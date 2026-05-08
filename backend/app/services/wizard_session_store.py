"""
WizardSessionStore — file-backed session store for multi-turn wizard agents.

Survives uvicorn --reload hot restarts by persisting to a temp JSON file.
Uses a dict-like proxy interface so existing code (dict checks, imports) works
without modification.

Usage:
    from app.services.wizard_session_store import WizardSessionStore

    SESSIONS = WizardSessionStore("encounter")   # namespace = "encounter"

    SESSIONS[sid]      = data   # set
    data = SESSIONS[sid]        # get
    del SESSIONS[sid]           # delete
    sid in SESSIONS             # membership test
    SESSIONS.get(sid)           # get or None
    dict(SESSIONS)              # snapshot
"""

import json
import logging
import os
import threading
from typing import Any, Iterator

logger = logging.getLogger(__name__)

# Store in system temp dir so it survives hot reloads but not machine reboots
_STORE_PATH = os.path.join(
    os.environ.get("TEMP", os.environ.get("TMP", "/tmp")),
    "clinical_wizard_sessions.json",
)
_GLOBAL_LOCK = threading.Lock()


def _load_all() -> dict[str, dict]:
    """Read the entire JSON file. Returns {} on any error."""
    try:
        if os.path.exists(_STORE_PATH):
            with open(_STORE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as exc:
        logger.warning("[WizardSessionStore] load failed: %s", exc)
    return {}


def _save_all(data: dict[str, dict]) -> None:
    """Write the entire JSON file atomically via rename."""
    try:
        tmp = _STORE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, _STORE_PATH)
    except Exception as exc:
        logger.warning("[WizardSessionStore] save failed: %s", exc)


class WizardSessionStore:
    """
    Dict-like proxy to a namespaced section of the shared JSON session file.
    Thread-safe and survives process restarts.
    """

    def __init__(self, namespace: str):
        self._ns = namespace

    # ── Internal helpers ──────────────────────────────────────────────────

    def _read_ns(self, all_data: dict) -> dict:
        return all_data.get(self._ns, {})

    # ── Public dict-like API ──────────────────────────────────────────────

    def __contains__(self, sid: str) -> bool:
        with _GLOBAL_LOCK:
            return sid in _load_all().get(self._ns, {})

    def __getitem__(self, sid: str) -> Any:
        with _GLOBAL_LOCK:
            ns = _load_all().get(self._ns, {})
        if sid not in ns:
            raise KeyError(sid)
        return ns[sid]

    def __setitem__(self, sid: str, value: Any) -> None:
        with _GLOBAL_LOCK:
            all_data = _load_all()
            all_data.setdefault(self._ns, {})[sid] = value
            _save_all(all_data)

    def __delitem__(self, sid: str) -> None:
        with _GLOBAL_LOCK:
            all_data = _load_all()
            all_data.get(self._ns, {}).pop(sid, None)
            _save_all(all_data)

    def __iter__(self) -> Iterator[str]:
        with _GLOBAL_LOCK:
            return iter(list(_load_all().get(self._ns, {}).keys()))

    def __len__(self) -> int:
        with _GLOBAL_LOCK:
            return len(_load_all().get(self._ns, {}))

    def get(self, sid: str, default: Any = None) -> Any:
        with _GLOBAL_LOCK:
            return _load_all().get(self._ns, {}).get(sid, default)

    def pop(self, sid: str, default: Any = None) -> Any:
        with _GLOBAL_LOCK:
            all_data = _load_all()
            val = all_data.get(self._ns, {}).pop(sid, default)
            _save_all(all_data)
        return val

    def keys(self):
        with _GLOBAL_LOCK:
            return list(_load_all().get(self._ns, {}).keys())

    def items(self):
        with _GLOBAL_LOCK:
            return list(_load_all().get(self._ns, {}).items())

    def values(self):
        with _GLOBAL_LOCK:
            return list(_load_all().get(self._ns, {}).values())

    def update_session(self, sid: str, **kwargs) -> None:
        """Merge kwargs into an existing session dict."""
        with _GLOBAL_LOCK:
            all_data = _load_all()
            ns = all_data.setdefault(self._ns, {})
            if sid in ns:
                ns[sid].update(kwargs)
                _save_all(all_data)
