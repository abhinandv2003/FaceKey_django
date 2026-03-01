"""
config.py — FaceKey ClientApp Server Configuration
====================================================
Single source of truth for the Django server URL.
All three scripts (caretaker_launcher, patient_request_gui,
face_mouse_control) import from here instead of using hardcoded IPs.

Persists to client_config.json next to this file.
"""

import os
import json

_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_config.json")
_LOCALHOST_URL = "http://127.0.0.1:8000"


def _load() -> dict:
    try:
        with open(_CONFIG_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {"mode": "localhost"}


def _save(data: dict):
    with open(_CONFIG_FILE, "w") as f:
        json.dump(data, f, indent=2)


def get_server_url() -> str:
    """Return the active server base URL (no trailing slash)."""
    cfg = _load()
    if cfg.get("mode") == "cloud":
        url = cfg.get("server_url", _LOCALHOST_URL).strip().rstrip("/")
        return url if url else _LOCALHOST_URL
    return _LOCALHOST_URL


def get_ws_url_base() -> str:
    """
    Return the WebSocket base URL derived from the HTTP server URL.
    http://  →  ws://
    https:// →  wss://
    """
    http = get_server_url()
    if http.startswith("https://"):
        return "wss://" + http[len("https://"):]
    return "ws://" + http[len("http://"):]


def get_mode() -> str:
    """Return 'localhost' or 'cloud'."""
    return _load().get("mode", "localhost")


def save_localhost():
    """Switch to localhost mode."""
    _save({"mode": "localhost"})


def save_cloud(url: str):
    """Switch to cloud mode and save the given URL."""
    _save({"mode": "cloud", "server_url": url.strip().rstrip("/")})
