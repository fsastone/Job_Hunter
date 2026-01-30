import os
import sys
import subprocess
import shutil
import argparse
import re
from pathlib import Path
from google import genai
from dotenv import load_dotenv

# 設定路徑與環境
CURRENT_DIR = Path(__file__).parent.absolute()
BACKEND_DIR = CURRENT_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.append(str(BACKEND_DIR))

load_dotenv(BACKEND_DIR.parent / ".env")

# 核心工作目錄：backend/resume_factory
RESUME_DIR = CURRENT_DIR
# 最終存放目錄：D:/Dev/Job_Hunter/output/resumes
OUTPUT_BASE = BACKEND_DIR.parent / "output" / "resumes"

class ResumeTailor:
    def __init__(self, api_key=None, master_cv_path=None):
        self.master_cv_path = Path(master_cv_path) if master_cv_path else None
        self.model_id = 'gemini-2.5-flash'
        if api_key:
            self.client = genai.Client(api_key=api_key)
        else:
            self.client = None
        OUTPUT_BASE.mkdir(parents=True, exist_ok=True)

    def _sanitize_filename(self, text, max_len=20):
        """極簡化檔名：移除括號、特殊字元並限制長度"""
        text = re.sub(r'\(.*\)', '', text)
        clean_text = re.sub(r'[^\w\u4e00-\u9fff]', '_', text)
        clean_text = re.sub(r'_+', '_', clean_text).strip('_')
        if len(clean_text) > max_len:
            clean_text = clean_text[:max_len]
        return clean_text

    def _prepare_prompt(self, master_cv, job_data):
        return f"""
# Role
你是一位專業的「履歷策略師」與「職涯教練」，專長是協助人才從「傳統產業」轉型至「科技/SaaS 產業」，並極大化 ATS (Applicant Tracking System) 通過率。

# Task
請根據下方的「目標職缺描述 (JD)」與「使用者核心檔案」，客製化我的「Master CV (YAML 格式)」。你必須優化 '摘要介紹' 與 '工作經歷' 區塊。

# Inputs
1. **目標職缺資訊 (JD)**:
   - 公司：{job_data.get('company', 'Unknown')}
   - 職稱：{job_data.get('title', 'Unknown')}
   - 描述與需求：{job_data.get('description', 'N/A')} {job_data.get('requirements', 'N/A')}

2. **使用者核心檔案 (User's Core Profile)**:
   - 目前職位：業務專案經理 Business Project Manager / 策略營運經理 Strategy Lead in Petrochemical Trading.
   - 核心價值：具備 "User-Developer" 思維（能自行開發工具解決業務問題，如 Python/Gen AI）。
   - 硬技能：Python, Gen AI (Gemini API), SQL concepts, Airtable, Excel PowerQuery, Docker, GCP.
   - 關鍵成就：市場資訊萃取率98%, 團隊營運效率提升 30%, 開發墨西哥市場創造 $20M 營收, 主導大型 ERP 系統上線。
   - 軟技能：利害關係人管理, 從 0 到 1 的跨國市場開發, 跨部門/跨文化領導力。

3. **我的 Master CV (YAML)**:
{master_cv}

# Constraints & Rules (CRITICAL)
1. **Professional Summary (YAML 中的 '摘要介紹' 欄位)**:
   - **語言**：必須使用繁體中文 (Traditional Chinese, Taiwan)。
   - **長度**：嚴格控制在 3 到 4 行之間 (約 130-180 字)。
   - **結構 (必須遵循)**：
     - **第 1 句 (The Hook)**：使用 JD 中的「職稱」或關鍵字定義身分 + 累計年資 + 核心領域。
     - **第 2 句 (The Hard Skills)**：精選與 JD 相符的硬技能 (如 Python, GenAI, SQL)，並連結到「產品開發」、「業務自動化」或「數據驅動決策」。
     - **第 3 句 (The Impact)**：引用最具相關性的數據成就。若 JD 偏重營收/開發則用 "$20M 營收"；若偏重產品/效率則用 "團隊 30% 效率提升"。
   - **語氣**：專業、精鍊、客觀。避免 "passionate" 或 "hardworking" 等虛詞。

2. **Work Experience (YAML 中的 'highlights' 區塊)**:
   - 掃描 JD 的前 3-5 個關鍵硬字眼 (如 "Agile", "SaaS", "Cross-functional", "Product Lifecycle") 並自然嵌入。
   - 確保每個 bullet point 都以強力動詞開頭。

3. **YAML 規範 (技術限制)**:
   - **嚴禁修改 Key 名稱** (例如 'label' 絕對不能改成 'name')。
   - **嚴禁使用 Markdown 格式** (例如不要出現 **粗體** 或 *斜體*)。
   - **輸出規範**：僅回傳修改後的完整 YAML 內容。不要包含任何說明文字或 Markdown 代碼區塊標籤 (```yaml)。

4. **策略目標**:
   - 確保內容能通過 ATS 篩選，同時讓招聘經理一眼看出「傳產經驗」如何轉化為「科技產業競爭力」。
   - 嚴格遵守「不編造事實」原則。
"""

    def run_rendercv(self, yaml_path):
        """執行 RenderCV 並將產出的 PDF 移至 output 資料夾"""
        yaml_path = Path(yaml_path).absolute()
        file_prefix = yaml_path.stem
        print(f"[Render] 正在處理: {file_prefix}...")
        
        # RenderCV 預設會在 YAML 同級目錄下產生 rendercv_output
        render_out = yaml_path.parent / "rendercv_output"
        if render_out.exists():
            shutil.rmtree(render_out)
        
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"

        # Force console output to UTF-8 for the current process
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)

        result = subprocess.run(
            ["rendercv", "render", str(yaml_path)],
            cwd=yaml_path.parent,
            capture_output=True,
            text=True,
            encoding='utf-8',
            env=env,
            errors='replace' # Handle potential encoding errors gracefully
        )
        
        if result.returncode != 0:
            print(f"[Error] RenderCV 失敗!\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}")
            return False

        # 搜尋產出的 PDF
        generated_pdfs = list(render_out.glob("**/*.pdf"))
        
        if generated_pdfs:
            target_pdf = max(generated_pdfs, key=os.path.getmtime)
            final_pdf_path = OUTPUT_BASE / f"{file_prefix}.pdf"
            shutil.copy2(str(target_pdf), str(final_pdf_path))
            print(f"[Success] PDF 已生成/更新: {final_pdf_path}")
            
            # 清理產出的雜物資料夾
            if render_out.exists():
                shutil.rmtree(render_out)
            return True
        else:
            print(f"[Error] 找不到產出的 PDF 檔案。")
            if render_out.exists():
                print("[Debug] 產出目錄內容:")
                for f in render_out.glob("**/*"):
                    print(f"  - {f.relative_to(render_out)}")
            return False

    def tailor(self, job_data, cv_version):
        if not self.master_cv_path or not self.client:
            print("[Error] 缺少 Master CV 或 API Key，無法執行 AI 客製化。")
            return

        with open(self.master_cv_path, 'r', encoding='utf-8') as f:
            master_cv_content = f.read()

        print(f"[AI] 正在為 {job_data.get('company')} 生成客製化內容...")
        prompt = self._prepare_prompt(master_cv_content, job_data)
        
        try:
            response = self.client.models.generate_content(model=self.model_id, contents=prompt)
            tailored_yaml = response.text.strip()
            if tailored_yaml.startswith("```"):
                lines = tailored_yaml.split("\n")
                if lines[0].startswith("```"): lines = lines[1:]
                if lines[-1].startswith("```"): lines = lines[:-1]
                tailored_yaml = "\n".join(lines)
            tailored_yaml = tailored_yaml.replace("**", "")
        except Exception as e:
            print(f"[Error] AI 生成失敗: {e}")
            return

        # 極簡化命名
        company_clean = self._sanitize_filename(job_data.get('company', 'Target'))
        title_clean = self._sanitize_filename(job_data.get('title', 'Job'))
        file_prefix = f"CV_{company_clean}_{title_clean}_{cv_version}"
        
        # 直接把 YAML 產在最終 output 資料夾，方便使用者修改
        final_yaml_path = OUTPUT_BASE / f"{file_prefix}.yaml"
        with open(final_yaml_path, 'w', encoding='utf-8') as f:
            f.write(tailored_yaml)
        
        print(f"[Info] 已生成客製化 YAML: {final_yaml_path}")
        # 渲染此 YAML
        self.run_rendercv(final_yaml_path)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="客製化履歷工具")
    parser.add_argument("--cv", type=str, choices=["v2", "v3", "v4", "master"], default="v4")
    parser.add_argument("--job_id", type=int, help="指定職缺 ID")
    parser.add_argument("--render", type=str, help="手動重新渲染指定的 YAML 檔案 (不使用 AI)")
    
    args = parser.parse_args()

    if args.render:
        tailor = ResumeTailor()
        tailor.run_rendercv(args.render)
        sys.exit(0)

    resume_map = {
        "v2": RESUME_DIR / "my_cv_v2.yaml",
        "v3": RESUME_DIR / "my_cv_v3_TPM.yaml",
        "v4": RESUME_DIR / "my_cv_v4.yaml",
        "master": RESUME_DIR / "my_cv.yaml"
    }
    selected_resume = resume_map[args.cv]
    api_key = os.getenv("GEMINI_API_KEY")

    from database import get_db_connection
    conn = get_db_connection()
    cursor = conn.cursor()
    if args.job_id:
        cursor.execute("SELECT company, title, description, requirements FROM jobs WHERE id = ?", (args.job_id,))
    else:
        cursor.execute("SELECT company, title, description, requirements FROM jobs WHERE is_detailed_scraped = 1 ORDER BY updated_at DESC LIMIT 1")
    
    job_row = cursor.fetchone()
    conn.close()

    if job_row:
        tailor = ResumeTailor(api_key, selected_resume)
        job_data = {
            "company": job_row["company"],
            "title": job_row["title"],
            "description": job_row["description"],
            "requirements": job_row["requirements"]
        }
        tailor.tailor(job_data, args.cv)
    else:
        print("找不到職缺。")