"""
FastAPI Backend for Job Hunter Resume Studio (Bilingual + Paired Presets + 104 Plain Text).

Provides endpoints for:
- Loading/saving ZH & EN master banks with immutable preset ID pairing & fallback
- Renaming presets cleanly without breaking ZH <-> EN links
- Live RenderCV compilation + PyMuPDF layout telemetry + 104 Markdown-free plain text
- One-click Auto-Fit 1-page convergence
- Paired Application Snapshot export (with optional save-as-new/paired preset) & history
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

# Ensure real-time UTF-8 output on Windows
if sys.platform == "win32":
    if hasattr(sys.stdout, "buffer") and not isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

API_DIR = Path(__file__).resolve().parent
BACKEND_DIR = API_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from backend.core.database import (
    get_job_by_id,
    init_db,
    list_application_snapshots,
    upsert_captured_job,
)
from backend.logic.resume.auto_fit import (
    _extract_margins,
    analyze_pdf,
    auto_fit_resume,
    render_yaml_to_pdf,
)
from backend.logic.resume.bank_manager import (
    build_workspace_state,
    compile_state_to_plain_text_104,
    compile_state_to_rendercv_yaml,
    create_application_snapshot,
    create_or_bind_preset,
    load_master_bank,
    rename_preset,
    sync_state_back_to_bank,
)
from backend.logic.resume.job_analyzer import analyze_job_against_bank

FRONTEND_HTML = PROJECT_ROOT / "frontend" / "index.html"
PREVIEW_PDF_PATH = PROJECT_ROOT / "output" / ".studio_preview.pdf"

app = FastAPI(title="Job Hunter Resume Studio", version="1.1.0")

# Allow local browser extension (Edge / Chrome) & localhost calls
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StatePayload(BaseModel):
    state: Dict[str, Any]
    allow_expand: bool = True


class RenamePresetPayload(BaseModel):
    lang: str = "zh"
    preset_id: str
    new_name: str


class ExportSnapshotPayload(BaseModel):
    state: Dict[str, Any]
    company: str
    role_title: str
    job_url: str = ""
    notes: str = ""
    run_autofit: bool = False
    save_as_preset: bool = False
    new_preset_name: str = ""
    bind_pair_id: Optional[str] = None


class CaptureJobPayload(BaseModel):
    url: str
    title: str
    company: str
    description: str = ""
    requirements: str = ""
    location: str = ""
    salary_raw: str = ""
    source: str = "edge_extension"
    run_analysis: bool = True
    use_ai: bool = True


@app.on_event("startup")
def _startup():
    init_db()
    PREVIEW_PDF_PATH.parent.mkdir(parents=True, exist_ok=True)


@app.get("/", response_class=HTMLResponse)
def serve_ui():
    if not FRONTEND_HTML.exists():
        raise HTTPException(status_code=404, detail="frontend/index.html not found")
    return HTMLResponse(content=FRONTEND_HTML.read_text(encoding="utf-8"))


@app.get("/api/bank")
def get_bank_workspace(
    lang: str = Query(default="zh", pattern="^(zh|en)$"),
    preset: Optional[str] = Query(default=None),
    target_pair_id: Optional[str] = Query(default=None),
    target_pair_name: Optional[str] = Query(default=None),
):
    try:
        bank = load_master_bank(lang)
        state = build_workspace_state(
            bank,
            lang=lang,
            preset_key=preset,
            target_pair_id=target_pair_id,
            target_pair_name=target_pair_name,
        )
        presets_meta = [
            {"key": k, "name": v.get("name", k)}
            for k, v in bank.get("presets", {}).items()
        ]
        summaries_meta = [
            {"id": k, "label": v.get("label", k), "text": v.get("text", "")}
            for k, v in bank.get("summaries", {}).items()
        ]
        return {
            "lang": lang,
            "presets": presets_meta,
            "summaries": summaries_meta,
            "state": state,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/bank/rename")
def api_rename_preset(payload: RenamePresetPayload):
    try:
        res = rename_preset(payload.lang, payload.preset_id, payload.new_name)
        return {"success": True, "renamed": res}
    except (ValueError, KeyError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/render")
def render_preview(payload: StatePayload):
    rendercv_yaml = compile_state_to_rendercv_yaml(payload.state)
    ok, err = render_yaml_to_pdf(rendercv_yaml, PREVIEW_PDF_PATH)
    if not ok:
        raise HTTPException(status_code=400, detail=f"RenderCV 渲染失敗: {err}")

    margins = _extract_margins(rendercv_yaml)
    metrics = analyze_pdf(PREVIEW_PDF_PATH, *margins)
    yaml_str = yaml.safe_dump(rendercv_yaml, allow_unicode=True, sort_keys=False, width=1000)
    plain_text_104 = compile_state_to_plain_text_104(payload.state)
    return {
        "success": True,
        "metrics": metrics.to_dict(),
        "design": rendercv_yaml.get("design", {}),
        "yaml_text": yaml_str,
        "plain_text_104": plain_text_104,
    }


@app.post("/api/autofit")
def run_autofit(payload: StatePayload):
    rendercv_yaml = compile_state_to_rendercv_yaml(payload.state)
    res = auto_fit_resume(
        rendercv_yaml,
        PREVIEW_PDF_PATH,
        allow_expand=payload.allow_expand,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=f"自動收斂失敗: {res.error}")

    yaml_str = yaml.safe_dump(res.yaml_data, allow_unicode=True, sort_keys=False, width=1000)
    plain_text_104 = compile_state_to_plain_text_104(payload.state)
    return {
        "success": True,
        "summary": res.to_summary(),
        "design": res.yaml_data.get("design", {}),
        "yaml_text": yaml_str,
        "plain_text_104": plain_text_104,
    }


@app.post("/api/bank/save")
def save_to_bank(payload: StatePayload):
    try:
        lang = payload.state.get("lang", "zh")
        sync_state_back_to_bank(payload.state, lang=lang)
        bank_file = "master_bank_en.yaml" if lang == "en" else "master_bank.yaml"
        return {"success": True, "message": f"已同步儲存至 {bank_file}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/preview.pdf")
def get_preview_pdf():
    if not PREVIEW_PDF_PATH.exists():
        raise HTTPException(status_code=404, detail="尚未產生預覽 PDF")
    return FileResponse(
        path=str(PREVIEW_PDF_PATH),
        media_type="application/pdf",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.post("/api/applications/export")
def export_application(payload: ExportSnapshotPayload):
    if not payload.company.strip() or not payload.role_title.strip():
        raise HTTPException(status_code=400, detail="請填寫公司名稱與應徵職稱")

    lang = payload.state.get("lang", "zh")
    preset_id = payload.state.get("preset_key", "CMPM")
    preset_name = payload.state.get("preset_name", preset_id)
    created_preset = None

    # Optional: Save this tailored version as a new preset (or bind to target_pair_id)
    if payload.save_as_preset:
        target_name = payload.new_preset_name.strip()
        if not target_name:
            raise HTTPException(status_code=400, detail="勾選另存為新角色預設時，請輸入角色名稱")
        created_preset = create_or_bind_preset(
            state=payload.state,
            new_name=target_name,
            explicit_preset_id=payload.bind_pair_id or None,
            lang=lang,
        )
        preset_id = created_preset["preset_id"]
        preset_name = created_preset["name"]

    rendercv_yaml = compile_state_to_rendercv_yaml(payload.state)
    if payload.run_autofit:
        res = auto_fit_resume(rendercv_yaml, PREVIEW_PDF_PATH)
        if not res.success:
            raise HTTPException(status_code=400, detail=f"自動收斂失敗: {res.error}")
        rendercv_yaml = res.yaml_data
    else:
        ok, err = render_yaml_to_pdf(rendercv_yaml, PREVIEW_PDF_PATH)
        if not ok:
            raise HTTPException(status_code=400, detail=f"RenderCV 渲染失敗: {err}")

    plain_text_104 = compile_state_to_plain_text_104(payload.state)
    snap = create_application_snapshot(
        company=payload.company.strip(),
        role_title=payload.role_title.strip(),
        preset_id=preset_id,
        preset_name=preset_name,
        lang=lang,
        rendercv_yaml=rendercv_yaml,
        rendered_pdf_path=PREVIEW_PDF_PATH,
        plain_text_104=plain_text_104,
        job_url=payload.job_url.strip(),
        notes=payload.notes.strip(),
    )
    return {
        "success": True,
        "snapshot": snap,
        "created_preset": created_preset,
    }


@app.get("/api/applications")
def get_applications():
    return {"applications": list_application_snapshots(limit=50)}


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "Job Hunter Resume Studio", "version": "1.2.0"}


@app.post("/api/jobs/capture")
def capture_job_from_extension(payload: CaptureJobPayload):
    import json

    if not payload.title.strip() or not payload.url.strip():
        raise HTTPException(status_code=400, detail="職缺標題與網址不可為空")

    job_dict = {
        "url": payload.url.strip(),
        "title": payload.title.strip(),
        "company": payload.company.strip() or "未命名公司",
        "description": payload.description.strip(),
        "requirements": payload.requirements.strip(),
        "location": payload.location.strip(),
        "salary_raw": payload.salary_raw.strip(),
    }

    analysis = None
    if payload.run_analysis:
        analysis = analyze_job_against_bank(job_dict, use_ai=payload.use_ai)

    job_id = upsert_captured_job(
        url=job_dict["url"],
        title=job_dict["title"],
        company=job_dict["company"],
        description=job_dict["description"],
        requirements=job_dict["requirements"],
        location=job_dict["location"],
        salary_raw=job_dict["salary_raw"],
        source_tag=payload.source,
        analysis_json=json.dumps(analysis, ensure_ascii=False) if analysis else "",
    )

    rec_preset = analysis.get("recommended_preset_id", "CMPM") if analysis else "CMPM"
    return {
        "success": True,
        "job_id": job_id,
        "analysis": analysis,
        "studio_url": f"http://127.0.0.1:8765/?job_id={job_id}&preset={rec_preset}",
    }


@app.get("/api/jobs/{job_id}")
def get_captured_job(job_id: int):
    import json

    job = get_job_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"找不到職缺 ID: {job_id}")

    analysis = None
    raw_analysis = job.get("analysis_tags") or ""
    if raw_analysis.startswith("{"):
        try:
            analysis = json.loads(raw_analysis)
        except Exception:
            analysis = None

    return {"job": job, "analysis": analysis}
