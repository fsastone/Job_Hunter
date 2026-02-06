import re
import twstock
from rapidfuzz import process, utils
import sys
from pathlib import Path

# 加入 core 路徑以讀取 config
LOGIC_DIR = Path(__file__).parent.absolute()
BACKEND_DIR = LOGIC_DIR.parent
if str(BACKEND_DIR.parent) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR.parent))

from backend.core.config import (
    FOREIGN_KEYWORDS, BLACKLIST_KEYWORDS, OUT_OF_SCOPE_KEYWORDS,
    SCORE_WEIGHT_PUBLIC, SCORE_WEIGHT_FOREIGN, SCORE_NEG_BLACKLIST, SCORE_BASE_NEGOTIABLE
)

class CompanyScorer:
    def __init__(self):
        # 載入上市櫃公司名單 (TWSE 與 TPEx)
        self.public_companies = {}
        for code, info in twstock.codes.items():
            if info.type in ['股票', 'ETF']:
                name = self._normalize_name(info.name)
                full_name = self._normalize_name(info.full_name) if hasattr(info, 'full_name') else name
                self.public_companies[name] = info.name
                self.public_companies[full_name] = info.name

        self.public_names_list = list(self.public_companies.keys())
        self.foreign_keywords = FOREIGN_KEYWORDS
        self.blacklist = BLACKLIST_KEYWORDS
        self.out_of_scope = OUT_OF_SCOPE_KEYWORDS

    def _normalize_name(self, name):
        if not name:
            return ""
        name = name.translate(str.maketrans('１２３４５６７８９０', '1234567890'))
        name = name.lower().strip()
        name = name.replace('臺灣', '台')
        suffixes = ['股份有限公司', '有限公司', '分公司', 'ltd', 'inc']
        for s in suffixes:
            name = name.replace(s, '')
        return name.strip()

    def _parse_salary(self, salary_raw, salary_type=None):
        """解析薪資字串，回傳推估年薪 (單位：萬 TWD)"""
        if not salary_raw or "面議" in salary_raw:
            return None
        
        # 1. 幣別偵測與匯率 (以台幣為基準)
        currency_rates = {
            'JPY': 0.21,    # 日圓
            'USD': 32.0,    # 美金
            'HKD': 4.1,     # 港幣
            'EUR': 35.0,    # 歐元
            'TWD': 1.0      # 台幣
        }
        
        active_rate = 1.0
        temp_salary = salary_raw.replace(',', '').upper()
        
        for curr, rate in currency_rates.items():
            if curr in temp_salary:
                active_rate = rate
                break

        # 2. 符號與單位預處理
        # 處理 "萬" (10,000)
        def replace_wan(match):
            return str(int(float(match.group(1)) * 10000))
        temp_salary = re.sub(r'([\d\.]+)\s*萬', replace_wan, temp_salary)
        
        # 處理 "M" (Million, 1,000,000)
        def replace_m(match):
            return str(int(float(match.group(1)) * 1000000))
        temp_salary = re.sub(r'([\d\.]+)\s*M', replace_m, temp_salary)

        # 3. 提取所有數字
        numbers = re.findall(r'\d+', temp_salary)
        if not numbers:
            return None
            
        vals = [int(n) for n in numbers]
        avg_val = sum(vals) / len(vals)
        
        # 4. 數值量級校正 (Magnitude Normalization)
        # 僅針對台幣 (active_rate == 1.0) 進行量級校正
        # 如果數字小於 5000，通常代表它本來就是以「萬」或「千」為單位
        # 但如果是「時薪」，不應隨意放大
        is_hourly = True if (salary_type == 'hourly' or '時' in salary_raw) else False

        if active_rate == 1.0 and avg_val < 5000 and not is_hourly:
            if avg_val < 50: # 極小值，如 5, 代表 5萬
                avg_val = avg_val * 10000
            elif avg_val > 100: # 中間值，如 120, 代表 120萬
                avg_val = avg_val * 10000

        # 5. 月/年/時 邏輯判定與異常校正
        is_monthly = False
        if is_hourly:
            is_monthly = False
        elif salary_type == 'monthly' or '月' in salary_raw:
            is_monthly = True
        elif salary_type == 'yearly' or '年' in salary_raw:
            is_monthly = False
        else:
            # 自動判定：月薪很少超過 50 萬，年薪很少低於 40 萬
            is_monthly = True if avg_val < 400000 else False

        # 異常校正
        if is_monthly and avg_val > 600000 and active_rate >= 1.0:
            is_monthly = False

        # 6. 計算年薪 (萬) 並換算匯率
        if is_hourly:
            # 時薪推估：時薪 * 160小時/月 * 13個月
            annual_raw = (avg_val * 160 * 13)
        elif is_monthly:
            annual_raw = (avg_val * 14)
        else:
            annual_raw = avg_val
            
        annual_wan_twd = (annual_raw * active_rate) / 10000
            
        # 7. 安全上限 (Sanity Cap)
        # 年薪超過 2000 萬台幣通常是極端值或錯誤
        return min(annual_wan_twd, 2000.0)

    def calculate_score(self, job_data):
        company_name = job_data.get('company_name', '')
        salary_raw = job_data.get('salary_raw', '')
        salary_type = job_data.get('salary_type', None)
        title = job_data.get('title', '')
        final_score = 0
        tags = []
        annual_salary_wan = self._parse_salary(salary_raw, salary_type)
        if annual_salary_wan:
            final_score += annual_salary_wan
            tags.append(f"預估年薪: {int(annual_salary_wan)}萬")
        elif "面議" in salary_raw:
            final_score += SCORE_BASE_NEGOTIABLE
            tags.append("薪資面議")
        norm_company = self._normalize_name(company_name)
        match = process.extractOne(norm_company, self.public_names_list, score_cutoff=85)
        if match:
            final_score += SCORE_WEIGHT_PUBLIC
            tags.append("上市櫃")
        combined_text = (company_name + " " + title).lower()
        if any(kw.lower() in combined_text for kw in self.foreign_keywords):
            final_score += SCORE_WEIGHT_FOREIGN
            tags.append("外商/國際")
        # 4. 負面扣分 (黑名單與領域不符)
        if any(b.lower() in combined_text for b in self.blacklist):
            final_score += SCORE_NEG_BLACKLIST
            tags.append("黑名單(派遣/約聘)")
            
        if any(o.lower() in combined_text for o in self.out_of_scope):
            final_score += SCORE_NEG_BLACKLIST
            tags.append("領域不符(研發/硬體工程)")

        return final_score, tags