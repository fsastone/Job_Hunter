import sqlite3
import sys
from pathlib import Path
from datetime import datetime, timedelta

# 取得 backend 資料夾的絕對路徑並加入 sys.path
backend_dir = Path(__file__).parent.absolute()
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from config import BACKEND_DIR

DB_PATH = BACKEND_DIR / "job_hunter.db"


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT UNIQUE,
            title TEXT,
            company TEXT,
            salary_raw TEXT,
            min_salary INTEGER,
            max_salary INTEGER,
            salary_type TEXT,
            currency TEXT,
            location TEXT,
            description TEXT,
            requirements TEXT,
            tags TEXT,
            analysis_tags TEXT,
            category_tag TEXT,
            final_score REAL DEFAULT 0,
            is_high_value BOOLEAN DEFAULT 0,
            is_detailed_scraped BOOLEAN DEFAULT 0,
            lifecycle_status TEXT DEFAULT 'active',
            scraped_at DATETIME,
            updated_at DATETIME
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT NOT NULL,
            role_title TEXT NOT NULL,
            preset_used TEXT,
            preset_id TEXT,
            lang TEXT DEFAULT 'zh',
            job_url TEXT,
            yaml_path TEXT,
            pdf_path TEXT,
            status TEXT DEFAULT 'exported',
            notes TEXT,
            created_at DATETIME
        )
    """)

    # Safe migrations for existing databases
    job_cols = {row[1] for row in cursor.execute("PRAGMA table_info(jobs)").fetchall()}
    if "lifecycle_status" not in job_cols:
        cursor.execute("ALTER TABLE jobs ADD COLUMN lifecycle_status TEXT DEFAULT 'active'")
        cursor.execute("UPDATE jobs SET lifecycle_status = 'active' WHERE lifecycle_status IS NULL")

    app_cols = {row[1] for row in cursor.execute("PRAGMA table_info(applications)").fetchall()}
    if "preset_id" not in app_cols:
        cursor.execute("ALTER TABLE applications ADD COLUMN preset_id TEXT")
    if "lang" not in app_cols:
        cursor.execute("ALTER TABLE applications ADD COLUMN lang TEXT DEFAULT 'zh'")

    conn.commit()
    conn.close()


def upsert_job(job_data):
    """插入或更新職缺基本資料 (Stage 1)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()

    cursor.execute("""
        INSERT INTO jobs (
            url, title, company, salary_raw, min_salary, max_salary,
            salary_type, currency, location, category_tag, lifecycle_status, scraped_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            title=excluded.title,
            company=excluded.company,
            salary_raw=excluded.salary_raw,
            min_salary=excluded.min_salary,
            max_salary=excluded.max_salary,
            category_tag=excluded.category_tag,
            updated_at=excluded.updated_at
    """, (
        job_data['link'], job_data['title'], job_data['company'],
        job_data['salary_raw'], job_data['min_salary'], job_data['max_salary'],
        job_data['salary_type'], job_data['currency'], job_data['location'],
        job_data.get('category_tag', ''), now, now
    ))
    conn.commit()
    conn.close()


def update_job_details(url, details, job_id=None):
    """更新職缺詳細資訊 (Stage 2)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()

    if job_id:
        cursor.execute("""
            UPDATE jobs SET
                description = ?,
                requirements = ?,
                tags = ?,
                is_detailed_scraped = 1,
                updated_at = ?
            WHERE id = ?
        """, (details['description'], details['requirements'], details['tags'], now, job_id))
    else:
        cursor.execute("""
            UPDATE jobs SET
                description = ?,
                requirements = ?,
                tags = ?,
                is_detailed_scraped = 1,
                updated_at = ?
            WHERE url = ?
        """, (details['description'], details['requirements'], details['tags'], now, url))

    conn.commit()
    conn.close()


def insert_application_snapshot(
    company,
    role_title,
    preset_used,
    yaml_path,
    pdf_path,
    job_url="",
    notes="",
    status="exported",
    preset_id="",
    lang="zh",
):
    """記錄一次履歷投遞快照 (版本管理)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute(
        """
        INSERT INTO applications (
            company, role_title, preset_used, preset_id, lang, job_url, yaml_path, pdf_path, status, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (company, role_title, preset_used, preset_id or preset_used, lang, job_url, yaml_path, pdf_path, status, notes, now),
    )
    app_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return app_id


def list_application_snapshots(limit=50):
    """查詢最近的投遞快照紀錄"""
    init_db()
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM applications ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def get_application_by_id(app_id):
    """依 ID 查詢單筆投遞快照"""
    init_db()
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def upsert_captured_job(
    url,
    title,
    company,
    description="",
    requirements="",
    location="",
    salary_raw="",
    source_tag="edge_extension",
    analysis_json="",
    final_score=0,
):
    """由瀏覽器插件擷取職缺並寫入/更新至 jobs 表，回傳 job_id"""
    init_db()
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()

    cursor.execute(
        """
        INSERT INTO jobs (
            url, title, company, salary_raw, location,
            description, requirements, category_tag, analysis_tags,
            final_score, is_detailed_scraped, lifecycle_status, scraped_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'active', ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            title = excluded.title,
            company = excluded.company,
            salary_raw = CASE WHEN excluded.salary_raw != '' THEN excluded.salary_raw ELSE jobs.salary_raw END,
            location = CASE WHEN excluded.location != '' THEN excluded.location ELSE jobs.location END,
            description = excluded.description,
            requirements = excluded.requirements,
            analysis_tags = CASE WHEN excluded.analysis_tags != '' THEN excluded.analysis_tags ELSE jobs.analysis_tags END,
            final_score = CASE WHEN excluded.final_score > 0 THEN excluded.final_score ELSE jobs.final_score END,
            lifecycle_status = 'active',
            is_detailed_scraped = 1,
            updated_at = excluded.updated_at
        """,
        (
            url,
            title,
            company,
            salary_raw,
            location,
            description,
            requirements,
            source_tag,
            analysis_json,
            final_score,
            now,
            now,
        ),
    )
    conn.commit()
    row = cursor.execute("SELECT id FROM jobs WHERE url = ?", (url,)).fetchone()
    conn.close()
    return row["id"] if row else None


def get_job_by_id(job_id):
    """依 ID 查詢單筆職缺（含分析結果）"""
    init_db()
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_job_analysis(job_id, analysis_json, final_score=None):
    """更新指定職缺的分析 JSON（及可選分數）"""
    init_db()
    conn = get_db_connection()
    now = datetime.now().isoformat()
    if final_score is not None:
        conn.execute(
            "UPDATE jobs SET analysis_tags = ?, final_score = ?, updated_at = ? WHERE id = ?",
            (analysis_json, final_score, now, job_id),
        )
    else:
        conn.execute(
            "UPDATE jobs SET analysis_tags = ?, updated_at = ? WHERE id = ?",
            (analysis_json, now, job_id),
        )
    conn.commit()
    conn.close()


def _job_has_application(cursor, job_row) -> bool:
    """檢查該職缺是否曾匯出過履歷投遞快照"""
    url = (job_row["url"] or "").strip()
    if url:
        hit = cursor.execute(
            "SELECT 1 FROM applications WHERE job_url = ? LIMIT 1", (url,)
        ).fetchone()
        if hit:
            return True
    comp = (job_row["company"] or "").strip()
    title = (job_row["title"] or "").strip()
    if comp and title:
        hit = cursor.execute(
            "SELECT 1 FROM applications WHERE company = ? AND role_title = ? LIMIT 1",
            (comp, title),
        ).fetchone()
        if hit:
            return True
    return False


def list_saved_jobs(status="active", query="", limit=100):
    """列出已存職缺，附帶是否曾製作過履歷的標記"""
    init_db()
    conn = get_db_connection()
    cursor = conn.cursor()

    sql = "SELECT * FROM jobs WHERE COALESCE(lifecycle_status, 'active') = ?"
    params = [status]
    if query and query.strip():
        q = f"%{query.strip()}%"
        sql += " AND (title LIKE ? OR company LIKE ? OR location LIKE ?)"
        params.extend([q, q, q])
    sql += " ORDER BY updated_at DESC LIMIT ?"
    params.append(limit)

    rows = cursor.execute(sql, params).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["has_resume"] = _job_has_application(cursor, r)
        result.append(d)
    conn.close()
    return result


def update_saved_job(job_id, fields):
    """由 Resume Studio 直接編輯職缺欄位"""
    init_db()
    allowed = {"title", "company", "location", "salary_raw", "url", "description", "requirements", "lifecycle_status"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return False
    updates["updated_at"] = datetime.now().isoformat()

    set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
    values = list(updates.values()) + [job_id]

    conn = get_db_connection()
    cur = conn.execute(f"UPDATE jobs SET {set_clause} WHERE id = ?", values)
    conn.commit()
    changed = cur.rowcount > 0
    conn.close()
    return changed


def delete_saved_job(job_id):
    """手動刪除指定職缺"""
    init_db()
    conn = get_db_connection()
    cur = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    conn.commit()
    deleted = cur.rowcount > 0
    conn.close()
    return deleted


def cleanup_stale_jobs(days=7):
    """
    定期清洗規則（全表套用）：
    - 超過 `days` 天且從未製作過履歷（無對應 applications 紀錄）→ 自動刪除
    - 超過 `days` 天但已製作過履歷 → 保留並標記為 archived（已封存）
    """
    init_db()
    conn = get_db_connection()
    cursor = conn.cursor()
    cutoff = datetime.now() - timedelta(days=days)

    rows = cursor.execute(
        "SELECT id, url, company, title, lifecycle_status, updated_at, scraped_at FROM jobs WHERE COALESCE(lifecycle_status, 'active') = 'active'"
    ).fetchall()

    deleted_count = 0
    archived_count = 0

    for row in rows:
        ts_raw = row["updated_at"] or row["scraped_at"]
        is_stale = False
        if not ts_raw:
            is_stale = True
        else:
            try:
                ts_clean = str(ts_raw).replace("Z", "").split(".")[0]
                dt = datetime.fromisoformat(ts_clean)
                if dt < cutoff:
                    is_stale = True
            except Exception:
                is_stale = True

        if not is_stale:
            continue

        if _job_has_application(cursor, row):
            cursor.execute("UPDATE jobs SET lifecycle_status = 'archived' WHERE id = ?", (row["id"],))
            archived_count += 1
        else:
            cursor.execute("DELETE FROM jobs WHERE id = ?", (row["id"],))
            deleted_count += 1

    conn.commit()
    conn.close()
    return {"deleted": deleted_count, "archived": archived_count, "days": days}


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {DB_PATH}")
