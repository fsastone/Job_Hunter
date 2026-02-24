import os
import sys
import argparse
from pathlib import Path
from dotenv import load_dotenv

# 修正路徑以引用 backend
WORKFLOW_DIR = Path(__file__).parent.absolute()
PROJECT_ROOT = WORKFLOW_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.database import get_db_connection
from backend.logic.resume.resume_tailor import ResumeTailor

load_dotenv(PROJECT_ROOT / ".env")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="客製化履歷工作流")
    parser.add_argument("--cv", type=str, choices=["v2", "v3", "v4.2", "master"], default="v4.2")
    parser.add_argument("--job_id", type=int, help="指定職缺 ID")
    parser.add_argument("--render", type=str, help="手動重新渲染指定的 YAML 檔案")
    parser.add_argument("--render-all", action="store_true", help="渲染所有 output/customized 下的 YAML 檔案")
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY")
    tailor = ResumeTailor(api_key=api_key)

    if args.render_all:
        tailor.render_all_yamls()
        sys.exit(0)

    if args.render:
        tailor.run_rendercv(args.render)
        sys.exit(0)

    # 執行 AI 客製化
    conn = get_db_connection()
    cursor = conn.cursor()
    # 這裡沿用原本 workflow 的邏輯：選取分數最高的職缺
    if args.job_id:
        cursor.execute("""
            SELECT id, company, title, description, requirements 
            FROM jobs 
            WHERE id = ?
        """, (args.job_id,))
    else:
        cursor.execute("""
            SELECT id, company, title, description, requirements 
            FROM jobs 
            WHERE is_detailed_scraped = 1 
            ORDER BY final_score DESC LIMIT 1
        """)
    row = cursor.fetchone()
    conn.close()

    if row:
        # 取得 Master CV 路徑 (對應 ResumeTailor 的預期)
        from backend.logic.resume.resume_tailor import RESUME_DIR
        resume_map = {
            "v2": RESUME_DIR / "my_cv_v2.yaml",
            "v3": RESUME_DIR / "my_cv_v3_TPM.yaml",
            "v4.2": RESUME_DIR / "my_cv_v4.2.yaml",
            "master": RESUME_DIR / "my_cv.yaml"
        }
        selected_resume = resume_map.get(args.cv)
        
        if selected_resume and selected_resume.exists():
            tailor.master_cv_path = selected_resume
            job_data = dict(row)
            tailor.tailor(job_data, args.cv)
        else:
            print(f"[!WARNING!] 找不到指定的 Master CV: {selected_resume}")
    else:
        print("找不到符合條件的職缺 (is_detailed_scraped = 1)。")