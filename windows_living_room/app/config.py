"""User settings, stored in C:\\Users\\<you>\\.window_living_room\\config.json"""

import json
from pathlib import Path

DIR = Path.home() / ".windows_living_room"
PATH = DIR / "config.json"
# A smart-TV browser identity makes youtube.com/tv serve its big-screen interface.
TV_USER_AGENT = (
    "Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) AppleWebKit/537.36"
    "(KHTML, like Gecko) 76.0.3809.146/6.0 TV Safari/537/537.36"

)
DEFAULTS = {
    "tv_user_agent": TV_USER_AGENT,
    
}

def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        if PATH.exists():
            cfg.update(json.loads(PATH.read_text(encoding="utf-8")))
        else:
            PATH.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass
    return cfg
