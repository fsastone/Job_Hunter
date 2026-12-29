"""
FastAPI Backend for Job Hunter Resume Studio (v2.0).

Architecture:
- Edge Extension -> 0-token local dual scoring (CompanyScorer + scoring_keywords.yaml)
- SQLite Job Lifecycle -> 7-day auto-cleanup (delete unused, archive used) + full UI CRUD
- Resume Studio -> Select preset first, then single-shot LLM call (gemini-3.5-flash-lite)
  sending ONLY the selected resume + JD for bullet advice + 104 cover letter
"""

from __future__ import annotations

import io
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

# Ensure real-time UTF-8 output on Windows (safe when running under pythonw.exe where stdout is None)
if sys.platform == "win32" and sys.stdout is not None:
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
    cleanup_stale_jobs,
    delete_saved_job,
    get_application_by_id,
    get_job_by_id,
    init_db,
    list_application_snapshots,
    list_saved_jobs,
    update_job_analysis,
    update_saved_job,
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
    delete_preset,
    find_duplicate_preset_by_name,
    load_master_bank,
    rename_preset,
    set_default_preset,
    sync_state_back_to_bank,
)
from backend.logic.resume.job_analyzer import (
    DEFAULT_USER_PROMPT_GUIDANCE,
    analyze_selected_resume_for_job,
    load_prompt_guidance,
    save_prompt_guidance,
    translate_zh_to_en_with_style,
)
from backend.logic.resume.local_scorer import (
    load_keywords_config,
    save_keywords_config,
    score_job_locally,
)

FRONTEND_HTML = PROJECT_ROOT / "frontend" / "index.html"
PREVIEW_PDF_PATH = PROJECT_ROOT / "output" / ".studio_preview.pdf"

app = FastAPI(title="Job Hunter Resume Studio", version="2.0.0")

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


class PresetIdPayload(BaseModel):
    lang: str = "zh"
    preset_id: str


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
    overwrite_existing: bool = False


class JobScorePayload(BaseModel):
    url: str = ""
    title: str = ""
    company: str = ""
    description: str = ""
    requirements: str = ""
    location: str = ""
    salary_raw: str = ""
    source: str = "edge_extension"


class UpdateJobPayload(BaseModel):
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    salary_raw: Optional[str] = None
    url: Optional[str] = None
    description: Optional[str] = None
    requirements: Optional[str] = None
    lifecycle_status: Optional[str] = None


class KeywordsConfigPayload(BaseModel):
    weights: Dict[str, int]
    external_export_dir: str = ""
    target_companies: List[str] = []
    core_keywords: List[str]
    bonus_keywords: List[str]
    red_flag_keywords: List[str]


class AiAnalyzePayload(BaseModel):
    state: Dict[str, Any]
    model: Optional[str] = None


class PromptConfigPayload(BaseModel):
    prompt_text: str


class TranslateEnPayload(BaseModel):
    zh_preset_id: Optional[str] = None
    ref_en_preset_id: Optional[str] = None
    en_state: Optional[Dict[str, Any]] = None
    model: Optional[str] = None


_ACTIVE_TABS: Dict[str, float] = {}
_TABS_LOCK = threading.Lock()
_EVER_HAD_TAB = False
_EMPTY_SINCE: Optional[float] = None
_START_TIME = time.time()


def _auto_shutdown_watchdog(timeout_sec: float):
    """Shut down background server `timeout_sec` seconds after the last Studio tab closes."""
    global _EMPTY_SINCE
    while True:
        time.sleep(0.5)
        now = time.time()
        with _TABS_LOCK:
            # Prune tabs only after 180s without ping (avoids false kills from Chromium/Edge background throttling)
            stale = [tid for tid, ts in _ACTIVE_TABS.items() if now - ts > 180.0]
            for tid in stale:
                _ACTIVE_TABS.pop(tid, None)

            if _ACTIVE_TABS:
                _EMPTY_SINCE = None
                continue

            if _EVER_HAD_TAB:
                if _EMPTY_SINCE is None:
                    _EMPTY_SINCE = now
                elif now - _EMPTY_SINCE >= timeout_sec:
                    os._exit(0)
            else:
                # Startup grace period: if no browser ever connects within 45s, exit cleanly
                if now - _START_TIME >= 45.0:
                    os._exit(0)


@app.on_event("startup")
def _startup():
    init_db()
    PREVIEW_PDF_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Automatically enforce 7-day DB lifecycle policy on startup
    res = cleanup_stale_jobs(days=7)
    if res["deleted"] or res["archived"]:
        print(f"[DB Cleanup] 啟動自動清洗（7天規則）：刪除 {res['deleted']} 筆未製作履歷職缺，封存 {res['archived']} 筆已製作履歷職缺。")

    auto_sec_raw = os.getenv("STUDIO_AUTO_SHUTDOWN_SECONDS", "0").strip()
    try:
        auto_sec = float(auto_sec_raw)
    except ValueError:
        auto_sec = 0.0
    if auto_sec > 0:
        threading.Thread(target=_auto_shutdown_watchdog, args=(auto_sec,), daemon=True).start()


@app.post("/api/heartbeat")
async def tab_heartbeat(request: Request):
    global _EVER_HAD_TAB, _EMPTY_SINCE
    try:
        body = await request.json()
        tab_id = str(body.get("tab_id") or "default")
    except Exception:
        tab_id = "default"
    with _TABS_LOCK:
        _EVER_HAD_TAB = True
        _EMPTY_SINCE = None
        _ACTIVE_TABS[tab_id] = time.time()
    return {"ok": True}


@app.post("/api/tab-close")
async def tab_close(request: Request):
    global _EMPTY_SINCE
    try:
        raw = await request.body()
        data = json.loads(raw.decode("utf-8")) if raw else {}
        tab_id = str(data.get("tab_id") or "")
    except Exception:
        tab_id = ""
    with _TABS_LOCK:
        if tab_id:
            _ACTIVE_TABS.pop(tab_id, None)
        if not _ACTIVE_TABS and _EVER_HAD_TAB and _EMPTY_SINCE is None:
            _EMPTY_SINCE = time.time()
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def serve_ui():
    if not FRONTEND_HTML.exists():
        raise HTTPException(status_code=404, detail="frontend/index.html not found")
    return HTMLResponse(content=FRONTEND_HTML.read_text(encoding="utf-8"))


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "Job Hunter Resume Studio", "version": "2.0.0"}


# ---------------------------------------------------------------------------
# Master Bank & Rendering
# ---------------------------------------------------------------------------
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
            {"key": k, "name": v.get("name", k), "is_default": k == bank.get("default_preset")}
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


@app.post("/api/bank/default")
def api_set_default_preset(payload: PresetIdPayload):
    try:
        res = set_default_preset(payload.lang, payload.preset_id)
        return {"success": True, "default": res}
    except (ValueError, KeyError) as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/bank/delete")
def api_delete_preset(payload: PresetIdPayload):
    try:
        res = delete_preset(payload.lang, payload.preset_id)
        return {"success": True, "deleted": res}
    except (ValueError, KeyError) as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/bank/save")
def save_to_bank(payload: StatePayload):
    try:
        lang = payload.state.get("lang", "zh")
        res = sync_state_back_to_bank(payload.state, lang=lang)
        if res.get("mode") == "master":
            msg = "已儲存母庫共用基準（未自訂之角色將自動同步）"
        else:
            pname = res.get("preset_name", "")
            msg = f"已儲存「{pname}」（僅更新此角色，不影響母庫）"
        return {"success": True, "mode": res.get("mode"), "message": msg}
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


@app.get("/api/preview.pdf")
def get_preview_pdf():
    if not PREVIEW_PDF_PATH.exists():
        raise HTTPException(status_code=404, detail="尚未產生預覽 PDF")
    return FileResponse(
        path=str(PREVIEW_PDF_PATH),
        media_type="application/pdf",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


# ---------------------------------------------------------------------------
# Application Snapshots
# ---------------------------------------------------------------------------
@app.post("/api/applications/export")
def export_application(payload: ExportSnapshotPayload):
    if not payload.company.strip() or not payload.role_title.strip():
        raise HTTPException(status_code=400, detail="請填寫公司名稱與應徵職稱")

    lang = payload.state.get("lang", "zh")
    preset_id = payload.state.get("preset_key", "CMPM")
    preset_name = payload.state.get("preset_name", preset_id)
    created_preset = None

    if payload.save_as_preset:
        target_name = payload.new_preset_name.strip()
        if not target_name:
            raise HTTPException(status_code=400, detail="勾選另存為新角色預設時，請輸入角色名稱")

        # Duplicate name protection
        dup = find_duplicate_preset_by_name(lang, target_name, exclude_id=payload.bind_pair_id)
        target_preset_id = payload.bind_pair_id or None
        if dup:
            if not payload.overwrite_existing:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "DUPLICATE_PRESET_NAME",
                        "message": f"已存在同名角色「{dup['name']}」",
                        "duplicate_preset_id": dup["preset_id"],
                        "duplicate_preset_name": dup["name"],
                    },
                )
            target_preset_id = dup["preset_id"]

        created_preset = create_or_bind_preset(
            state=payload.state,
            new_name=target_name,
            explicit_preset_id=target_preset_id,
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
    ext_dir = load_keywords_config().get("external_export_dir", "")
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
        external_export_dir=ext_dir,
    )
    return {
        "success": True,
        "snapshot": snap,
        "created_preset": created_preset,
    }


@app.get("/api/applications")
def get_applications():
    return {"applications": list_application_snapshots(limit=50)}


@app.get("/api/applications/{app_id}/pdf")
def open_application_pdf(app_id: int):
    from urllib.parse import quote

    app_row = get_application_by_id(app_id)
    if not app_row:
        raise HTTPException(status_code=404, detail="找不到該筆投遞紀錄")
    pdf_path = Path(app_row.get("pdf_path") or "")
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="專案內部 PDF 檔案已遺失")
    encoded_name = quote(pdf_path.name)
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}"},
    )


@app.post("/api/translate-en")
def api_translate_zh_to_en(payload: TranslateEnPayload):
    """3-column style-matched translation: ZH source + chosen EN reference -> AI EN draft."""
    zh_bank = load_master_bank("zh")
    zh_state = build_workspace_state(zh_bank, lang="zh", preset_key=payload.zh_preset_id)

    if payload.ref_en_preset_id:
        en_bank = load_master_bank("en")
        ref_en_state = build_workspace_state(en_bank, lang="en", preset_key=payload.ref_en_preset_id)
    elif payload.en_state:
        ref_en_state = payload.en_state
    else:
        en_bank = load_master_bank("en")
        ref_en_state = build_workspace_state(en_bank, lang="en")

    res = translate_zh_to_en_with_style(zh_state, ref_en_state, model_override=payload.model)
    if not res.get("success"):
        raise HTTPException(status_code=502, detail=f"AI 翻譯失敗: {res.get('error', 'unknown')}")
    return {
        "success": True,
        "zh_source": zh_state,
        "en_reference": ref_en_state,
        "en_translated": res,
    }


# ---------------------------------------------------------------------------
# Local Keywords Config (Editable in Studio UI)
# ---------------------------------------------------------------------------
@app.get("/api/keywords")
def get_keywords():
    return load_keywords_config()


@app.put("/api/keywords")
def update_keywords(payload: KeywordsConfigPayload):
    saved = save_keywords_config(payload.model_dump())
    return {"success": True, "config": saved}


@app.get("/api/prompt")
def get_ai_prompt():
    return {
        "prompt_text": load_prompt_guidance(),
        "default_prompt": DEFAULT_USER_PROMPT_GUIDANCE,
    }


@app.put("/api/prompt")
def update_ai_prompt(payload: PromptConfigPayload):
    saved = save_prompt_guidance(payload.prompt_text)
    return {"success": True, "prompt_text": saved}


# ---------------------------------------------------------------------------
# Jobs: 0-Token Score, Capture, CRUD, 7-Day Cleanup, and Single-Shot AI Call
# ---------------------------------------------------------------------------
@app.post("/api/jobs/score")
def score_job_zero_token(payload: JobScorePayload):
    """Instant 0-token local dual scoring for Edge Extension popup (no DB write)."""
    local_res = score_job_locally(payload.model_dump())
    return {"success": True, "analysis": local_res}


@app.post("/api/jobs/capture")
def capture_job_from_extension(payload: JobScorePayload):
    """Save job to SQLite with 0-token local score (NO LLM call)."""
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

    local_analysis = score_job_locally(job_dict)

    job_id = upsert_captured_job(
        url=job_dict["url"],
        title=job_dict["title"],
        company=job_dict["company"],
        description=job_dict["description"],
        requirements=job_dict["requirements"],
        location=job_dict["location"],
        salary_raw=job_dict["salary_raw"],
        source_tag=payload.source,
        analysis_json=json.dumps(local_analysis, ensure_ascii=False),
        final_score=local_analysis["match_score"],
    )

    return {
        "success": True,
        "job_id": job_id,
        "analysis": local_analysis,
        "studio_url": f"http://127.0.0.1:8765/?job_id={job_id}",
    }


@app.get("/api/jobs")
def api_list_jobs(
    status: str = Query(default="active", pattern="^(active|archived)$"),
    q: str = Query(default=""),
):
    rows = list_saved_jobs(status=status, query=q, limit=150)
    # Attach parsed local analysis if present
    for r in rows:
        raw = r.get("analysis_tags") or ""
        if raw.startswith("{"):
            try:
                r["analysis"] = json.loads(raw)
            except Exception:
                r["analysis"] = None
        else:
            r["analysis"] = None
    return {"jobs": rows}


@app.get("/api/jobs/{job_id}")
def get_captured_job(job_id: int):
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

    # If no local score cached yet, compute on the fly (0 tokens)
    if not analysis:
        analysis = score_job_locally(job)

    return {"job": job, "analysis": analysis}


@app.put("/api/jobs/{job_id}")
def api_update_job(job_id: int, payload: UpdateJobPayload):
    fields = {k: v for k, v in payload.model_dump().items() if v is not None}
    if not update_saved_job(job_id, fields):
        raise HTTPException(status_code=404, detail=f"找不到職缺 ID: {job_id}")
    # Re-score locally if title/company/description changed
    job = get_job_by_id(job_id)
    if job:
        local_res = score_job_locally(job)
        # Preserve any existing AI cover letter if present
        raw = job.get("analysis_tags") or ""
        if raw.startswith("{"):
            try:
                prev = json.loads(raw)
                if prev.get("ai_result"):
                    local_res["ai_result"] = prev["ai_result"]
            except Exception:
                pass
        update_job_analysis(job_id, json.dumps(local_res, ensure_ascii=False), local_res["match_score"])
    return {"success": True}


@app.delete("/api/jobs/{job_id}")
def api_delete_job(job_id: int):
    if not delete_saved_job(job_id):
        raise HTTPException(status_code=404, detail=f"找不到職缺 ID: {job_id}")
    return {"success": True}


@app.post("/api/jobs/cleanup")
def api_cleanup_jobs(days: int = Query(default=7, ge=1, le=365)):
    res = cleanup_stale_jobs(days=days)
    return {"success": True, "cleanup": res}


@app.post("/api/jobs/{job_id}/ai-analyze")
def api_single_shot_ai_analyze(job_id: int, payload: AiAnalyzePayload):
    """
    Single-shot LLM call from Resume Studio AFTER user selected the target resume preset.
    Sends ONLY the selected resume state + target JD to gemini-3.5-flash-lite.
    """
    job = get_job_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"找不到職缺 ID: {job_id}")

    ai_res = analyze_selected_resume_for_job(job, payload.state, model_override=payload.model)
    if not ai_res.get("success"):
        raise HTTPException(status_code=502, detail=f"LLM 分析失敗: {ai_res.get('error', 'unknown')}")

    # Merge AI result into stored analysis_tags alongside local score
    existing = {}
    raw = job.get("analysis_tags") or ""
    if raw.startswith("{"):
        try:
            existing = json.loads(raw)
        except Exception:
            existing = {}
    if not existing:
        existing = score_job_locally(job)

    existing["ai_result"] = ai_res
    existing["ai_preset_used"] = payload.state.get("preset_name", payload.state.get("preset_key", ""))
    update_job_analysis(job_id, json.dumps(existing, ensure_ascii=False))

    return {"success": True, "analysis": existing, "ai_result": ai_res}
