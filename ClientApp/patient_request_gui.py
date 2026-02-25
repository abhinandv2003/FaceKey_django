import sys
import tkinter as tk
from tkinter import messagebox
import requests
import webbrowser
import urllib.parse
import winsound
import threading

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
    # Default fallback for testing
    PATIENT_ID = 1

# Color scheme
BG_COLOR = "#0f172a"
CARD_BG = "#1e293b"
ACCENT_COLOR = "#3b82f6"
ACCENT_HOVER = "#2563eb"
TEXT_COLOR = "#f1f5f9"
SECONDARY_TEXT = "#94a3b8"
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
        search_btn.config(bg=SUCCESS_COLOR, text="✓ Opened!")
        root.after(2000, lambda: search_btn.config(bg=SEARCH_COLOR, text="🔍 Search"))
        # Keep focus on search entry for convenience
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
            send_btn.config(bg=SUCCESS_COLOR, text="✓ Sent!")
            root.after(2000, lambda: send_btn.config(bg=ACCENT_COLOR, text="📤 Send Request"))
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
    # Start sound in async loop
    winsound.PlaySound("SystemHand", winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_LOOP)

def stop_sos_sound():
    global is_sos_ringing
    if is_sos_ringing:
        is_sos_ringing = False
        winsound.PlaySound(None, winsound.SND_PURGE)

def trigger_sos():
    global active_sos_id
    if is_sos_ringing:
        return # already ringing

    try:
        res = requests.post(SOS_URL, data={'pid': PATIENT_ID}, timeout=5)
        data = res.json()
        if data.get('status') == 'ok':
            active_sos_id = data.get('sos_id')
            start_sos_sound()
            poll_sos_ack()
            sos_btn.config(bg="#991b1b", text="🚨 SOS TRIGGERED! RINGING... 🚨")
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
            sos_btn.config(bg=DANGER_COLOR, text="🚨 SOS EMERGENCY 🚨")
            messagebox.showinfo("SOS Acknowledged", "Caretaker has acknowledged your SOS. Help is on the way!")
            return # Stop polling
    except:
        pass # silently ignore polling errors
        
    # Poll again in 2 seconds
    root.after(2000, poll_sos_ack)


# -----------------------------
# AI SOS TOGGLE (CONFIG WRITER)
# -----------------------------
import json
import os

ai_sos_enabled = True
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "ai_sos_config.json")

def initialize_ai_config():
    """Ensure the config file exists on startup with default True."""
    global ai_sos_enabled
    if not os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, 'w') as f:
                json.dump({"ai_sos_enabled": True}, f)
        except Exception as e:
            print("Could not create AI SOS config:", e)
    else:
        # Read the existing config
        try:
            with open(CONFIG_PATH, 'r') as f:
                data = json.load(f)
                ai_sos_enabled = data.get("ai_sos_enabled", True)
        except Exception:
            pass

def toggle_ai_sos():
    """Toggle the background AI SOS monitoring script state via JSON."""
    global ai_sos_enabled
    ai_sos_enabled = not ai_sos_enabled
    
    # Update UI
    if ai_sos_enabled:
        ai_sos_toggle_btn.config(bg=SUCCESS_COLOR, text="🤖 AI Auto-SOS: ON")
    else:
        ai_sos_toggle_btn.config(bg=WARNING_COLOR, text="🤖 AI Auto-SOS: OFF")
        
    # Write to config file for face_mouse_control.py to read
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
            print(f"Loaded {len(frequent_requests_data)} frequent requests")
            display_suggestion_cards()
        else:
            print("No data from server or invalid response")
            frequent_requests_data = []
            display_suggestion_cards()
    except Exception as e:
        print(f"Error loading requests: {e}")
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
    card = tk.Frame(parent, bg=CARD_BG, relief=tk.FLAT, bd=0, cursor="hand2")

    inner = tk.Frame(card, bg=CARD_BG)
    inner.pack(fill=tk.BOTH, expand=True, padx=15, pady=12)

    icon_label = tk.Label(inner, text="💬", font=("Arial", 20),
                          bg=CARD_BG, fg=ACCENT_COLOR)
    icon_label.pack(side=tk.LEFT, padx=(0, 10))

    text_label = tk.Label(inner, text=text, font=("Arial", 14),
                          bg=CARD_BG, fg=TEXT_COLOR, anchor="w", justify=tk.LEFT)
    text_label.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    arrow_label = tk.Label(inner, text="→", font=("Arial", 16, "bold"),
                           bg=CARD_BG, fg=SECONDARY_TEXT)
    arrow_label.pack(side=tk.RIGHT)

    def on_enter(e):
        card.config(bg=ACCENT_COLOR)
        inner.config(bg=ACCENT_COLOR)
        icon_label.config(bg=ACCENT_COLOR, fg="white")
        text_label.config(bg=ACCENT_COLOR, fg="white")
        arrow_label.config(bg=ACCENT_COLOR, fg="white")

    def on_leave(e):
        card.config(bg=CARD_BG)
        inner.config(bg=CARD_BG)
        icon_label.config(bg=CARD_BG, fg=ACCENT_COLOR)
        text_label.config(bg=CARD_BG, fg=TEXT_COLOR)
        arrow_label.config(bg=CARD_BG, fg=SECONDARY_TEXT)

    def on_click(e):
        entry.delete("1.0", tk.END)
        entry.insert("1.0", text)
        entry.focus()
        send_request()

    for widget in [card, inner, icon_label, text_label, arrow_label]:
        widget.bind("<Enter>", on_enter)
        widget.bind("<Leave>", on_leave)
        widget.bind("<Button-1>", on_click)

    return card


# -----------------------------
# KEYBOARD FUNCTIONS (FIXED)
# -----------------------------
def get_focused_widget():
    """Return the currently focused widget (either search_entry or entry)"""
    focused = root.focus_get()
    if focused in (search_entry, entry):
        return focused
    return entry  # fallback to request field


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
root = tk.Tk()
root.title("Patient Request System")
root.attributes('-fullscreen', True)
root.config(bg=BG_COLOR)


def toggle_fullscreen(event=None):
    root.attributes('-fullscreen', False)
    root.geometry("1200x800")


def exit_app():
    root.destroy()


root.bind('<Escape>', toggle_fullscreen)
root.bind('<F11>', lambda e: root.attributes('-fullscreen', not root.attributes('-fullscreen')))

# Main container
main_container = tk.Frame(root, bg=BG_COLOR)
main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

# Header
header = tk.Frame(main_container, bg=BG_COLOR)
header.pack(fill=tk.X, pady=(0, 20))

# Header left side
header_left = tk.Frame(header, bg=BG_COLOR)
header_left.pack(side=tk.LEFT, fill=tk.X, expand=True)

tk.Label(header_left, text="🏥 Patient Request System",
         font=("Arial", 24, "bold"), bg=BG_COLOR, fg=TEXT_COLOR).pack(anchor="w")
tk.Label(header_left, text="Select a suggestion or type your request below",
         font=("Arial", 12), bg=BG_COLOR, fg=SECONDARY_TEXT).pack(anchor="w", pady=(5, 0))

# Header right side - Window controls
header_right = tk.Frame(header, bg=BG_COLOR)
header_right.pack(side=tk.RIGHT)


# SOS BUTTON IN HEADER
sos_btn = tk.Button(header_right, text="🚨 SOS EMERGENCY 🚨", font=("Arial", 16, "bold"),
                    bg=DANGER_COLOR, fg="white", relief=tk.FLAT, bd=0,
                    cursor="hand2", activebackground="#991b1b",
                    activeforeground="white", command=trigger_sos,
                    pady=8, padx=20)
sos_btn.pack(side=tk.LEFT, padx=(0, 20))

# AI TOGGLE BUTTON
ai_sos_toggle_btn = tk.Button(header_right, text="🤖 AI Auto-SOS: ON", font=("Arial", 14, "bold"),
                    bg=SUCCESS_COLOR, fg="white", relief=tk.FLAT, bd=0,
                    cursor="hand2", activebackground="#059669",
                    activeforeground="white", command=toggle_ai_sos,
                    pady=8, padx=10)
ai_sos_toggle_btn.pack(side=tk.LEFT, padx=(0, 20))



def minimize_window():
    root.iconify()


def toggle_fullscreen_btn():
    is_fullscreen = root.attributes('-fullscreen')
    root.attributes('-fullscreen', not is_fullscreen)


minimize_btn = tk.Button(header_right, text="—", font=("Arial", 16, "bold"),
                         bg="#334155", fg=TEXT_COLOR, relief=tk.FLAT, bd=0,
                         cursor="hand2", activebackground=WARNING_COLOR,
                         activeforeground="white", command=minimize_window,
                         width=3, height=1)
minimize_btn.pack(side=tk.LEFT, padx=2)

fullscreen_btn = tk.Button(header_right, text="⛶", font=("Arial", 14, "bold"),
                           bg="#334155", fg=TEXT_COLOR, relief=tk.FLAT, bd=0,
                           cursor="hand2", activebackground=ACCENT_COLOR,
                           activeforeground="white", command=toggle_fullscreen_btn,
                           width=3, height=1)
fullscreen_btn.pack(side=tk.LEFT, padx=2)

close_btn = tk.Button(header_right, text="✕", font=("Arial", 16, "bold"),
                      bg="#334155", fg=TEXT_COLOR, relief=tk.FLAT, bd=0,
                      cursor="hand2", activebackground=DANGER_COLOR,
                      activeforeground="white", command=exit_app,
                      width=3, height=1)
close_btn.pack(side=tk.LEFT, padx=2)

# Left panel (Text entry + Keyboard + Search)
left_panel = tk.Frame(main_container, bg=BG_COLOR)
left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 15))

# ===== WEB SEARCH CARD (NEW) =====
search_card = tk.Frame(left_panel, bg=CARD_BG, relief=tk.FLAT, bd=0)
search_card.pack(fill=tk.X, pady=(0, 15))

search_inner = tk.Frame(search_card, bg=CARD_BG)
search_inner.pack(fill=tk.BOTH, padx=20, pady=20)

search_header_frame = tk.Frame(search_inner, bg=CARD_BG)
search_header_frame.pack(fill=tk.X, pady=(0, 10))

tk.Label(search_header_frame, text="🌐 Web Search", font=("Arial", 12, "bold"),
         bg=CARD_BG, fg=TEXT_COLOR, anchor="w").pack(side=tk.LEFT)

tk.Label(search_header_frame, text="Search anything on Google",
         font=("Arial", 9), bg=CARD_BG, fg=SECONDARY_TEXT, anchor="w").pack(side=tk.LEFT, padx=(10, 0))

search_input_frame = tk.Frame(search_inner, bg="#0f172a", relief=tk.FLAT, bd=0)
search_input_frame.pack(fill=tk.X, pady=(0, 10))

search_entry = tk.Entry(search_input_frame, font=("Arial", 14),
                        bg="#0f172a", fg=TEXT_COLOR, insertbackground=TEXT_COLOR,
                        relief=tk.FLAT, bd=0)
search_entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=15, pady=10)
search_entry.bind('<Return>', search_on_enter)

search_btn = tk.Button(search_inner, text="🔍 Search", font=("Arial", 14, "bold"),
                       bg=SEARCH_COLOR, fg="white", relief=tk.FLAT, bd=0,
                       cursor="hand2", activebackground="#7c3aed",
                       activeforeground="white", command=perform_search, pady=10)
search_btn.pack(fill=tk.X)

# Text entry card
entry_card = tk.Frame(left_panel, bg=CARD_BG, relief=tk.FLAT, bd=0)
entry_card.pack(fill=tk.X, pady=(0, 15))

entry_inner = tk.Frame(entry_card, bg=CARD_BG)
entry_inner.pack(fill=tk.BOTH, padx=20, pady=20)

tk.Label(entry_inner, text="Your Request", font=("Arial", 12, "bold"),
         bg=CARD_BG, fg=TEXT_COLOR, anchor="w").pack(fill=tk.X, pady=(0, 10))

entry = tk.Text(entry_inner, font=("Arial", 16), height=4, wrap=tk.WORD,
                bg="#0f172a", fg=TEXT_COLOR, insertbackground=TEXT_COLOR,
                relief=tk.FLAT, bd=0, padx=15, pady=12)
entry.pack(fill=tk.BOTH, expand=True)

send_btn = tk.Button(entry_inner, text="📤 Send Request", font=("Arial", 16, "bold"),
                     bg=ACCENT_COLOR, fg="white", relief=tk.FLAT, bd=0,
                     cursor="hand2", activebackground=ACCENT_HOVER,
                     activeforeground="white", command=send_request, pady=12)
send_btn.pack(fill=tk.X, pady=(15, 0))

# Keyboard card
keyboard_card = tk.Frame(left_panel, bg=CARD_BG, relief=tk.FLAT, bd=0)
keyboard_card.pack(fill=tk.BOTH, expand=True)

keyboard_inner = tk.Frame(keyboard_card, bg=CARD_BG)
keyboard_inner.pack(fill=tk.BOTH, padx=15, pady=15)

tk.Label(keyboard_inner, text="Keyboard", font=("Arial", 12, "bold"),
         bg=CARD_BG, fg=TEXT_COLOR, anchor="w").pack(fill=tk.X, pady=(0, 10))

keyboard_frame = tk.Frame(keyboard_inner, bg=CARD_BG)
keyboard_frame.pack()

keys = [
    ['Q', 'W', 'E', 'R', 'T', 'Y', 'U', 'I', 'O', 'P'],
    ['A', 'S', 'D', 'F', 'G', 'H', 'J', 'K', 'L'],
    ['Z', 'X', 'C', 'V', 'B', 'N', 'M']
]

for row in keys:
    row_frame = tk.Frame(keyboard_frame, bg=CARD_BG)
    row_frame.pack(pady=2)

    for key in row:
        btn = tk.Button(
            row_frame, text=key, width=5, height=2,
            font=("Arial", 12, "bold"),
            bg="#334155", fg=TEXT_COLOR, relief=tk.FLAT, bd=0,
            cursor="hand2", activebackground=ACCENT_COLOR,
            activeforeground="white",
            command=lambda k=key: key_press(k.lower())
        )
        btn.pack(side=tk.LEFT, padx=2)

# Special keys row
special_row = tk.Frame(keyboard_frame, bg=CARD_BG)
special_row.pack(pady=2)

tk.Button(
    special_row, text='SPACE', width=30, height=2,
    font=("Arial", 12, "bold"),
    bg="#334155", fg=TEXT_COLOR, relief=tk.FLAT, bd=0,
    cursor="hand2", activebackground=ACCENT_COLOR,
    activeforeground="white",
    command=lambda: key_press(' ')
).pack(side=tk.LEFT, padx=2)

tk.Button(
    special_row, text='⌫', width=8, height=2,
    font=("Arial", 12, "bold"),
    bg=WARNING_COLOR, fg="white", relief=tk.FLAT, bd=0,
    cursor="hand2", activebackground="#d97706",
    activeforeground="white",
    command=backspace
).pack(side=tk.LEFT, padx=2)

tk.Button(
    special_row, text='CLEAR', width=10, height=2,
    font=("Arial", 12, "bold"),
    bg=DANGER_COLOR, fg="white", relief=tk.FLAT, bd=0,
    cursor="hand2", activebackground="#dc2626",
    activeforeground="white",
    command=clear_text
).pack(side=tk.LEFT, padx=2)

# Right panel (Frequent requests)
right_panel = tk.Frame(main_container, bg=BG_COLOR, width=450)
right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
right_panel.pack_propagate(False)

# Suggestions header
suggestions_header = tk.Frame(right_panel, bg=BG_COLOR)
suggestions_header.pack(fill=tk.X, pady=(0, 15))

tk.Label(suggestions_header, text="✨ Quick Suggestions",
         font=("Arial", 16, "bold"), bg=BG_COLOR, fg=TEXT_COLOR).pack(anchor="w")
tk.Label(suggestions_header, text="Click any card to use",
         font=("Arial", 10), bg=BG_COLOR, fg=SECONDARY_TEXT).pack(anchor="w", pady=(2, 0))

# Scrollable suggestions area
suggestions_canvas = tk.Canvas(right_panel, bg=BG_COLOR, highlightthickness=0, bd=0)
suggestions_scrollbar = tk.Scrollbar(right_panel, orient="vertical",
                                     command=suggestions_canvas.yview,
                                     bg=CARD_BG, troughcolor=BG_COLOR)
suggestions_frame = tk.Frame(suggestions_canvas, bg=BG_COLOR)


def on_frame_configure(event):
    suggestions_canvas.configure(scrollregion=suggestions_canvas.bbox("all"))


suggestions_frame.bind("<Configure>", on_frame_configure)

canvas_window = suggestions_canvas.create_window((0, 0), window=suggestions_frame, anchor="nw")


def on_canvas_configure(event):
    suggestions_canvas.itemconfig(canvas_window, width=event.width)


suggestions_canvas.bind("<Configure>", on_canvas_configure)
suggestions_canvas.configure(yscrollcommand=suggestions_scrollbar.set)

suggestions_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
suggestions_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

# Exit button at bottom
exit_btn = tk.Button(root, text="❌ Exit Application", font=("Arial", 12, "bold"),
                     bg=DANGER_COLOR, fg="white", relief=tk.FLAT, bd=0,
                     cursor="hand2", activebackground="#dc2626",
                     activeforeground="white", command=exit_app,
                     pady=10, padx=20)
exit_btn.pack(side=tk.BOTTOM, pady=(10, 20))

# Load data and start
initialize_ai_config()
if not ai_sos_enabled:
    ai_sos_toggle_btn.config(bg=WARNING_COLOR, text="🤖 AI Auto-SOS: OFF")

load_frequent_requests()
search_entry.focus_set()  # Start with search field focused if preferred, or change to entry.focus()
root.mainloop()