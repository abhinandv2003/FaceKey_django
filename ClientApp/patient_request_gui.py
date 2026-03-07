"""
Patient Request GUI — Improved Version
=======================================
Changes vs. original:
  1. Atomic JSON write  → os.replace() to avoid IPC race conditions
  2. Dynamic scaling    → all sizes computed from actual screen resolution
  3. Basic Needs        → 6 hardcoded items always shown (top section)
  4. Dwell/Gaze feedback → hover = highlight + progress bar + beep;
                           1.5 s dwell = auto-click
"""

import sys
import tkinter as tk
import customtkinter as ctk
from tkinter import messagebox
import requests
import webbrowser
import urllib.parse
import winsound
import json
import os
import tempfile
import threading
import atexit
from config import get_server_url

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ─────────────────────────────────────────────────────────
#  CONFIG
# ─────────────────────────────────────────────────────────
# Resolved once at startup (config won't change while app is running)
_SERVER           = get_server_url() + "/myapp"
SEND_URL          = _SERVER + "/PatientRequestDetect/"
FREQ_URL          = _SERVER + "/PatientFrequentRequests/"
SOS_URL           = _SERVER + "/TriggerSOS/"
CHECK_SOS_ACK_URL = _SERVER + "/CheckSOSAck/"
DEVICE_ALLOC_URL  = _SERVER + "/GetDeviceAllocation/"

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "ai_sos_config.json")

PATIENT_ID = 1
if len(sys.argv) > 1:
    try:
        PATIENT_ID = int(sys.argv[1])
    except ValueError:
        pass

# ─────────────────────────────────────────────────────────
#  COLORS
# ─────────────────────────────────────────────────────────
SUCCESS_COLOR = "#10b981"
DANGER_COLOR  = "#ef4444"
WARNING_COLOR = "#f59e0b"
SEARCH_COLOR  = "#8b5cf6"
CARD_BG       = "#1e293b"
BG_COLOR      = "#0f172a"

# ─────────────────────────────────────────────────────────
#  BASIC NEEDS — always shown, even when API offline
# ─────────────────────────────────────────────────────────
BASIC_NEEDS = [
    {"request": "🚨 Emergency — Help Now"},
    {"request": "💧 I need water"},
    {"request": "🧑‍⚕️ Call Nurse"},
    {"request": "💊 I need pain medication"},
    {"request": "🍽️ I need food"},
    {"request": "🚶 Help me to bathroom"},
]

# ─────────────────────────────────────────────────────────
#  DWELL CONFIG
# ─────────────────────────────────────────────────────────
DWELL_MS        = 1500        # ms to hover before auto-click
DWELL_BEEP_HZ   = 880
DWELL_BEEP_MS   = 50
HOVER_BEEP_HZ   = 440
HOVER_BEEP_MS   = 40

# ─────────────────────────────────────────────────────────
#  ATOMIC JSON WRITE — replaces plain open/write to avoid race conditions
# ─────────────────────────────────────────────────────────
def _atomic_write_json(path: str, data: dict):
    """Write JSON atomically: write to temp file first, then rename."""
    dir_ = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=dir_, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)           # atomic on NTFS
    except Exception as e:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise e

# ─────────────────────────────────────────────────────────
#  AI SOS CONFIG
# ─────────────────────────────────────────────────────────
ai_sos_enabled = True

def initialize_ai_config():
    global ai_sos_enabled
    if not os.path.exists(CONFIG_PATH):
        try:
            _atomic_write_json(CONFIG_PATH, {"ai_sos_enabled": True})
        except Exception as e:
            print("Could not create AI SOS config:", e)
    else:
        try:
            with open(CONFIG_PATH, "r") as f:
                ai_sos_enabled = json.load(f).get("ai_sos_enabled", True)
        except Exception:
            pass

def toggle_ai_sos():
    global ai_sos_enabled
    ai_sos_enabled = not ai_sos_enabled
    if ai_sos_enabled:
        ai_sos_toggle_btn.configure(fg_color=SUCCESS_COLOR, text="🤖 AI Auto-SOS: ON", hover_color="#059669")
    else:
        ai_sos_toggle_btn.configure(fg_color=WARNING_COLOR, text="🤖 AI Auto-SOS: OFF", hover_color="#d97706")
    try:
        _atomic_write_json(CONFIG_PATH, {"ai_sos_enabled": ai_sos_enabled})
    except Exception as e:
        messagebox.showerror("Error", f"Could not save AI config:\n{e}")

# ─────────────────────────────────────────────────────────
#  SOS
# ─────────────────────────────────────────────────────────
active_sos_id  = None
is_sos_ringing = False

def start_sos_sound():
    global is_sos_ringing
    is_sos_ringing = True
    winsound.PlaySound("SystemHand", winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_LOOP)

def stop_sos_sound():
    global is_sos_ringing
    if is_sos_ringing:
        is_sos_ringing = False
        try:
            winsound.PlaySound(None, winsound.SND_PURGE)
        except:
            pass

atexit.register(stop_sos_sound)

def trigger_sos():
    global active_sos_id
    if is_sos_ringing:
        return
    try:
        res  = requests.post(SOS_URL, data={"pid": PATIENT_ID}, timeout=5)
        data = res.json()
        if data.get("status") == "ok":
            active_sos_id = data.get("sos_id")
            start_sos_sound()
            poll_sos_ack()
            sos_btn.configure(fg_color="#991b1b", text="🚨 SOS TRIGGERED! RINGING… 🚨", hover_color="#7f1d1d")
            messagebox.showinfo("SOS Triggered", "Emergency alert sent to caretaker!")
        else:
            messagebox.showerror("Error", "Failed to trigger SOS")
    except Exception as e:
        messagebox.showerror("Connection Error", str(e))

def poll_sos_ack():
    global active_sos_id, is_sos_ringing
    if not is_sos_ringing or not active_sos_id:
        return
    try:
        res  = requests.post(CHECK_SOS_ACK_URL, data={"sos_id": active_sos_id}, timeout=3)
        data = res.json()
        if data.get("status") == "ok" and data.get("sos_status") == "Acknowledged":
            stop_sos_sound()
            active_sos_id = None
            sos_btn.configure(fg_color=DANGER_COLOR, text="🚨 SOS EMERGENCY 🚨", hover_color="#b91c1c")
            messagebox.showinfo("SOS Acknowledged", "Caretaker has acknowledged your SOS!")
            return
    except Exception:
        pass
    root.after(2000, poll_sos_ack)

# ─────────────────────────────────────────────────────────
#  WEB SEARCH + PLATFORM SEARCH
# ─────────────────────────────────────────────────────────
PLATFORMS = [
    ("YouTube",   "https://www.youtube.com/results?search_query="),
    ("Google",    "https://www.google.com/search?q="),
    ("Wikipedia", "https://en.wikipedia.org/w/index.php?search="),
    ("Amazon",    "https://www.amazon.in/s?k="),
    ("Spotify",   "https://open.spotify.com/search/"),
]

def perform_search(base_url=None):
    query = search_entry.get().strip()
    if not query:
        messagebox.showwarning("Empty Search", "Please enter a search query")
        return
    if base_url is None:
        base_url = "https://www.google.com/search?q="
    url = base_url + urllib.parse.quote(query)
    try:
        webbrowser.open(url)
        search_btn.configure(fg_color=SUCCESS_COLOR, text="Opened!")
        root.after(2000, lambda: search_btn.configure(fg_color=SEARCH_COLOR, text="Search"))
        search_entry.focus_set()
    except Exception as e:
        messagebox.showerror("Error", str(e))

# ─────────────────────────────────────────────────────────
#  SEND REQUEST
# ─────────────────────────────────────────────────────────
def send_request():
    text = entry.get("1.0", tk.END).strip()
    if not text:
        messagebox.showwarning("Empty Request", "Please enter or select a request")
        return
    try:
        res = requests.post(SEND_URL, data={"pid": PATIENT_ID, "request": text}, timeout=5)
        if res.status_code == 200:
            send_btn.configure(fg_color=SUCCESS_COLOR, text="✓ Sent!")
            root.after(2000, lambda: send_btn.configure(
                fg_color=["#3a7ebf", "#1f538d"], text="📤 Send Request"))
            entry.delete("1.0", tk.END)
            load_frequent_requests()
        else:
            messagebox.showerror("Error", "Failed to send request")
    except Exception as e:
        messagebox.showerror("Connection Error", str(e))

# ─────────────────────────────────────────────────────────
#  FREQUENT REQUESTS
# ─────────────────────────────────────────────────────────
frequent_requests_data = []

def load_frequent_requests():
    global frequent_requests_data
    try:
        res  = requests.post(FREQ_URL, data={"pid": PATIENT_ID}, timeout=5)
        data = res.json()
        if data.get("status") == "ok" and "data" in data:
            frequent_requests_data = data["data"]
        else:
            frequent_requests_data = []
    except Exception:
        frequent_requests_data = []
    display_suggestion_cards()

def display_suggestion_cards():
    for w in suggestions_frame.winfo_children():
        w.destroy()

    # Always show basic needs first
    if basic_needs_frame:
        for w in basic_needs_frame.winfo_children():
            w.destroy()
        for item in BASIC_NEEDS:
            _make_dwell_card(basic_needs_frame, item["request"], color="#1e3a5f", hover_color="#1d4ed8")

    # API results follow
    for item in frequent_requests_data:
        _make_dwell_card(suggestions_frame, item["request"])

# ─────────────────────────────────────────────────────────
#  SMART DEVICE CONTROLS
# ─────────────────────────────────────────────────────────
FIREBASE_URL_BASE = "https://facekey-85532-default-rtdb.asia-southeast1.firebasedatabase.app"

def toggle_smart_device(node, state):
    try:
        url = f"{FIREBASE_URL_BASE}{node}.json"
        requests.put(url, json=state, timeout=3)
    except Exception as e:
        print("Device control failed:", e)

def check_smart_device_allocation():
    try:
        res = requests.post(DEVICE_ALLOC_URL, data={"pid": PATIENT_ID}, timeout=5)
        data = res.json()
        if data.get("status") == "ok" and data.get("allocated"):
            node = data.get("firebase_node", "/light")
            # Must run UI updates in the main thread
            root.after(0, lambda: render_smart_device_controls(node))
    except Exception as e:
        print("Failed to get device allocation:", e)

def render_smart_device_controls(node):
    for w in smart_device_frame.winfo_children():
        w.destroy()
        
    ctk.CTkFrame(smart_device_frame, fg_color="#1e3a5f", height=1).pack(fill=tk.X, pady=S(10))
    ctk.CTkLabel(smart_device_frame, text="💡 Smart Device Control",
                 font=ctk.CTkFont(size=S(16), weight="bold")).pack(anchor="w")
                 
    btn_frame = ctk.CTkFrame(smart_device_frame, fg_color="transparent")
    btn_frame.pack(fill=tk.X, pady=S(5))
    
    on_btn = ctk.CTkButton(btn_frame, text="TURN ON", fg_color=SUCCESS_COLOR, height=S(40),
                           hover_color="#059669", font=ctk.CTkFont(size=S(14), weight="bold"),
                           command=lambda: toggle_smart_device(node, 1))
    on_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=S(5))
    
    off_btn = ctk.CTkButton(btn_frame, text="TURN OFF", fg_color=DANGER_COLOR, height=S(40),
                            hover_color="#b91c1c", font=ctk.CTkFont(size=S(14), weight="bold"),
                            command=lambda: toggle_smart_device(node, 0))
    off_btn.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=S(5))

# ─────────────────────────────────────────────────────────
#  DWELL / GAZE FEEDBACK
#  Each card is a CTkFrame + label mimicking a button but
#  with a CTkProgressBar for the dwell indicator.
# ─────────────────────────────────────────────────────────

def _play_hover_beep():
    try:
        winsound.Beep(HOVER_BEEP_HZ, HOVER_BEEP_MS)
    except Exception:
        pass

def _play_click_beep():
    try:
        winsound.Beep(DWELL_BEEP_HZ, DWELL_BEEP_MS)
    except Exception:
        pass

def _make_dwell_card(parent, text, color=CARD_BG, hover_color="#3b82f6"):
    """
    Create a dwell-enabled suggestion card.
    - Hover: highlight + progress bar starts filling over DWELL_MS
    - After DWELL_MS: auto-fires send
    - Leave: resets immediately
    """
    outer = ctk.CTkFrame(parent, fg_color=color, corner_radius=10, cursor="hand2")
    outer.pack(fill=tk.X, padx=4, pady=5)

    lbl = ctk.CTkLabel(
        outer, text=text,
        font=ctk.CTkFont(size=max(12, S(14)), weight="bold"),
        text_color="#f1f5f9", anchor="w",
        wraplength=int(right_panel_width * 0.88),
        cursor="hand2"
    )
    lbl.pack(fill=tk.X, padx=14, pady=(10, 4))

    bar = ctk.CTkProgressBar(outer, height=3, corner_radius=2,
                              fg_color="#0f172a", progress_color="#3b82f6")
    bar.set(0)
    bar.pack(fill=tk.X, padx=14, pady=(0, 8))

    _dwell_id = [None]   # mutable container to cancel after()

    def on_enter(_e):
        outer.configure(fg_color=hover_color)
        lbl.configure(font=ctk.CTkFont(size=max(13, S(15)), weight="bold"))
        bar.set(0)
        threading.Thread(target=_play_hover_beep, daemon=True).start()
        _start_dwell()

    def on_leave(_e):
        outer.configure(fg_color=color)
        lbl.configure(font=ctk.CTkFont(size=max(12, S(14)), weight="bold"))
        bar.set(0)
        if _dwell_id[0]:
            root.after_cancel(_dwell_id[0])
            _dwell_id[0] = None

    def _start_dwell():
        steps    = 20
        interval = DWELL_MS // steps
        progress = [0.0]

        def _tick():
            progress[0] += 1.0 / steps
            bar.set(progress[0])
            if progress[0] >= 1.0:
                threading.Thread(target=_play_click_beep, daemon=True).start()
                _fire()
            else:
                _dwell_id[0] = root.after(interval, _tick)

        _dwell_id[0] = root.after(interval, _tick)

    def _fire():
        entry.delete("1.0", tk.END)
        entry.insert("1.0", text)
        send_request()

    def _click(_e):
        threading.Thread(target=_play_click_beep, daemon=True).start()
        _fire()

    for w in [outer, lbl]:
        w.bind("<Enter>", on_enter)
        w.bind("<Leave>", on_leave)
        w.bind("<Button-1>", _click)

# ─────────────────────────────────────────────────────────
#  KEYBOARD HELPERS
# ─────────────────────────────────────────────────────────
def get_focused_widget():
    focused = root.focus_get()
    if focused == search_entry._entry:
        return search_entry._entry
    return entry._textbox

def key_press(char):
    w = get_focused_widget()
    if isinstance(w, tk.Entry):
        w.insert(tk.INSERT, char)
    elif isinstance(w, tk.Text):
        w.insert(tk.INSERT, char)
        w.see(tk.INSERT)   # only tk.Text has .see()

def backspace():
    w = get_focused_widget()
    if isinstance(w, tk.Entry):
        cur = w.get()
        if cur:
            w.delete(len(cur) - 1, tk.END)
    elif isinstance(w, tk.Text):
        if len(w.get("1.0", tk.END)) > 1:
            w.delete("insert-1c")

def clear_text():
    w = get_focused_widget()
    w.delete(0, tk.END) if isinstance(w, tk.Entry) else w.delete("1.0", tk.END)

# ─────────────────────────────────────────────────────────
#  ROOT WINDOW
# ─────────────────────────────────────────────────────────
root = ctk.CTk()
root.title("Patient Request System")
root.attributes("-fullscreen", True)

# ── DYNAMIC SCALING ──────────────────────────────────────
SCR_W = root.winfo_screenwidth()
SCR_H = root.winfo_screenheight()
BASE_W, BASE_H = 1920, 1080
SX = SCR_W / BASE_W    # horizontal scale factor
SY = SCR_H / BASE_H    # vertical scale factor

def S(px: int) -> int:
    """Scale a pixel value relative to 1920×1080 baseline."""
    return max(1, int(px * min(SX, SY)))

right_panel_width = int(SCR_W * 0.28)   # 28% of screen width

def toggle_fullscreen(event=None):
    root.attributes("-fullscreen", False)
    root.geometry(f"{int(SCR_W*0.85)}x{int(SCR_H*0.85)}")

def exit_app():
    stop_sos_sound()
    root.destroy()

root.bind("<Escape>", toggle_fullscreen)
root.bind("<F11>", lambda e: root.attributes("-fullscreen", not root.attributes("-fullscreen")))

# ─────────────────────────────────────────────────────────
#  MAIN LAYOUT
# ─────────────────────────────────────────────────────────
main_container = ctk.CTkFrame(root, fg_color="transparent")
main_container.pack(fill=tk.BOTH, expand=True, padx=S(20), pady=S(20))

# ── HEADER ───────────────────────────────────────────────
header = ctk.CTkFrame(main_container, fg_color="transparent")
header.pack(fill=tk.X, pady=(0, S(16)))

header_left = ctk.CTkFrame(header, fg_color="transparent")
header_left.pack(side=tk.LEFT, fill=tk.X, expand=True)

ctk.CTkLabel(header_left, text="Patient Request System",
             font=ctk.CTkFont(size=S(26), weight="bold")).pack(anchor="w")
ctk.CTkLabel(header_left, text="Hover over a button and hold to select  ·  Or type below",
             font=ctk.CTkFont(size=S(13)), text_color="gray").pack(anchor="w", pady=(2, 0))

header_right = ctk.CTkFrame(header, fg_color="transparent")
header_right.pack(side=tk.RIGHT)

# SOS button
sos_btn = ctk.CTkButton(
    header_right, text="🚨 SOS EMERGENCY 🚨",
    font=ctk.CTkFont(size=S(15), weight="bold"),
    fg_color=DANGER_COLOR, hover_color="#b91c1c",
    command=trigger_sos, height=S(42), corner_radius=8
)
sos_btn.pack(side=tk.LEFT, padx=(0, S(12)))

# AI Toggle
ai_sos_toggle_btn = ctk.CTkButton(
    header_right, text="🤖 AI Auto-SOS: ON",
    font=ctk.CTkFont(size=S(13), weight="bold"),
    fg_color=SUCCESS_COLOR, hover_color="#059669",
    command=toggle_ai_sos, height=S(42), corner_radius=8
)
ai_sos_toggle_btn.pack(side=tk.LEFT, padx=(0, S(18)))

# Window controls
def _minimize(): root.iconify()
def _toggle_fs():
    root.attributes("-fullscreen", not root.attributes("-fullscreen"))

for txt, cmd, hover in [("—", _minimize, WARNING_COLOR),
                         ("⛶", _toggle_fs, "#334155"),
                         ("✕", exit_app, DANGER_COLOR)]:
    ctk.CTkButton(header_right, text=txt, font=ctk.CTkFont(size=S(16), weight="bold"),
                  fg_color="#334155", hover_color=hover,
                  command=cmd, width=S(38), height=S(38)).pack(side=tk.LEFT, padx=2)

# ── BODY SPLIT: left | right ─────────────────────────────
body = ctk.CTkFrame(main_container, fg_color="transparent")
body.pack(fill=tk.BOTH, expand=True)

# Left panel
left_panel = ctk.CTkFrame(body, fg_color="transparent")
left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, S(16)))

# ── WEB SEARCH CARD ──────────────────────────────────────
search_card  = ctk.CTkFrame(left_panel, corner_radius=12, fg_color=CARD_BG)
search_card.pack(fill=tk.X, pady=(0, S(12)))
search_inner = ctk.CTkFrame(search_card, fg_color="transparent")
search_inner.pack(fill=tk.BOTH, padx=S(18), pady=S(16))

sh_row = ctk.CTkFrame(search_inner, fg_color="transparent")
sh_row.pack(fill=tk.X, pady=(0, S(8)))
ctk.CTkLabel(sh_row, text="🌐 Web Search", font=ctk.CTkFont(size=S(13), weight="bold")).pack(side=tk.LEFT)
ctk.CTkLabel(sh_row, text="Google", font=ctk.CTkFont(size=S(11)), text_color="gray").pack(side=tk.LEFT, padx=(8, 0))

search_row = ctk.CTkFrame(search_inner, fg_color="transparent")
search_row.pack(fill=tk.X)
search_entry = ctk.CTkEntry(search_row, font=ctk.CTkFont(size=S(15)), height=S(42),
                             corner_radius=8, fg_color="#0f172a", border_width=0)
search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, S(12)))
search_entry.bind("<Return>", lambda e: perform_search())

search_btn = ctk.CTkButton(search_row, text="🔍 Search",
                            font=ctk.CTkFont(size=S(13), weight="bold"),
                            fg_color=SEARCH_COLOR, hover_color="#7c3aed",
                            command=perform_search, height=S(42), width=S(110), corner_radius=8)
search_btn.pack(side=tk.RIGHT)

# ── BROWSE & SEARCH PLATFORM CARD ─────────────────────────
plat_card  = ctk.CTkFrame(left_panel, corner_radius=12, fg_color=CARD_BG)
plat_card.pack(fill=tk.X, pady=(0, S(12)))
plat_inner = ctk.CTkFrame(plat_card, fg_color="transparent")
plat_inner.pack(fill=tk.BOTH, padx=S(18), pady=S(14))

ctk.CTkLabel(plat_inner, text="Browse & Search",
             font=ctk.CTkFont(size=S(13), weight="bold")).pack(anchor="w", pady=(0, S(4)))
ctk.CTkLabel(plat_inner,
             text="Type a search term above, then click a platform to open",
             font=ctk.CTkFont(size=S(10)), text_color="gray").pack(anchor="w", pady=(0, S(10)))

plat_btn_row = ctk.CTkFrame(plat_inner, fg_color="transparent")
plat_btn_row.pack(fill=tk.X)

_PLAT_COLORS = ["#dc2626", "#4285F4", "#3f9142", "#f97316", "#1DB954"]
for (label, base_url), color in zip(PLATFORMS, _PLAT_COLORS):
    ctk.CTkButton(plat_btn_row, text=label,
                  font=ctk.CTkFont(size=S(12), weight="bold"),
                  height=S(40), corner_radius=8,
                  fg_color=color, hover_color=color,
                  command=lambda u=base_url: perform_search(u)).pack(
                      side=tk.LEFT, padx=(0, S(6)))

# ── TEXT ENTRY CARD ───────────────────────────────────────
entry_card  = ctk.CTkFrame(left_panel, corner_radius=12, fg_color=CARD_BG)
entry_card.pack(fill=tk.X, pady=(0, S(12)))
entry_inner = ctk.CTkFrame(entry_card, fg_color="transparent")
entry_inner.pack(fill=tk.BOTH, padx=S(18), pady=S(16))

ctk.CTkLabel(entry_inner, text="Your Request",
             font=ctk.CTkFont(size=S(13), weight="bold")).pack(anchor="w", pady=(0, S(8)))
entry = ctk.CTkTextbox(entry_inner, font=ctk.CTkFont(size=S(17)), height=S(90),
                       corner_radius=8, fg_color="#0f172a", border_width=0)
entry.pack(fill=tk.X, pady=(0, S(12)))

send_btn = ctk.CTkButton(entry_inner, text="📤 Send Request",
                          font=ctk.CTkFont(size=S(15), weight="bold"),
                          height=S(44), corner_radius=8, command=send_request)
send_btn.pack(fill=tk.X)

# ── KEYBOARD CARD ────────────────────────────────────────
kb_card  = ctk.CTkFrame(left_panel, corner_radius=12, fg_color=CARD_BG)
kb_card.pack(fill=tk.BOTH, expand=True)
kb_inner = ctk.CTkFrame(kb_card, fg_color="transparent")
kb_inner.pack(fill=tk.BOTH, padx=S(14), pady=S(14))

ctk.CTkLabel(kb_inner, text="On-Screen Keyboard",
             font=ctk.CTkFont(size=S(13), weight="bold")).pack(anchor="w", pady=(0, S(8)))

kb_frame = ctk.CTkFrame(kb_inner, fg_color="transparent")
kb_frame.pack()

KEY_W = S(58)   # was S(46) — wider for easier gaze targeting
KEY_H = S(52)   # was S(42) — taller for easier gaze targeting

for row in [["Q","W","E","R","T","Y","U","I","O","P"],
            ["A","S","D","F","G","H","J","K","L"],
            ["Z","X","C","V","B","N","M"]]:
    row_f = ctk.CTkFrame(kb_frame, fg_color="transparent")
    row_f.pack(pady=S(3))
    for k in row:
        ctk.CTkButton(row_f, text=k, width=KEY_W, height=KEY_H,
                      font=ctk.CTkFont(size=S(18), weight="bold"),
                      fg_color="#334155", corner_radius=7,
                      command=lambda ch=k: key_press(ch.lower())).pack(side=tk.LEFT, padx=S(3))

sp_row = ctk.CTkFrame(kb_frame, fg_color="transparent")
sp_row.pack(pady=S(3))
ctk.CTkButton(sp_row, text="SPACE", width=S(340), height=KEY_H,
              font=ctk.CTkFont(size=S(16), weight="bold"),
              fg_color="#334155", corner_radius=7,
              command=lambda: key_press(" ")).pack(side=tk.LEFT, padx=S(3))
ctk.CTkButton(sp_row, text="⌫", width=S(80), height=KEY_H,
              font=ctk.CTkFont(size=S(16), weight="bold"),
              fg_color=WARNING_COLOR, hover_color="#d97706", corner_radius=7,
              command=backspace).pack(side=tk.LEFT, padx=S(3))
ctk.CTkButton(sp_row, text="CLEAR", width=S(100), height=KEY_H,
              font=ctk.CTkFont(size=S(15), weight="bold"),
              fg_color=DANGER_COLOR, hover_color="#dc2626", corner_radius=7,
              command=clear_text).pack(side=tk.LEFT, padx=S(2))

# ── RIGHT PANEL ───────────────────────────────────────────
right_panel = ctk.CTkFrame(body, width=right_panel_width, corner_radius=12, fg_color=CARD_BG)
right_panel.pack(side=tk.RIGHT, fill=tk.Y)
right_panel.pack_propagate(False)

rp_inner = ctk.CTkFrame(right_panel, fg_color="transparent")
rp_inner.pack(fill=tk.BOTH, expand=True, padx=S(16), pady=S(16))

# Basic Needs section (always shown)
ctk.CTkLabel(rp_inner, text="⚡ Basic Needs",
             font=ctk.CTkFont(size=S(16), weight="bold")).pack(anchor="w")
ctk.CTkLabel(rp_inner, text="Hover & hold to send",
             font=ctk.CTkFont(size=S(11)), text_color="gray").pack(anchor="w", pady=(2, S(8)))

basic_needs_frame = ctk.CTkFrame(rp_inner, fg_color="transparent")
basic_needs_frame.pack(fill=tk.X)

# Smart Device placeholder frame
smart_device_frame = ctk.CTkFrame(rp_inner, fg_color="transparent")
smart_device_frame.pack(fill=tk.X)

# Divider and frequent section
ctk.CTkFrame(rp_inner, fg_color="#1e3a5f", height=1).pack(fill=tk.X, pady=S(10))
ctk.CTkLabel(rp_inner, text="✨ Frequent Requests",
             font=ctk.CTkFont(size=S(14), weight="bold")).pack(anchor="w", pady=(0, S(6)))

suggestions_frame = ctk.CTkScrollableFrame(rp_inner, fg_color="transparent")
suggestions_frame.pack(fill=tk.BOTH, expand=True)

# ── BOTTOM EXIT ───────────────────────────────────────────
ctk.CTkButton(root, text="❌ Exit Application",
              font=ctk.CTkFont(size=S(13), weight="bold"),
              fg_color=DANGER_COLOR, hover_color="#dc2626",
              height=S(42), corner_radius=8,
              command=exit_app).pack(side=tk.BOTTOM, pady=(0, S(16)), padx=S(20), fill=tk.X)

# ─────────────────────────────────────────────────────────
#  STARTUP
# ─────────────────────────────────────────────────────────
initialize_ai_config()
if not ai_sos_enabled:
    ai_sos_toggle_btn.configure(fg_color=WARNING_COLOR, text="🤖 AI Auto-SOS: OFF")

# Populate basic needs immediately, then load API requests in background
for item in BASIC_NEEDS:
    _make_dwell_card(basic_needs_frame, item["request"], color="#1e3a5f", hover_color="#1d4ed8")

threading.Thread(target=load_frequent_requests, daemon=True).start()
threading.Thread(target=check_smart_device_allocation, daemon=True).start()
search_entry.focus_set()

try:
    root.mainloop()
finally:
    stop_sos_sound()