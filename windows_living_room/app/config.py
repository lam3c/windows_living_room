"""User settings, stored in C:\\Users\\<you>\\.windows_living_room\\config.json
Secrets such as the TMDB API key live in that file (or in environment variables), never in the code."""
import copy
import json
import os
from pathlib import Path

DIR = Path.home() / ".windows_living_room"
PATH = DIR / "config.json"

# A smart-TV browser identity makes youtube.com/tv serve its big-screen interface.
TV_USER_AGENT = (
    "Mozilla/5.0 (SMART-TV; Linux; Tizen 10.0)"
    "AppleWebKit/537.36 (KHTML, like Gecko)"
    "SamsungBrowser/9.0 Chrome/130.0.6723.116"
    "TV Safari/537.36"
)

DEFAULTS = {
    "tv_user_agent": TV_USER_AGENT,
    # Movies (TMDB). Either a v3 "API Key" or a v4 "API Read Access Token" works.
    "tmdb_api_key": "",
    "tmdb_language": "en-US",
    "tmdb_region": "",  # ISO country such as "KE"; empty = detect from Windows
    "movie_folders": [],  # folders scanned for local movie files
    # Music
    "music_folders": [],
    "music_volume": 0.7,
    "music_shuffle": False,
    "music_repeat": "off",  # off | all | one
}

TMDB_ENV_VARS = ("TMDB_API_KEY", "TMDB_READ_ACCESS_TOKEN")


def load() -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        if PATH.exists():
            cfg.update(json.loads(PATH.read_text(encoding="utf-8")))
        else:
            PATH.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass
    return cfg


def update(**changes) -> dict:
    """Merge 'changes' into the stored settings and write them back."""
    cfg = load()
    cfg.update(changes)
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        tmp.replace(PATH)
    except OSError:
        pass
    return cfg


def tmdb_credential() -> str:
    """The configured TMDB key/token: environment variables first, then config.json."""
    for name in TMDB_ENV_VARS:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return str(load().get("tmdb_api_key", "") or "").strip()
