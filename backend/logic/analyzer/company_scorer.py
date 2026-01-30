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
    FOREIGN_KEYWORDS, BLACKLIST_KEYWORDS, SCORE_WEIGHT_PUBLIC, 
    SCORE_WEIGHT_FOREIGN, SCORE_NEG_BLACKLIST, SCORE_BASE_NEGOTIABLE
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
        if not salary_raw or "面議" in salary_raw:
            return None
        temp_salary = salary_raw.replace(',', '')
        def replace_wan(match):
            val = float(match.group(1))
            return str(int(val * 10000))
        temp_salary = re.sub(r'([\d\.]+)\s*萬', replace_wan, temp_salary)
        numbers = re.findall(r'\d+', temp_salary)
        if not numbers:
            return None
        vals = [int(n) for n in numbers]
        avg_val = sum(vals) / len(vals)
        is_monthly = False
        if salary_type == 'monthly':
            is_monthly = True
        elif salary_type == 'yearly':
            is_monthly = False
        else:
            if '月' in salary_raw:
                is_monthly = True
            elif '年' in salary_raw:
                is_monthly = False
            else:
                if avg_val < 300000: 
                    is_monthly = True
        if is_monthly:
            return (avg_val * 14) / 10000
        else:
            return avg_val / 10000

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
        if any(b in combined_text for b in self.blacklist):
            final_score += SCORE_NEG_BLACKLIST
            tags.append("黑名單(派遣/約聘)")
        return final_score, tags