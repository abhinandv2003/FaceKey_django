import tkinter as tk
import customtkinter as ctk
from tkinter import messagebox
import requests
import subprocess
import threading
import os
import atexit
from io import BytesIO
from PIL import Image
from datetime import datetime
from config import get_server_url, get_mode, save_localhost, save_cloud

# -----------------------------
# CONFIG  (URLs resolved at runtime from config.py)
# -----------------------------
def _base_url():
    return get_server_url() + "/myapp"

def _django_url():
    return get_server_url()

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

BG_COLOR      = "#0a0f1e"
CARD_BG       = "#111827"
CARD_BG2      = "#1a2236"
ACCENT_COLOR  = "#3b82f6"
ACCENT_HOVER  = "#2563eb"
TEXT_COLOR    = "#f1f5f9"
SECONDARY_TEXT= "#64748b"
SUCCESS_COLOR = "#10b981"
DANGER_COLOR  = "#ef4444"
WARNING_COLOR = "#f59e0b"
SIDEBAR_BG    = "#0d1424"

# ─────────────────────────────────────────────────────────
#  GLOBAL PROCESS REGISTRY  — zombie-process prevention
# ─────────────────────────────────────────────────────────
_spawned_processes: list[subprocess.Popen] = []

def _spawn(args: list[str]) -> subprocess.Popen:
    """Spawn a child process and register it for cleanup."""
    proc = subprocess.Popen(args)
    _spawned_processes.append(proc)
    return proc

def _terminate_all():
    """Kill every registered child process that is still alive."""
    for proc in _spawned_processes:
        try:
            if proc.poll() is None:          # still running?
                proc.terminate()
                proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    _spawned_processes.clear()

atexit.register(_terminate_all)           # fires even on crash / force-quit


# ─────────────────────────────────────────────────────────
#  SESSION
# ─────────────────────────────────────────────────────────
class Session:
    def __init__(self):
        self.lid            = None
        self.caretaker_name = "Caretaker"
        self.photo_url      = None
        self.patients       = []

session = Session()


def load_image_from_url(url_path, size=(100, 100)):
    """Fetch an image from Django and return a CTkImage, or None."""
    if not url_path:
        return None
    if not url_path.startswith("http"):
        url_path = f"{_django_url()}{url_path}"
    try:
        response = requests.get(url_path, timeout=5)
        response.raise_for_status()
        pil_image = Image.open(BytesIO(response.content))
        return ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=size)
    except Exception as e:
        print(f"Image load failed ({url_path}): {e}")
        return None


def _fmt_time(iso_string):
    """Convert ISO8601 timestamp to a compact human-readable string."""
    try:
        dt = datetime.fromisoformat(iso_string)
        return dt.strftime("%b %d  %I:%M %p")
    except Exception:
        return iso_string


# ─────────────────────────────────────────────────────────
#  MAIN APPLICATION
# ─────────────────────────────────────────────────────────
class CaretakerLauncherApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Caretaker Hub")
        self.configure(fg_color=BG_COLOR)

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w, h = min(1100, sw - 100), min(720, sh - 100)
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(900, 600)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.current_frame = None
        self.show_login_screen()

    def _on_close(self):
        """Clean up all child processes before quitting."""
        _terminate_all()
        self.destroy()

    def switch_frame(self, frame_class, *args):
        if self.current_frame is not None:
            self.current_frame.destroy()
        self.current_frame = frame_class(self, *args)
        self.current_frame.pack(fill=tk.BOTH, expand=True)

    def show_login_screen(self):
        self.switch_frame(LoginScreen)

    def show_patient_selection(self):
        self.switch_frame(PatientSelectionScreen)

    def show_dashboard(self, patient):
        self.switch_frame(DashboardScreen, patient)


# ─────────────────────────────────────────────────────────
#  SERVER SETTINGS PANEL
# ─────────────────────────────────────────────────────────
class ServerSettingsPanel(ctk.CTkToplevel):
    """Modal dialog to switch between Localhost and Cloud server."""

    def __init__(self, master):
        super().__init__(master)
        self.title("Server Settings")
        self.resizable(False, False)
        self.grab_set()          # modal
        self.configure(fg_color=CARD_BG)
        self.geometry("420x300")

        # Center over parent
        self.update_idletasks()
        px = master.winfo_rootx() + (master.winfo_width()  - 420) // 2
        py = master.winfo_rooty() + (master.winfo_height() - 300) // 2
        self.geometry(f"+{px}+{py}")

        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill=tk.BOTH, expand=True, padx=28, pady=24)

        ctk.CTkLabel(inner, text="⚙  Server Connection",
                     font=ctk.CTkFont(size=17, weight="bold"),
                     text_color=TEXT_COLOR).pack(anchor="w", pady=(0, 6))
        ctk.CTkLabel(inner, text="Choose where the FaceKey backend is running.",
                     font=ctk.CTkFont(size=12), text_color=SECONDARY_TEXT).pack(anchor="w", pady=(0, 18))

        # ── Mode toggle buttons ──────────────────────
        btn_row = ctk.CTkFrame(inner, fg_color="transparent")
        btn_row.pack(fill=tk.X, pady=(0, 14))

        self._mode = tk.StringVar(value=get_mode())

        self._btn_local = ctk.CTkButton(
            btn_row, text="🏠  Localhost",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=40, corner_radius=8, width=170,
            command=lambda: self._set_mode("localhost"))
        self._btn_local.pack(side=tk.LEFT, padx=(0, 10))

        self._btn_cloud = ctk.CTkButton(
            btn_row, text="☁  Cloud / Hosted",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=40, corner_radius=8, width=170,
            command=lambda: self._set_mode("cloud"))
        self._btn_cloud.pack(side=tk.LEFT)

        # ── URL field (only shown in cloud mode) ─────
        self._url_frame = ctk.CTkFrame(inner, fg_color="transparent")
        ctk.CTkLabel(self._url_frame, text="Server URL",
                     font=ctk.CTkFont(size=12), text_color=SECONDARY_TEXT).pack(anchor="w")
        url_row = ctk.CTkFrame(self._url_frame, fg_color="transparent")
        url_row.pack(fill=tk.X, pady=(4, 0))
        self._url_entry = ctk.CTkEntry(
            url_row, font=ctk.CTkFont(size=13),
            height=38, corner_radius=8, width=240,
            border_color=ACCENT_COLOR, border_width=1,
            placeholder_text="https://yourapp.com")
        self._url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        self._test_btn = ctk.CTkButton(
            url_row, text="Test",
            font=ctk.CTkFont(size=12), height=38, width=68, corner_radius=8,
            fg_color=CARD_BG2, hover_color="#1e3a5f",
            command=self._test_connection)
        self._test_btn.pack(side=tk.LEFT)

        self._status_lbl = ctk.CTkLabel(
            self._url_frame, text="",
            font=ctk.CTkFont(size=11), text_color=SECONDARY_TEXT)
        self._status_lbl.pack(anchor="w", pady=(4, 0))

        # ── Save button ──────────────────────────────
        ctk.CTkButton(inner, text="Save",
                      font=ctk.CTkFont(size=14, weight="bold"),
                      height=40, corner_radius=8,
                      fg_color=ACCENT_COLOR, hover_color=ACCENT_HOVER,
                      command=self._save).pack(fill=tk.X, pady=(14, 0))

        # Populate saved cloud URL if any
        from config import _load
        cfg = _load()
        if cfg.get("server_url"):
            self._url_entry.insert(0, cfg["server_url"])

        # Apply initial mode styling
        self._set_mode(get_mode())

    def _set_mode(self, mode: str):
        self._mode.set(mode)
        if mode == "localhost":
            self._btn_local.configure(fg_color=ACCENT_COLOR, hover_color=ACCENT_HOVER)
            self._btn_cloud.configure(fg_color=CARD_BG2, hover_color="#1e3a5f")
            self._url_frame.pack_forget()
        else:
            self._btn_cloud.configure(fg_color="#7c3aed", hover_color="#6d28d9")
            self._btn_local.configure(fg_color=CARD_BG2, hover_color="#1e3a5f")
            self._url_frame.pack(fill=tk.X, pady=(0, 0))

    def _test_connection(self):
        url = self._url_entry.get().strip().rstrip("/")
        if not url:
            self._status_lbl.configure(text="⚠  Enter a URL first.", text_color=WARNING_COLOR)
            return
        self._test_btn.configure(state="disabled", text="…")
        self._status_lbl.configure(text="Testing…", text_color=SECONDARY_TEXT)
        def _run():
            try:
                r = requests.get(url, timeout=5)
                self.after(0, lambda: self._status_lbl.configure(
                    text=f"✅  Connected  (HTTP {r.status_code})", text_color=SUCCESS_COLOR))
            except Exception as e:
                self.after(0, lambda: self._status_lbl.configure(
                    text=f"❌  {e}", text_color=DANGER_COLOR))
            self.after(0, lambda: self._test_btn.configure(state="normal", text="Test"))
        threading.Thread(target=_run, daemon=True).start()

    def _save(self):
        mode = self._mode.get()
        if mode == "localhost":
            save_localhost()
        else:
            url = self._url_entry.get().strip().rstrip("/")
            if not url:
                messagebox.showwarning("Missing URL", "Please enter a server URL.", parent=self)
                return
            save_cloud(url)
        self.destroy()


# ─────────────────────────────────────────────────────────
#  LOGIN SCREEN
# ─────────────────────────────────────────────────────────
class LoginScreen(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR)
        self.master = master

        # Gradient-like accent bar at top
        accent = tk.Frame(self, bg=ACCENT_COLOR, height=4)
        accent.pack(fill=tk.X)

        card = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=18)
        card.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(padx=50, pady=50)

        # ── Header row: title + gear button ──────────
        title_row = ctk.CTkFrame(inner, fg_color="transparent")
        title_row.pack(fill=tk.X, pady=(0, 8))

        left_title = ctk.CTkFrame(title_row, fg_color="transparent")
        left_title.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ctk.CTkLabel(left_title, text="⚕", font=ctk.CTkFont(size=36)).pack(side=tk.LEFT, padx=(0, 10))
        ctk.CTkLabel(left_title, text="Caretaker Hub",
                     font=ctk.CTkFont(size=26, weight="bold"),
                     text_color=TEXT_COLOR).pack(side=tk.LEFT)

        # Gear / settings button
        ctk.CTkButton(title_row, text="⚙",
                      font=ctk.CTkFont(size=18),
                      width=36, height=36, corner_radius=8,
                      fg_color="transparent", hover_color=CARD_BG2,
                      text_color=SECONDARY_TEXT,
                      command=lambda: ServerSettingsPanel(self.master)).pack(side=tk.RIGHT)

        ctk.CTkLabel(inner, text="Professional Healthcare Console",
                     font=ctk.CTkFont(size=13), text_color=SECONDARY_TEXT).pack(pady=(0, 30))

        ctk.CTkLabel(inner, text="Username", font=ctk.CTkFont(size=12),
                     text_color=SECONDARY_TEXT).pack(anchor="w")
        self.username_entry = ctk.CTkEntry(inner, font=ctk.CTkFont(size=14),
                                           height=42, corner_radius=10, width=320,
                                           border_color=ACCENT_COLOR, border_width=1)
        self.username_entry.pack(fill=tk.X, pady=(4, 16))

        ctk.CTkLabel(inner, text="Password", font=ctk.CTkFont(size=12),
                     text_color=SECONDARY_TEXT).pack(anchor="w")
        self.password_entry = ctk.CTkEntry(inner, font=ctk.CTkFont(size=14), show="*",
                                           height=42, corner_radius=10, width=320,
                                           border_color=ACCENT_COLOR, border_width=1)
        self.password_entry.pack(fill=tk.X, pady=(4, 28))

        self.login_btn = ctk.CTkButton(inner, text="Login  →",
                                       font=ctk.CTkFont(size=16, weight="bold"),
                                       height=46, corner_radius=10,
                                       fg_color=ACCENT_COLOR, hover_color=ACCENT_HOVER,
                                       command=self.do_login)
        self.login_btn.pack(fill=tk.X)

        self.password_entry.bind("<Return>", lambda e: self.do_login())
        self.username_entry.focus_set()

    def do_login(self):
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()
        if not username or not password:
            messagebox.showwarning("Incomplete", "Please enter both username and password")
            return
        self.login_btn.configure(state="disabled", text="Connecting…")
        threading.Thread(target=self._do_login_bg, args=(username, password), daemon=True).start()

    def _do_login_bg(self, username, password):
        try:
            login_url = _base_url() + "/FlutterLogin/"
            res = requests.post(login_url, data={"username": username, "password": password}, timeout=6)
            data = res.json()
            if "status" not in data:
                self.after(0, lambda: (
                    messagebox.showerror("Error", "Invalid response from server."),
                    self.login_btn.configure(state="normal", text="Login  →")
                ))
                return
            if data["status"] == "ok":
                session.lid = data.get("lid")
                self._fetch_profile()
                self.after(0, self.master.show_patient_selection)
            elif data["status"] == "pending":
                self.after(0, lambda: (messagebox.showinfo("Pending", "Account pending approval."), self.login_btn.configure(state="normal", text="Login  →")))
            elif data["status"] == "reject":
                self.after(0, lambda: (messagebox.showerror("Rejected", "Account has been rejected."), self.login_btn.configure(state="normal", text="Login  →")))
            else:
                self.after(0, lambda: (messagebox.showerror("Failed", "Invalid credentials."), self.login_btn.configure(state="normal", text="Login  →")))
        except Exception as e:
            self.after(0, lambda: (messagebox.showerror("Connection Error", f"Cannot reach server:\n{e}"), self.login_btn.configure(state="normal", text="Login  →")))

    def _fetch_profile(self):
        try:
            res = requests.post(_base_url() + "/ViewProfile/", data={"lid": session.lid}, timeout=5)
            data = res.json()
            if data.get("status") == "ok":
                profile = data.get("data", {})
                session.caretaker_name = profile.get("name", "Caretaker")
                session.photo_url = profile.get("photo")
        except Exception:
            pass


# ─────────────────────────────────────────────────────────
#  PATIENT SELECTION SCREEN
# ─────────────────────────────────────────────────────────
class PatientSelectionScreen(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR)
        self.master = master

        # ── TOP BAR ────────────────────────────────────────
        top = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=0, height=72)
        top.pack(fill=tk.X)
        top.pack_propagate(False)

        left_hdr = ctk.CTkFrame(top, fg_color="transparent")
        left_hdr.pack(side=tk.LEFT, padx=24, pady=12)

        if session.photo_url:
            img = load_image_from_url(session.photo_url, size=(44, 44))
            if img:
                ctk.CTkLabel(left_hdr, image=img, text="").pack(side=tk.LEFT, padx=(0, 12))

        info_col = ctk.CTkFrame(left_hdr, fg_color="transparent")
        info_col.pack(side=tk.LEFT)
        ctk.CTkLabel(info_col, text=f"Welcome, {session.caretaker_name}",
                     font=ctk.CTkFont(size=17, weight="bold"), text_color=TEXT_COLOR).pack(anchor="w")
        ctk.CTkLabel(info_col, text="Caretaker Portal", font=ctk.CTkFont(size=12),
                     text_color=SECONDARY_TEXT).pack(anchor="w")

        right_hdr = ctk.CTkFrame(top, fg_color="transparent")
        right_hdr.pack(side=tk.RIGHT, padx=24, pady=12)

        ctk.CTkButton(right_hdr, text="Logout", fg_color="transparent",
                      border_color=DANGER_COLOR, border_width=1, text_color=DANGER_COLOR,
                      hover_color="#450a0a", width=90, corner_radius=8, command=self._logout).pack()

        # ── CONTENT ────────────────────────────────────────
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(fill=tk.BOTH, expand=True, padx=36, pady=28)

        header_row = ctk.CTkFrame(content, fg_color="transparent")
        header_row.pack(fill=tk.X, pady=(0, 18))

        ctk.CTkLabel(header_row, text="Your Patients",
                     font=ctk.CTkFont(size=26, weight="bold"), text_color=TEXT_COLOR).pack(side=tk.LEFT)

        self.refresh_btn = ctk.CTkButton(header_row, text="↻ Refresh",
                                         font=ctk.CTkFont(size=13), width=100,
                                         fg_color=CARD_BG2, hover_color="#1e3a5f",
                                         corner_radius=8, command=self._load)
        self.refresh_btn.pack(side=tk.RIGHT)

        self.scroll = ctk.CTkScrollableFrame(content, fg_color="transparent")
        self.scroll.pack(fill=tk.BOTH, expand=True)

        self._load()

    def _logout(self):
        session.lid = None
        session.patients = []
        session.photo_url = None
        self.master.show_login_screen()

    def _load(self):
        for w in self.scroll.winfo_children():
            w.destroy()

        ctk.CTkLabel(self.scroll, text="Loading patients…",
                     text_color=SECONDARY_TEXT, font=ctk.CTkFont(size=14)).pack(pady=20)
        threading.Thread(target=self._fetch_patients, daemon=True).start()

    def _fetch_patients(self):
        try:
            res = requests.post(_base_url() + "/ViewPatients/", data={"lid": session.lid}, timeout=6)
            data = res.json()
            self.after(0, lambda: self._render(data))
        except Exception as e:
            self.after(0, lambda: messagebox.showerror("Error", f"Could not fetch patients:\n{e}"))

    def _render(self, data):
        for w in self.scroll.winfo_children():
            w.destroy()

        if data.get("status") != "ok":
            messagebox.showerror("Error", "Could not load patient list.")
            return
        patients = data.get("data", [])
        if not patients:
            ctk.CTkLabel(self.scroll, text="No patients linked to your account.",
                         text_color=SECONDARY_TEXT, font=ctk.CTkFont(size=16)).pack(pady=40)
            return
        for p in patients:
            self._make_card(p)

    def _make_card(self, patient):
        card = ctk.CTkFrame(self.scroll, fg_color=CARD_BG, corner_radius=14, cursor="hand2")
        card.pack(fill=tk.X, pady=7, padx=4)

        inner = ctk.CTkFrame(card, fg_color="transparent", cursor="hand2")
        inner.pack(fill=tk.BOTH, padx=20, pady=16)

        # Photo
        img_lbl = None
        if patient.get("photo"):
            img = load_image_from_url(patient["photo"], size=(68, 68))
            if img:
                img_lbl = ctk.CTkLabel(inner, image=img, text="", cursor="hand2")
                img_lbl.pack(side=tk.LEFT, padx=(0, 18))

        # Text info
        txt = ctk.CTkFrame(inner, fg_color="transparent", cursor="hand2")
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        name = ctk.CTkLabel(txt, text=patient["patient"],
                            font=ctk.CTkFont(size=19, weight="bold"),
                            text_color=TEXT_COLOR, anchor="w", cursor="hand2")
        name.pack(fill=tk.X)

        info_str = f"ID: {patient['id']}  ·  Age: {patient['age']}  ·  {patient['gender']}  ·  {patient['place']}"
        info = ctk.CTkLabel(txt, text=info_str,
                            font=ctk.CTkFont(size=13), text_color=SECONDARY_TEXT,
                            anchor="w", cursor="hand2")
        info.pack(fill=tk.X, pady=(3, 0))

        # Right side → View button
        right = ctk.CTkFrame(inner, fg_color="transparent")
        right.pack(side=tk.RIGHT, padx=(12, 0))

        view_btn = ctk.CTkButton(right, text="Open Dashboard →",
                                 font=ctk.CTkFont(size=13, weight="bold"),
                                 fg_color=ACCENT_COLOR, hover_color=ACCENT_HOVER,
                                 corner_radius=8, height=36, width=160,
                                 command=lambda p=patient: self.master.show_dashboard(p))
        view_btn.pack()

        # Hover highlight
        def on_enter(_e): card.configure(fg_color=CARD_BG2)
        def on_leave(_e): card.configure(fg_color=CARD_BG)

        all_widgets = [card, inner, txt, name, info]
        if img_lbl:
            all_widgets.append(img_lbl)
        for w in all_widgets:
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)
            w.bind("<Button-1>", lambda _e, p=patient: self.master.show_dashboard(p))


# ─────────────────────────────────────────────────────────
#  DASHBOARD SCREEN
# ─────────────────────────────────────────────────────────
class DashboardScreen(ctk.CTkFrame):
    def __init__(self, master, patient):
        super().__init__(master, fg_color=BG_COLOR)
        self.master   = master
        self.patient  = patient
        self._req_proc  = None   # Reference to patient_request_gui process
        self._face_proc = None   # Reference to face_mouse_control process
        self._launching = False

        self._build_layout()
        self._load_requests()

    # ── LAYOUT ─────────────────────────────────────────────
    def _build_layout(self):
        # Root split: sidebar | main
        root_split = ctk.CTkFrame(self, fg_color="transparent")
        root_split.pack(fill=tk.BOTH, expand=True)

        # ── LEFT SIDEBAR ───────────────────────────────────
        sidebar = ctk.CTkFrame(root_split, fg_color=SIDEBAR_BG, corner_radius=0, width=200)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)

        sb_inner = ctk.CTkFrame(sidebar, fg_color="transparent")
        sb_inner.pack(fill=tk.BOTH, expand=True, padx=14, pady=20)

        # Caretaker mini avatar
        if session.photo_url:
            img = load_image_from_url(session.photo_url, size=(48, 48))
            if img:
                ctk.CTkLabel(sb_inner, image=img, text="").pack(pady=(0, 6))
        ctk.CTkLabel(sb_inner, text=session.caretaker_name,
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_COLOR).pack()
        ctk.CTkLabel(sb_inner, text="Caretaker", font=ctk.CTkFont(size=11),
                     text_color=SECONDARY_TEXT).pack(pady=(0, 20))

        # Divider
        tk.Frame(sb_inner, bg="#1e293b", height=1).pack(fill=tk.X, pady=(0, 20))

        # Nav buttons
        nav_items = [
            ("← All Patients", self.master.show_patient_selection),
            ("⟳ Refresh Data", self._load_requests),
        ]
        for label, cmd in nav_items:
            b = ctk.CTkButton(sb_inner, text=label,
                              font=ctk.CTkFont(size=13),
                              fg_color="transparent", hover_color=CARD_BG2,
                              text_color=TEXT_COLOR, anchor="w",
                              corner_radius=8, height=38, command=cmd)
            b.pack(fill=tk.X, pady=3)

        # Bottom: Logout
        def do_logout():
            _terminate_all()
            session.lid = None
            self.master.show_login_screen()

        ctk.CTkButton(sb_inner, text="Logout",
                      font=ctk.CTkFont(size=13),
                      fg_color="transparent", hover_color="#450a0a",
                      text_color=DANGER_COLOR, anchor="w",
                      corner_radius=8, height=38, command=do_logout).pack(
            side=tk.BOTTOM, fill=tk.X)

        # ── MAIN AREA ──────────────────────────────────────
        main = ctk.CTkFrame(root_split, fg_color="transparent")
        main.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Top bar header
        top_bar = ctk.CTkFrame(main, fg_color=CARD_BG, corner_radius=0, height=64)
        top_bar.pack(fill=tk.X)
        top_bar.pack_propagate(False)

        tb_inner = ctk.CTkFrame(top_bar, fg_color="transparent")
        tb_inner.pack(side=tk.LEFT, padx=24, pady=12)

        # Patient photo in header
        if self.patient.get("photo"):
            img = load_image_from_url(self.patient["photo"], size=(38, 38))
            if img:
                ctk.CTkLabel(tb_inner, image=img, text="").pack(side=tk.LEFT, padx=(0, 12))

        ctk.CTkLabel(tb_inner,
                     text=f"{self.patient['patient']}",
                     font=ctk.CTkFont(size=17, weight="bold"), text_color=TEXT_COLOR).pack(side=tk.LEFT)
        ctk.CTkLabel(tb_inner,
                     text=f"  ·  Age {self.patient['age']}  ·  {self.patient['place']}",
                     font=ctk.CTkFont(size=13), text_color=SECONDARY_TEXT).pack(side=tk.LEFT)

        # Scrollable content area
        content_scroll = ctk.CTkScrollableFrame(main, fg_color="transparent")
        content_scroll.pack(fill=tk.BOTH, expand=True, padx=24, pady=20)

        # ── LAUNCH BUTTONS ─────────────────────────────────
        launch_section = ctk.CTkFrame(content_scroll, fg_color=CARD_BG, corner_radius=14)
        launch_section.pack(fill=tk.X, pady=(0, 20))
        ls_inner = ctk.CTkFrame(launch_section, fg_color="transparent")
        ls_inner.pack(fill=tk.BOTH, padx=20, pady=20)

        ctk.CTkLabel(ls_inner, text="Feature Launcher",
                     font=ctk.CTkFont(size=16, weight="bold"), text_color=TEXT_COLOR).pack(anchor="w", pady=(0, 14))

        self.status_label = ctk.CTkLabel(ls_inner, text="",
                                         font=ctk.CTkFont(size=13), text_color=SECONDARY_TEXT)
        self.status_label.pack(anchor="w")

        self.progress_bar = ctk.CTkProgressBar(ls_inner, height=5, corner_radius=3)
        self.progress_bar.set(0)
        self.progress_bar.pack_forget()

        btn_row = ctk.CTkFrame(ls_inner, fg_color="transparent")
        btn_row.pack(fill=tk.X, pady=(10, 0))

        self.btn_req = ctk.CTkButton(
            btn_row, text="🏥  Launch Patient Request GUI",
            font=ctk.CTkFont(size=15, weight="bold"),
            height=54, corner_radius=12,
            fg_color=ACCENT_COLOR, hover_color=ACCENT_HOVER,
            command=self.launch_request_gui)
        self.btn_req.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))

        self.btn_face = ctk.CTkButton(
            btn_row, text="🖱  Launch Face Mouse",
            font=ctk.CTkFont(size=15, weight="bold"),
            height=54, corner_radius=12,
            fg_color="#7c3aed", hover_color="#6d28d9",
            command=self.launch_face_control)
        self.btn_face.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # ── RECENT REQUESTS PANEL ──────────────────────────
        req_section = ctk.CTkFrame(content_scroll, fg_color=CARD_BG, corner_radius=14)
        req_section.pack(fill=tk.X, pady=(0, 20))
        self.req_inner = ctk.CTkFrame(req_section, fg_color="transparent")
        self.req_inner.pack(fill=tk.BOTH, padx=20, pady=20)

        header_row = ctk.CTkFrame(self.req_inner, fg_color="transparent")
        header_row.pack(fill=tk.X, pady=(0, 12))
        ctk.CTkLabel(header_row, text="Recent Requests (last 24h)",
                     font=ctk.CTkFont(size=15, weight="bold"), text_color=TEXT_COLOR).pack(side=tk.LEFT)

        self.req_list_frame = ctk.CTkFrame(self.req_inner, fg_color="transparent")
        self.req_list_frame.pack(fill=tk.X)

        ctk.CTkLabel(self.req_list_frame, text="Loading…",
                     text_color=SECONDARY_TEXT, font=ctk.CTkFont(size=13)).pack(pady=10)

    # ── RECENT REQUESTS LOADER ─────────────────────────────
    def _load_requests(self):
        threading.Thread(target=self._fetch_requests, daemon=True).start()

    def _fetch_requests(self):
        try:
            res = requests.post(_base_url() + "/ViewPatientRequest/", data={"lid": session.lid}, timeout=6)
            data = res.json()
            if data.get("status") == "ok":
                # Filter to only this patient
                reqs = [r for r in data.get("data", []) if r["name"] == self.patient["patient"]]
                self.after(0, lambda: self._render_requests(reqs[:8]))
            else:
                self.after(0, lambda: self._render_requests([]))
        except Exception:
            self.after(0, lambda: self._render_requests([]))

    def _render_requests(self, reqs):
        if not self.winfo_exists():
            return
            
        for w in self.req_list_frame.winfo_children():
            # if w.winfo_exists() check since widget might be already destroyed by another event
            if w.winfo_exists():
                w.destroy()

        if not reqs:
            ctk.CTkLabel(self.req_list_frame,
                         text="No recent requests for this patient.",
                         text_color=SECONDARY_TEXT, font=ctk.CTkFont(size=13)).pack(pady=10)
            return

        for r in reqs:
            status = r.get("status", "pending")
            status_color = SUCCESS_COLOR if status == "Resolved" else WARNING_COLOR

            row = ctk.CTkFrame(self.req_list_frame, fg_color=CARD_BG2, corner_radius=8)
            row.pack(fill=tk.X, pady=4)
            row_inner = ctk.CTkFrame(row, fg_color="transparent")
            row_inner.pack(fill=tk.X, padx=14, pady=10)

            # Status dot
            dot_canvas = tk.Canvas(row_inner, width=10, height=10, bg=CARD_BG2,
                                   highlightthickness=0)
            dot_canvas.create_oval(1, 1, 9, 9, fill=status_color, outline="")
            dot_canvas.pack(side=tk.LEFT, padx=(0, 10))

            ctk.CTkLabel(row_inner, text=r["request"],
                         font=ctk.CTkFont(size=13), text_color=TEXT_COLOR,
                         anchor="w").pack(side=tk.LEFT, fill=tk.X, expand=True)

            ctk.CTkLabel(row_inner, text=_fmt_time(r.get("request_time", "")),
                         font=ctk.CTkFont(size=11), text_color=SECONDARY_TEXT).pack(side=tk.RIGHT)

    # ── LOADING HELPERS ────────────────────────────────────
    def _show_loading(self, msg):
        self._launching = True
        self.btn_req.configure(state="disabled", fg_color="#1e293b")
        self.btn_face.configure(state="disabled", fg_color="#1e293b")
        self.status_label.configure(text=f"⏳  {msg}")
        self.progress_bar.pack(pady=(4, 0), fill=tk.X)
        self.progress_bar.configure(mode="indeterminate")
        self.progress_bar.start()

    def _hide_loading(self, success_msg="Application launched!"):
        self._launching = False
        self.progress_bar.stop()
        self.progress_bar.pack_forget()
        self.status_label.configure(text=f"✅  {success_msg}")
        self.after(3000, lambda: [
            self.btn_req.configure(state="normal", fg_color=ACCENT_COLOR),
            self.btn_face.configure(state="normal", fg_color="#7c3aed"),
            self.status_label.configure(text=""),
        ])

    # ── LAUNCH HANDLERS ────────────────────────────────────
    def launch_request_gui(self):
        if self._launching:
            return
        # Kill previous instance if still running
        if self._req_proc and self._req_proc.poll() is None:
            self._req_proc.terminate()
        self._show_loading("Launching Patient Request GUI…")
        script = os.path.join(os.path.dirname(__file__), "patient_request_gui.py")

        def _run():
            self._req_proc = _spawn(["python", script, str(self.patient["id"])])
            self.after(0, lambda: self.after(1500, self._hide_loading))

        threading.Thread(target=_run, daemon=True).start()

    def launch_face_control(self):
        if self._launching:
            return
        # Kill previous instance if still running
        if self._face_proc and self._face_proc.poll() is None:
            self._face_proc.terminate()
        self._show_loading("Loading AI Face Mouse Control…")
        script = os.path.join(os.path.dirname(__file__), "face_mouse_control.py")

        def _run():
            self._face_proc = _spawn(["python", script, str(self.patient["id"])])
            self.after(0, lambda: self.after(3500, self._hide_loading))

        threading.Thread(target=_run, daemon=True).start()


# ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = CaretakerLauncherApp()
    app.mainloop()
