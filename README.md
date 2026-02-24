# FacialGuesture V2 Setup Documentation

The project has been successfully restructured to separate the core **Django Backend Server** from the **Assistive Client Applications**. This reduces complexity and allows independent environments.

## Overview of the New Structure
The new project root is `Main_Project/FacialGuesture`. 
Inside, there are two primary systems:
1. **FacialGuesture Server (Backend App)**: Handles databases, care takers, and API endpoints. 
2. **ClientApp (Frontend App)**: Standalone Python desktop applications for the patients.

## 1. Setting Up and Running the Django Backend
This provides the data backbone for the project.

### Step 1: Initialize Backend Environment
1. Open a terminal inside `Main_Project/FacialGuesture`.
2. Delete the old environment logic if starting entirely fresh, or simply create a new virtual environment:
   ```bash
   python -m venv venv
   ```
3. Activate the virtual environment:
   - **Windows PowerShell:** `.\venv\Scripts\Activate.ps1`
   - **Command Prompt:** `.\venv\Scripts\activate.bat`
   - **Mac/Linux:** `source venv/bin/activate`

### Step 2: Install Dependencies
Install the backend dependencies from the root requirements file:
```bash
pip install -r requirements.txt
```

### Step 3: Database Migration
Ensure you have MySQL running locally with user `root` and password `abhi`.
```bash
python manage.py migrate
```

### Step 4: Run the Server
```bash
python manage.py runserver
```
*The backend should now run at http://127.0.0.1:8000! Leave this terminal running.*

---

## 2. Setting Up and Running the Client Applications
The client scripts simulate the actual interactions the patients have with the backend. 
**Note:** These can be run in the *same* virtual environment as the backend or on entirely different machines.

### Step 1: Install Client Dependencies
Open a **new** terminal inside `Main_Project/FacialGuesture`, activate the same virtual environment, and install the client dependencies:
```bash
.\venv\Scripts\Activate.ps1
pip install -r ClientApp/requirements.txt
```

### Step 2: Running the Patient Request GUI (Main Interface)
This is the visual screen where patients make their data requests.
```bash
python ClientApp/patient_request_gui.py
```

### Step 3: Running the Assistive Face Mouse (Control Interface)
This is the webcam program that allows the patient to interact with the GUI using facial gestures. Open a third terminal, activate the environment, and run:
```bash
python ClientApp/face_mouse_control.py
```

> **Controls:** Tilt head to move mouse, Blink twice to click, Open mouth to scroll. Press `ESC` to stop.
