import os
import sys
import tempfile
from pathlib import Path

# Point the app at a throwaway database and screenshots dir BEFORE app modules import
# (the engine and settings are created at import time).
_tmp = Path(tempfile.mkdtemp(prefix="jobagent-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["SCREENSHOTS_DIR"] = str(_tmp / "screenshots")
os.environ["SECRET_KEY"] = "3oT0ZQ8wJ8n0yJ6s1uZz0B8m8gXyJ3Yh5r7Kc9vWq2A="
os.environ.setdefault("ANTHROPIC_API_KEY", "")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
