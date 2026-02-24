import tkinter as tk
from tkinter import messagebox, ttk
import requests
import subprocess
import os

# -----------------------------
# CONFIG
# -----------------------------
BASE_URL = "http://127.0.0.1:8000/myapp"
LOGIN_URL = f"{BASE_URL}/FlutterLogin/"
PATIENTS_URL = f"{BASE_URL}/ViewPatients/"
PROFILE_URL = f"{BASE_URL}/ViewProfile/"

# Color scheme to match the existing apps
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
        self.patients = []

session = Session()

class CaretakerLauncherApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Caretaker Hub")
        self.geometry("800x600")
        self.configure(bg=BG_COLOR)
        
        # Center window
        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry('{}x{}+{}+{}'.format(width, height, x, y))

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


class LoginScreen(tk.Frame):
    def __init__(self, master):
        super().__init__(master, bg=BG_COLOR)
        self.master = master

        self.container = tk.Frame(self, bg=CARD_BG, padx=40, pady=40)
        self.container.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

        tk.Label(self.container, text="🧑‍⚕️ Caretaker Login", font=("Arial", 24, "bold"), 
                 bg=CARD_BG, fg=TEXT_COLOR).pack(pady=(0, 30))

        tk.Label(self.container, text="Username", font=("Arial", 12), 
                 bg=CARD_BG, fg=SECONDARY_TEXT).pack(anchor="w")
        self.username_entry = tk.Entry(self.container, font=("Arial", 14), 
                                       bg=BG_COLOR, fg=TEXT_COLOR, insertbackground=TEXT_COLOR)
        self.username_entry.pack(fill=tk.X, pady=(5, 15))

        tk.Label(self.container, text="Password", font=("Arial", 12), 
                 bg=CARD_BG, fg=SECONDARY_TEXT).pack(anchor="w")
        self.password_entry = tk.Entry(self.container, font=("Arial", 14), show="*", 
                                       bg=BG_COLOR, fg=TEXT_COLOR, insertbackground=TEXT_COLOR)
        self.password_entry.pack(fill=tk.X, pady=(5, 30))

        login_btn = tk.Button(self.container, text="Login", font=("Arial", 14, "bold"),
                              bg=ACCENT_COLOR, fg="white", activebackground=ACCENT_HOVER,
                              activeforeground="white", relief=tk.FLAT, command=self.do_login)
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
                session.caretaker_name = data.get('data', {}).get('name', 'Caretaker')
        except:
            pass # ignore if failing to fetch profile name


class PatientSelectionScreen(tk.Frame):
    def __init__(self, master):
        super().__init__(master, bg=BG_COLOR)
        self.master = master
        
        top_bar = tk.Frame(self, bg=CARD_BG, pady=15, padx=20)
        top_bar.pack(fill=tk.X)
        
        tk.Label(top_bar, text=f"Welcome, {session.caretaker_name}", font=("Arial", 16, "bold"), 
                 bg=CARD_BG, fg=TEXT_COLOR).pack(side=tk.LEFT)
                 
        logout_btn = tk.Button(top_bar, text="Logout", bg=DANGER_COLOR, fg="white", 
                               relief=tk.FLAT, command=self.logout)
        logout_btn.pack(side=tk.RIGHT)

        content = tk.Frame(self, bg=BG_COLOR, padx=40, pady=20)
        content.pack(fill=tk.BOTH, expand=True)
        
        tk.Label(content, text="Select a Patient", font=("Arial", 20, "bold"), 
                 bg=BG_COLOR, fg=TEXT_COLOR).pack(pady=(0, 20))

        # Canvas & Scrollbar for patients list
        self.canvas = tk.Canvas(content, bg=BG_COLOR, highlightthickness=0)
        scrollbar = tk.Scrollbar(content, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = tk.Frame(self.canvas, bg=BG_COLOR)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )

        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.load_patients()

    def logout(self):
        session.lid = None
        session.patients = []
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
                    tk.Label(self.scrollable_frame, text="No patients linked to you.", 
                             bg=BG_COLOR, fg=SECONDARY_TEXT, font=("Arial", 14)).pack(pady=20)
                    return
                
                for patient in patients:
                    self.create_patient_card(patient)
            else:
                messagebox.showerror("Error", "Failed to get patients list.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to fetch patients: {e}")

    def create_patient_card(self, patient):
        card = tk.Frame(self.scrollable_frame, bg=CARD_BG, relief=tk.FLAT, bd=0, pady=10, padx=15, cursor="hand2")
        card.pack(fill=tk.X, pady=5, padx=10)
        
        info = f"ID: {patient['id']} | Age: {patient['age']} | {patient['gender']}"
        tk.Label(card, text=patient['patient'], font=("Arial", 16, "bold"), 
                 bg=CARD_BG, fg=TEXT_COLOR, anchor="w").pack(fill=tk.X)
        tk.Label(card, text=info, font=("Arial", 12), 
                 bg=CARD_BG, fg=SECONDARY_TEXT, anchor="w").pack(fill=tk.X)
                 
        card.bind("<Button-1>", lambda e: self.master.show_dashboard(patient))
        for child in card.winfo_children():
            child.bind("<Button-1>", lambda e: self.master.show_dashboard(patient))


class DashboardScreen(tk.Frame):
    def __init__(self, master, patient):
        super().__init__(master, bg=BG_COLOR)
        self.master = master
        self.patient = patient
        
        top_bar = tk.Frame(self, bg=CARD_BG, pady=15, padx=20)
        top_bar.pack(fill=tk.X)
        
        back_btn = tk.Button(top_bar, text="← Back to Patients", bg=BG_COLOR, fg=TEXT_COLOR, 
                             relief=tk.FLAT, command=self.master.show_patient_selection)
        back_btn.pack(side=tk.LEFT)
        
        tk.Label(top_bar, text=f"Patient: {patient['patient']}", font=("Arial", 16, "bold"), 
                 bg=CARD_BG, fg=TEXT_COLOR).pack(side=tk.RIGHT)
                 
        content = tk.Frame(self, bg=BG_COLOR, padx=40, pady=40)
        content.pack(fill=tk.BOTH, expand=True)

        tk.Label(content, text="Feature Launcher", font=("Arial", 22, "bold"), 
                 bg=BG_COLOR, fg=TEXT_COLOR).pack(pady=(0, 30))

        # Launch Requst GUI
        btn_req = tk.Button(content, text="🏥 Launch Patient Request GUI", font=("Arial", 16, "bold"),
                            bg=ACCENT_COLOR, fg="white", activebackground=ACCENT_HOVER, activeforeground="white",
                            relief=tk.FLAT, pady=15, command=self.launch_request_gui)
        btn_req.pack(fill=tk.X, pady=10)

        # Launch Face Mouse
        btn_face = tk.Button(content, text="🖱️ Launch Assistive Face Mouse", font=("Arial", 16, "bold"),
                             bg="#8b5cf6", fg="white", activebackground="#7c3aed", activeforeground="white",
                             relief=tk.FLAT, pady=15, command=self.launch_face_control)
        btn_face.pack(fill=tk.X, pady=10)

    def launch_request_gui(self):
        script_path = os.path.join(os.path.dirname(__file__), "patient_request_gui.py")
        subprocess.Popen(["python", script_path, str(self.patient['id'])])
        
    def launch_face_control(self):
        script_path = os.path.join(os.path.dirname(__file__), "face_mouse_control.py")
        subprocess.Popen(["python", script_path, str(self.patient['id'])])


if __name__ == "__main__":
    app = CaretakerLauncherApp()
    app.mainloop()
