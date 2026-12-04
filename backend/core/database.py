import sqlite3
import sys
import os
from pathlib import Path
from datetime import datetime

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
    # Safe migration for existing databases
    existing_cols = {row[1] for row in cursor.execute("PRAGMA table_info(applications)").fetchall()}
    if "preset_id" not in existing_cols:
        cursor.execute("ALTER TABLE applications ADD COLUMN preset_id TEXT")
    if "lang" not in existing_cols:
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
            salary_type, currency, location, category_tag, scraped_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            is_detailed_scraped, scraped_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            title = excluded.title,
            company = excluded.company,
            salary_raw = CASE WHEN excluded.salary_raw != '' THEN excluded.salary_raw ELSE jobs.salary_raw END,
            location = CASE WHEN excluded.location != '' THEN excluded.location ELSE jobs.location END,
            description = excluded.description,
            requirements = excluded.requirements,
            analysis_tags = CASE WHEN excluded.analysis_tags != '' THEN excluded.analysis_tags ELSE jobs.analysis_tags END,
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
            now,
            now,
        ),
    )
    conn.commit()
    row = cursor.execute("SELECT id FROM jobs WHERE url = ?", (url,)).fetchone()
    conn.close()
    return row["id"] if row else None


def get_job_by_id(job_id):
    """依 ID 查詢單筆職缺（含插件分析結果）"""
    init_db()
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {DB_PATH}")
