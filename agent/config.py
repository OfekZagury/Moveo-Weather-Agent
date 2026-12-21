"""Settings from the .env file in the project root (or real environment variables, which win).

.env (not committed, see .gitignore):
    OPENROUTER_API_KEY=...                      required
    OPENROUTER_AGENT_MODEL=google/gemini-3.8-flash   required, any OpenRouter model id with tool support
    OPENROUTER_BASE_URL=https://openrouter.ai/api/v1  optional
    AGENT_REASONING_EFFORT=medium                optional: low / medium / high (provider default if unset)
    AGENT_MAX_TOKENS=16000                       optional
On Vercel, set the same names as project environment variables.
"""
import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _load_env_file(path=ENV_FILE):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)   # real environment variables win over .env


_load_env_file()

OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
MODEL = os.environ.get("OPENROUTER_AGENT_MODEL", "")
BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
REASONING_EFFORT = os.environ.get("AGENT_REASONING_EFFORT", "").strip() or None
MAX_TOKENS = int(os.environ.get("AGENT_MAX_TOKENS", "16000"))
