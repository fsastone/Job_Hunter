import os
import sys
import argparse
import re
from datetime import datetime
from pathlib import Path
from google import genai
from dotenv import load_dotenv

# 修正路徑以引用 backend
WORKFLOW_DIR = Path(__file__).parent.absolute()
PROJECT_ROOT = WORKFLOW_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.database import get_db_connection
from backend.core.config import BACKEND_DIR

load_dotenv(PROJECT_ROOT / ".env")

def get_master_cv(version="v4"):
    """讀取 Master CV 內容"""
    cv_path = BACKEND_DIR / "logic" / "resume" / f"my_cv_{version}.yaml"
    if not cv_path.exists():
        print(f"[!WARNING!] 找不到 CV 檔案: {cv_path}")
        return ""
    with open(cv_path, "r", encoding="utf-8") as f:
        return f.read()

def get_high_value_data(limit=None):
    """從資料庫提取已深度掃描的高價值職缺資料"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    query = """
        SELECT title, category_tag, description, requirements 
        FROM jobs 
        WHERE is_high_value = 1 AND is_detailed_scraped = 1
        ORDER BY final_score DESC
    """
    if limit:
        query += f" LIMIT {limit}"
        
    cursor.execute(query)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def generate_report(job_data_list, cv_content):
    """呼叫 Gemini 進行市場需求分析與個人化建議"""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("[!WARNING!] 找不到 GEMINI_API_KEY")
        return

    client = genai.Client(api_key=api_key)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    
    # 組合資料文本
    context_parts = []
    for i, job in enumerate(job_data_list):
        part = f"--- Job #{i+1} ---\nTitle: {job['title']}\nCategory: {job['category_tag']}\n"
        part += f"Requirements: {job['requirements']}\nDescription: {job['description']}\n"
        context_parts.append(part)
    
    full_context = "\n".join(context_parts)

    prompt = f"""
# Role
你是一位資深的技術招募專家與職涯發展教練。
報告生成時間：{now_str}

# Task
請根據提供的多份「職缺描述 (JD)」與「我的個人履歷 (Master CV)」，進行市場趨勢分析，並針對我的現況提供「個人化轉型與求職策略報告」。

# Input Data 1: 市場職缺 (JD Context)
{full_context}

# Input Data 2: 我的個人履歷 (Master CV)
{cv_content}

# Requirements
請產出以下分析項目：
1. **市場核心技術榜**：根據 JD 歸納目前最火熱的程式語言、工具與硬技能。
2. **履歷缺口分析 (Gap Analysis)**：對比我的 Master CV 與市場需求，找出我目前最明顯的「技能缺口」或「包裝不足」之處。
3. **高頻關鍵字優化**：建議我應在履歷中多強調哪些專業術語，以提升 ATS 通過率。
4. **個人化行動建議**：針對我的背景，我應該優先學習什麼技術，或是如何重新描述我現有的專案，才能更有競爭力？
5. **面試攻略**：針對這批職缺，面試官最可能問我的「技術結合業務」問題。

# Output Format
請使用繁體中文 (台灣)，並以 Markdown 格式輸出。
"""

    print(f"[REPORTING] 正在分析 {len(job_data_list)} 筆職缺並對比個人履歷...")
    try:
        response = client.models.generate_content(
            model='gemini-2.5-flash', 
            contents=prompt
        )
        return response.text
    except Exception as e:
        return f"AI 分析失敗: {str(e)}"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成市場分析報告")
    parser.add_argument("--cv", type=str, default="v4", help="指定使用的 CV 版本 (預設 v4)")
    parser.add_argument("--test", action="store_true", help="測試模式：僅分析前 5 筆職缺")
    parser.add_argument("--limit", type=int, help="限制分析的職缺數量")
    args = parser.parse_args()

    # 讀取資料
    cv_content = get_master_cv(args.cv)
    fetch_limit = args.limit if args.limit else (5 if args.test else None)
    jobs = get_high_value_data(limit=fetch_limit)
    
    if not jobs or not cv_content:
        print("[!WARNING!] 缺少職缺資料或 CV 內容，無法生成報告。")
        sys.exit(0)

    report_content = generate_report(jobs, cv_content)
    
    # 建立檔名 (包含時間戳記)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    output_filename = f"market_analysis_report_{timestamp}.md"
    output_path = PROJECT_ROOT / "output" / output_filename
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(report_content)
        
    print(f"[REPORTING] 報告已生成並儲存至: {output_path}")
