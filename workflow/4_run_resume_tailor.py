import os
import sys
import subprocess
import shutil
import argparse
import re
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

# 核心工作目錄
RESUME_DIR = BACKEND_DIR / "logic" / "resume"
OUTPUT_BASE = PROJECT_ROOT / "output" / "resumes"

class ResumeTailor:
    def __init__(self, api_key=None, master_cv_path=None):
        self.master_cv_path = Path(master_cv_path) if master_cv_path else None
        self.model_id = 'gemini-2.0-flash'
        self.client = genai.Client(api_key=api_key) if api_key else None
        OUTPUT_BASE.mkdir(parents=True, exist_ok=True)

    def _sanitize_filename(self, text, max_len=20):
        text = re.sub(r'\(.*\)', '', text)
        clean_text = re.sub(r'[^\w\u4e00-\u9fff]', '_', text)
        clean_text = re.sub(r'_+', '_', clean_text).strip('_')
        return clean_text[:max_len]

    def run_rendercv(self, yaml_path):
        yaml_path = Path(yaml_path).absolute()
        file_prefix = yaml_path.stem
        print(f"[Rendering] 正在處理: {file_prefix}...")
        
        render_out = yaml_path.parent / "rendercv_output"
        if render_out.exists(): shutil.rmtree(render_out)
        
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"

        result = subprocess.run(
            ["rendercv", "render", str(yaml_path)],
            cwd=yaml_path.parent,
            capture_output=True,
            text=True,
            encoding='utf-8',
            env=env,
            errors='replace'
        )
        
        if result.returncode != 0:
            print(f"[!WARNING!] RenderCV 失敗!\n{result.stdout}")
            return False

        generated_pdfs = list(render_out.glob("**/*.pdf"))
        if generated_pdfs:
            target_pdf = max(generated_pdfs, key=os.path.getmtime)
            final_pdf_path = OUTPUT_BASE / f"{file_prefix}.pdf"
            shutil.copy2(str(target_pdf), str(final_pdf_path))
            print(f"[Rendering] PDF 已生成: {final_pdf_path}")
            if render_out.exists(): shutil.rmtree(render_out)
            return True
        return False

    def tailor(self, job_data, cv_version):
        if not self.master_cv_path or not self.client: return
        with open(self.master_cv_path, 'r', encoding='utf-8') as f:
            master_cv_content = f.read()

        # 精簡 Prompt 以獲得更純淨的 YAML
        prompt = f"""
# Task
根據下方的「職缺描述 (JD)」與「Master CV」，生成一份客製化的 YAML 履歷。
請優化 'summary' 以匹配職缺需求。保持其餘結構不變。

# Constraints
1. 只輸出 YAML 內容。
2. 不要包含 ```yaml 或任何說明文字。
3. 確保 YAML 語法正確。

# JD
{job_data}

# Master CV
{master_cv_content}
"""
        try:
            response = self.client.models.generate_content(model=self.model_id, contents=prompt)
            tailored_yaml = response.text.strip()
            
            # 強力清理：只保留 cv: 之後的內容，並移除可能存在的 markdown 標籤
            if "cv:" in tailored_yaml:
                tailored_yaml = tailored_yaml[tailored_yaml.find("cv:"):]
            
            # 移除所有 ``` 標籤
            tailored_yaml = re.sub(r'```[a-z]*', '', tailored_yaml).strip()
            
        except Exception as e:
            print(f"[!WARNING!] AI 生成失敗: {e}")
            return

        company_clean = self._sanitize_filename(job_data.get('company', 'Target'))
        job_id = job_data.get('id', 'N/A')
        file_prefix = f"ID{job_id}_CV_{company_clean}_{cv_version}"
        final_yaml_path = OUTPUT_BASE / f"{file_prefix}.yaml"
        with open(final_yaml_path, 'w', encoding='utf-8') as f:
            f.write(tailored_yaml)
        self.run_rendercv(final_yaml_path)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cv", type=str, choices=["v2", "v3", "v4"], default="v4")
    parser.add_argument("--render", type=str)
    args = parser.parse_args()

    tailor = ResumeTailor(os.getenv("GEMINI_API_KEY"))
    if args.render:
        tailor.run_rendercv(args.render)
    else:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, company, title, description, requirements FROM jobs WHERE is_detailed_scraped = 1 ORDER BY final_score DESC LIMIT 1")
        row = cursor.fetchone()
        if row:
            resume_path = RESUME_DIR / f"my_cv_{args.cv}.yaml"
            tailor.master_cv_path = resume_path
            tailor.tailor(dict(row), args.cv)
        conn.close()
