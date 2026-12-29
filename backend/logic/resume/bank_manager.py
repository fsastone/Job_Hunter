"""
Bilingual Master Resume Bank Manager, 104 Plain-Text Compiler & Application Snapshot Store.

Key design guarantees:
1. Immutable Preset IDs (`preset_key`): Display names (`name`) can be freely renamed
   in the UI without ever breaking ZH <-> EN pairing.
2. Fallback Pairing Context: Switching to EN when a ZH preset has no EN match loads
   the default EN preset while preserving `target_pair_id` so exporting/saving can
   bind the new EN preset directly to that exact ID.
3. 104 Plain-Text Compiler: Strips all Markdown syntax (`**bold**`, `[text](url)`)
   and generates clean per-section copyable text for 104's native resume fields.
4. Paired Application Snapshots: Reuses same-day `YYYY-MM-DD_{company}_{role}` folder
   for ZH & EN exports and records `lang` + `preset_id` in SQLite.
"""

from __future__ import annotations

import copy
import re
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

CURRENT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = CURRENT_DIR.parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
MASTER_PRESET_KEY = "__MASTER__"
MASTER_BANK_ZH_PATH = CURRENT_DIR / "master_bank.yaml"
MASTER_BANK_EN_PATH = CURRENT_DIR / "master_bank_en.yaml"
MASTER_BANK_ZH_EXAMPLE = CURRENT_DIR / "master_bank.example.yaml"
MASTER_BANK_EN_EXAMPLE = CURRENT_DIR / "master_bank_en.example.yaml"
APPLICATIONS_DIR = PROJECT_ROOT / "output" / "applications"


def get_bank_path(lang: str = "zh") -> Path:
    return MASTER_BANK_EN_PATH if lang == "en" else MASTER_BANK_ZH_PATH


def ensure_bank_exists(lang: str = "zh", bank_path: Optional[Path] = None) -> Path:
    """Auto-bootstrap local master bank from .example.yaml on first run (never overwrites existing)."""
    path = bank_path or get_bank_path(lang)
    if not path.exists():
        example = MASTER_BANK_EN_EXAMPLE if lang == "en" else MASTER_BANK_ZH_EXAMPLE
        if example.exists():
            shutil.copy2(str(example), str(path))
            print(f"[Bootstrap] 首次啟動：已從 {example.name} 自動建立 {path.name}")
    return path


def load_master_bank(lang: str = "zh", bank_path: Optional[Path] = None) -> Dict[str, Any]:
    path = ensure_bank_exists(lang, bank_path)
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_master_bank(bank_data: Dict[str, Any], lang: str = "zh", bank_path: Optional[Path] = None) -> None:
    path = bank_path or get_bank_path(lang)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(bank_data, f, allow_unicode=True, sort_keys=False, width=1000)


def get_paired_preset_info(preset_id: str, from_lang: str) -> Dict[str, Any]:
    """Check whether the opposite-language bank has a matching preset_id."""
    other_lang = "en" if from_lang == "zh" else "zh"
    other_path = get_bank_path(other_lang)
    if not other_path.exists():
        return {"has_pair": False, "other_lang": other_lang, "other_name": ""}
    other_bank = load_master_bank(other_lang)
    other_presets = other_bank.get("presets", {})
    if preset_id in other_presets:
        return {
            "has_pair": True,
            "other_lang": other_lang,
            "other_name": other_presets[preset_id].get("name", preset_id),
        }
    return {"has_pair": False, "other_lang": other_lang, "other_name": ""}


def build_workspace_state(
    bank: Dict[str, Any],
    lang: str = "zh",
    preset_key: Optional[str] = None,
    target_pair_id: Optional[str] = None,
    target_pair_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Build an editable workspace payload for Resume Studio.
    - When `preset_key == "__MASTER__"`: enters Master Library Edit Mode (edits shared base).
    - Otherwise: loads a Role Preset that inherits base texts from Master and overlays
      any role-specific `highlight_overrides` / `leadership_overrides` / `group_title_overrides`.
    """
    presets = bank.get("presets", {})
    default_key = bank.get("default_preset") or next(iter(presets.keys()))

    # Special Mode: Master Library Edit Mode
    if preset_key == MASTER_PRESET_KEY:
        master_groups = []
        for g in bank.get("experience_groups", []):
            gc = copy.deepcopy(g)
            gc["enabled"] = True
            gc["base_title"] = gc.get("title", "")
            gc["is_overridden"] = False
            for h in gc.get("highlights", []):
                h["enabled"] = True
                h["base_text"] = h.get("text", "")
                h["is_overridden"] = False
            master_groups.append(gc)

        master_leads = []
        for item in bank.get("leadership_items", []):
            ic = copy.deepcopy(item)
            ic["enabled"] = True
            ic["base_text"] = ic.get("text", "")
            ic["is_overridden"] = False
            master_leads.append(ic)

        def_preset = presets.get(default_key, {})
        def_sum_id = def_preset.get("summary_id", next(iter(bank.get("summaries", {}).keys()), "default"))
        def_sum_text = bank.get("summaries", {}).get(def_sum_id, {}).get("text", "")

        return {
            "lang": lang,
            "is_master_mode": True,
            "preset_key": MASTER_PRESET_KEY,
            "preset_name": "📚 編輯母庫（共用基準）" if lang == "zh" else "📚 Master Library (Shared Base)",
            "is_fallback": False,
            "fallback_source": None,
            "target_pair_id": None,
            "target_pair_name": None,
            "pair_info": {"has_pair": True, "other_lang": "en" if lang == "zh" else "zh", "other_name": "Master"},
            "profile": copy.deepcopy(bank.get("profile", {})),
            "summary_id": def_sum_id,
            "summary_text": def_sum_text,
            "experience_header": copy.deepcopy(bank.get("experience_header", {})),
            "experience_groups": master_groups,
            "leadership_items": master_leads,
            "skills": {
                "tech_skills": def_preset.get("tech_skills", ""),
                "certifications": bank.get("skills", {}).get("certifications", ""),
                "languages": bank.get("skills", {}).get("languages", ""),
            },
            "education": copy.deepcopy(bank.get("education", [])),
            "design": copy.deepcopy(bank.get("design", {})),
            "locale": copy.deepcopy(bank.get("locale", {"language": "english"})),
        }

    is_fallback = False
    fallback_source = None
    resolved_target_id = target_pair_id
    resolved_target_name = target_pair_name

    if preset_key and preset_key in presets:
        key = preset_key
        resolved_target_id = None
        resolved_target_name = None
    elif preset_key and preset_key not in presets:
        key = default_key
        is_fallback = True
        fallback_source = default_key
        resolved_target_id = target_pair_id or preset_key
        if not resolved_target_name:
            other_lang = "zh" if lang == "en" else "en"
            try:
                other_bank = load_master_bank(other_lang)
                resolved_target_name = other_bank.get("presets", {}).get(resolved_target_id, {}).get("name", resolved_target_id)
            except Exception:
                resolved_target_name = resolved_target_id
    else:
        key = default_key

    preset = presets[key]
    hl_overrides = preset.get("highlight_overrides") or {}
    lead_overrides = preset.get("leadership_overrides") or {}
    grp_title_overrides = preset.get("group_title_overrides") or {}

    # Map groups by id and apply Copy-on-Write overrides
    group_map = {g["id"]: copy.deepcopy(g) for g in bank.get("experience_groups", [])}
    enabled_hl_list = preset.get("enabled_highlights", [])
    enabled_hl_set = set(enabled_hl_list)
    hl_rank = {hid: idx for idx, hid in enumerate(enabled_hl_list)}

    def _decorate_group(g: Dict[str, Any], is_in_order: bool) -> Dict[str, Any]:
        base_title = g.get("title", "")
        g["base_title"] = base_title
        if g["id"] in grp_title_overrides and grp_title_overrides[g["id"]] != base_title:
            g["title"] = grp_title_overrides[g["id"]]
            g["is_overridden"] = True
        else:
            g["is_overridden"] = False

        hls = g.get("highlights", [])
        for idx, h in enumerate(hls):
            base_txt = h.get("text", "")
            h["base_text"] = base_txt
            if h["id"] in hl_overrides and hl_overrides[h["id"]] != base_txt:
                h["text"] = hl_overrides[h["id"]]
                h["is_overridden"] = True
            else:
                h["is_overridden"] = False
            h["enabled"] = (h["id"] in enabled_hl_set) if is_in_order else False
            h["_orig_idx"] = idx
        hls.sort(key=lambda h: (0, hl_rank[h["id"]]) if h["id"] in hl_rank else (1, h["_orig_idx"]))
        for h in hls:
            h.pop("_orig_idx", None)
        g["enabled"] = any(h["enabled"] for h in hls) if is_in_order else False
        return g

    ordered_groups: List[Dict[str, Any]] = []
    seen_groups = set()
    for gid in preset.get("group_order", []):
        if gid in group_map:
            seen_groups.add(gid)
            ordered_groups.append(_decorate_group(group_map[gid], True))

    for g in bank.get("experience_groups", []):
        if g["id"] not in seen_groups:
            ordered_groups.append(_decorate_group(copy.deepcopy(g), False))

    # Leadership items ordered by preset with overrides
    lead_map = {item["id"]: copy.deepcopy(item) for item in bank.get("leadership_items", [])}
    enabled_lead_list = preset.get("enabled_leadership", [])
    ordered_leadership: List[Dict[str, Any]] = []
    seen_leads = set()

    def _decorate_lead(item: Dict[str, Any], enabled: bool) -> Dict[str, Any]:
        base_txt = item.get("text", "")
        item["base_text"] = base_txt
        if item["id"] in lead_overrides and lead_overrides[item["id"]] != base_txt:
            item["text"] = lead_overrides[item["id"]]
            item["is_overridden"] = True
        else:
            item["is_overridden"] = False
        item["enabled"] = enabled
        return item

    for lid in enabled_lead_list:
        if lid in lead_map:
            seen_leads.add(lid)
            ordered_leadership.append(_decorate_lead(lead_map[lid], True))
    for item in bank.get("leadership_items", []):
        if item["id"] not in seen_leads:
            ordered_leadership.append(_decorate_lead(copy.deepcopy(item), False))

    summary_id = preset.get("summary_id", next(iter(bank.get("summaries", {}).keys()), "default"))
    summary_text = bank.get("summaries", {}).get(summary_id, {}).get("text", "")
    pair_info = get_paired_preset_info(resolved_target_id or key, lang)

    effective_design = copy.deepcopy(preset.get("design_override") or bank.get("design", {}))

    return {
        "lang": lang,
        "is_master_mode": False,
        "preset_key": key,
        "preset_name": preset.get("name", key),
        "is_fallback": is_fallback,
        "fallback_source": fallback_source,
        "target_pair_id": resolved_target_id,
        "target_pair_name": resolved_target_name,
        "pair_info": pair_info,
        "profile": copy.deepcopy(bank.get("profile", {})),
        "summary_id": summary_id,
        "summary_text": summary_text,
        "experience_header": copy.deepcopy(bank.get("experience_header", {})),
        "experience_groups": ordered_groups,
        "leadership_items": ordered_leadership,
        "skills": {
            "tech_skills": preset.get("tech_skills", ""),
            "certifications": bank.get("skills", {}).get("certifications", ""),
            "languages": bank.get("skills", {}).get("languages", ""),
        },
        "education": copy.deepcopy(bank.get("education", [])),
        "design": effective_design,
        "locale": copy.deepcopy(bank.get("locale", {"language": "english"})),
    }


def compile_state_to_rendercv_yaml(state: Dict[str, Any]) -> Dict[str, Any]:
    """Compile workspace state into a strictly valid RenderCV v2.6 YAML dict (ZH or EN)."""
    lang = state.get("lang", "zh")
    profile = state.get("profile", {})
    exp_header = state.get("experience_header", {})

    if lang == "en":
        sec_summary = "Summary"
        sec_exp = "Experience"
        sec_lead = "Projects & Leadership"
        sec_skills = "Skills"
        sec_edu = "Education"
        lbl_tech = "Technical Skills"
        lbl_cert = "Certifications"
        lbl_lang = "Languages"
    else:
        sec_summary = "摘要介紹"
        sec_exp = "工作經歷"
        sec_lead = "技術專案／組織領導"
        sec_skills = "專業技能"
        sec_edu = "教育背景"
        lbl_tech = "技術技能 "
        lbl_cert = "專業認證 "
        lbl_lang = "語言能力 "

    work_entries: List[Dict[str, Any]] = [
        {
            "name": exp_header.get("company", ""),
            "start_date": exp_header.get("start_date", ""),
            "end_date": exp_header.get("end_date", ""),
        },
        {
            "name": exp_header.get("role", ""),
            "location": exp_header.get("location", ""),
        },
    ]

    group_idx = 1
    for grp in state.get("experience_groups", []):
        if not grp.get("enabled", True):
            continue
        active_hls = [
            h["text"].strip()
            for h in grp.get("highlights", [])
            if h.get("enabled", True) and h.get("text", "").strip()
        ]
        if not active_hls:
            continue
        clean_title = re.sub(r"^\d+\.\s*", "", grp.get("title", "").strip())
        work_entries.append(
            {
                "name": f"{group_idx}. {clean_title}",
                "highlights": active_hls,
            }
        )
        group_idx += 1

    leadership_entries = [
        {"bullet": item["text"].strip()}
        for item in state.get("leadership_items", [])
        if item.get("enabled", True) and item.get("text", "").strip()
    ]

    skills = state.get("skills", {})
    skill_entries = []
    if skills.get("tech_skills", "").strip():
        skill_entries.append({"label": lbl_tech, "details": skills["tech_skills"].strip()})
    if skills.get("certifications", "").strip():
        skill_entries.append({"label": lbl_cert, "details": skills["certifications"].strip()})
    if skills.get("languages", "").strip():
        skill_entries.append({"label": lbl_lang, "details": skills["languages"].strip()})

    sections: Dict[str, Any] = {}
    if state.get("summary_text", "").strip():
        sections[sec_summary] = [state["summary_text"].strip()]
    sections[sec_exp] = work_entries
    if leadership_entries:
        sections[sec_lead] = leadership_entries
    if skill_entries:
        sections[sec_skills] = skill_entries
    if state.get("education"):
        sections[sec_edu] = state["education"]

    cv_block: Dict[str, Any] = {
        "name": profile.get("name", ""),
        "location": profile.get("location", ""),
        "email": profile.get("email", ""),
        "phone": profile.get("phone", ""),
        "social_networks": profile.get("social_networks", []),
        "sections": sections,
    }

    return {
        "cv": cv_block,
        "design": copy.deepcopy(state.get("design", {})),
        "locale": copy.deepcopy(state.get("locale", {"language": "english"})),
    }


# ---------------------------------------------------------------------------
# 104 Plain-Text Compiler (Zero Markdown)
# ---------------------------------------------------------------------------
def strip_markdown(text: str) -> str:
    """Remove Markdown bold/italic/code/link syntax cleanly for 104 plain-text fields."""
    if not text:
        return ""
    # Convert markdown links: [**Label**](url) or [Label](url) -> Label (url)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    # Strip bold / italic / inline code markers
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"__([^_]+)__", r"\1", s)
    s = re.sub(r"(?<!\w)\*([^*]+)\*(?!\w)", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    # Normalize redundant spaces around Chinese punctuation
    s = re.sub(r"[ \t]+", " ", s).strip()
    return s


def compile_state_to_plain_text_104(state: Dict[str, Any]) -> Dict[str, str]:
    """Compile workspace state into clean, Markdown-free plain text tailored for 104."""
    summary = strip_markdown(state.get("summary_text", ""))

    exp_blocks: List[str] = []
    group_idx = 1
    for grp in state.get("experience_groups", []):
        if not grp.get("enabled", True):
            continue
        active_hls = [
            strip_markdown(h.get("text", ""))
            for h in grp.get("highlights", [])
            if h.get("enabled", True) and h.get("text", "").strip()
        ]
        if not active_hls:
            continue
        clean_title = re.sub(r"^\d+\.\s*", "", strip_markdown(grp.get("title", "")))
        lines = [f"{group_idx}. {clean_title}"] + [f"• {hl}" for hl in active_hls]
        exp_blocks.append("\n".join(lines))
        group_idx += 1
    experience = "\n\n".join(exp_blocks)

    lead_lines = [
        f"• {strip_markdown(item.get('text', ''))}"
        for item in state.get("leadership_items", [])
        if item.get("enabled", True) and item.get("text", "").strip()
    ]
    leadership = "\n".join(lead_lines)

    skills_obj = state.get("skills", {})
    skill_lines: List[str] = []
    is_en = state.get("lang") == "en"
    if skills_obj.get("tech_skills", "").strip():
        skill_lines.append(f"{'Technical Skills' if is_en else '技術技能'}：{strip_markdown(skills_obj['tech_skills'])}")
    if skills_obj.get("certifications", "").strip():
        skill_lines.append(f"{'Certifications' if is_en else '專業認證'}：{strip_markdown(skills_obj['certifications'])}")
    if skills_obj.get("languages", "").strip():
        skill_lines.append(f"{'Languages' if is_en else '語言能力'}：{strip_markdown(skills_obj['languages'])}")
    skills_text = "\n".join(skill_lines)

    full_parts = []
    if summary:
        full_parts.append(f"【{'Summary' if is_en else '個人簡介'}】\n{summary}")
    if experience:
        full_parts.append(f"【{'Experience' if is_en else '工作經歷'}】\n{experience}")
    if leadership:
        full_parts.append(f"【{'Projects & Leadership' if is_en else '技術專案／組織領導'}】\n{leadership}")
    if skills_text:
        full_parts.append(f"【{'Skills' if is_en else '專業技能'}】\n{skills_text}")

    return {
        "summary": summary,
        "experience": experience,
        "leadership": leadership,
        "skills": skills_text,
        "full_text": "\n\n".join(full_parts),
    }


# ---------------------------------------------------------------------------
# Bank Mutations: Save, Rename, Create/Bind Paired Preset
# ---------------------------------------------------------------------------
def _apply_state_items_to_bank(bank: Dict[str, Any], state: Dict[str, Any]) -> Tuple[List[str], List[str], List[str]]:
    """Update shared profile, header, education, groups, highlights, and leadership in bank."""
    if state.get("profile"):
        bank["profile"] = copy.deepcopy(state["profile"])
    if state.get("experience_header"):
        bank["experience_header"] = copy.deepcopy(state["experience_header"])
    if state.get("education") is not None:
        bank["education"] = copy.deepcopy(state["education"])

    group_order: List[str] = []
    enabled_highlights: List[str] = []
    new_bank_groups: List[Dict[str, Any]] = []

    for g in state.get("experience_groups", []):
        gid = g["id"]
        if g.get("enabled", True):
            group_order.append(gid)
        clean_title = re.sub(r"^\d+\.\s*", "", (g.get("title") or "").strip())
        hls_clean: List[Dict[str, Any]] = []
        for h in g.get("highlights", []):
            if h.get("enabled", True):
                enabled_highlights.append(h["id"])
            hls_clean.append(
                {
                    "id": h["id"],
                    "priority": h.get("priority", 2),
                    "tags": h.get("tags", []),
                    "text": h.get("text", ""),
                }
            )
        new_bank_groups.append(
            {
                "id": gid,
                "title": clean_title,
                "tags": g.get("tags", []),
                "highlights": hls_clean,
            }
        )
    bank["experience_groups"] = new_bank_groups

    enabled_leadership: List[str] = []
    new_bank_leads: List[Dict[str, Any]] = []
    for item in state.get("leadership_items", []):
        if item.get("enabled", True):
            enabled_leadership.append(item["id"])
        new_bank_leads.append(
            {
                "id": item["id"],
                "priority": item.get("priority", 2),
                "tags": item.get("tags", []),
                "text": item.get("text", ""),
            }
        )
    bank["leadership_items"] = new_bank_leads

    if state.get("skills", {}).get("certifications") is not None:
        bank.setdefault("skills", {})["certifications"] = state["skills"]["certifications"]
    if state.get("skills", {}).get("languages") is not None:
        bank.setdefault("skills", {})["languages"] = state["skills"]["languages"]
    if state.get("design"):
        bank["design"] = copy.deepcopy(state["design"])

    return group_order, enabled_highlights, enabled_leadership


def _compute_role_overrides(bank: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compute Copy-on-Write role-specific overrides WITHOUT mutating shared master texts.
    If the user added a brand-new group/highlight/leadership ID inside a role,
    register its base item in the bank so it persists cleanly, while existing items
    only record per-role text overrides if they differ from master base text.
    """
    bank_groups = {g["id"]: g for g in bank.get("experience_groups", [])}
    bank_hl_base: Dict[str, str] = {}
    for g in bank.get("experience_groups", []):
        for h in g.get("highlights", []):
            bank_hl_base[h["id"]] = h.get("text", "")

    group_order: List[str] = []
    enabled_highlights: List[str] = []
    grp_title_overrides: Dict[str, str] = {}
    hl_overrides: Dict[str, str] = {}

    for g in state.get("experience_groups", []):
        gid = g["id"]
        clean_title = re.sub(r"^\d+\.\s*", "", (g.get("title") or "").strip())
        if g.get("enabled", True):
            group_order.append(gid)

        if gid not in bank_groups:
            new_grp = {
                "id": gid,
                "title": clean_title,
                "tags": g.get("tags", []),
                "highlights": [],
            }
            bank.setdefault("experience_groups", []).append(new_grp)
            bank_groups[gid] = new_grp
        elif clean_title != (bank_groups[gid].get("title") or "").strip():
            grp_title_overrides[gid] = clean_title

        for h in g.get("highlights", []):
            hid = h["id"]
            htxt = h.get("text", "")
            if h.get("enabled", True):
                enabled_highlights.append(hid)
            if hid not in bank_hl_base:
                bank_groups[gid].setdefault("highlights", []).append(
                    {
                        "id": hid,
                        "priority": h.get("priority", 2),
                        "tags": h.get("tags", []),
                        "text": htxt,
                    }
                )
                bank_hl_base[hid] = htxt
            elif htxt != bank_hl_base[hid]:
                hl_overrides[hid] = htxt

    bank_leads = {item["id"]: item for item in bank.get("leadership_items", [])}
    enabled_leadership: List[str] = []
    lead_overrides: Dict[str, str] = {}
    for item in state.get("leadership_items", []):
        lid = item["id"]
        ltxt = item.get("text", "")
        if item.get("enabled", True):
            enabled_leadership.append(lid)
        if lid not in bank_leads:
            new_lead = {
                "id": lid,
                "priority": item.get("priority", 2),
                "tags": item.get("tags", []),
                "text": ltxt,
            }
            bank.setdefault("leadership_items", []).append(new_lead)
            bank_leads[lid] = new_lead
        elif ltxt != (bank_leads[lid].get("text") or ""):
            lead_overrides[lid] = ltxt

    return {
        "group_order": group_order,
        "enabled_highlights": enabled_highlights,
        "enabled_leadership": enabled_leadership,
        "group_title_overrides": grp_title_overrides,
        "highlight_overrides": hl_overrides,
        "leadership_overrides": lead_overrides,
    }


def sync_state_back_to_bank(state: Dict[str, Any], lang: Optional[str] = None) -> Dict[str, Any]:
    """
    Save workspace state cleanly:
    - Master Mode (`preset_key == "__MASTER__"`): updates shared base library (profile,
      experience_header, education, base texts, design) -> auto-propagates to all roles
      that have not overridden those items.
    - Role Preset Mode: saves ONLY this role's summary, order, toggles, tech skills,
      and per-role text/design overrides -> NEVER mutates shared master base texts!
    """
    resolved_lang = lang or state.get("lang", "zh")
    bank = load_master_bank(resolved_lang)
    preset_key = state.get("preset_key") or bank.get("default_preset")

    if preset_key == MASTER_PRESET_KEY or state.get("is_master_mode"):
        _apply_state_items_to_bank(bank, state)
        save_master_bank(bank, resolved_lang)
        return {"mode": "master", "bank": bank}

    # Normal Role Preset Mode (isolated Copy-on-Write save)
    ov = _compute_role_overrides(bank, state)
    preset_entry = bank.setdefault("presets", {}).setdefault(
        preset_key, {"name": state.get("preset_name", preset_key)}
    )

    # Ensure this role has its own summary entry if edited
    summary_id = state.get("summary_id") or f"sum_{preset_key.lower()}"
    bank.setdefault("summaries", {})[summary_id] = {
        "label": preset_entry.get("name", preset_key),
        "text": state.get("summary_text", ""),
    }
    preset_entry["summary_id"] = summary_id
    preset_entry["group_order"] = ov["group_order"]
    preset_entry["enabled_highlights"] = ov["enabled_highlights"]
    preset_entry["enabled_leadership"] = ov["enabled_leadership"]
    preset_entry["tech_skills"] = state.get("skills", {}).get("tech_skills", "")

    # Store or clear sparse overrides
    for field_name in ("group_title_overrides", "highlight_overrides", "leadership_overrides"):
        if ov[field_name]:
            preset_entry[field_name] = ov[field_name]
        else:
            preset_entry.pop(field_name, None)

    if state.get("design") and state["design"] != bank.get("design"):
        preset_entry["design_override"] = copy.deepcopy(state["design"])
    else:
        preset_entry.pop("design_override", None)

    save_master_bank(bank, resolved_lang)
    return {"mode": "preset", "preset_name": preset_entry.get("name", preset_key), "bank": bank}


def rename_preset(lang: str, preset_id: str, new_name: str) -> Dict[str, Any]:
    """Rename a preset's display name WITHOUT modifying its immutable preset_id, and sync its summary label."""
    clean_name = new_name.strip()
    if not clean_name:
        raise ValueError("角色名稱不可為空")
    bank = load_master_bank(lang)
    presets = bank.get("presets", {})
    if preset_id not in presets:
        raise KeyError(f"找不到角色預設 ID: {preset_id}")
    presets[preset_id]["name"] = clean_name

    # Sync linked summary label if not shared by another preset
    sum_id = presets[preset_id].get("summary_id")
    if sum_id and sum_id in bank.get("summaries", {}):
        shared_by_others = any(
            pid != preset_id and p.get("summary_id") == sum_id
            for pid, p in presets.items()
        )
        if not shared_by_others:
            bank["summaries"][sum_id]["label"] = clean_name

    save_master_bank(bank, lang)
    return {"preset_id": preset_id, "name": clean_name, "lang": lang}


def set_default_preset(lang: str, preset_id: str) -> Dict[str, Any]:
    """Set which preset loads by default (and serves as fallback) for this language."""
    bank = load_master_bank(lang)
    presets = bank.get("presets", {})
    if preset_id not in presets:
        raise KeyError(f"找不到角色預設 ID: {preset_id}")
    bank["default_preset"] = preset_id
    save_master_bank(bank, lang)
    return {"preset_id": preset_id, "name": presets[preset_id].get("name", preset_id), "lang": lang}


def delete_preset(lang: str, preset_id: str) -> Dict[str, Any]:
    """Delete a preset safely (keeps at least 1 preset; updates default_preset if needed)."""
    bank = load_master_bank(lang)
    presets = bank.get("presets", {})
    if preset_id not in presets:
        raise KeyError(f"找不到角色預設 ID: {preset_id}")
    if len(presets) <= 1:
        raise ValueError("至少須保留 1 個角色範本，無法刪除最後一個角色")
    removed_name = presets[preset_id].get("name", preset_id)
    removed_sum_id = presets[preset_id].get("summary_id")
    del presets[preset_id]

    # Remove orphaned summary if no remaining preset references it
    if removed_sum_id and removed_sum_id in bank.get("summaries", {}):
        still_used = any(p.get("summary_id") == removed_sum_id for p in presets.values())
        if not still_used:
            del bank["summaries"][removed_sum_id]

    if bank.get("default_preset") == preset_id:
        bank["default_preset"] = next(iter(presets.keys()))
    save_master_bank(bank, lang)
    return {
        "deleted_id": preset_id,
        "deleted_name": removed_name,
        "new_default": bank["default_preset"],
        "lang": lang,
    }


def find_duplicate_preset_by_name(
    lang: str,
    name: str,
    exclude_id: Optional[str] = None,
) -> Optional[Dict[str, str]]:
    """Return existing preset info if another preset in the same language has the same display name."""
    target = name.strip().lower()
    if not target:
        return None
    bank = load_master_bank(lang)
    for pid, pdata in bank.get("presets", {}).items():
        if exclude_id and pid == exclude_id:
            continue
        if (pdata.get("name") or "").strip().lower() == target:
            return {"preset_id": pid, "name": pdata.get("name", pid)}
    return None


def create_or_bind_preset(
    state: Dict[str, Any],
    new_name: str,
    explicit_preset_id: Optional[str] = None,
    lang: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a new role preset (during export) OR bind an EN preset to an existing
    immutable ZH preset ID (`explicit_preset_id`).
    """
    resolved_lang = lang or state.get("lang", "zh")
    clean_name = new_name.strip()
    if not clean_name:
        raise ValueError("請輸入新角色預設名稱")

    bank = load_master_bank(resolved_lang)
    presets = bank.setdefault("presets", {})

    if explicit_preset_id:
        preset_id = explicit_preset_id
    else:
        # Generate stable, immutable system ID
        preset_id = f"role_{datetime.now().strftime('%Y%m%d')}_{uuid.uuid4().hex[:4]}"

    # Create a dedicated summary entry for this preset so editing it won't overwrite other presets
    summary_id = f"sum_{preset_id.lower()}"
    bank.setdefault("summaries", {})[summary_id] = {
        "label": clean_name,
        "text": state.get("summary_text", ""),
    }

    ov = _compute_role_overrides(bank, state)

    preset_entry: Dict[str, Any] = {
        "name": clean_name,
        "summary_id": summary_id,
        "group_order": ov["group_order"],
        "enabled_highlights": ov["enabled_highlights"],
        "enabled_leadership": ov["enabled_leadership"],
        "tech_skills": state.get("skills", {}).get("tech_skills", ""),
    }
    for field_name in ("group_title_overrides", "highlight_overrides", "leadership_overrides"):
        if ov[field_name]:
            preset_entry[field_name] = ov[field_name]
    if state.get("design") and state["design"] != bank.get("design"):
        preset_entry["design_override"] = copy.deepcopy(state["design"])

    presets[preset_id] = preset_entry

    save_master_bank(bank, resolved_lang)
    return {"preset_id": preset_id, "name": clean_name, "lang": resolved_lang}


# ---------------------------------------------------------------------------
# Application Snapshot Export (Paired ZH + EN Folder)
# ---------------------------------------------------------------------------
def sanitize_slug(text: str, max_len: int = 28) -> str:
    clean = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", text.strip())
    clean = re.sub(r"_+", "_", clean).strip("_")
    return clean[:max_len] or "Untitled"


def create_application_snapshot(
    company: str,
    role_title: str,
    preset_id: str,
    preset_name: str,
    lang: str,
    rendercv_yaml: Dict[str, Any],
    rendered_pdf_path: Path,
    plain_text_104: Optional[Dict[str, str]] = None,
    job_url: str = "",
    notes: str = "",
    external_export_dir: str = "",
) -> Dict[str, Any]:
    """
    Save an immutable snapshot inside `output/applications/` (for Studio history)
    AND optionally copy a user-ready PDF to `external_export_dir` for renaming/attaching.
    """
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from core.database import init_db, insert_application_snapshot

    init_db()
    date_str = datetime.now().strftime("%Y-%m-%d")
    slug_company = sanitize_slug(company)
    slug_role = sanitize_slug(role_title)
    lang_tag = "EN" if lang == "en" else "ZH"

    snap_dir = APPLICATIONS_DIR / f"{date_str}_{slug_company}_{slug_role}"
    snap_dir.mkdir(parents=True, exist_ok=True)

    yaml_out = snap_dir / f"resume_{lang_tag.lower()}.yaml"
    pdf_out = snap_dir / f"{slug_company}_{slug_role}_{lang_tag}.pdf"

    if pdf_out.exists():
        ts = datetime.now().strftime("%H%M%S")
        yaml_out = snap_dir / f"resume_{lang_tag.lower()}_{ts}.yaml"
        pdf_out = snap_dir / f"{slug_company}_{slug_role}_{lang_tag}_{ts}.pdf"

    with open(yaml_out, "w", encoding="utf-8") as f:
        yaml.safe_dump(rendercv_yaml, f, allow_unicode=True, sort_keys=False, width=1000)

    shutil.copy2(str(rendered_pdf_path), str(pdf_out))

    # Optional user-facing copy in external_export_dir (so user can rename/move freely)
    external_pdf_out = None
    if external_export_dir and external_export_dir.strip():
        try:
            ext_dir = Path(external_export_dir.strip()).expanduser()
            ext_dir.mkdir(parents=True, exist_ok=True)
            ext_pdf = ext_dir / f"{slug_company}_{slug_role}_{lang_tag}.pdf"
            shutil.copy2(str(rendered_pdf_path), str(ext_pdf))
            external_pdf_out = str(ext_pdf)
        except Exception:
            external_pdf_out = None

    txt_out = None
    if plain_text_104 and plain_text_104.get("full_text"):
        txt_out = snap_dir / f"resume_104_{lang_tag.lower()}.txt"
        with open(txt_out, "w", encoding="utf-8") as f:
            f.write(plain_text_104["full_text"])

    app_id = insert_application_snapshot(
        company=company,
        role_title=role_title,
        preset_used=preset_name,
        preset_id=preset_id,
        lang=lang,
        yaml_path=str(yaml_out),
        pdf_path=str(pdf_out),
        job_url=job_url,
        notes=notes,
    )

    return {
        "id": app_id,
        "company": company,
        "role_title": role_title,
        "preset_id": preset_id,
        "preset_used": preset_name,
        "lang": lang,
        "yaml_path": str(yaml_out),
        "pdf_path": str(pdf_out),
        "external_pdf_path": external_pdf_out,
        "txt_104_path": str(txt_out) if txt_out else None,
        "folder": str(snap_dir),
    }
