"""Userscript loader: a small Tampermonkey replacement for the embedded browser.

Every *.js file in  C:\\Users\\<you>\\.windows_living_room\\userscripts\\
is injected into the page, like a Tampermonkey script. Understood header lines:

    // @match     https://www.youtube.com/tv*      (also @include; * is a wildcard)
    // @run-at    document-start | document-end | document-idle
    // @grant     none                              (GM_addStyle, GM_log, GM_getValue,
                                                     GM_setValue are provided anyway)

Rename a script to  name.js.disabled  (or start it with _) to switch it off.

Use from webview.py:

    from . import userscripts
    ...
    userscripts.install(self.profile)
"""

import json
import re

from . import config

FOLDER = config.DIR / "userscripts"

SHIM = r"""
const GM_info = { script: { name: NAME } };
const GM_log = (...args) => console.log('[' + NAME + ']', ...args);
const GM_addStyle = css => {
    const style = document.createElement('style');
    style.textContent = css;
    (document.head || document.documentElement).appendChild(style);
    return style;
};
const GM_getValue = (key, fallback) => {
    try {
        const value = localStorage.getItem('GM_' + NAME + '_' + key);
        return value === null ? fallback : JSON.parse(value);
    } catch (_) { return fallback; }
};
const GM_setValue = (key, value) => {
    try { localStorage.setItem('GM_' + NAME + '_' + key, JSON.stringify(value)); } catch (_) {}
};
"""

WRAPPER = """(() => {
const NAME = __NAME__;
const PATTERNS = __PATTERNS__;
if (PATTERNS.length && !PATTERNS.some(p => new RegExp(p).test(location.href))) return;
__SHIM__
try {
__CODE__
} catch (error) {
    console.error('[userscript ' + NAME + ']', error);
}
})();
"""


def parse_header(text: str) -> dict:
    meta = {}
    block = re.search(r"// ==UserScript==(.*?)// ==/UserScript==", text, re.S)

    if block:
        for line in block.group(1).splitlines():
            found = re.match(r"\s*//\s*@(\S+)\s*(.*)", line)
            if found:
                meta.setdefault(found.group(1).lower(), []).append(found.group(2).strip())

    return meta


def glob_to_regex(pattern: str) -> str:
    return "^" + re.escape(pattern).replace(r"\*", ".*") + "$"


def build_source(name: str, text: str, meta: dict) -> str:
    patterns = [
        glob_to_regex(p) for p in meta.get("match", []) + meta.get("include", []) if p
    ]

    return (
        WRAPPER.replace("__NAME__", json.dumps(name))
        .replace("__PATTERNS__", json.dumps(patterns))
        .replace("__SHIM__", SHIM)
        .replace("__CODE__", text)
    )


def install(profile) -> list:
    """Adds every enabled userscript to a QWebEngineProfile. Returns their names."""
    from PySide6.QtWebEngineCore import QWebEngineScript

    points = {
        "document-start": QWebEngineScript.InjectionPoint.DocumentCreation,
        "document-idle": QWebEngineScript.InjectionPoint.Deferred,
    }

    try:
        FOLDER.mkdir(parents=True, exist_ok=True)
        print("USERSCRIPTS DIRECTORY:", FOLDER)
        print("DIRECTORY EXISTS:", FOLDER.exists())
        files = sorted(FOLDER.glob("*.js"))
    except OSError:
        return []

    loaded = []

    for path in files:
        if path.name.startswith("_"):
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue

        meta = parse_header(text)
        run_at = (meta.get("run-at") or ["document-end"])[0]

        script = QWebEngineScript()
        script.setName("userscript-" + path.stem)
        script.setSourceCode(build_source(path.stem, text, meta))
        script.setInjectionPoint(
            points.get(run_at, QWebEngineScript.InjectionPoint.DocumentReady)
        )
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)

        profile.scripts().insert(script)
        loaded.append(path.stem)

    print("Userscripts loaded:", ", ".join(loaded) if loaded else "none")
    return loaded