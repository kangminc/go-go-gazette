from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_DB_PATH = DATA_DIR / "gwanbo.db"
DEFAULT_PDF_DIR = DATA_DIR / "pdfs"

BASE_URL = "https://www.gwanbo.go.kr"
DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; go-go-gazette/0.1)"

DEFAULT_TIMEOUT = 30.0
DEFAULT_RETRIES = 3
DEFAULT_BACKOFF_FACTOR = 0.5
DEFAULT_REQUEST_DELAY = 0.3
