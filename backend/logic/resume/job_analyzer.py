"""
Single-Shot Tailored AI Analyzer for Resume Studio (Editable Prompt + Structured Diff).

- Prompt guidance is user-editable in Resume Studio -> 「⚙️ 設定」 (stored in ai_prompt_template.md).
- Always returns human-readable Before/After diffs for Summary, Experience Group Order,
  and Key Bullets, plus section-mapped missing keywords (keyword + suggested_section + how_to_mention)
  and a grounded 104 cover letter.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=True)

from backend.logic.resume.bank_manager import strip_markdown

AI_PROMPT_TEMPLATE_PATH = CURRENT_DIR / "ai_prompt_template.md"

DEFAULT_USER_PROMPT_GUIDANCE = """【最高原則 — 嚴格防幻覺與防爆頁】
1. 絕對禁止造假、誇大或捏造原履歷中不存在的經歷、數據、年資或技能。
2. 摘要（summary_suggestion）與單條經歷（bullet_suggestions）的建議改寫，字數必須與原文相近（誤差 ±10% 以內），並保留原本的 Markdown `**粗體**` 風格，以免 PDF 超出 1 頁。
3. 必須提供「摘要修改建議」（summary_suggestion）以及「2～3 條最值得微調的工作經歷」（bullet_suggestions），只調整開頭切角與對齊 JD 術語，維持真實數據。
4. 若履歷中有與本職缺關聯度偏低的經歷條目，請在 trim_suggestions 提出建議：若仍具跨領域加分價值則建議 "deemphasize"（去粗體淡化），若幾乎無關或恐使焦點發散則建議 "hide"（暫時隱藏）。
5. 缺口關鍵字（missing_keywords）不可只列名詞，每一項都必須明確指出「建議放在履歷哪個區塊（例如：專業技能、摘要介紹、或哪一段工作經歷）」以及「如何在不造假的前提下自然帶入」。
6. 104 自我推薦信（cover_letter_104）：語氣專業沉穩、不浮誇、無 Markdown 符號，限制 220～320 字繁體中文。結構：簡短自我定位對齊職稱 → 挑選 2 項最貼合 JD 痛點的真實實績（附數據） → 表達面談意願。"""


def load_prompt_guidance() -> str:
    if AI_PROMPT_TEMPLATE_PATH.exists():
        txt = AI_PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8").strip()
        if txt:
            return txt
    return DEFAULT_USER_PROMPT_GUIDANCE


def save_prompt_guidance(prompt_text: str) -> str:
    clean = (prompt_text or "").strip() or DEFAULT_USER_PROMPT_GUIDANCE
    AI_PROMPT_TEMPLATE_PATH.write_text(clean, encoding="utf-8")
    return clean


def _digest_selected_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """Extract currently selected resume groups & bullets with human-readable titles."""
    groups: List[Dict[str, Any]] = []
    for grp in state.get("experience_groups", []):
        if not grp.get("enabled", True):
            continue
        active_hls = []
        for h in grp.get("highlights", []):
            if h.get("enabled", True) and h.get("text", "").strip():
                active_hls.append({"id": h["id"], "text": h["text"].strip()})
        if active_hls:
            groups.append(
                {
                    "id": grp["id"],
                    "title": grp.get("title", "").strip(),
                    "highlights": active_hls,
                }
            )

    return {
        "preset_name": state.get("preset_name", state.get("preset_key", "")),
        "lang": state.get("lang", "zh"),
        "summary": state.get("summary_text", "").strip(),
        "experience_groups": groups,
        "tech_skills": state.get("skills", {}).get("tech_skills", ""),
        "certifications": state.get("skills", {}).get("certifications", ""),
        "languages": state.get("skills", {}).get("languages", ""),
    }


def _enrich_diff_result(parsed: Dict[str, Any], selected_state: Dict[str, Any]) -> Dict[str, Any]:
    """Attach original texts and human-readable titles so the UI never displays raw IDs."""
    group_title_map: Dict[str, str] = {}
    current_group_ids: List[str] = []
    bullet_map: Dict[str, Dict[str, str]] = {}

    for grp in selected_state.get("experience_groups", []):
        if not grp.get("enabled", True):
            continue
        gid = grp["id"]
        gtitle = re.sub(r"^\d+\.\s*", "", (grp.get("title") or "").strip())
        group_title_map[gid] = gtitle
        current_group_ids.append(gid)
        for h in grp.get("highlights", []):
            if h.get("enabled", True) and h.get("text", "").strip():
                plain = re.sub(r"\s*\(https?://[^)]+\)", "", strip_markdown(h["text"]))
                short_label = plain.split("：")[0].split(":")[0][:28].strip()
                bullet_map[h["id"]] = {
                    "group_id": gid,
                    "group_title": gtitle,
                    "label": short_label,
                    "original_text": h["text"].strip(),
                }

    # 1. Summary suggestion
    sum_sug = parsed.get("summary_suggestion") or {}
    if isinstance(sum_sug, dict) and (sum_sug.get("suggested_text") or "").strip():
        sum_sug["original_text"] = selected_state.get("summary_text", "").strip()
        sum_sug["suggested_text"] = sum_sug["suggested_text"].strip()
    else:
        sum_sug = None
    parsed["summary_suggestion"] = sum_sug

    # 2. Group order suggestion
    ord_sug = parsed.get("group_order_suggestion") or {}
    rec_ids = [gid for gid in (ord_sug.get("recommended_group_ids") or []) if gid in group_title_map]
    for gid in current_group_ids:
        if gid not in rec_ids:
            rec_ids.append(gid)
    order_changed = rec_ids != current_group_ids and len(rec_ids) > 1
    parsed["group_order_suggestion"] = {
        "changed": order_changed,
        "reason": (ord_sug.get("reason") or "").strip(),
        "current_ids": current_group_ids,
        "current_titles": [group_title_map[g] for g in current_group_ids],
        "recommended_ids": rec_ids,
        "recommended_titles": [group_title_map[g] for g in rec_ids],
    }

    # 3. Bullet-level Before/After suggestions
    enriched_bullets: List[Dict[str, Any]] = []
    for b in parsed.get("bullet_suggestions") or []:
        if not isinstance(b, dict):
            continue
        bid = b.get("id")
        if bid in bullet_map and (b.get("suggested_text") or "").strip():
            meta = bullet_map[bid]
            enriched_bullets.append(
                {
                    "id": bid,
                    "group_id": meta["group_id"],
                    "group_title": meta["group_title"],
                    "label": meta["label"],
                    "reason": (b.get("reason") or "").strip(),
                    "original_text": meta["original_text"],
                    "suggested_text": b["suggested_text"].strip(),
                }
            )
    parsed["bullet_suggestions"] = enriched_bullets

    # 3.5. Trim / De-emphasize suggestions (never show raw IDs)
    enriched_trims: List[Dict[str, Any]] = []
    for tr in parsed.get("trim_suggestions") or []:
        if not isinstance(tr, dict):
            continue
        bid = tr.get("id")
        if bid in bullet_map:
            meta = bullet_map[bid]
            action = tr.get("action", "deemphasize")
            if action not in ("deemphasize", "hide"):
                action = "deemphasize"
            enriched_trims.append(
                {
                    "id": bid,
                    "group_id": meta["group_id"],
                    "group_title": meta["group_title"],
                    "label": meta["label"],
                    "action": action,
                    "reason": (tr.get("reason") or "").strip(),
                    "original_text": meta["original_text"],
                }
            )
    parsed["trim_suggestions"] = enriched_trims

    # 4. Normalize missing_keywords into structured objects with human-readable section names
    normalized_gaps: List[Dict[str, str]] = []
    for item in parsed.get("missing_keywords") or []:
        if isinstance(item, dict) and (item.get("keyword") or "").strip():
            sec = (item.get("suggested_section") or "專業技能").strip()
            how = (item.get("how_to_mention") or "").strip()
            # Replace any raw internal IDs (grp_xxx / exp_xxx) with clean Chinese titles
            for gid, gtitle in group_title_map.items():
                if gid in sec:
                    sec = sec.replace(gid, f"工作經歷（{gtitle}）")
                if gid in how:
                    how = how.replace(gid, gtitle)
            for bid, bmeta in bullet_map.items():
                if bid in sec:
                    sec = sec.replace(bid, f"工作經歷（{bmeta['label']}）")
                if bid in how:
                    how = how.replace(bid, bmeta["label"])
            normalized_gaps.append(
                {
                    "keyword": item["keyword"].strip(),
                    "suggested_section": sec,
                    "how_to_mention": how,
                }
            )
        elif isinstance(item, str) and item.strip():
            normalized_gaps.append(
                {
                    "keyword": item.strip(),
                    "suggested_section": "專業技能／摘要",
                    "how_to_mention": "若具備相關經驗，建議於對應經歷或技能欄補充",
                }
            )
    parsed["missing_keywords"] = normalized_gaps
    parsed["schema_version"] = 2
    return parsed


def analyze_selected_resume_for_job(
    job: Dict[str, Any],
    selected_state: Dict[str, Any],
    model_override: str | None = None,
) -> Dict[str, Any]:
    """Single-shot LLM call returning structured Before/After diffs + section-mapped gaps + 104 cover letter."""
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    model_id = (model_override or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()

    if not api_key:
        return {
            "success": False,
            "mode": "no_api_key",
            "model": model_id,
            "error": "未設定 GEMINI_API_KEY，無法呼叫 AI 分析。",
        }

    resume_digest = _digest_selected_state(selected_state)
    user_guidance = load_prompt_guidance()
    is_en = resume_digest["lang"] == "en"
    resume_lang_label = "English" if is_en else "繁體中文（台灣）"

    prompt = f"""你是一位嚴謹的履歷微調顧問。求職者已選定本次投遞要使用的履歷版本，請對照目標 JD，產出可直接並排比對與套用的微調建議與 104 自我推薦信。

{user_guidance}

【語言與輸出要求】
- 履歷建議改寫內容（summary_suggestion.suggested_text、bullet_suggestions[].suggested_text）必須與原履歷同語言：{resume_lang_label}。
- 所有修改理由（reason）、缺口建議與 104 自我推薦信一律使用繁體中文。
- 只輸出合法 JSON，不要包含 Markdown 程式碼區塊或額外文字。

【目標職缺】
- 公司：{job.get('company', '')}
- 職稱：{job.get('title', '')}
- 地點：{job.get('location', '')}
- 薪資：{job.get('salary_raw', '')}
- JD 內容：
{(job.get('description') or '')[:3500]}
{(job.get('requirements') or '')[:1500]}

【求職者已選定的履歷】
{json.dumps(resume_digest, ensure_ascii=False)}

【輸出 JSON 格式（每個欄位皆必填）】
{{
  "summary_suggestion": {{
    "reason": "1句說明為何這樣微調摘要以貼合本職缺",
    "suggested_text": "完整的建議版摘要文字（保留**粗體**，字數與原文相近，絕不造假）"
  }},
  "group_order_suggestion": {{
    "recommended_group_ids": ["依JD關聯度從高到低排列所有 experience_groups 的 id"],
    "reason": "1句說明為何建議這樣排序（若原順序已最佳請說明原因）"
  }},
  "bullet_suggestions": [
    {{
      "id": "原履歷中實際存在的 highlight id（請至少挑選 2 條最值得微調對齊的經歷）",
      "reason": "1句說明對齊了 JD 哪項具體需求",
      "suggested_text": "完整的建議微調版條目文字（保留**粗體**與真實數據，字數與原文相近）"
    }}
  ],
  "trim_suggestions": [
    {{
      "id": "原履歷中與本職缺關聯度較低的 highlight id（若都高度相關可為空陣列，最多 2 條）",
      "action": "deemphasize（建議去粗體淡化）或 hide（建議暫時隱藏）",
      "reason": "1句說明為何建議淡化或隱藏"
    }}
  ],
  "missing_keywords": [
    {{
      "keyword": "JD重點要求但履歷未明確出現的關鍵字",
      "suggested_section": "建議放置區塊（例如：專業技能、摘要介紹、或具體某個工作經歷模組名）",
      "how_to_mention": "一句話說明如何以真實經歷自然帶入（25字內）"
    }}
  ],
  "cover_letter_104": "繁體中文 104 自我推薦信純文字（無 Markdown 符號）"
}}
"""

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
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
        parsed = _enrich_diff_result(parsed, selected_state)
        parsed["success"] = True
        parsed["mode"] = "gemini"
        parsed["model"] = model_id
        return parsed
    except Exception as e:
        return {
            "success": False,
            "mode": "error",
            "model": model_id,
            "error": str(e),
        }


def translate_zh_to_en_with_style(
    zh_state: Dict[str, Any],
    ref_en_state: Dict[str, Any],
    model_override: str | None = None,
) -> Dict[str, Any]:
    """
    Translate a Chinese resume workspace state into concise English, strictly
    mirroring the tone, phrasing, and conciseness of `ref_en_state`.
    Uses Pydantic response_schema to guarantee exact JSON keys from Gemini.
    """
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    model_id = (model_override or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()

    if not api_key:
        return {"success": False, "error": "未設定 GEMINI_API_KEY，無法執行 AI 翻譯。"}

    zh_digest = _digest_selected_state(zh_state)
    en_ref_digest = _digest_selected_state(ref_en_state)

    prompt = f"""You are an expert bilingual tech resume translator.
Translate EVERY section of the candidate's LATEST Chinese resume into crisp, ATS-friendly English by imitating the writing style, conciseness, action-verb phrasing, and Markdown `**bold**` formatting of the Reference English Resume.

【Strict Rules】
1. NEVER fabricate, exaggerate, or add facts/metrics not present in the Chinese resume.
2. Keep English bullets concise (1-2 lines each) so the final PDF fits comfortably on 1 page, matching the density of the Reference English Resume.
3. Preserve all `id` values EXACTLY so each translated group and highlight maps 1-to-1 back to the editor.
4. Preserve Markdown `**bold**` lead-ins and `[**Label**](url)` links if present.
5. You MUST populate `summary_en`, ALL groups/highlights in `experience_groups_en`, and `tech_skills_en`.

【Reference English Resume (Style & Tone Benchmark)】
{json.dumps(en_ref_digest, ensure_ascii=False)}

【Latest Chinese Resume (Source to Translate)】
{json.dumps(zh_digest, ensure_ascii=False)}
"""

    try:
        from google import genai
        from google.genai import types
        from pydantic import BaseModel

        class TranslatedHighlight(BaseModel):
            id: str
            text: str

        class TranslatedGroup(BaseModel):
            id: str
            title: str
            highlights: List[TranslatedHighlight]

        class TranslateEnResponse(BaseModel):
            summary_en: str
            experience_groups_en: List[TranslatedGroup]
            tech_skills_en: str

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_id,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=TranslateEnResponse,
                temperature=0.15,
            ),
        )
        raw_text = (response.text or "").strip()
        raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
        parsed = json.loads(raw_text)
        if isinstance(parsed, list) and parsed:
            parsed = parsed[0]

        # Defensive key normalization
        summary_en = (parsed.get("summary_en") or parsed.get("summary") or "").strip()
        groups_en = parsed.get("experience_groups_en") or parsed.get("experience_groups") or []
        skills_en = (parsed.get("tech_skills_en") or parsed.get("tech_skills") or "").strip()

        if not summary_en and not groups_en:
            return {"success": False, "error": "AI 回傳內容為空，請切換模型或再試一次。"}

        return {
            "success": True,
            "summary_en": summary_en,
            "experience_groups_en": groups_en,
            "tech_skills_en": skills_en,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
