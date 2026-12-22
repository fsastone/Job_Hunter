"""
Zero-Token Local Job Scoring Engine.

Combines:
1. CompanyScorer (twstock public company lookup, foreign keywords, blacklist, salary annualization)
2. User-editable target_companies whitelist + weighted keywords (scoring_keywords.yaml)
3. Unified categorized tag output for clean color-coded rendering:
   - gold: annual salary >= 100萬
   - purple: company tags (上市櫃, 外商/國際, 目標名企, 薪資面議)
   - green: core keywords
   - blue: bonus keywords
   - red: red flags & blacklist penalties
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

CURRENT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = CURRENT_DIR.parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.logic.analyzer.company_scorer import CompanyScorer
from backend.logic.resume.bank_manager import load_master_bank, strip_markdown

KEYWORDS_CONFIG_PATH = CURRENT_DIR / "scoring_keywords.yaml"
KEYWORDS_EXAMPLE_PATH = CURRENT_DIR / "scoring_keywords.example.yaml"

_COMPANY_SCORER_SINGLETON: Optional[CompanyScorer] = None


def _get_company_scorer() -> CompanyScorer:
    global _COMPANY_SCORER_SINGLETON
    if _COMPANY_SCORER_SINGLETON is None:
        _COMPANY_SCORER_SINGLETON = CompanyScorer()
    return _COMPANY_SCORER_SINGLETON


def load_keywords_config(path: Path = KEYWORDS_CONFIG_PATH) -> Dict[str, Any]:
    if not path.exists() and KEYWORDS_EXAMPLE_PATH.exists():
        shutil.copy2(str(KEYWORDS_EXAMPLE_PATH), str(path))
        print(f"[Bootstrap] 首次啟動：已從 {KEYWORDS_EXAMPLE_PATH.name} 自動建立 {path.name}")
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data.setdefault("weights", {})
    data.setdefault("target_companies", [])
    data.setdefault("core_keywords", [])
    data.setdefault("bonus_keywords", [])
    data.setdefault("red_flag_keywords", [])
    data.setdefault("external_export_dir", str(PROJECT_ROOT / "output" / "resumes"))
    return data


def save_keywords_config(config: Dict[str, Any], path: Path = KEYWORDS_CONFIG_PATH) -> Dict[str, Any]:
    w = config.get("weights", {})
    cleaned = {
        "weights": {
            "base_score": int(w.get("base_score", 35)),
            "core_weight": int(w.get("core_weight", 6)),
            "bonus_weight": int(w.get("bonus_weight", 2)),
            "red_flag_weight": int(w.get("red_flag_weight", -15)),
            "company_public_bonus": int(w.get("company_public_bonus", 15)),
            "company_foreign_bonus": int(w.get("company_foreign_bonus", 15)),
            "company_target_bonus": int(w.get("company_target_bonus", 15)),
            "salary_1m_bonus": int(w.get("salary_1m_bonus", 15)),
            "salary_negotiable_bonus": int(w.get("salary_negotiable_bonus", 3)),
            "company_blacklist_penalty": int(w.get("company_blacklist_penalty", -40)),
        },
        "external_export_dir": str(config.get("external_export_dir") or "").strip(),
        "target_companies": [k.strip() for k in config.get("target_companies", []) if str(k).strip()],
        "core_keywords": [k.strip() for k in config.get("core_keywords", []) if str(k).strip()],
        "bonus_keywords": [k.strip() for k in config.get("bonus_keywords", []) if str(k).strip()],
        "red_flag_keywords": [k.strip() for k in config.get("red_flag_keywords", []) if str(k).strip()],
    }
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cleaned, f, allow_unicode=True, sort_keys=False)
    return cleaned


def _keyword_in_text(keyword: str, text_lower: str) -> bool:
    kw = keyword.strip().lower()
    if not kw:
        return False
    if re.fullmatch(r"[a-z0-9/+#.-]{1,4}", kw):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text_lower))
    return kw in text_lower


def _recommend_preset_locally(jd_lower: str, bank: Dict[str, Any]) -> Dict[str, str]:
    presets = bank.get("presets", {})
    summaries = bank.get("summaries", {})
    best_pid = bank.get("default_preset") or next(iter(presets.keys()))
    best_score = -1

    for pid, pdata in presets.items():
        score = 0
        skills = [s.strip() for s in pdata.get("tech_skills", "").split(",") if s.strip()]
        for sk in skills:
            if _keyword_in_text(sk, jd_lower):
                score += 3
        sum_text = strip_markdown(summaries.get(pdata.get("summary_id", ""), {}).get("text", "")).lower()
        for cue in ["軟硬體", "ai", "跨國", "b2b", "poc", "現場", "標案", "資料治理", "sop", "變更控制", "合約", "風險"]:
            if cue in sum_text and cue in jd_lower:
                score += 2
        if score > best_score:
            best_score = score
            best_pid = pid

    return {
        "recommended_preset_id": best_pid,
        "recommended_preset_name": presets.get(best_pid, {}).get("name", best_pid),
    }


def score_job_locally(job: Dict[str, Any]) -> Dict[str, Any]:
    """Compute objective, zero-token match score combining CompanyScorer + scoring_keywords.yaml."""
    cfg = load_keywords_config()
    w = cfg.get("weights", {})
    bank = load_master_bank("zh")

    title = job.get("title", "") or ""
    company = job.get("company", "") or ""
    desc = job.get("description", "") or ""
    req = job.get("requirements", "") or ""
    salary_raw = job.get("salary_raw", "") or ""

    full_text = f"{title}\n{company}\n{desc}\n{req}".lower()
    company_lower = company.lower()

    # Unified color-coded tags list: {label, color}
    # color in: "gold" | "purple" | "green" | "blue" | "red"
    scored_tags: List[Dict[str, str]] = []

    # 1. Keyword matching
    matched_core = [k for k in cfg.get("core_keywords", []) if _keyword_in_text(k, full_text)]
    matched_bonus = [k for k in cfg.get("bonus_keywords", []) if _keyword_in_text(k, full_text)]
    red_flags = [k for k in cfg.get("red_flag_keywords", []) if _keyword_in_text(k, full_text)]

    core_pts = min(30, len(matched_core) * int(w.get("core_weight", 6)))
    bonus_pts = min(16, len(matched_bonus) * int(w.get("bonus_weight", 2)))
    red_pts = len(red_flags) * int(w.get("red_flag_weight", -15))

    # 2. Company & salary evaluation via CompanyScorer + target_companies whitelist
    scorer = _get_company_scorer()
    comp_tags: List[str] = []
    comp_pts = 0
    salary_pts = 0
    has_enterprise_bonus = False

    # Target companies whitelist match (catches TI, Synology, NVIDIA, etc.)
    matched_target_comp = next(
        (tc for tc in cfg.get("target_companies", []) if _keyword_in_text(tc, company_lower)),
        None,
    )
    if matched_target_comp:
        comp_tags.append("目標名企")
        scored_tags.append({"label": "目標名企", "color": "purple"})
        comp_pts += int(w.get("company_target_bonus", 15))
        has_enterprise_bonus = True

    try:
        _, raw_tags = scorer.calculate_score(
            {
                "company_name": company,
                "salary_raw": salary_raw,
                "salary_type": None,
                "title": title,
            }
        )
        for t in raw_tags:
            if "上市櫃" in t:
                comp_tags.append(t)
                scored_tags.append({"label": t, "color": "purple"})
                if not has_enterprise_bonus:
                    comp_pts += int(w.get("company_public_bonus", 15))
                    has_enterprise_bonus = True
                else:
                    comp_pts += 5  # secondary stacking bonus
            elif "外商" in t:
                comp_tags.append(t)
                scored_tags.append({"label": t, "color": "purple"})
                if not has_enterprise_bonus:
                    comp_pts += int(w.get("company_foreign_bonus", 15))
                    has_enterprise_bonus = True
                else:
                    comp_pts += 5
            elif "預估年薪" in t:
                comp_tags.append(t)
                m_sal = re.search(r"(\d+)", t)
                wan = int(m_sal.group(1)) if m_sal else 0
                if wan >= 100:
                    salary_pts += int(w.get("salary_1m_bonus", 15))
                    scored_tags.append({"label": f"💰 {t}", "color": "gold"})
                else:
                    scored_tags.append({"label": t, "color": "purple"})
            elif "薪資面議" in t:
                comp_tags.append(t)
                salary_pts += int(w.get("salary_negotiable_bonus", 3))
                scored_tags.append({"label": t, "color": "purple"})
            elif "黑名單" in t or "領域不符" in t:
                comp_tags.append(t)
                comp_pts += int(w.get("company_blacklist_penalty", -40))
                if t not in red_flags:
                    red_flags.append(t)
    except Exception as e:
        comp_tags.append(f"評分異常: {e}")

    # Append keyword tags in order: green (core) -> blue (bonus) -> red (penalties)
    for k in matched_core:
        scored_tags.append({"label": k, "color": "green"})
    for k in matched_bonus:
        scored_tags.append({"label": k, "color": "blue"})
    for k in red_flags:
        scored_tags.append({"label": f"⚠️ {k}", "color": "red"})

    base_score = int(w.get("base_score", 35))
    total_score = max(0, min(100, base_score + comp_pts + salary_pts + core_pts + bonus_pts + red_pts))

    rec = _recommend_preset_locally(full_text, bank)

    reason_parts = [f"基礎 {base_score}"]
    if comp_pts:
        reason_parts.append(f"企業 {comp_pts:+d}")
    if salary_pts:
        reason_parts.append(f"薪資 {salary_pts:+d}")
    if core_pts:
        reason_parts.append(f"核心詞 +{core_pts}")
    if bonus_pts:
        reason_parts.append(f"次要詞 +{bonus_pts}")
    if red_pts:
        reason_parts.append(f"紅旗 {red_pts:+d}")

    return {
        "mode": "local",
        "match_score": total_score,
        "recommended_preset_id": rec["recommended_preset_id"],
        "recommended_preset_name": rec["recommended_preset_name"],
        "reason": " ｜ ".join(reason_parts),
        "scored_tags": scored_tags,
        "company_tags": comp_tags,
        "matched_keywords": matched_core + matched_bonus,
        "matched_core": matched_core,
        "matched_bonus": matched_bonus,
        "red_flags": red_flags,
        "breakdown": {
            "base": base_score,
            "company_pts": comp_pts,
            "salary_pts": salary_pts,
            "core_pts": core_pts,
            "bonus_pts": bonus_pts,
            "red_flag_pts": red_pts,
        },
    }
