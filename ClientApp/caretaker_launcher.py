import tkinter as tk
import customtkinter as ctk
from tkinter import messagebox
import requests
import subprocess
import threading
import os
from io import BytesIO
from PIL import Image

# -----------------------------
# CONFIG
# -----------------------------
BASE_URL = "http://127.0.0.1:8000/myapp"
LOGIN_URL = f"{BASE_URL}/FlutterLogin/"
PATIENTS_URL = f"{BASE_URL}/ViewPatients/"
PROFILE_URL = f"{BASE_URL}/ViewProfile/"

# Root Django media URL to attach relative paths to 
DJANGO_SERVER_URL = "http://127.0.0.1:8000"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Keeping legacy explicit colors for targeted adjustments
BG_COLOR = "#0f172a"
CARD_BG = "#1e293b"
ACCENT_COLOR = "#3b82f6"
ACCENT_HOVER = "#2563eb"
TEXT_COLOR = "#f1f5f9"
SECONDARY_TEXT = "#94a3b8"
SUCCESS_COLOR = "#10b981"
DANGER_COLOR = "#ef4444"

class Session:
    def __init__(self):
        self.lid = None
        self.caretaker_name = "Caretaker"
        self.photo_url = None
        self.patients = []

session = Session()

def load_image_from_url(url_path, size=(100, 100)):
    """Fetch an image from Django securely and return a CTkImage."""
    if not url_path:
        return None
        
    if not url_path.startswith('http'):
        url_path = f"{DJANGO_SERVER_URL}{url_path}"

    try:
        response = requests.get(url_path, timeout=5)
        response.raise_for_status()
        img_data = BytesIO(response.content)
        pil_image = Image.open(img_data)
        
        # Convert to CTkImage natively supporting high-DPI
        return ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=size)
    except Exception as e:
        print(f"Failed to load image from {url_path}: {e}")
        return None


class CaretakerLauncherApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Caretaker Hub")
        
        # Center window
        width = 900
        height = 650
        x = int((self.winfo_screenwidth() // 2) - (width // 2))
        y = int((self.winfo_screenheight() // 2) - (height // 2))
        self.geometry(f'{width}x{height}+{x}+{y}')
        self.minsize(800, 600)

        self.current_frame = None
        self.show_login_screen()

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


class LoginScreen(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        self.master = master

        self.container = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=15)
        self.container.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        
        # Inner padding frame
        inner = ctk.CTkFrame(self.container, fg_color="transparent")
        inner.pack(padx=40, pady=40)

        ctk.CTkLabel(inner, text="🧑‍⚕️ Caretaker Login", font=ctk.CTkFont(size=24, weight="bold"), 
                     text_color=TEXT_COLOR).pack(pady=(0, 30))

        ctk.CTkLabel(inner, text="Username", font=ctk.CTkFont(size=12), 
                     text_color=SECONDARY_TEXT).pack(anchor="w")
        self.username_entry = ctk.CTkEntry(inner, font=ctk.CTkFont(size=14), 
                                           height=40, corner_radius=8, width=300)
        self.username_entry.pack(fill=tk.X, pady=(5, 15))

        ctk.CTkLabel(inner, text="Password", font=ctk.CTkFont(size=12), 
                     text_color=SECONDARY_TEXT).pack(anchor="w")
        self.password_entry = ctk.CTkEntry(inner, font=ctk.CTkFont(size=14), show="*", 
                                           height=40, corner_radius=8, width=300)
        self.password_entry.pack(fill=tk.X, pady=(5, 30))

        login_btn = ctk.CTkButton(inner, text="Login", font=ctk.CTkFont(size=16, weight="bold"),
                                  height=45, corner_radius=8, command=self.do_login)
        login_btn.pack(fill=tk.X)

        self.password_entry.bind('<Return>', lambda e: self.do_login())

    def do_login(self):
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()

        if not username or not password:
            messagebox.showwarning("Incomplete", "Please enter both username and password")
            return

        try:
            res = requests.post(LOGIN_URL, data={'username': username, 'password': password}, timeout=5)
            # Handle Django HTML response for unsuccessful logins redirecting
            if 'status' not in res.json():
                 messagebox.showerror("Error", "Invalid Login response format.")
                 return
                 
            data = res.json()
            if data.get('status') == 'ok':
                session.lid = data.get('lid')
                self.fetch_profile()
                self.master.show_patient_selection()
            elif data.get('status') == 'pending':
                messagebox.showinfo("Pending", "Your account is pending approval.")
            elif data.get('status') == 'reject':
                messagebox.showerror("Rejected", "Your account has been rejected.")
            else:
                messagebox.showerror("Failed", "Invalid credentials or unauthorized.")
        except Exception as e:
            messagebox.showerror("Connection Error", f"Could not connect to server: {e}")

    def fetch_profile(self):
        try:
            res = requests.post(PROFILE_URL, data={'lid': session.lid}, timeout=5)
            data = res.json()
            if data.get('status') == 'ok':
                profile_data = data.get('data', {})
                session.caretaker_name = profile_data.get('name', 'Caretaker')
                session.photo_url = profile_data.get('photo')
        except:
            pass 


class PatientSelectionScreen(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        self.master = master
        
        top_bar = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=0, height=80)
        top_bar.pack(fill=tk.X)
        
        # Caretaker Profile in Header
        welcome_frame = ctk.CTkFrame(top_bar, fg_color="transparent")
        welcome_frame.pack(side=tk.LEFT, padx=20, pady=15)
        
        if session.photo_url:
            ctk_img = load_image_from_url(session.photo_url, size=(45, 45))
            if ctk_img:
                ctk.CTkLabel(welcome_frame, image=ctk_img, text="").pack(side=tk.LEFT, padx=(0, 15))
                
        ctk.CTkLabel(welcome_frame, text=f"Welcome, {session.caretaker_name}", font=ctk.CTkFont(size=18, weight="bold"), 
                     text_color=TEXT_COLOR).pack(side=tk.LEFT)
                 
        logout_btn = ctk.CTkButton(top_bar, text="Logout", fg_color=DANGER_COLOR, hover_color="#dc2626", 
                                   width=100, corner_radius=8, command=self.logout)
        logout_btn.pack(side=tk.RIGHT, padx=20, pady=15)

        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(fill=tk.BOTH, expand=True, padx=40, pady=20)
        
        ctk.CTkLabel(content, text="Select a Patient", font=ctk.CTkFont(size=24, weight="bold"), 
                     text_color=TEXT_COLOR).pack(pady=(0, 20), anchor="w")

        # Scrollable patients list
        self.scrollable_frame = ctk.CTkScrollableFrame(content, fg_color="transparent")
        self.scrollable_frame.pack(fill=tk.BOTH, expand=True)

        self.load_patients()

    def logout(self):
        session.lid = None
        session.patients = []
        session.photo_url = None
        self.master.show_login_screen()

    def load_patients(self):
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()
            
        try:
            res = requests.post(PATIENTS_URL, data={'lid': session.lid}, timeout=5)
            data = res.json()
            if data.get('status') == 'ok':
                patients = data.get('data', [])
                if not patients:
                    ctk.CTkLabel(self.scrollable_frame, text="No patients linked to you.", 
                             text_color=SECONDARY_TEXT, font=ctk.CTkFont(size=16)).pack(pady=40)
                    return
                
                for patient in patients:
                    self.create_patient_card(patient)
            else:
                messagebox.showerror("Error", "Failed to get patients list.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to fetch patients: {e}")

    def create_patient_card(self, patient):
        card = ctk.CTkFrame(
            self.scrollable_frame, 
            fg_color=CARD_BG, 
            corner_radius=15,
            cursor="hand2"
        )
        card.pack(fill=tk.X, pady=8, padx=5)
        
        inner = ctk.CTkFrame(card, fg_color="transparent", cursor="hand2")
        inner.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)
        
        # Load patient image
        img_lbl = None
        if patient.get('photo'):
            pt_img = load_image_from_url(patient['photo'], size=(80, 80))
            if pt_img:
                img_lbl = ctk.CTkLabel(inner, image=pt_img, text="", cursor="hand2")
                img_lbl.pack(side=tk.LEFT, padx=(0, 20))
        
        text_frame = ctk.CTkFrame(inner, fg_color="transparent", cursor="hand2")
        text_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        name_lbl = ctk.CTkLabel(text_frame, text=patient['patient'], font=ctk.CTkFont(size=20, weight="bold"), 
                 text_color=TEXT_COLOR, anchor="w", cursor="hand2")
        name_lbl.pack(fill=tk.X)
                 
        info = f"ID: {patient['id']}  •  Age: {patient['age']}  •  {patient['gender']}  •  {patient['place']}"
        info_lbl = ctk.CTkLabel(text_frame, text=info, font=ctk.CTkFont(size=14), 
                 text_color=SECONDARY_TEXT, anchor="w", cursor="hand2")
        info_lbl.pack(fill=tk.X, pady=(5,0))
                 
        # Hover bindings to simulate a button
        def on_enter(e):
            card.configure(fg_color="#334155")
        def on_leave(e):
            card.configure(fg_color=CARD_BG)
        
        def on_click(e):
            self.master.show_dashboard(patient)
            
        # Bind the events to the card and all internal widgets
        widgets = [card, inner, text_frame, name_lbl, info_lbl]
        if img_lbl:
            widgets.append(img_lbl)
            
        for w in widgets:
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)
            w.bind("<Button-1>", on_click)


class DashboardScreen(ctk.CTkFrame):
    def __init__(self, master, patient):
        super().__init__(master, fg_color="transparent")
        self.master = master
        self.patient = patient
        self._launching = False  # Prevent double-launch
        
        top_bar = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=0, height=80)
        top_bar.pack(fill=tk.X)
        
        nav_frame = ctk.CTkFrame(top_bar, fg_color="transparent")
        nav_frame.pack(side=tk.LEFT, padx=20, pady=15)
        
        back_btn = ctk.CTkButton(nav_frame, text="← Back to Patients", fg_color="transparent", 
                                 text_color=TEXT_COLOR, hover_color="#334155", 
                                 width=150, corner_radius=8, command=self.master.show_patient_selection)
        back_btn.pack(side=tk.LEFT)
        
        patient_frame = ctk.CTkFrame(top_bar, fg_color="transparent")
        patient_frame.pack(side=tk.RIGHT, padx=20, pady=15)
        
        ctk.CTkLabel(patient_frame, text=f"Active Patient: {patient['patient']}", font=ctk.CTkFont(size=16, weight="bold"), 
                     text_color=TEXT_COLOR).pack(side=tk.RIGHT)
                 
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(fill=tk.BOTH, expand=True, padx=80, pady=60)

        ctk.CTkLabel(content, text="Feature Launcher", font=ctk.CTkFont(size=28, weight="bold"), 
                     text_color=TEXT_COLOR).pack(pady=(0, 40))

        # Status label (shown when launching)
        self.status_label = ctk.CTkLabel(
            content, text="", 
            font=ctk.CTkFont(size=14), 
            text_color="#94a3b8"
        )
        self.status_label.pack(pady=(0, 10))

        # Progress bar (hidden until launch)
        self.progress_bar = ctk.CTkProgressBar(content, width=400, height=6, corner_radius=3)
        self.progress_bar.set(0)
        self.progress_bar.pack(pady=(0, 20))
        self.progress_bar.pack_forget()  # Hide initially

        # Launch Request GUI
        self.btn_req = ctk.CTkButton(
            content, text="🏥  Launch Patient Request GUI", 
            font=ctk.CTkFont(size=18, weight="bold"),
            height=60, corner_radius=12, 
            command=self.launch_request_gui
        )
        self.btn_req.pack(fill=tk.X, pady=15)

        # Launch Face Mouse
        self.btn_face = ctk.CTkButton(
            content, text="🖱️  Launch Assistive Face Mouse", 
            font=ctk.CTkFont(size=18, weight="bold"),
            fg_color="#8b5cf6", hover_color="#7c3aed",
            height=60, corner_radius=12, 
            command=self.launch_face_control
        )
        self.btn_face.pack(fill=tk.X, pady=15)

    def _show_loading(self, message):
        """Show loading status with animated progress bar."""
        self._launching = True
        self.btn_req.configure(state="disabled", fg_color="#334155")
        self.btn_face.configure(state="disabled", fg_color="#334155")
        self.status_label.configure(text=f"⏳  {message}")
        self.progress_bar.pack(pady=(0, 10))
        self.progress_bar.configure(mode="indeterminate")
        self.progress_bar.start()

    def _hide_loading(self):
        """Restore buttons after launch."""
        self._launching = False
        self.progress_bar.stop()
        self.progress_bar.pack_forget()
        self.status_label.configure(text="✅  Application launched successfully!")
        # Re-enable buttons after 3 seconds
        self.after(3000, lambda: [
            self.btn_req.configure(state="normal", fg_color=["#3a7ebf", "#1f538d"]),
            self.btn_face.configure(state="normal", fg_color="#8b5cf6"),
            self.status_label.configure(text="")
        ])

    def launch_request_gui(self):
        if self._launching:
            return
        self._show_loading("Launching Patient Request GUI...")
        script_path = os.path.join(os.path.dirname(__file__), "patient_request_gui.py")
        
        def _do_launch():
            import time
            time.sleep(0.5)  # Small delay so UI updates first
            subprocess.Popen(["python", script_path, str(self.patient['id'])])
            self.after(0, self._hide_loading)
            
        threading.Thread(target=_do_launch, daemon=True).start()
        
    def launch_face_control(self):
        if self._launching:
            return
        self._show_loading("Loading AI Face Mouse Control (this may take a few seconds)...")
        script_path = os.path.join(os.path.dirname(__file__), "face_mouse_control.py")
        
        def _do_launch():
            import time
            time.sleep(0.5)  # Small delay so UI updates first
            subprocess.Popen(["python", script_path, str(self.patient['id'])])
            self.after(0, self._hide_loading)
            
        threading.Thread(target=_do_launch, daemon=True).start()


if __name__ == "__main__":
    app = CaretakerLauncherApp()
    app.mainloop()
