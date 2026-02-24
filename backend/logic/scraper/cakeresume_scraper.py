import asyncio
import json
import random
import time
import re
import sys
import io
from pathlib import Path
from playwright.async_api import async_playwright
from fake_useragent import UserAgent
import pandas as pd

import sys
from pathlib import Path

# Add project root to sys.path
LOGIC_SCRAPER_DIR = Path(__file__).parent.absolute()
PROJECT_ROOT = LOGIC_SCRAPER_DIR.parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.config import DATA_DIR

class CakeResumeScraper:
    def __init__(self, headless=True):
        self.ua = UserAgent()
        self.headless = headless
        self.base_url = "https://www.cake.me/jobs"

    def _get_random_viewport(self):
        # 模擬不同螢幕解析度
        viewports = [
            {"width": 1920, "height": 1080},
            {"width": 1440, "height": 900},
            {"width": 1366, "height": 768},
            {"width": 1536, "height": 864}
        ]
        return random.choice(viewports)

    async def _human_delay(self, min_sec=3, max_sec=7):
        # 隨機延遲，模擬人類行為
        delay = random.uniform(min_sec, max_sec)
        await asyncio.sleep(delay)

    async def _simulate_mouse_move(self, page):
        # 隨機移動滑鼠以規避偵測
        width = page.viewport_size["width"]
        height = page.viewport_size["height"]
        for _ in range(3):
            x = random.randint(0, width)
            y = random.randint(0, height)
            await page.mouse.move(x, y, steps=10)
            await asyncio.sleep(random.uniform(0.1, 0.5))

    def _parse_salary(self, salary_str):
        """
        清洗薪資資料，將其轉換為數值。
        支援格式：
        - "4.5萬 ~ 5萬 TWD / 月"
        - "658000 ~ 770000 TWD / 年"
        - "面議"
        """
        if not salary_str or "面議" in salary_str:
            return {"min": None, "max": None, "currency": "TWD", "type": "negotiable"}

        try:
            # 移除逗號與空格
            clean_str = salary_str.replace(",", "").strip()
            
            # 判斷幣別
            currency = "TWD"
            if "USD" in clean_str: currency = "USD"
            
            # 判斷頻率
            pay_type = "monthly"
            if "/ 年" in clean_str or "年" in clean_str: pay_type = "yearly"
            elif "/ 小時" in clean_str: pay_type = "hourly"

            # 擷取數字部分
            # 匹配 4.5萬, 5萬 或 直接數字
            matches = re.findall(r"(\d+(?:\.\d+)?)(萬)?", clean_str)
            
            vals = []
            for num_str, unit in matches:
                val = float(num_str)
                if unit == "萬":
                    val *= 10000
                vals.append(int(val))

            if len(vals) >= 2:
                return {"min": vals[0], "max": vals[1], "currency": currency, "type": pay_type}
            elif len(vals) == 1:
                return {"min": vals[0], "max": vals[0], "currency": currency, "type": pay_type}
            
        except Exception as e:
            print(f"[!WARNING!] 薪資解析失敗: {salary_str}, Error: {e}")
        
        return {"min": None, "max": None, "currency": "TWD", "type": "unknown"}

    async def scrape_jobs(self, keyword, pages=1, output_dir=None):
        results = []
        target_dir = Path(output_dir) if output_dir else DATA_DIR
        async with async_playwright() as p:
            # 啟動瀏覽器，使用隨機 Viewport
            viewport = self._get_random_viewport()
            browser = await p.chromium.launch(headless=self.headless)
            
            # 設定隨機 User-Agent
            context = await browser.new_context(
                user_agent=self.ua.random,
                viewport=viewport
            )
            page = await context.new_page()

            for p_idx in range(1, pages + 1):
                # 構建 URL (CakeResume 分頁使用 ?page=n)
                # 預設地點為 Taiwan: /in-Taiwan
                search_url = f"{self.base_url}/{keyword}/in-Taiwan?page={p_idx}"
                print(f"[List_Scan] 正在連線: ...{search_url[-30:]}")

                try:
                    await page.goto(search_url, wait_until="domcontentloaded")
                    await self._human_delay(3, 6) # 初次進入頁面的隨機等待
                    await self._simulate_mouse_move(page)
                    
                    # 滾動一下頁面，確保懶加載內容觸發
                    await page.evaluate("window.scrollTo(0, document.body.scrollHeight/2)")
                    await asyncio.sleep(1)
                    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    
                    # 等待職缺卡片出現
                    job_card_selector = 'div[class*="JobSearchItem"][class*="container"]'
                    await page.wait_for_selector(job_card_selector, timeout=10000)
                    
                    cards = await page.query_selector_all(job_card_selector)
                    print(f"[List_Scan] 正在爬取第 {p_idx} 頁 {len(cards)} 個職缺卡片")
                    
                    for card in cards:
                        # 擷取各項欄位
                        title_el = await card.query_selector('a[class*="JobSearchItem"][class*="jobTitle"]')
                        company_el = await card.query_selector('a[class*="JobSearchItem"][class*="companyName"]')
                        
                        title = await title_el.inner_text() if title_el else ""
                        link = await title_el.get_attribute("href") if title_el else ""
                        if link and not link.startswith("http"):
                            link = "https://www.cake.me" + link
                            
                        company = await company_el.inner_text() if company_el else ""

                        # 薪資、地點、更新時間
                        salary = "面議"
                        location = ""
                        
                        # 獲取所有訊息項目
                        info_items = await card.query_selector_all('[class*="InlineMessage"][class*="inlineMessage"]')
                        for item in info_items:
                            # 檢查圖標類型
                            icon = await item.query_selector('i')
                            if not icon: continue
                            
                            icon_class = await icon.get_attribute("class")
                            label_el = await item.query_selector('[class*="InlineMessage"][class*="label"]')
                            if not label_el: continue
                            
                            label_text = await label_el.inner_text()
                            
                            if "fa-dollar-sign" in icon_class:
                                salary = label_text
                            elif "fa-map-marker-alt" in icon_class:
                                location = label_text

                        # 找更新時間
                        update_info = ""
                        footer_el = await card.query_selector('[class*="JobSearchItem"][class*="footer"]')
                        if footer_el:
                            update_info = await footer_el.inner_text()
                        else:
                            # 嘗試找活躍時間圖標
                            active_icon = await card.query_selector('.fa-signal-strong')
                            if active_icon:
                                update_info = await card.evaluate('(icon) => icon.closest("[class*=\'InlineMessage\'][class*=\'inlineMessage\']").querySelector("[class*=\'InlineMessage\'][class*=\'label\']").innerText', active_icon)

                        # 清洗薪資
                        parsed_salary = self._parse_salary(salary)

                        job_data = {
                            "title": title,
                            "company": company,
                            "salary_raw": salary,
                            "min_salary": parsed_salary["min"],
                            "max_salary": parsed_salary["max"],
                            "salary_type": parsed_salary["type"],
                            "currency": parsed_salary["currency"],
                            "location": location,
                            "link": link,
                            "update_info": update_info,
                            "scraped_at": time.strftime("%Y-%m-%d %H:%M:%S")
                        }
                        results.append(job_data)

                    # 如果當前頁面職缺少於 10 個，代表已經是最後一頁
                    if len(cards) < 10 or not cards:
                        break
                    
                except Exception as e:
                    print(f"[!WARNING!] 爬取第 {p_idx} 頁失敗: {e}")
                    # 截圖存證
                    await page.screenshot(path=f"error_page_{p_idx}.png")
                
                # 翻頁間隔
                await self._human_delay(5, 10)

            await browser.close()
        
        # 儲存結果
        output_path = target_dir / f"cakeresume_raw_{keyword.replace(' ', '_')}.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        
        print(f"[List_Scan] 爬取完成，共 {len(results)} 筆資料，儲存至 ...{str(output_path)[-40:]}")
        return results

class JobDetailScraper:
    def __init__(self, headless=True):
        self.ua = UserAgent()
        self.headless = headless

    def _clean_text(self, text):
        """清理職缺描述中的垃圾資訊與罐頭文字"""
        if not text: return ""
        
        # 移除常見的 CakeResume 罐頭文字與活躍資訊 (更精確的正則)
        noise_patterns = [
            r"職缺(大約)? \d+ [^\s]+前更新",
            r"雇主活躍於 \d+ [^\s]+前",
            r"此職缺是由第三方招募平台發佈.*獲取最新與最精確資訊。",
            r"職缺描述",
            r"其他"
        ]
        
        cleaned = text
        for pattern in noise_patterns:
            cleaned = re.sub(pattern, "", cleaned)
            
        # 定義導航、UI、側邊欄與頁尾雜訊關鍵字
        noise_keywords = [
            "找工作", "找公司", "工具", "資源", "徵才", "登入", "註冊", "搜尋職缺", "中文（繁體）",
            "相似職缺", "推薦職缺", "關於公司", "應徵人數", "更新於", "活躍於", "第三方招募",
            "立即應徵", "儲存職缺", "分享職缺", "檢舉職缺", "您的邀請連結", "關於我們", "隱私權政策",
            "服務條款", "常見問題", "Cake Meet", "Cake AI", "Cake Premium", "企業方案", "人力資源",
            "ATS", "獵才服務", "校園代理", "職涯分析", "面試經驗", "薪資情報", "優化履歷", "查看所有職缺",
            "中高階", "需具備", "工作經驗", "遠端工作", "應徵此職缺的人也應徵了", "了解更多", "查看所有團隊",
            "建立關係", "求職者", "搜尋公司", "AI 履歷編輯器", "AI 履歷健檢", "作品集", "你是什麼蛋糕?",
            "企業雇主", "人才搜尋", "職缺刊登", "Cake 獵才顧問", "雇主品牌推廣", "名義雇主", "成功案例",
            "價格方案", "履歷模板", "履歷範本", "精選履歷", "Cake 白皮書專區", "如何防制就業歧視",
            "求職防騙教戰策略", "勞動條件與就業平等", "新聞資料袋", "加入我們", "聯繫我們", "隱私政策",
            "English", "中文（简体）", "Tiếng Việt", "Bahasa Indonesia", "日本語", "Powered by AI", "© 2026 Cake"
        ]
        
        lines = cleaned.split("\n")
        clean_lines = []
        is_discarding = False
        
        # 定義截斷關鍵字：一旦遇到這些字，後面的內容通常都是推薦職缺或頁尾
        truncation_keywords = ["應徵此職缺的人也應徵了", "相似職缺", "推薦職缺", "求職者", "企業雇主"]
        
        for line in lines:
            line = line.strip()
            if not line: continue
            
            # 檢查是否觸發截斷
            if any(tk in line for tk in truncation_keywords):
                is_discarding = True
            
            if is_discarding: continue
            
            # 常規雜訊檢查
            is_noise = any(nk in line for nk in noise_keywords)
            is_salary_line = any(curr in line for curr in ["TWD", "USD", "JPY", "面議"])
            
            if not is_noise and not is_salary_line and len(line) > 2:
                clean_lines.append(line)
        
        return "\n".join(clean_lines)

    async def _human_delay(self, min_sec=2, max_sec=4):
        delay = random.uniform(min_sec, max_sec)
        await asyncio.sleep(delay)

    async def scrape_detail(self, url):
        """爬取單一職缺的詳細內容"""
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=self.headless)
            context = await browser.new_context(user_agent=self.ua.random)
            page = await context.new_page()
            
            details = {
                "description": "",
                "requirements": "",
                "tags": "",
                "is_closed": False
            }

            try:
                response = await page.goto(url, wait_until="domcontentloaded")
                
                # 檢查 HTTP 狀態碼
                if response and (response.status >= 400):
                    print(f"[!WARNING!] 偵測到錯誤狀態碼: {response.status}")
                    details["is_closed"] = True
                    return details

                await asyncio.sleep(4) # 等待動態內容加載

                # 檢查內容是否包含「找不到頁面」或「Error (4xx)」
                page_text = await page.inner_text("body")
                if "找不到您想找的頁面" in page_text or "Error (4" in page_text:
                    print(f"[!WARNING!] 偵測到失效頁面文字")
                    details["is_closed"] = True
                    return details

                # CakeResume 的新結構：
                # 1. 嘗試捉取主描述區塊
                desc_selectors = [
                    '[class*="JobDescription"][class*="jobDescription"]',
                    '[class*="JobDescription"][class*="descriptionSection"]',
                    '#job-description',
                    '.job-description',
                    'div[class*="JobDescription"][class*="container"]'
                ]
                
                for sel in desc_selectors:
                    desc_el = await page.query_selector(sel)
                    if desc_el:
                        details["description"] = self._clean_text(await desc_el.inner_text())
                        break

                # 2. 嘗試捉取標籤 (Tags)
                tag_selectors = [
                    '[class*="JobDescription"][class*="label"]',
                    '[class*="Tag"][class*="tag"]',
                    '.job-label'
                ]
                tags = []
                for sel in tag_selectors:
                    tag_elements = await page.query_selector_all(sel)
                    if tag_elements:
                        for el in tag_elements:
                            text = await el.inner_text()
                            if text and text not in tags: tags.append(text)
                        if tags: break
                details["tags"] = ",".join(tags)

                # 3. 針對 "Requirements" 進行捉取
                sections = await page.query_selector_all('[class*="ContentSection"][class*="contentSection"]')
                for section in sections:
                    title_el = await section.query_selector('[class*="ContentSection"][class*="title"]')
                    if title_el:
                        title_text = await title_el.inner_text()
                        if any(kw in title_text for kw in ["需求", "Requirement", "條件", "Qualification"]):
                            content_el = await section.query_selector('[class*="ContentSection"][class*="content"]')
                            if content_el:
                                details["requirements"] = self._clean_text(await content_el.inner_text())
                            else:
                                details["requirements"] = self._clean_text(await section.inner_text())
                            break
                
                # 如果還是沒找到 requirements，嘗試舊的啟發式方法
                if not details["requirements"]:
                    all_sections = await page.query_selector_all('section')
                    for section in all_sections:
                        header = await section.query_selector('h1, h2, h3, h4')
                        if header:
                            header_text = await header.inner_text()
                            if any(kw in header_text for kw in ["需求", "Requirement", "條件"]):
                                details["requirements"] = self._clean_text(await section.inner_text())
                                break

                # 最後保險：如果 description 還是空的，拿整個 body text (並過濾掉導航列等雜訊)
                if not details["description"]:
                    body_text = await page.inner_text("body")
                    details["description"] = self._clean_text(body_text)[:2500]
                
                return details

            except Exception as e:
                print(f"[!WARNING!] 深度爬取失敗 {url}: {e}")
            
            finally:
                await browser.close()
                return details

if __name__ == "__main__":
    # 測試執行
    scraper = CakeResumeScraper(headless=True)
    asyncio.run(scraper.scrape_jobs("Project Manager", pages=1))
