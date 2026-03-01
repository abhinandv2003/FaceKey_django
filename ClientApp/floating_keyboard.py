"""
floating_keyboard.py — Global On-Screen Keyboard
==================================================
Launched as a subprocess by face_mouse_control.py on triple blink.
Uses pyautogui to type into whatever window the OS currently has focused
(browser, YouTube search bar, any app).

Controls:
  - Move face mouse to a key and double-blink to press it
  - Dwell (hover 1.5s) also presses a key
  - Triple blink (from face_mouse_control) kills this process to close
"""

import tkinter as tk
import customtkinter as ctk
import pyautogui
import threading
import time

pyautogui.FAILSAFE = False

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ── Colors ────────────────────────────────────────────────
BG       = "#0d1117"
KEY_BG   = "#1e293b"
KEY_HOV  = "#3b82f6"
SPEC_BG  = "#374151"
ENTER_BG = "#10b981"
BACK_BG  = "#f59e0b"
CLOSE_BG = "#ef4444"
TEXT     = "#f1f5f9"

DWELL_MS = 1500   # ms to hover before auto-press

# ── Keyboard layout ────────────────────────────────────────
ROWS = [
    ["1","2","3","4","5","6","7","8","9","0"],
    ["q","w","e","r","t","y","u","i","o","p"],
    ["a","s","d","f","g","h","j","k","l"],
    ["z","x","c","v","b","n","m"],
]

# ──────────────────────────────────────────────────────────
class FloatingKeyboard:
    def __init__(self):
        self.root = ctk.CTk()
        self.root.title("⌨ Keyboard")
        self.root.attributes("-topmost", True)       # always on top
        self.root.attributes("-alpha", 0.95)
        self.root.configure(fg_color=BG)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)

        # Position: bottom-center of screen with safe margin
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w, h = 680, 340      # estimated — actual may be a touch taller
        x = (sw - w) // 2
        y = sh - h - 120     # 120px above taskbar so nothing clips
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        self._build()

    def _build(self):
        outer = ctk.CTkFrame(self.root, fg_color=BG, corner_radius=0)
        outer.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # Title bar
        title_row = ctk.CTkFrame(outer, fg_color="transparent")
        title_row.pack(fill=tk.X, pady=(0, 6))
        ctk.CTkLabel(title_row, text="[KB]  On-Screen Keyboard  --  Double-blink or dwell to press",
                     font=ctk.CTkFont(size=11), text_color="#64748b").pack(side=tk.LEFT)
        ctk.CTkButton(title_row, text="X  Close", width=70, height=24,
                      font=ctk.CTkFont(size=11), fg_color=CLOSE_BG,
                      hover_color="#b91c1c", corner_radius=6,
                      command=self.root.destroy).pack(side=tk.RIGHT)

        # Key grid
        kb = ctk.CTkFrame(outer, fg_color="transparent")
        kb.pack()

        KEY_W, KEY_H = 56, 44

        for row_keys in ROWS:
            row_f = ctk.CTkFrame(kb, fg_color="transparent")
            row_f.pack(pady=2)
            for k in row_keys:
                self._make_key(row_f, k.upper(), KEY_W, KEY_H,
                               lambda ch=k: self._press(ch))

        # Bottom row: SPACE, BACKSPACE, ENTER
        bot = ctk.CTkFrame(kb, fg_color="transparent")
        bot.pack(pady=2)
        self._make_key(bot, "SPACE", 260, KEY_H,
                       lambda: self._press("space"), bg=SPEC_BG)
        self._make_key(bot, "<--", 80, KEY_H,
                       lambda: self._press("backspace"), bg=BACK_BG, hov="#d97706")
        self._make_key(bot, "ENTER", 100, KEY_H,
                       lambda: self._press("enter"), bg=ENTER_BG, hov="#059669")

    def _make_key(self, parent, label, w, h, action, bg=KEY_BG, hov=KEY_HOV):
        """Create a key button with dwell support."""
        btn = ctk.CTkButton(
            parent, text=label, width=w, height=h,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=bg, hover_color=hov,
            corner_radius=6, text_color=TEXT,
            command=action
        )
        btn.pack(side=tk.LEFT, padx=2)
        _add_dwell(btn, action, self.root, DWELL_MS)

    def _press(self, key):
        """Send keystroke to the OS-focused window."""
        # Release keyboard focus so pyautogui targets the actual app
        self.root.after(50, lambda: pyautogui.press(key))

    def run(self):
        self.root.mainloop()


# ── Dwell helper ────────────────────────────────────────────
def _add_dwell(widget, action, root, dwell_ms):
    """Add hover-dwell auto-press to a widget."""
    _id = [None]
    _prog_steps = 20
    _interval   = dwell_ms // _prog_steps
    _progress   = [0.0]

    def on_enter(_e):
        _progress[0] = 0.0
        _tick()

    def on_leave(_e):
        if _id[0]:
            root.after_cancel(_id[0])
            _id[0] = None

    def _tick():
        _progress[0] += 1.0 / _prog_steps
        if _progress[0] >= 1.0:
            _id[0] = None
            action()
        else:
            _id[0] = root.after(_interval, _tick)

    widget.bind("<Enter>", on_enter)
    widget.bind("<Leave>", on_leave)


# ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    FloatingKeyboard().run()
