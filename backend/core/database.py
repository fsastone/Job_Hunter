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

if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {DB_PATH}")
