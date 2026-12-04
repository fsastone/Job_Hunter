"""
Grounded JD Analyzer for Edge Extension + Resume Studio.

Strictly constrains Gemini to act as a Selector & Ranker against master_bank.yaml:
- Recommends the best-matching role preset ID
- Identifies matched & missing JD keywords
- Suggests which existing real bullets to prioritize (no fabrication)
- Drafts a concise, grounded 104 self-recommendation letter (自我推薦信)
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")

from backend.logic.resume.bank_manager import load_master_bank, strip_markdown


def _build_bank_digest(bank: Dict[str, Any]) -> Dict[str, Any]:
    """Create a compact, factual digest of presets and bullets for the LLM."""
    presets_digest = []
    summaries = bank.get("summaries", {})
    for pid, pdata in bank.get("presets", {}).items():
        sum_id = pdata.get("summary_id", "")
        presets_digest.append(
            {
                "preset_id": pid,
                "name": pdata.get("name", pid),
                "summary": strip_markdown(summaries.get(sum_id, {}).get("text", "")),
                "tech_skills": pdata.get("tech_skills", ""),
            }
        )

    bullets_digest = []
    for grp in bank.get("experience_groups", []):
        for h in grp.get("highlights", []):
            bullets_digest.append(
                {
                    "id": h["id"],
                    "group": grp.get("title", ""),
                    "tags": h.get("tags", []),
                    "text": strip_markdown(h.get("text", "")),
                }
            )

    return {
        "presets": presets_digest,
        "bullets": bullets_digest,
        "certifications": bank.get("skills", {}).get("certifications", ""),
        "languages": bank.get("skills", {}).get("languages", ""),
    }


def _heuristic_fallback_analysis(job: Dict[str, Any], bank: Dict[str, Any]) -> Dict[str, Any]:
    """Fast local keyword matching when GEMINI_API_KEY is unavailable."""
    jd_text = f"{job.get('title', '')} {job.get('description', '')} {job.get('requirements', '')}".lower()
    presets = bank.get("presets", {})
    best_pid = bank.get("default_preset", next(iter(presets.keys())))
    best_score = -1

    common_terms = [
        "python", "ai", "llm", "rag", "erp", "airtable", "excel", "powerquery",
        "sqlite", "docker", "gcp", "ci/cd", "pm", "project manager", "b2b",
        "poc", "sop", "風險", "合約", "談判", "跨部門", "數位轉型", "自動化", "專案管理",
    ]
    matched = [t for t in common_terms if t in jd_text]

    for pid, pdata in presets.items():
        skills = [s.strip().lower() for s in pdata.get("tech_skills", "").split(",") if s.strip()]
        score = sum(1 for s in skills if s in jd_text)
        if score > best_score:
            best_score = score
            best_pid = pid

    return {
        "recommended_preset_id": best_pid,
        "recommended_preset_name": presets.get(best_pid, {}).get("name", best_pid),
        "match_score": min(95, 55 + len(matched) * 4),
        "reason": "（離線關鍵字比對模式）依職缺技能關鍵字與各角色預設之重合度推薦。",
        "matched_keywords": matched[:10],
        "missing_keywords": [],
        "highlights_to_prioritize": [],
        "cover_letter_104": (
            f"您好，我是范皓章，對貴公司「{job.get('title', '')}」職位深感興趣。"
            f"過去於跨國大宗原物料貿易商擔任業務專案經理，具備從需求定義、系統建置（ERP／自動化工具）、"
            f"跨部門協調到風險與合約控管的完整交付實績，並具 AI 自動化系統實作背景與 iPAS AI 應用規劃師認證。"
            f"期待有機會進一步面談交流，謝謝！"
        ),
        "mode": "heuristic",
    }


def analyze_job_against_bank(job: Dict[str, Any], use_ai: bool = True) -> Dict[str, Any]:
    """Analyze a captured JD against master_bank.yaml using Gemini Structured JSON Output."""
    bank = load_master_bank("zh")
    api_key = os.getenv("GEMINI_API_KEY")

    if not use_ai or not api_key:
        return _heuristic_fallback_analysis(job, bank)

    digest = _build_bank_digest(bank)
    valid_preset_ids = [p["preset_id"] for p in digest["presets"]]

    prompt = f"""你是一位嚴謹的求職顧問（Selector & Ranker）。請根據以下「目標職缺 JD」與「求職者真實履歷母庫」，產出結構化 JSON 分析與 104 自我推薦信。

【嚴格約束】
1. 絕對禁止造假、誇大或捏造母庫中不存在的經歷、數據或技能。
2. recommended_preset_id 必須從以下清單中擇一：{json.dumps(valid_preset_ids, ensure_ascii=False)}。
3. highlights_to_prioritize 只能列出母庫中實際存在的 bullet id（最多 3 個）並簡述為何該排在前面。
4. cover_letter_104（104 自我推薦信）限制在 220～320 字繁體中文，語氣專業沉穩、不浮誇，只引用母庫真實實績對齊 JD 痛點。
5. 只輸出合法 JSON，不要包含 Markdown 程式碼區塊或額外說明。

【目標職缺】
- 公司：{job.get('company', '')}
- 職稱：{job.get('title', '')}
- 地點：{job.get('location', '')}
- 薪資：{job.get('salary_raw', '')}
- 職缺內容與條件：
{job.get('description', '')}
{job.get('requirements', '')}

【求職者真實履歷母庫】
{json.dumps(digest, ensure_ascii=False)}

【輸出 JSON 格式】
{{
  "recommended_preset_id": "字串",
  "match_score": 0到100整數,
  "reason": "1-2句推薦該角色的具體理由",
  "matched_keywords": ["已命中的JD關鍵字", "..."],
  "missing_keywords": ["JD要求但履歷較少提及的關鍵字", "..."],
  "highlights_to_prioritize": [
    {{"id": "bullet_id", "note": "建議往前提的原因（15字內）"}}
  ],
  "cover_letter_104": "繁體中文自我推薦信純文字"
}}
"""

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        model_id = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        response = client.models.generate_content(
            model=model_id,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
        raw_text = (response.text or "").strip()
        raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
        parsed = json.loads(raw_text)

        pid = parsed.get("recommended_preset_id")
        if pid not in bank.get("presets", {}):
            pid = bank.get("default_preset", valid_preset_ids[0])
        parsed["recommended_preset_id"] = pid
        parsed["recommended_preset_name"] = bank["presets"][pid].get("name", pid)
        parsed["mode"] = "gemini"
        return parsed
    except Exception as e:
        fb = _heuristic_fallback_analysis(job, bank)
        fb["reason"] = f"Gemini 分析暫時無法使用（{e}），已自動切換為關鍵字比對模式。"
        return fb
