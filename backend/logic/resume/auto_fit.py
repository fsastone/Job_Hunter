"""
PDF Auto-Fit Convergence Engine for RenderCV (v2.6+ / Typst).

Analyzes rendered PDF geometry using PyMuPDF (fitz) — page count, vertical fill
ratio, ink/text density, and orphan lines — and iteratively converges a RenderCV
YAML document to exactly 1 balanced page within aesthetic guardrails.
"""

from __future__ import annotations

import argparse
import copy
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pymupdf
import yaml

# Ensure real-time UTF-8 output on Windows
if sys.platform == "win32":
    if hasattr(sys.stdout, "buffer") and not isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)


# ---------------------------------------------------------------------------
# Unit helpers (pt / cm / em)
# ---------------------------------------------------------------------------
CM_TO_PT = 28.3464567


def parse_unit(value: Any, default_val: float, default_unit: str) -> Tuple[float, str]:
    """Parse RenderCV length string like '1.2cm', '10pt', '0.75em'."""
    if isinstance(value, (int, float)):
        return float(value), default_unit
    if not isinstance(value, str):
        return default_val, default_unit
    m = re.match(r"^\s*([0-9]*\.?[0-9]+)\s*([a-zA-Z%]+)?\s*$", value)
    if not m:
        return default_val, default_unit
    return float(m.group(1)), (m.group(2) or default_unit)


def fmt_unit(val: float, unit: str, decimals: int = 2) -> str:
    formatted = f"{val:.{decimals}f}".rstrip("0").rstrip(".")
    return f"{formatted}{unit}"


# ---------------------------------------------------------------------------
# PDF Metrics & Analysis
# ---------------------------------------------------------------------------
@dataclass
class OrphanLineInfo:
    text: str
    width_ratio: float
    y_pt: float


@dataclass
class PdfMetrics:
    page_count: int
    page_width_pt: float
    page_height_pt: float
    content_bottom_pt: float
    fill_ratio: float  # 0.0 ~ 1.0+ (on page 1)
    text_coverage_ratio: float  # fraction of content area covered by text boxes
    orphan_lines: List[OrphanLineInfo] = field(default_factory=list)
    status: str = "ok"  # "ok", "overflow", "underflow", "crowded"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["fill_ratio"] = round(self.fill_ratio, 4)
        d["text_coverage_ratio"] = round(self.text_coverage_ratio, 4)
        return d


def analyze_pdf(
    pdf_path: Path,
    top_margin_cm: float = 1.2,
    bottom_margin_cm: float = 1.1,
    left_margin_cm: float = 1.2,
    right_margin_cm: float = 1.2,
    orphan_threshold: float = 0.22,
) -> PdfMetrics:
    """Measure layout metrics of a rendered PDF without using any vision model."""
    doc = pymupdf.open(str(pdf_path))
    try:
        page_count = len(doc)
        page = doc[0]
        rect = page.rect
        page_w = rect.width
        page_h = rect.height

        top_pt = top_margin_cm * CM_TO_PT
        bottom_pt = bottom_margin_cm * CM_TO_PT
        left_pt = left_margin_cm * CM_TO_PT
        right_pt = right_margin_cm * CM_TO_PT

        # Footer exclusion zone: RenderCV places footer inside the bottom margin
        footer_cutoff_y = page_h - max(bottom_pt * 0.72, 18.0)

        text_dict = page.get_text("dict")
        content_bottom = top_pt
        total_line_area = 0.0
        content_width = max(page_w - left_pt - right_pt, 1.0)
        content_height = max(page_h - top_pt - bottom_pt, 1.0)

        orphans: List[OrphanLineInfo] = []

        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:  # text block only
                continue
            lines = block.get("lines", [])
            if not lines:
                continue

            # Collect non-footer lines in this block
            valid_lines = []
            for ln in lines:
                x0, y0, x1, y1 = ln["bbox"]
                line_text = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                if not line_text:
                    continue
                # Skip footer lines
                if y0 >= footer_cutoff_y and ("yaml" in line_text.lower() or "更新" in line_text or "page" in line_text.lower() or y1 > page_h - bottom_pt * 0.45):
                    continue
                valid_lines.append((x0, y0, x1, y1, line_text))
                if y1 > content_bottom:
                    content_bottom = y1
                total_line_area += max(0.0, (x1 - x0) * (y1 - y0))

            # Detect orphan trailing line in multi-line paragraphs/bullets
            if len(valid_lines) >= 2:
                prev_x0, _, prev_x1, _, _ = valid_lines[-2]
                last_x0, last_y0, last_x1, _, last_text = valid_lines[-1]
                prev_w = prev_x1 - prev_x0
                last_w = last_x1 - last_x0
                # Only flag if the preceding line was nearly full (>65% of content width)
                if prev_w >= content_width * 0.65:
                    width_ratio = last_w / content_width
                    if width_ratio <= orphan_threshold and len(last_text) <= 18:
                        orphans.append(
                            OrphanLineInfo(
                                text=last_text,
                                width_ratio=round(width_ratio, 3),
                                y_pt=round(last_y0, 1),
                            )
                        )

        fill_ratio = max(0.0, (content_bottom - top_pt) / content_height)
        text_coverage_ratio = total_line_area / (content_width * content_height)

        if page_count > 1:
            status = "overflow"
        elif fill_ratio < 0.85:
            status = "underflow"
        elif text_coverage_ratio > 0.72:
            status = "crowded"
        else:
            status = "ok"

        return PdfMetrics(
            page_count=page_count,
            page_width_pt=round(page_w, 1),
            page_height_pt=round(page_h, 1),
            content_bottom_pt=round(content_bottom, 1),
            fill_ratio=fill_ratio,
            text_coverage_ratio=text_coverage_ratio,
            orphan_lines=orphans,
            status=status,
        )
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# RenderCV Runner
# ---------------------------------------------------------------------------
def _find_rendercv_cmd() -> List[str]:
    """Locate rendercv executable inside the active venv first, then PATH."""
    py_dir = Path(sys.executable).parent
    for candidate in ("rendercv.exe", "rendercv"):
        exe = py_dir / candidate
        if exe.exists():
            return [str(exe)]
    which = shutil.which("rendercv")
    if which:
        return [which]
    return [sys.executable, "-m", "rendercv"]


def render_yaml_to_pdf(yaml_data: Dict[str, Any], output_pdf: Path) -> Tuple[bool, str]:
    """Render a RenderCV YAML dict to a target PDF path using a temp directory."""
    cmd_base = _find_rendercv_cmd()
    with tempfile.TemporaryDirectory(prefix="rendercv_fit_") as tmpdir:
        tmp_path = Path(tmpdir)
        yaml_file = tmp_path / "resume.yaml"
        out_dir = tmp_path / "out"

        with open(yaml_file, "w", encoding="utf-8") as f:
            yaml.safe_dump(yaml_data, f, allow_unicode=True, sort_keys=False)

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"

        cmd = cmd_base + [
            "render",
            str(yaml_file),
            "--pdf-path",
            str(out_dir / "resume.pdf"),
            "--dont-generate-markdown",
            "--dont-generate-html",
            "--dont-generate-png",
        ]
        result = subprocess.run(
            cmd,
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )

        pdf_candidate = out_dir / "resume.pdf"
        if result.returncode != 0 or not pdf_candidate.exists():
            # Fallback: try plain `rendercv render` in case CLI flags differ
            fallback = subprocess.run(
                cmd_base + ["render", str(yaml_file)],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
            pdfs = list(tmp_path.glob("**/*.pdf"))
            if fallback.returncode != 0 or not pdfs:
                err = (result.stderr or result.stdout or fallback.stderr or fallback.stdout).strip()
                return False, err
            pdf_candidate = max(pdfs, key=lambda p: p.stat().st_mtime)

        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(pdf_candidate), str(output_pdf))
        return True, ""


# ---------------------------------------------------------------------------
# Auto-Fit Convergence Engine
# ---------------------------------------------------------------------------
@dataclass
class AutoFitGuardrails:
    min_body_pt: float = 9.0
    max_body_pt: float = 10.4
    body_step_pt: float = 0.2
    min_line_spacing_em: float = 0.62
    max_line_spacing_em: float = 0.85
    min_top_margin_cm: float = 0.85
    min_bottom_margin_cm: float = 0.85
    min_section_above_cm: float = 0.32
    min_section_below_cm: float = 0.16
    min_entry_gap_cm: float = 0.10
    min_item_gap_cm: float = 0.02
    min_header_conn_cm: float = 0.35
    target_fill_min: float = 0.86
    target_fill_max: float = 0.97


@dataclass
class AutoFitResult:
    success: bool
    converged: bool
    iterations: int
    stage_reached: str
    metrics: Optional[PdfMetrics]
    yaml_data: Dict[str, Any]
    applied_changes: List[str] = field(default_factory=list)
    error: str = ""

    def to_summary(self) -> Dict[str, Any]:
        design = self.yaml_data.get("design", {})
        return {
            "success": self.success,
            "converged": self.converged,
            "iterations": self.iterations,
            "stage_reached": self.stage_reached,
            "metrics": self.metrics.to_dict() if self.metrics else None,
            "applied_changes": self.applied_changes,
            "design_snapshot": {
                "body_font_size": design.get("typography", {}).get("font_size", {}).get("body"),
                "line_spacing": design.get("typography", {}).get("line_spacing"),
                "top_margin": design.get("page", {}).get("top_margin"),
                "bottom_margin": design.get("page", {}).get("bottom_margin"),
                "section_space_above": design.get("section_titles", {}).get("space_above"),
                "section_space_below": design.get("section_titles", {}).get("space_below"),
                "item_gap": design.get("entries", {}).get("highlights", {}).get("space_between_items"),
            },
            "error": self.error,
        }


def _extract_margins(yaml_data: Dict[str, Any]) -> Tuple[float, float, float, float]:
    page = yaml_data.get("design", {}).get("page", {})
    top_v, _ = parse_unit(page.get("top_margin"), 1.2, "cm")
    bot_v, _ = parse_unit(page.get("bottom_margin"), 1.1, "cm")
    left_v, _ = parse_unit(page.get("left_margin"), 1.2, "cm")
    right_v, _ = parse_unit(page.get("right_margin"), 1.2, "cm")
    return top_v, bot_v, left_v, right_v


def _interpolate_spacing(
    base_yaml: Dict[str, Any],
    factor: float,
    g: AutoFitGuardrails,
) -> Dict[str, Any]:
    """Interpolate spacing parameters between baseline (factor=0) and guardrails (factor=1)."""
    data = copy.deepcopy(base_yaml)
    design = data.setdefault("design", {})

    def lerp_field(container: Dict[str, Any], key: str, default_val: float, target_val: float, unit: str):
        cur_val, cur_unit = parse_unit(container.get(key), default_val, unit)
        new_val = cur_val + (min(cur_val, target_val) - cur_val) * factor
        container[key] = fmt_unit(new_val, cur_unit, 2)

    page = design.setdefault("page", {})
    lerp_field(page, "top_margin", 1.2, g.min_top_margin_cm, "cm")
    lerp_field(page, "bottom_margin", 1.1, g.min_bottom_margin_cm, "cm")

    sec_titles = design.setdefault("section_titles", {})
    lerp_field(sec_titles, "space_above", 0.6, g.min_section_above_cm, "cm")
    lerp_field(sec_titles, "space_below", 0.3, g.min_section_below_cm, "cm")

    sections = design.setdefault("sections", {})
    lerp_field(sections, "space_between_regular_entries", 0.2, g.min_entry_gap_cm, "cm")

    highlights = design.setdefault("entries", {}).setdefault("highlights", {})
    lerp_field(highlights, "space_between_items", 0.05, g.min_item_gap_cm, "cm")

    header = design.setdefault("header", {})
    lerp_field(header, "space_below_connections", 0.7, g.min_header_conn_cm, "cm")
    lerp_field(header, "space_below_name", 0.5, 0.30, "cm")

    return data


def _expand_spacing(
    base_yaml: Dict[str, Any],
    factor: float,
    g: AutoFitGuardrails,
) -> Dict[str, Any]:
    """Gently relax spacing & line_spacing when page 1 has too much bottom whitespace."""
    data = copy.deepcopy(base_yaml)
    design = data.setdefault("design", {})

    def relax_field(container: Dict[str, Any], key: str, default_val: float, max_val: float, unit: str):
        cur_val, cur_unit = parse_unit(container.get(key), default_val, unit)
        target = max(cur_val, max_val)
        new_val = cur_val + (target - cur_val) * factor
        container[key] = fmt_unit(new_val, cur_unit, 2)

    sec_titles = design.setdefault("section_titles", {})
    relax_field(sec_titles, "space_above", 0.6, 0.85, "cm")
    relax_field(sec_titles, "space_below", 0.3, 0.42, "cm")

    sections = design.setdefault("sections", {})
    relax_field(sections, "space_between_regular_entries", 0.2, 0.32, "cm")

    highlights = design.setdefault("entries", {}).setdefault("highlights", {})
    relax_field(highlights, "space_between_items", 0.05, 0.14, "cm")

    typo = design.setdefault("typography", {})
    relax_field(typo, "line_spacing", 0.75, g.max_line_spacing_em, "em")

    return data


def auto_fit_resume(
    yaml_data: Dict[str, Any],
    output_pdf: Path,
    guardrails: Optional[AutoFitGuardrails] = None,
    allow_expand: bool = True,
) -> AutoFitResult:
    """
    Iteratively render and adjust RenderCV YAML design parameters to converge
    on exactly 1 well-balanced page.
    """
    g = guardrails or AutoFitGuardrails()
    base_yaml = copy.deepcopy(yaml_data)
    iterations = 0
    changes: List[str] = []

    def evaluate(candidate: Dict[str, Any]) -> Tuple[bool, Optional[PdfMetrics], str]:
        nonlocal iterations
        iterations += 1
        ok, err = render_yaml_to_pdf(candidate, output_pdf)
        if not ok:
            return False, None, err
        margins = _extract_margins(candidate)
        metrics = analyze_pdf(output_pdf, *margins)
        return True, metrics, ""

    # 0. Baseline evaluation
    ok, metrics, err = evaluate(base_yaml)
    if not ok or metrics is None:
        return AutoFitResult(
            success=False,
            converged=False,
            iterations=iterations,
            stage_reached="baseline_failed",
            metrics=None,
            yaml_data=base_yaml,
            error=err,
        )

    # Already balanced 1 page
    if metrics.page_count == 1 and metrics.fill_ratio >= g.target_fill_min:
        return AutoFitResult(
            success=True,
            converged=True,
            iterations=iterations,
            stage_reached="baseline_ok",
            metrics=metrics,
            yaml_data=base_yaml,
            applied_changes=["原始排版已剛好為 1 頁且留白均衡，無需調整"],
        )

    # Case A: Underflow (1 page but too empty at bottom) -> gently expand
    if metrics.page_count == 1 and metrics.fill_ratio < g.target_fill_min:
        if not allow_expand:
            return AutoFitResult(
                success=True,
                converged=True,
                iterations=iterations,
                stage_reached="baseline_underflow_kept",
                metrics=metrics,
                yaml_data=base_yaml,
                applied_changes=["目前為 1 頁（留白較多，未啟用自動補白）"],
            )

        best_yaml = base_yaml
        best_metrics = metrics
        for factor in (0.35, 0.7, 1.0):
            cand = _expand_spacing(base_yaml, factor, g)
            ok, m, err = evaluate(cand)
            if not ok or m is None:
                break
            if m.page_count == 1 and m.fill_ratio <= g.target_fill_max:
                best_yaml = cand
                best_metrics = m
                if m.fill_ratio >= g.target_fill_min:
                    break
            else:
                # Re-render best_yaml so output_pdf matches best_yaml
                render_yaml_to_pdf(best_yaml, output_pdf)
                break

        if best_yaml is not base_yaml:
            changes.append(
                f"自動補白：放寬段距與行距，滿版率 {metrics.fill_ratio*100:.1f}% → {best_metrics.fill_ratio*100:.1f}%"
            )
        return AutoFitResult(
            success=True,
            converged=True,
            iterations=iterations,
            stage_reached="stage_expand",
            metrics=best_metrics,
            yaml_data=best_yaml,
            applied_changes=changes or ["保留原始單頁排版"],
        )

    # Case B: Overflow (> 1 page) -> Stage 1: Spacing compression
    for factor in (0.35, 0.7, 1.0):
        cand = _interpolate_spacing(base_yaml, factor, g)
        ok, m, err = evaluate(cand)
        if not ok or m is None:
            return AutoFitResult(
                success=False,
                converged=False,
                iterations=iterations,
                stage_reached="stage1_error",
                metrics=metrics,
                yaml_data=base_yaml,
                error=err,
            )
        if m.page_count == 1:
            changes.append(f"Stage 1 間距微收（係數 {factor:.2f}）成功收斂至 1 頁（滿版率 {m.fill_ratio*100:.1f}%）")
            return AutoFitResult(
                success=True,
                converged=True,
                iterations=iterations,
                stage_reached="stage1_spacing",
                metrics=m,
                yaml_data=cand,
                applied_changes=changes,
            )

    # Stage 2: Typography compression (on top of Stage 1 max spacing compression)
    stage1_max = _interpolate_spacing(base_yaml, 1.0, g)
    changes.append("Stage 1 間距收斂至護欄下限仍超頁，進入 Stage 2 字體／行距微調")

    typo = stage1_max.setdefault("design", {}).setdefault("typography", {})
    font_sizes = typo.setdefault("font_size", {})
    cur_body, body_unit = parse_unit(font_sizes.get("body"), 10.0, "pt")
    cur_ls, ls_unit = parse_unit(typo.get("line_spacing"), 0.75, "em")

    cand = copy.deepcopy(stage1_max)
    last_metrics = metrics
    step = 0
    while cur_body > g.min_body_pt + 1e-6 or cur_ls > g.min_line_spacing_em + 1e-6:
        step += 1
        if cur_body > g.min_body_pt + 1e-6:
            cur_body = max(g.min_body_pt, round(cur_body - g.body_step_pt, 2))
        if cur_ls > g.min_line_spacing_em + 1e-6:
            cur_ls = max(g.min_line_spacing_em, round(cur_ls - 0.03, 2))

        cand = copy.deepcopy(stage1_max)
        cand["design"]["typography"]["font_size"]["body"] = fmt_unit(cur_body, body_unit, 1)
        cand["design"]["typography"]["line_spacing"] = fmt_unit(cur_ls, ls_unit, 2)

        ok, m, err = evaluate(cand)
        if not ok or m is None:
            return AutoFitResult(
                success=False,
                converged=False,
                iterations=iterations,
                stage_reached="stage2_error",
                metrics=last_metrics,
                yaml_data=cand,
                error=err,
            )
        last_metrics = m
        if m.page_count == 1:
            changes.append(
                f"Stage 2 調整字體至 {fmt_unit(cur_body, body_unit, 1)}、行距至 {fmt_unit(cur_ls, ls_unit, 2)}，成功收斂至 1 頁（滿版率 {m.fill_ratio*100:.1f}%）"
            )
            return AutoFitResult(
                success=True,
                converged=True,
                iterations=iterations,
                stage_reached="stage2_typography",
                metrics=m,
                yaml_data=cand,
                applied_changes=changes,
            )

    # Reached guardrails and still > 1 page
    changes.append(
        f"已達美感護欄下限（字體 {g.min_body_pt}pt / 行距 {g.min_line_spacing_em}em）仍為 {last_metrics.page_count} 頁，建議刪減孤行或停用次要條目"
    )
    return AutoFitResult(
        success=True,
        converged=False,
        iterations=iterations,
        stage_reached="guardrail_limit_reached",
        metrics=last_metrics,
        yaml_data=cand,
        applied_changes=changes,
    )


def main():
    parser = argparse.ArgumentParser(description="RenderCV 單頁自動收斂引擎")
    parser.add_argument("yaml_path", type=str, help="輸入的 RenderCV YAML 路徑")
    parser.add_argument("--out-pdf", type=str, default=None, help="輸出 PDF 路徑")
    parser.add_argument("--save-yaml", type=str, default=None, help="另存收斂後的 YAML 路徑")
    parser.add_argument("--no-expand", action="store_true", help="停用留白過多時的自動補白")
    args = parser.parse_args()

    yaml_path = Path(args.yaml_path).resolve()
    if not yaml_path.exists():
        print(f"[Error] 找不到 YAML 檔案: {yaml_path}")
        sys.exit(1)

    with open(yaml_path, "r", encoding="utf-8") as f:
        yaml_data = yaml.safe_load(f)

    out_pdf = Path(args.out_pdf).resolve() if args.out_pdf else yaml_path.with_suffix(".autofit.pdf")
    print(f"[AutoFit] 開始處理: {yaml_path.name}")
    res = auto_fit_resume(yaml_data, out_pdf, allow_expand=not args.no_expand)

    if not res.success:
        print(f"[Error] 渲染失敗: {res.error}")
        sys.exit(1)

    m = res.metrics
    print(f"[Result] 收斂狀態: {'成功 (1 頁)' if res.converged else '未完全收斂'} | 階段: {res.stage_reached} | 迭代次數: {res.iterations}")
    if m:
        print(f"[Metrics] 頁數: {m.page_count} | 垂直填滿率: {m.fill_ratio*100:.1f}% | 文字覆蓋率: {m.text_coverage_ratio*100:.1f}% | 狀態: {m.status}")
        if m.orphan_lines:
            print(f"[Orphans] 偵測到 {len(m.orphan_lines)} 處孤行（微調字數可省一整行）:")
            for o in m.orphan_lines:
                print(f"  - 「{o.text}」 (行寬佔比 {o.width_ratio*100:.0f}%)")
    for ch in res.applied_changes:
        print(f"  * {ch}")
    print(f"[Output] PDF 已輸出至: {out_pdf}")

    if args.save_yaml:
        save_p = Path(args.save_yaml).resolve()
        with open(save_p, "w", encoding="utf-8") as f:
            yaml.safe_dump(res.yaml_data, f, allow_unicode=True, sort_keys=False)
        print(f"[Output] 收斂後 YAML 已儲存至: {save_p}")


if __name__ == "__main__":
    main()
