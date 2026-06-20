import os

ROOT               = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR           = os.path.join(ROOT, "data")
LOG_DIR            = os.path.join(ROOT, "logs")
CONFIG_DIR         = os.path.join(ROOT, "config")
BROWSER_PROFILE_DIR = os.path.join(ROOT, "browser_profile")
RESUME_PATH        = os.path.join(ROOT, "resume.pdf")
LEARNED_QA_PATH    = os.path.join(DATA_DIR, "learned_qa.json")
DB_PATH            = os.path.join(DATA_DIR, "jobs.db")
