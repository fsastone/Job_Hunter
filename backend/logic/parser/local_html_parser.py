import os
import shutil
import sys
from pathlib import Path
from bs4 import BeautifulSoup
import json
from datetime import datetime

# 確保能找到 backend 模組
sys.path.append(str(Path(__file__).parent.parent))
from database import upsert_job, update_job_details, init_db
from config import BACKEND_DIR

# 定義路徑
IMPORT_DIR = BACKEND_DIR / "raw_data" / "manual_import"
PROCESSED_DIR = BACKEND_DIR / "raw_data" / "processed"

class LocalHTMLParser:
    def __init__(self):
        IMPORT_DIR.mkdir(parents=True, exist_ok=True)
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        init_db()

    def identify_source(self, soup):
        """智慧識別 HTML 來源"""
        html_content = str(soup).lower()
        
        # 識別 CakeResume
        if "cake.me" in html_content or "cakeresume" in html_content:
            if soup.find("div", class_=lambda x: x and "JobSearchItem" in x and "container" in x):
                return "CakeResume_List"
            if soup.find("div", class_=lambda x: x and ("JobDescription" in x or "ContentSection" in x)):
                return "CakeResume_Detail"
        
        # 識別 104 (預留)
        if "104.com.tw" in html_content:
            return "104_Detail"
            
        return "Unknown"

    def parse_cakeresume_list(self, soup):
        """解析 CakeResume 搜尋結果列表頁"""
        jobs = []
        # 使用 fuzzy match 找出職缺卡片
        cards = soup.find_all("div", class_=lambda x: x and "JobSearchItem" in x and "container" in x)
        
        for card in cards:
            title_el = card.find("a", class_=lambda x: x and "JobSearchItem" in x and "jobTitle" in x)
            company_el = card.find("a", class_=lambda x: x and "JobSearchItem" in x and "companyName" in x)
            
            if not title_el: continue
            
            link = title_el.get("href", "")
            if link and not link.startswith("http"):
                link = "https://www.cake.me" + link

            # 這裡簡化處理，詳細解析邏輯可複用 cakeresume_scraper.py 的邏輯
            # 由於 HTML parser 主要是為了拿詳細資料，列表頁資料僅做為 Upsert
            job_data = {
                "title": title_el.get_text(strip=True),
                "company": company_el.get_text(strip=True) if company_el else "Unknown",
                "link": link,
                "salary_raw": "See Detail",
                "min_salary": None,
                "max_salary": None,
                "salary_type": "unknown",
                "currency": "TWD",
                "location": "",
                "category_tag": "Manual Import"
            }
            jobs.append(job_data)
        return jobs

    def parse_cakeresume_detail(self, soup):
        """解析 CakeResume 職缺詳情頁"""
        # 取得 URL (通常 SingleFile 會在註解或特定 Meta 中保留原始 URL)
        # 若找不到，可能需要使用者在檔名標註或是手動輸入，這裡暫用啟發式
        
        details = {
            "description": "",
            "requirements": "",
            "tags": ""
        }
        
        # 嘗試多個可能的描述區塊
        desc_section = soup.find("div", class_=lambda x: x and "JobDescription" in x and ("descriptionSection" in x or "jobDescription" in x or "container" in x))
        if not desc_section:
            desc_section = soup.find("div", class_=lambda x: x and "ContentSection" in x and "contentSection" in x)
            
        if desc_section:
            details["description"] = desc_section.get_text(separator="\n", strip=True)
            
        # 提取標籤
        tag_elements = soup.find_all("div", class_=lambda x: x and ("JobDescription" in x or "Tag" in x) and ("label" in x or "tag" in x))
        details["tags"] = ",".join([t.get_text(strip=True) for t in tag_elements])
        
        # 嘗試找出網址 (SingleFile 通常會存放在 meta content-location)
        url_meta = soup.find("meta", attrs={"property": "og:url"})
        url = url_meta.get("content") if url_meta else None
        
        return url, details

    def process_files(self):
        """掃描並處理資料夾下的所有 HTML"""
        html_files = list(IMPORT_DIR.glob("*.html"))
        if not html_files:
            print("[Parser] 沒有發現待處理的 HTML 檔案。\n")
            return

        for file_path in html_files:
            print(f"[Parser] 正在處理: {file_path.name}")
            with open(file_path, "r", encoding="utf-8") as f:
                soup = BeautifulSoup(f, "lxml")
                
            source_type = self.identify_source(soup)
            print(f"  > 識別來源: {source_type}")
            
            if source_type == "CakeResume_List":
                jobs = self.parse_cakeresume_list(soup)
                for job in jobs:
                    upsert_job(job)
                print(f"  > 已匯入 {len(jobs)} 筆職缺清單。")
                
            elif source_type == "CakeResume_Detail":
                url, details = self.parse_cakeresume_detail(soup)
                if url:
                    # 先 Upsert 基本資料（避免資料庫還沒這條 URL）
                    upsert_job({
                        "title": soup.title.string if soup.title else "Manual Detail",
                        "company": "Unknown",
                        "link": url,
                        "salary_raw": "", "min_salary": None, "max_salary": None,
                        "salary_type": "", "currency": "", "location": ""
                    })
                    update_job_details(url, details)
                    print(f"  > 已更新職缺詳情: {url}")
                else:
                    print(f"  > [錯誤] 無法從 HTML 中識別原始 URL，略過詳細資料更新。\n")

            # 移動檔案到已處理區
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            target_path = PROCESSED_DIR / f"{timestamp}_{file_path.name}"
            shutil.move(file_path, target_path)
            print(f"  > 檔案已移動至: {target_path}")

if __name__ == "__main__":
    parser = LocalHTMLParser()
    parser.process_files()
