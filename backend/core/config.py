from pathlib import Path

# Project structure
# Note: Since this will be moved to backend/core/config.py, we adjust the parent lookups
CORE_DIR = Path(__file__).parent.absolute()
BACKEND_DIR = CORE_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
ARCHIVE_DIR = DATA_DIR / "archive"

# Ensure directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

# --- Data Management ---
STALE_DAYS_THRESHOLD = 7  # 刪除超過 7 天未更新的職缺

# --- Company Scoring Configuration ---
FOREIGN_KEYWORDS = [
    '美商', '英商', '日商', '新加坡商', '外商', 'Global', 'International', 'Taiwan Branch', 
    'Ltd.', 'Inc.', 'Logitech', 'NVIDIA', 'Google', 'Amazon', 'Meta', 'Apple', 'Microsoft', 
    'Netflix', 'Tesla', 'AMD', 'Intel', 'Micron', 'ASML', 'Qualcomm'
]

BLACKLIST_KEYWORDS = ['派遣', '駐點', '約聘', '時薪', 'hourly', '工讀', '兼職', 'freelance', '外包', '外站', '實習']

# --- Out of Scope (Deep Engineering) ---
OUT_OF_SCOPE_KEYWORDS = [
    'IC Design', 'Verilog', 'FPGA', 'PCB Layout', 
    'Firmware', 'Hardware Engineer', 'Embedded Engineer',
    'Layout Engineer', 'Analog', 'RF Engineer', 'CPU Performance'
]

# Scoring Weights
SCORE_WEIGHT_PUBLIC = 40
SCORE_WEIGHT_FOREIGN = 60
SCORE_NEG_BLACKLIST = -100
SCORE_BASE_NEGOTIABLE = 80

# Filter Threshold
HIGH_VALUE_THRESHOLD = 120