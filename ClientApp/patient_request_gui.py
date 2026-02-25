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

ctk.set_appearance_mode("dark")  
ctk.set_default_color_theme("blue")  

# -----------------------------
# CONFIG
# -----------------------------
SEND_URL = "http://127.0.0.1:8000/myapp/PatientRequestDetect/"
FREQ_URL = "http://127.0.0.1:8000/myapp/PatientFrequentRequests/"
SOS_URL = "http://127.0.0.1:8000/myapp/TriggerSOS/"
CHECK_SOS_ACK_URL = "http://127.0.0.1:8000/myapp/CheckSOSAck/"

if len(sys.argv) > 1:
    try:
        PATIENT_ID = int(sys.argv[1])
    except ValueError:
        PATIENT_ID = 1
else:
    PATIENT_ID = 1

# Color scheme (used occasionally where explicit overrides are needed)
SUCCESS_COLOR = "#10b981"
DANGER_COLOR = "#ef4444"
WARNING_COLOR = "#f59e0b"
SEARCH_COLOR = "#8b5cf6"

# -----------------------------
# WEB SEARCH FUNCTION
# -----------------------------
def perform_search():
    query = search_entry.get().strip()
    if not query:
        messagebox.showwarning("Empty Search", "Please enter a search query")
        return

    encoded_query = urllib.parse.quote(query)
    search_url = f"https://www.google.com/search?q={encoded_query}"

    try:
        webbrowser.open(search_url)
        search_btn.configure(fg_color=SUCCESS_COLOR, text="✓ Opened!")
        root.after(2000, lambda: search_btn.configure(fg_color=SEARCH_COLOR, text="🔍 Search"))
        search_entry.focus_set()
    except Exception as e:
        messagebox.showerror("Error", f"Could not open browser:\n{str(e)}")

def search_on_enter(event):
    perform_search()

# -----------------------------
# SEND REQUEST
# -----------------------------
def send_request():
    text = entry.get("1.0", tk.END).strip()
    if not text:
        messagebox.showwarning("Empty Request", "Please enter or select a request")
        return

    try:
        res = requests.post(
            SEND_URL,
            data={'pid': PATIENT_ID, 'request': text},
            timeout=5
        )

        if res.status_code == 200:
            send_btn.configure(fg_color=SUCCESS_COLOR, text="✓ Sent!")
            # Reset button to default CTk blue after 2 seconds by passing empty string or resetting fg_color
            root.after(2000, lambda: send_btn.configure(fg_color=["#3a7ebf", "#1f538d"], text="📤 Send Request"))
            entry.delete("1.0", tk.END)
            load_frequent_requests()
        else:
            messagebox.showerror("Error", "Failed to send request")

    except Exception as e:
        messagebox.showerror("Connection Error", f"Could not connect to server:\n{str(e)}")

# -----------------------------
# SOS EMERGENCY
# -----------------------------
active_sos_id = None
is_sos_ringing = False

def start_sos_sound():
    global is_sos_ringing
    is_sos_ringing = True
    winsound.PlaySound("SystemHand", winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_LOOP)

def stop_sos_sound():
    global is_sos_ringing
    if is_sos_ringing:
        is_sos_ringing = False
        winsound.PlaySound(None, winsound.SND_PURGE)

def trigger_sos():
    global active_sos_id
    if is_sos_ringing:
        return 

    try:
        res = requests.post(SOS_URL, data={'pid': PATIENT_ID}, timeout=5)
        data = res.json()
        if data.get('status') == 'ok':
            active_sos_id = data.get('sos_id')
            start_sos_sound()
            poll_sos_ack()
            sos_btn.configure(fg_color="#991b1b", text="🚨 SOS TRIGGERED! RINGING... 🚨", hover_color="#7f1d1d")
            messagebox.showinfo("SOS Triggered", "Emergency alert sent to caretaker!")
        else:
            messagebox.showerror("Error", "Failed to trigger SOS")
    except Exception as e:
        messagebox.showerror("Connection Error", f"Could not connect to server:\n{str(e)}")

def poll_sos_ack():
    global active_sos_id, is_sos_ringing
    if not is_sos_ringing or not active_sos_id:
        return
        
    try:
        res = requests.post(CHECK_SOS_ACK_URL, data={'sos_id': active_sos_id}, timeout=3)
        data = res.json()
        if data.get('status') == 'ok' and data.get('sos_status') == 'Acknowledged':
            stop_sos_sound()
            active_sos_id = None
            sos_btn.configure(fg_color=DANGER_COLOR, text="🚨 SOS EMERGENCY 🚨", hover_color="#b91c1c")
            messagebox.showinfo("SOS Acknowledged", "Caretaker has acknowledged your SOS. Help is on the way!")
            return 
    except:
        pass 
        
    root.after(2000, poll_sos_ack)


# -----------------------------
# AI SOS TOGGLE (CONFIG WRITER)
# -----------------------------
ai_sos_enabled = True
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "ai_sos_config.json")

def initialize_ai_config():
    global ai_sos_enabled
    if not os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, 'w') as f:
                json.dump({"ai_sos_enabled": True}, f)
        except Exception as e:
            print("Could not create AI SOS config:", e)
    else:
        try:
            with open(CONFIG_PATH, 'r') as f:
                data = json.load(f)
                ai_sos_enabled = data.get("ai_sos_enabled", True)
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
        with open(CONFIG_PATH, 'w') as f:
            json.dump({"ai_sos_enabled": ai_sos_enabled}, f)
    except Exception as e:
        messagebox.showerror("Error", f"Failed to save AI config: {e}")

# -----------------------------
# FREQUENT REQUESTS (CARD STYLE)
# -----------------------------
frequent_requests_data = []
suggestion_cards = []

def load_frequent_requests():
    global frequent_requests_data
    try:
        res = requests.post(FREQ_URL, data={'pid': PATIENT_ID}, timeout=5)
        data = res.json()

        if data['status'] == 'ok' and 'data' in data:
            frequent_requests_data = data['data']
            display_suggestion_cards()
        else:
            frequent_requests_data = []
            display_suggestion_cards()
    except Exception as e:
        frequent_requests_data = [
            {'request': 'I need water'},
            {'request': 'Please help me to the bathroom'},
            {'request': 'I need pain medication'},
            {'request': 'Can I get some food'},
            {'request': 'I need assistance'},
        ]
        display_suggestion_cards()

def display_suggestion_cards():
    for widget in suggestions_frame.winfo_children():
        widget.destroy()

    suggestion_cards.clear()

    for idx, item in enumerate(frequent_requests_data):
        card = create_suggestion_card(suggestions_frame, item['request'], idx)
        card.pack(fill=tk.X, padx=5, pady=5)
        suggestion_cards.append(card)

def create_suggestion_card(parent, text, idx):
    card = ctk.CTkButton(
        parent, 
        text=text, 
        fg_color="#1e293b", 
        text_color="#f1f5f9", 
        hover_color="#3b82f6", 
        font=ctk.CTkFont(size=14),
        anchor="w",
        height=50,
        corner_radius=8,
        command=lambda t=text: on_suggestion_click(t)
    )
    return card

def on_suggestion_click(text):
    entry.delete("1.0", tk.END)
    entry.insert("1.0", text)
    entry.focus()
    send_request()

# -----------------------------
# KEYBOARD FUNCTIONS
# -----------------------------
def get_focused_widget():
    focused = root.focus_get()
    if focused == search_entry._entry: 
        return search_entry._entry
    return entry._textbox 

def key_press(char):
    widget = get_focused_widget()
    if isinstance(widget, tk.Entry):
        widget.insert(tk.INSERT, char)
    elif isinstance(widget, tk.Text):
        widget.insert(tk.INSERT, char)
    widget.see(tk.INSERT)

def backspace():
    widget = get_focused_widget()
    if isinstance(widget, tk.Entry):
        current = widget.get()
        if current:
            widget.delete(len(current)-1, tk.END)
    elif isinstance(widget, tk.Text):
        content = widget.get("1.0", tk.END)
        if len(content) > 1:
            widget.delete("insert-1c")

def clear_text():
    widget = get_focused_widget()
    widget.delete(0, tk.END) if isinstance(widget, tk.Entry) else widget.delete("1.0", tk.END)

# -----------------------------
# UI SETUP
# -----------------------------
root = ctk.CTk()
root.title("Patient Request System")
root.attributes('-fullscreen', True)

def toggle_fullscreen(event=None):
    root.attributes('-fullscreen', False)
    root.geometry("1200x800")

def exit_app():
    root.destroy()

root.bind('<Escape>', toggle_fullscreen)
root.bind('<F11>', lambda e: root.attributes('-fullscreen', not root.attributes('-fullscreen')))

# Main container
main_container = ctk.CTkFrame(root, fg_color="transparent")
main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

# Header
header = ctk.CTkFrame(main_container, fg_color="transparent")
header.pack(fill=tk.X, pady=(0, 20))

# Header left side
header_left = ctk.CTkFrame(header, fg_color="transparent")
header_left.pack(side=tk.LEFT, fill=tk.X, expand=True)

ctk.CTkLabel(header_left, text="🏥 Patient Request System", font=ctk.CTkFont(size=28, weight="bold")).pack(anchor="w")
ctk.CTkLabel(header_left, text="Select a suggestion or type your request below", font=ctk.CTkFont(size=14), text_color="gray").pack(anchor="w", pady=(2, 0))

# Header right side
header_right = ctk.CTkFrame(header, fg_color="transparent")
header_right.pack(side=tk.RIGHT)

# SOS BUTTON IN HEADER
sos_btn = ctk.CTkButton(
    header_right, 
    text="🚨 SOS EMERGENCY 🚨", 
    font=ctk.CTkFont(size=16, weight="bold"),
    fg_color=DANGER_COLOR, 
    hover_color="#b91c1c",
    command=trigger_sos,
    height=40,
    corner_radius=8
)
sos_btn.pack(side=tk.LEFT, padx=(0, 15))

# AI TOGGLE BUTTON
ai_sos_toggle_btn = ctk.CTkButton(
    header_right, 
    text="🤖 AI Auto-SOS: ON", 
    font=ctk.CTkFont(size=14, weight="bold"),
    fg_color=SUCCESS_COLOR,
    hover_color="#059669",
    command=toggle_ai_sos,
    height=40,
    corner_radius=8
)
ai_sos_toggle_btn.pack(side=tk.LEFT, padx=(0, 20))

def minimize_window():
    root.iconify()

def toggle_fullscreen_btn():
    is_fullscreen = root.attributes('-fullscreen')
    root.attributes('-fullscreen', not is_fullscreen)

ctk.CTkButton(header_right, text="—", font=ctk.CTkFont(size=16, weight="bold"), fg_color="#334155", hover_color=WARNING_COLOR, command=minimize_window, width=40, height=40).pack(side=tk.LEFT, padx=3)
ctk.CTkButton(header_right, text="⛶", font=ctk.CTkFont(size=16, weight="bold"), fg_color="#334155", command=toggle_fullscreen_btn, width=40, height=40).pack(side=tk.LEFT, padx=3)
ctk.CTkButton(header_right, text="✕", font=ctk.CTkFont(size=16, weight="bold"), fg_color="#334155", hover_color=DANGER_COLOR, command=exit_app, width=40, height=40).pack(side=tk.LEFT, padx=3)

# Left panel (Text entry + Keyboard + Search)
left_panel = ctk.CTkFrame(main_container, fg_color="transparent")
left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 20))

# ===== WEB SEARCH CARD =====
search_card = ctk.CTkFrame(left_panel, corner_radius=15, fg_color="#1e293b")
search_card.pack(fill=tk.X, pady=(0, 15))

search_inner = ctk.CTkFrame(search_card, fg_color="transparent")
search_inner.pack(fill=tk.BOTH, padx=20, pady=20)

search_header_frame = ctk.CTkFrame(search_inner, fg_color="transparent")
search_header_frame.pack(fill=tk.X, pady=(0, 10))

ctk.CTkLabel(search_header_frame, text="🌐 Web Search", font=ctk.CTkFont(size=14, weight="bold")).pack(side=tk.LEFT)
ctk.CTkLabel(search_header_frame, text="Search anything on Google", font=ctk.CTkFont(size=12), text_color="gray").pack(side=tk.LEFT, padx=(10, 0))

search_entry = ctk.CTkEntry(search_inner, font=ctk.CTkFont(size=16), height=45, corner_radius=8, fg_color="#0f172a", border_width=0)
search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 15))
search_entry.bind('<Return>', search_on_enter)

search_btn = ctk.CTkButton(search_inner, text="🔍 Search", font=ctk.CTkFont(size=14, weight="bold"), fg_color=SEARCH_COLOR, hover_color="#7c3aed", command=perform_search, height=45, corner_radius=8, width=120)
search_btn.pack(side=tk.RIGHT)

# ===== TEXT ENTRY CARD =====
entry_card = ctk.CTkFrame(left_panel, corner_radius=15, fg_color="#1e293b")
entry_card.pack(fill=tk.X, pady=(0, 15))

entry_inner = ctk.CTkFrame(entry_card, fg_color="transparent")
entry_inner.pack(fill=tk.BOTH, padx=20, pady=20)

ctk.CTkLabel(entry_inner, text="Your Request", font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", pady=(0, 10))

entry = ctk.CTkTextbox(entry_inner, font=ctk.CTkFont(size=18), height=100, corner_radius=8, fg_color="#0f172a", border_width=0)
entry.pack(fill=tk.X, pady=(0, 15))

send_btn = ctk.CTkButton(entry_inner, text="📤 Send Request", font=ctk.CTkFont(size=16, weight="bold"), height=45, corner_radius=8, command=send_request)
send_btn.pack(fill=tk.X)

# ===== KEYBOARD CARD =====
keyboard_card = ctk.CTkFrame(left_panel, corner_radius=15, fg_color="#1e293b")
keyboard_card.pack(fill=tk.BOTH, expand=True)

keyboard_inner = ctk.CTkFrame(keyboard_card, fg_color="transparent")
keyboard_inner.pack(fill=tk.BOTH, padx=15, pady=15)

ctk.CTkLabel(keyboard_inner, text="Keyboard", font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", pady=(0, 10))

keyboard_frame = ctk.CTkFrame(keyboard_inner, fg_color="transparent")
keyboard_frame.pack()

keys = [
    ['Q', 'W', 'E', 'R', 'T', 'Y', 'U', 'I', 'O', 'P'],
    ['A', 'S', 'D', 'F', 'G', 'H', 'J', 'K', 'L'],
    ['Z', 'X', 'C', 'V', 'B', 'N', 'M']
]

for row in keys:
    row_frame = ctk.CTkFrame(keyboard_frame, fg_color="transparent")
    row_frame.pack(pady=3)

    for key in row:
        btn = ctk.CTkButton(
            row_frame, text=key, width=50, height=45,
            font=ctk.CTkFont(size=16, weight="bold"),
            fg_color="#334155", corner_radius=8,
            command=lambda k=key: key_press(k.lower())
        )
        btn.pack(side=tk.LEFT, padx=3)

# Special keys row
special_row = ctk.CTkFrame(keyboard_frame, fg_color="transparent")
special_row.pack(pady=3)

ctk.CTkButton(special_row, text='SPACE', width=300, height=45, font=ctk.CTkFont(size=16, weight="bold"), fg_color="#334155", corner_radius=8, command=lambda: key_press(' ')).pack(side=tk.LEFT, padx=3)
ctk.CTkButton(special_row, text='⌫', width=70, height=45, font=ctk.CTkFont(size=16, weight="bold"), fg_color=WARNING_COLOR, hover_color="#d97706", corner_radius=8, command=backspace).pack(side=tk.LEFT, padx=3)
ctk.CTkButton(special_row, text='CLEAR', width=90, height=45, font=ctk.CTkFont(size=14, weight="bold"), fg_color=DANGER_COLOR, hover_color="#dc2626", corner_radius=8, command=clear_text).pack(side=tk.LEFT, padx=3)

# ===== RIGHT PANEL (FREQUENT REQUESTS) =====
right_panel = ctk.CTkFrame(main_container, width=380, corner_radius=15, fg_color="#1e293b")
right_panel.pack(side=tk.RIGHT, fill=tk.Y)
right_panel.pack_propagate(False)

suggestions_inner = ctk.CTkFrame(right_panel, fg_color="transparent")
suggestions_inner.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

ctk.CTkLabel(suggestions_inner, text="✨ Quick Suggestions", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w")
ctk.CTkLabel(suggestions_inner, text="Click any card to use", font=ctk.CTkFont(size=12), text_color="gray").pack(anchor="w", pady=(2, 15))

suggestions_frame = ctk.CTkScrollableFrame(suggestions_inner, fg_color="transparent")
suggestions_frame.pack(fill=tk.BOTH, expand=True)

# Exit button at bottom
exit_btn = ctk.CTkButton(
    root, text="❌ Exit Application", 
    font=ctk.CTkFont(size=14, weight="bold"),
    fg_color=DANGER_COLOR, hover_color="#dc2626", 
    height=45, corner_radius=8,
    command=exit_app
)
exit_btn.pack(side=tk.BOTTOM, pady=(0, 20), padx=20, fill=tk.X)

# Load data and start
initialize_ai_config()
if not ai_sos_enabled:
    ai_sos_toggle_btn.configure(fg_color=WARNING_COLOR, text="🤖 AI Auto-SOS: OFF")

load_frequent_requests()
search_entry.focus_set()
root.mainloop()