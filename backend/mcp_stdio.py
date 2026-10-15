"""Launch the job agent's MCP server over stdio from any working directory.

Claude Desktop / Claude Code config:
  "command": "/absolute/path/to/Personal-job-agent/backend/.venv/bin/python",
  "args": ["/absolute/path/to/Personal-job-agent/backend/mcp_stdio.py"]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)  # so .env and the relative SQLite path resolve exactly as for the dashboard
sys.path.insert(0, HERE)

from app.database import init_db  # noqa: E402
from app.mcp_server import mcp  # noqa: E402

init_db()
mcp.run()
