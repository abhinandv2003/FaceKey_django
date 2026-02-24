# FacialGesture System: Comprehensive Project Overview

This document provides a detailed breakdown of your final year project, designed to help you confidently explain the architecture, implementation, and code flow during your viva evaluation.

---

## 1. Overall Project Overview

### The Objective and Purpose
The goal of the **FacialGesture** system is to provide an assistive technology platform for patients with severe motor disabilities. It enables them to communicate their needs (like asking for water or assistance) to their assigned caretakers using only facial movements. 

The project bridges the gap between advanced computer vision (for accessibility) and traditional web-based healthcare management systems. It provides a complete administrative backend for caretakers and a specialized, hands-free frontend GUI for patients.

### Hardware & Software Architecture 
The project utilizes a distinct **Client-Server Architecture**:
*   **The Backend Server (Django, MySQL):** Acts as the central hub. It stores user profiles, manages the relationships between caretakers and patients, stores tutorial videos, handles authentications, and logs all incoming patient requests using a relational MySQL database. 
*   **The Client Frontend (Python Desktop Apps):** 
    *   `patient_request_gui.py`: A Tkinter-based graphical user interface (GUI) that runs on the patient's local machine. It allows them to view quick suggestions or type custom text.
    *   `face_mouse_control.py`: The core assistive script. It uses AI (MediaPipe) to track the user's face via a webcam and maps those movements directly to the computer's mouse pointer, allowing hands-free control of the `patient_request_gui`.

### How the Components Interact
1. **Input:** The patient moves their head, blinks, or opens their mouth. 
2. **Processing:** The `face_mouse_control.py` script captures the webcam feed, processes the facial landmarks, and translates them into OS-level mouse movements and clicks.
3. **Execution:** The patient uses this "face mouse" to click on a request in the `patient_request_gui.py` application.
4. **Transmission:** The GUI application packages the request and sends it via an HTTP POST request to the Django Backend (`/myapp/PatientRequestDetect/`).
5. **Storage & Review:** The Django backend receives the data, logs it into the `PatientRequest` MySQL database table, and makes it visible to the patient's assigned caretaker on their dashboard.

---

## 2. Working of the Entire Project (Start to Finish)

1. **System Initialization:** The caretaker logs into the web platform and manages their profile and assigned patients.
2. **Client Startup:** The patient's desktop is set up with both the `patient_request_gui` and the `face_mouse_control` applications running. 
3. **Calibration:** When `face_mouse_control` starts, the patient holds their head still for a few seconds to establish a "neutral" center point.
4. **Interaction:** 
   * The patient turns their head Left/Right or Up/Down. The mouse cursor moves proportionally to the distance from the neutral point.
   * The patient double-blinks quickly. The AI detects the eye aspect ratio dropping below a strict threshold twice within a time limit, triggering a mouse click.
   * The patient opens their mouth. The AI detects the mouth aspect ratio increasing, switching the head-movement from "Mouse Pointer Mode" to "Scroll Mode".
5. **Request Submission:** The patient clicks "I need water" on the GUI. 
6. **Data Flow:**
   * The Tkinter button triggers the `send_request()` function.
   * A REST API `POST` request is fired to the Django Server endpoint URL (`http://127.0.0.1:8000/myapp/PatientRequestDetect/`).
   * `views.PatientRequestDetect` receives the text, fetches the Patient from the database, creates a new `PatientRequest` row, marks it as "pending", and saves it.
7. **Resolution:** The Caretaker logs into their Flutter app or Web View, sees the pending request, addresses the patient's need, and marks the request as "Resolved" (which updates the database via `views.UpdatePatientRequest`). 

---

## 3. Features of the Project

*   **Assistive Face Mouse Control:** Uses MediaPipe Face Mesh to provide a highly tunable, hands-free computer control system. It features dead-zones (to prevent jitter) and motion smoothing (for accuracy).
*   **Intelligent Patient UI:** A fullscreen, high-contrast, card-based interface built in Tkinter that is optimized for easy clicking. It dynamically pulls the top 5 most "Frequent Requests" from the backend database to save the patient time.
*   **Web Integration & Search:** The UI features a built-in search bar that encodes queries and opens the default web browser, giving the patient access to the internet.
*   **Caretaker Management System:** A complete administrative suite where admins can accept/reject caretaker applications, and caretakers can update their profiles, ask doubts, and submit feedback.
*   **Patient Database:** Complete CRUD (Create, Read, Update, Delete) operations for managing patient profiles assigned to specific caretakers.
*   **Tutorial Video Hosting:** Admins can upload video tutorials (saved in the `/media` folder) that caretakers can view to learn how to use the system or care for patients.

---

## 4. File-Level and Module-Level Explanation

### The Backend (Django `myapp` module)
*   **`models.py`:** The blueprint of the database. It defines `CareTakerTable`, `PatientTable`, `PatientRequest`, `TutorialTable`, `ComplaintTable`, `DoubtTable`, and `FeedbackTable`. Relational foreign keys heavily tie everything back to a specific CareTaker.
*   **`views.py`:** The brain of the server. It contains all the logic. It's split into two types of functions:
    *   *HTML Renderers:* Functions like `AdminHome` or `AdminViewComplaints` fetch data and return it injected into HTML templates for web viewing.
    *   *JSON API Endpoints:* Functions like `CareTakerRegistration` or `PatientRequestDetect` are built to serve external apps (like the Flutter app or your Python Tkinter GUI). They accept POST data and return dictionary `JsonResponse` data.
*   **`urls.py`:** Maps URLs like `/myapp/LoginScreen/` to the specific python functions inside `views.py`.

### The Frontend (ClientApp)
*   **`face_mouse_control.py`:** Creates an OpenCV video capture loop. Every frame, it processes the image using `mediapipe.solutions.face_mesh` to find 468 3D facial landmarks. It calculates the math (Aspect Ratios) for the eyes and mouth to trigger `pyautogui` clicks and scrolls.
*   **`patient_request_gui.py`:** Uses `tkinter` to draw the screen elements. Uses the `requests` library to fetch frequent requests on startup, and to send new requests to the server on button clicks.

---

## 5. Specific Clarification: `camera_service.py` & `django_video_stream.py`

During your evaluation, examiners will likely ask about these two files. **It is highly important that you explain that these are experimental/support modules meant for sharing the camera over the local network via a web browser.**

### The Purpose
Normally, OpenCV (which captures webcam video) "locks" the camera hardware. If your Python Face Mouse script is using the webcam, no other program can use it. 
These two files were written to allow the Django website to broadcast the patient's webcam feed directly to an HTML webpage so a caretaker could check in on them *remotely* over the network. 

### How They Work Internally
*   **`camera_service.py`**: This is implemented as a **Thread-Safe Singleton Pattern**. 
    *   *Singleton:* Ensures that no matter how many people load the webpage, only *one* instance of the camera is opened in the background. 
    *   *Background Thread:* It spins up a `threading.Thread` that continuously reads frames from the camera into memory (`self.frame`), separating the camera hardware from the web requests.
*   **`django_video_stream.py`**: This ties the camera to the web. 
    *   It contains a python generator function `gen_frames()` that takes the latest image from the camera, compresses it into a JPEG, and yields it as a stream of bytes.
    *   The function `video_feed` wraps this stream in a specialized Django response (`StreamingHttpResponse` using a `multipart/x-mixed-replace` boundary). This tells the web browser "Keep this connection open, I am going to constantly replace the image you are seeing with a new one," which essentially creates a live video player without needing complex video codecs. 

### Are They Essential for Core Functionality?
**No, they are not strictly essential for the core "Assistive Request" workflow.** 
The main functionality relies on the desktop `face_mouse_control.py` interacting with the desktop `patient_request_gui.py`. 
These video streaming files represent an advanced, supplementary feature (remote video monitoring) built into the backend, but your Tkinter patient GUI does not rely on them to function.
