# import cv2
# import mediapipe as mp
# import pyautogui
# import time
#
#
# def safe_move(x, y):
#     """Ensure cursor stays within screen boundaries"""
#     x = max(10, min(screen_w - 10, x))
#     y = max(10, min(screen_h - 10, y))
#     pyautogui.moveTo(x, y, _pause=False)
#
#
# # Screen size
# screen_w, screen_h = pyautogui.size()
# pyautogui.FAILSAFE = True  # Move mouse to corner to stop
#
# mp_face_mesh = mp.solutions.face_mesh
# mp_draw = mp.solutions.drawing_utils
#
# face_mesh = mp_face_mesh.FaceMesh(
#     refine_landmarks=True,
#     max_num_faces=1,
#     min_detection_confidence=0.7,
#     min_tracking_confidence=0.7
# )
#
# cap = cv2.VideoCapture(0)
# cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
# cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
#
# # ========== TUNABLE SETTINGS ==========
# HEAD_DEAD_ZONE = 0.015  # Ignore small movements (prevent jitter)
# HEAD_SENSITIVITY = 25  # Cursor speed multiplier
# MAX_SPEED = 40  # Maximum pixels per frame
#
# # Double blink settings
# EYE_BLINK_THRESHOLD = 0.018  # Eye aspect ratio threshold (adjusted for better detection)
# DOUBLE_BLINK_TIME_WINDOW = 0.6  # Time window to complete 2 blinks (seconds)
# MIN_BLINK_DURATION = 0.05  # Minimum time eye must be closed (seconds)
# MAX_BLINK_DURATION = 0.4  # Maximum time eye must be closed (seconds)
# CLICK_COOLDOWN = 0.8  # Seconds between clicks
#
# # Mouth settings (for scrolling)
# MOUTH_OPEN_THRESHOLD = 0.03  # How open mouth needs to be for scroll
# SCROLL_SPEED = 30  # Scroll amount per frame
#
# # Smoothing
# SMOOTHING_FACTOR = 0.3  # Lower = smoother but slower response
# # ======================================
#
# # State variables
# neutral_nose_x = None
# neutral_nose_y = None
#
# # Smoothing
# smooth_x = 0
# smooth_y = 0
#
# # Double blink detection state
# blink_times = []  # Store timestamps of blinks
# last_click_time = 0
# eyes_currently_closed = False
# eye_close_start_time = None
#
#
# def get_eye_aspect_ratio(eye_landmarks):
#     """Calculate vertical eye opening ratio"""
#     vertical = abs(eye_landmarks[0][1] - eye_landmarks[1][1])
#     return vertical
#
#
# def get_mouth_aspect_ratio(mouth_landmarks):
#     """Calculate mouth opening ratio"""
#     vertical = abs(mouth_landmarks[0][1] - mouth_landmarks[1][1])
#     return vertical
#
#
# def detect_double_blink(both_eyes_closed, current_time):
#     """Detect when both eyes blink twice in quick succession"""
#     global eyes_currently_closed, eye_close_start_time, blink_times, last_click_time
#
#     # Detect transition from open to closed
#     if both_eyes_closed and not eyes_currently_closed:
#         eyes_currently_closed = True
#         eye_close_start_time = current_time
#
#     # Detect transition from closed to open (blink completed)
#     elif not both_eyes_closed and eyes_currently_closed:
#         eyes_currently_closed = False
#
#         if eye_close_start_time is not None:
#             blink_duration = current_time - eye_close_start_time
#
#             # Only count as valid blink if duration is within range
#             if MIN_BLINK_DURATION <= blink_duration <= MAX_BLINK_DURATION:
#                 blink_times.append(current_time)
#
#                 # Clean up old blinks outside time window
#                 blink_times[:] = [t for t in blink_times if current_time - t <= DOUBLE_BLINK_TIME_WINDOW]
#
#                 # Check if we have 2 blinks within the time window
#                 if len(blink_times) >= 2:
#                     time_between_blinks = blink_times[-1] - blink_times[-2]
#
#                     if time_between_blinks <= DOUBLE_BLINK_TIME_WINDOW:
#                         # Check cooldown period
#                         if current_time - last_click_time > CLICK_COOLDOWN:
#                             blink_times.clear()  # Reset after successful click
#                             last_click_time = current_time
#                             return True
#
#     return False
#
#
# print("🎮 Assistive Face Mouse Control")
# print("=" * 50)
# print("Controls:")
# print("  • Tilt head to move cursor")
# print("  • BLINK BOTH EYES TWICE QUICKLY to CLICK")
# print("  • Open MOUTH + tilt head to SCROLL")
# print("  • Press ESC to exit")
# print("=" * 50)
# print("\n⏳ Calibrating... Keep your head straight!\n")
#
# calibration_frames = 30
# frame_count = 0
#
# while True:
#     ret, frame = cap.read()
#     if not ret:
#         break
#
#     frame = cv2.flip(frame, 1)
#     rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
#     results = face_mesh.process(rgb)
#
#     status_text = "No face detected"
#     status_color = (0, 0, 255)
#
#     if results.multi_face_landmarks:
#         face = results.multi_face_landmarks[0]
#         lm = face.landmark
#
#         # Draw face mesh
#         mp_draw.draw_landmarks(
#             frame,
#             face,
#             mp_face_mesh.FACEMESH_TESSELATION,
#             mp_draw.DrawingSpec(color=(0, 255, 0), thickness=1, circle_radius=1),
#             mp_draw.DrawingSpec(color=(0, 100, 0), thickness=1)
#         )
#
#         # Get nose tip for head tracking
#         nose = lm[1]
#
#         # Calibration phase
#         if neutral_nose_x is None:
#             if frame_count < calibration_frames:
#                 frame_count += 1
#                 status_text = f"Calibrating... {frame_count}/{calibration_frames}"
#                 status_color = (255, 165, 0)
#             else:
#                 neutral_nose_x = nose.x
#                 neutral_nose_y = nose.y
#                 print("✅ Calibration complete! You can now use the controls.\n")
#
#         else:
#             # Calculate head displacement from neutral position
#             dx = nose.x - neutral_nose_x
#             dy = nose.y - neutral_nose_y
#
#             # Apply dead zone (prevent jitter)
#             if abs(dx) < HEAD_DEAD_ZONE:
#                 dx = 0
#             if abs(dy) < HEAD_DEAD_ZONE:
#                 dy = 0
#
#             # Calculate movement with acceleration
#             move_x = dx * HEAD_SENSITIVITY
#             move_y = dy * HEAD_SENSITIVITY
#
#             # Clamp to max speed
#             move_x = max(-MAX_SPEED, min(MAX_SPEED, move_x))
#             move_y = max(-MAX_SPEED, min(MAX_SPEED, move_y))
#
#             # Smooth the movement
#             smooth_x = smooth_x * (1 - SMOOTHING_FACTOR) + move_x * SMOOTHING_FACTOR
#             smooth_y = smooth_y * (1 - SMOOTHING_FACTOR) + move_y * SMOOTHING_FACTOR
#
#             # Get mouth opening for scroll mode
#             mouth_top = lm[13]
#             mouth_bottom = lm[14]
#             mouth_ratio = get_mouth_aspect_ratio([(mouth_top.x, mouth_top.y),
#                                                   (mouth_bottom.x, mouth_bottom.y)])
#
#             is_mouth_open = mouth_ratio > MOUTH_OPEN_THRESHOLD
#
#             # SCROLL MODE: Mouth open
#             if is_mouth_open:
#                 status_text = "SCROLL MODE"
#                 status_color = (255, 0, 255)
#
#                 # Scroll based on vertical head tilt
#                 if abs(dy) > HEAD_DEAD_ZONE:
#                     scroll_amount = int(-dy * SCROLL_SPEED)
#                     pyautogui.scroll(scroll_amount)
#
#             # CURSOR MODE: Mouth closed
#             else:
#                 if abs(smooth_x) > 0.1 or abs(smooth_y) > 0.1:
#                     curr_x, curr_y = pyautogui.position()
#                     new_x = curr_x + int(smooth_x)
#                     new_y = curr_y + int(smooth_y)
#                     safe_move(new_x, new_y)
#                     status_text = "Moving cursor"
#                     status_color = (0, 255, 0)
#                 else:
#                     status_text = "Ready"
#                     status_color = (0, 255, 0)
#
#             # EYE BLINK DETECTION
#             # Left eye landmarks
#             left_top = lm[159]
#             left_bottom = lm[145]
#             left_ratio = get_eye_aspect_ratio([(left_top.x, left_top.y),
#                                                (left_bottom.x, left_bottom.y)])
#
#             # Right eye landmarks
#             right_top = lm[386]
#             right_bottom = lm[374]
#             right_ratio = get_eye_aspect_ratio([(right_top.x, right_top.y),
#                                                 (right_bottom.x, right_bottom.y)])
#
#             # Check if both eyes are closed
#             both_eyes_closed = (left_ratio < EYE_BLINK_THRESHOLD and
#                                 right_ratio < EYE_BLINK_THRESHOLD)
#
#             # Detect double blink
#             now = time.time()
#             if detect_double_blink(both_eyes_closed, now):
#                 pyautogui.click()
#                 status_text = "CLICK!"
#                 status_color = (0, 255, 255)
#                 print("👁️👁️ Double blink detected - CLICK!")
#
#             # Show blink count indicator
#             blink_count = len(blink_times)
#             if blink_count > 0:
#                 cv2.putText(frame, f"Blinks: {blink_count}/2", (10, 90),
#                             cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)
#
#             # Debug display (optional - shows eye ratios)
#             cv2.putText(frame, f"L: {left_ratio:.4f} R: {right_ratio:.4f}", (10, 60),
#                         cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
#
#             # Show eye status
#             eye_status = "CLOSED" if both_eyes_closed else "OPEN"
#             cv2.putText(frame, f"Eyes: {eye_status}", (10, 120),
#                         cv2.FONT_HERSHEY_SIMPLEX, 0.6,
#                         (0, 0, 255) if both_eyes_closed else (0, 255, 0), 2)
#
#     # Display status
#     cv2.putText(frame, status_text, (10, 30),
#                 cv2.FONT_HERSHEY_SIMPLEX, 0.8, status_color, 2)
#
#     # Display controls reminder
#     cv2.putText(frame, "ESC to exit | Blink both eyes 2x fast to click",
#                 (10, frame.shape[0] - 10),
#                 cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
#
#     cv2.imshow("Assistive Face Mouse Control", frame)
#
#     if cv2.waitKey(1) & 0xFF == 27:  # ESC key
#         break
#
# cap.release()
# cv2.destroyAllWindows()
# print("\n👋 Face mouse control stopped.")

import sys
import cv2
import mediapipe as mp
import pyautogui
import time
import requests
import threading
import math
import os
import json
import queue

try:
    from deepface import DeepFace
    HAS_DEEPFACE = True
except ImportError:
    print("⚠️ DeepFace not found. Facial Pain Detection will be disabled.")
    HAS_DEEPFACE = False

if len(sys.argv) > 1:
    try:
        PATIENT_ID = int(sys.argv[1])
    except ValueError:
        PATIENT_ID = 1
else:
    PATIENT_ID = 1


def safe_move(x, y):
    """Ensure cursor stays within screen boundaries"""
    x = max(10, min(screen_w - 10, x))
    y = max(10, min(screen_h - 10, y))
    pyautogui.moveTo(x, y, _pause=False)

# ==========================================
# AI AUTO-SOS Configuration & State
# ==========================================
SOS_URL = "http://127.0.0.1:8000/myapp/TriggerSOS/"
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "ai_sos_config.json")
SOS_COOLDOWN = 60.0  # Seconds between automated SOS triggers
last_auto_sos_time = 0

# 1. Fall Detection
FALL_TIME_THRESHOLD = 20.0  # Seconds of no face detected
face_absence_start = None

# 2. Respiratory Distress (Choking)
CHOKING_TIME_THRESHOLD = 3.5 # Seconds mouth is wide open continuously
CHOKING_MOUTH_THRESHOLD = 0.10  # 0.10+ represents a very wide open jaw (gasping)
mouth_open_start = None

# 3. Seizure Detection
seizure_history = []  # Store (timestamp, instantaneous distance)
SEIZURE_DISTANCE_THRESHOLD = 3.0  # Total normalized distance traveled in 3 seconds
SEIZURE_TIME_WINDOW = 3.0  # Analyze last 3 seconds
prev_nose_x = None
prev_nose_y = None

# 4. Pain Detection (DeepFace)
PAIN_TIME_THRESHOLD = 6.0 # Seconds - Increased to prevent false positives when concentrating
pain_start = None
emotion_queue = queue.Queue(maxsize=1) # Send 1 frame at a time to thread
current_emotion = "neutral"

def is_ai_sos_enabled():
    """Read toggle state from GUI config file."""
    if not os.path.exists(CONFIG_PATH):
        return True
    try:
        with open(CONFIG_PATH, 'r') as f:
            data = json.load(f)
            return data.get("ai_sos_enabled", True)
    except Exception:
        return True

def trigger_auto_sos(reason):
    """Background thread function to hit the Django SOS API."""
    global last_auto_sos_time
    now = time.time()
    if now - last_auto_sos_time < SOS_COOLDOWN:
        return # Skip if on cooldown
        
    print(f"\n🚨🚨 AI AUTO-SOS TRIGGERED: {reason} 🚨🚨")
    last_auto_sos_time = now
    
    def post_req():
        try:
            requests.post(SOS_URL, data={'pid': PATIENT_ID, 'reason': reason}, timeout=5)
            # We trigger the alarm locally too
            import winsound
            winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
        except Exception as e:
            print(f"Failed to send Auto-SOS: {e}")
            
    threading.Thread(target=post_req, daemon=True).start()

def emotion_worker():
    """Background thread to process face emotions using DeepFace."""
    global current_emotion
    while True:
        try:
            frame = emotion_queue.get() 
            if frame is None:
                break
            # analyze emotion without displaying
            results = DeepFace.analyze(frame, actions=['emotion'], enforce_detection=False, silent=True)
            if isinstance(results, list) and len(results) > 0:
                current_emotion = results[0]['dominant_emotion']
            else:
                current_emotion = "neutral"
        except Exception:
            current_emotion = "neutral"

if HAS_DEEPFACE:
    threading.Thread(target=emotion_worker, daemon=True).start()
# ==========================================


# Screen size
screen_w, screen_h = pyautogui.size()
pyautogui.FAILSAFE = False  # Disable fail-safe as face mouse can naturally hit corners

mp_face_mesh = mp.solutions.face_mesh
mp_draw = mp.solutions.drawing_utils

face_mesh = mp_face_mesh.FaceMesh(
    refine_landmarks=True,
    max_num_faces=1,
    min_detection_confidence=0.7,
    min_tracking_confidence=0.7
)

cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

# ========== TUNABLE SETTINGS ==========
HEAD_DEAD_ZONE = 0.010      # Tighter deadzone for better micro-adjustments
BASE_HEAD_SENSITIVITY = 35  # Tighter base precision mapping
ACCELERATION_FACTOR = 60    # Dynamic speed multiplier over distances
MAX_SPEED = 70              # Much faster turning caps
EYE_BLINK_THRESHOLD = 0.018
DOUBLE_BLINK_TIME_WINDOW = 0.6
MIN_BLINK_DURATION = 0.05
MAX_BLINK_DURATION = 0.4
CLICK_COOLDOWN = 0.8
MOUTH_OPEN_THRESHOLD = 0.03
SCROLL_SPEED = 30
SMOOTHING_FACTOR = 0.45     # Quicker smoothing response
PAUSE_GESTURE_DURATION = 2.0 # Seconds eyes must be closed to toggle pause
# ======================================

# State variables
neutral_nose_x = None
neutral_nose_y = None
smooth_x = 0
smooth_y = 0
blink_times = []
last_click_time = 0
eyes_currently_closed = False
eye_close_start_time = None
prev_nose_x = None
prev_nose_y = None
is_paused = False
pause_gesture_start = None


def get_eye_aspect_ratio(eye_landmarks):
    """Calculate vertical eye opening ratio"""
    vertical = abs(eye_landmarks[0][1] - eye_landmarks[1][1])
    return vertical


def get_mouth_aspect_ratio(mouth_landmarks):
    """Calculate mouth opening ratio"""
    vertical = abs(mouth_landmarks[0][1] - mouth_landmarks[1][1])
    return vertical


def detect_double_blink(both_eyes_closed, current_time):
    """Detect when both eyes blink twice in quick succession"""
    global eyes_currently_closed, eye_close_start_time, blink_times, last_click_time

    if both_eyes_closed and not eyes_currently_closed:
        eyes_currently_closed = True
        eye_close_start_time = current_time

    elif not both_eyes_closed and eyes_currently_closed:
        eyes_currently_closed = False

        if eye_close_start_time is not None:
            blink_duration = current_time - eye_close_start_time

            if MIN_BLINK_DURATION <= blink_duration <= MAX_BLINK_DURATION:
                blink_times.append(current_time)
                blink_times[:] = [t for t in blink_times if current_time - t <= DOUBLE_BLINK_TIME_WINDOW]

                if len(blink_times) >= 2:
                    time_between_blinks = blink_times[-1] - blink_times[-2]

                    if time_between_blinks <= DOUBLE_BLINK_TIME_WINDOW:
                        if current_time - last_click_time > CLICK_COOLDOWN:
                            blink_times.clear()
                            last_click_time = current_time
                            return True

    return False


print("🎮 Assistive Face Mouse Control")
print("=" * 50)
print("Controls:")
print("  • Tilt head to move cursor")
print("  • BLINK BOTH EYES TWICE QUICKLY to CLICK")
print("  • Open MOUTH + tilt head to SCROLL")
print("  • Press ESC to exit")
print("=" * 50)
print("\n⏳ Calibrating... Keep your head straight!\n")

calibration_frames = 30
frame_count = 0

try:
    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = face_mesh.process(rgb)

        status_text = "No face detected"
        status_color = (0, 0, 255)
        
        ai_enabled = is_ai_sos_enabled()
        now = time.time()

        if not results.multi_face_landmarks:
            # AI Check 1: Fall Detection (No face for 20 seconds)
            if ai_enabled:
                if face_absence_start is None:
                    face_absence_start = now
                elif now - face_absence_start > FALL_TIME_THRESHOLD:
                    trigger_auto_sos("Patient Out of Bed / Possible Fall")
                    face_absence_start = now # reset to prevent spamming while waiting for cooldown
        else:
            face_absence_start = None # Reset fall detection
            
        if results.multi_face_landmarks:
            face = results.multi_face_landmarks[0]
            lm = face.landmark

            mp_draw.draw_landmarks(
                frame,
                face,
                mp_face_mesh.FACEMESH_TESSELATION,
                mp_draw.DrawingSpec(color=(0, 255, 0), thickness=1, circle_radius=1),
                mp_draw.DrawingSpec(color=(0, 100, 0), thickness=1)
            )

            nose = lm[1]

            if neutral_nose_x is None:
                if frame_count < calibration_frames:
                    frame_count += 1
                    status_text = f"Calibrating... {frame_count}/{calibration_frames}"
                    status_color = (255, 165, 0)
                else:
                    neutral_nose_x = nose.x
                    neutral_nose_y = nose.y
                    print("✅ Calibration complete! You can now use the controls.\n")

            else:
                dx = nose.x - neutral_nose_x
                dy = nose.y - neutral_nose_y

                if abs(dx) < HEAD_DEAD_ZONE:
                    dx = 0
                if abs(dy) < HEAD_DEAD_ZONE:
                    dy = 0

                # Implement Dynamic Acceleration: 
                # Small movements (precision) move slowly, but aiming far accelerates the cursor exponentially
                accel_x = 1.0 + (abs(dx) * ACCELERATION_FACTOR)
                accel_y = 1.0 + (abs(dy) * ACCELERATION_FACTOR)

                move_x = dx * BASE_HEAD_SENSITIVITY * accel_x
                move_y = dy * BASE_HEAD_SENSITIVITY * accel_y

                move_x = max(-MAX_SPEED, min(MAX_SPEED, move_x))
                move_y = max(-MAX_SPEED, min(MAX_SPEED, move_y))

                smooth_x = smooth_x * (1 - SMOOTHING_FACTOR) + move_x * SMOOTHING_FACTOR
                smooth_y = smooth_y * (1 - SMOOTHING_FACTOR) + move_y * SMOOTHING_FACTOR

                mouth_top = lm[13]
                mouth_bottom = lm[14]
                mouth_ratio = get_mouth_aspect_ratio([(mouth_top.x, mouth_top.y),
                                                      (mouth_bottom.x, mouth_bottom.y)])

                # AI Check 3: Seizure Detection (Erratic Movement)
                if ai_enabled:
                    if prev_nose_x is not None:
                        # Calculate distance moved since exactly the last frame
                        inst_dist = math.hypot(nose.x - prev_nose_x, nose.y - prev_nose_y)
                        seizure_history.append((now, inst_dist))
                        
                    # clean old data
                    seizure_history[:] = [(t, v) for t, v in seizure_history if now - t <= SEIZURE_TIME_WINDOW]
                    
                    # Sum all the movement distances in the last 3 seconds
                    total_dist = sum(v for t, v in seizure_history)
                    if total_dist >= SEIZURE_DISTANCE_THRESHOLD:
                        trigger_auto_sos("Seizure & Erratic Head Movement")
                        seizure_history.clear()
                        total_dist = 0
                        
                    # Show visual debug bar so the user knows how close they are to triggering it
                    cv2.putText(frame, f"Seizure Activity: {total_dist:.1f}/{SEIZURE_DISTANCE_THRESHOLD}", (10, 150),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 165, 255), 2)

                prev_nose_x = nose.x
                prev_nose_y = nose.y

                # Respiratory & Scroll Checks
                is_mouth_open = mouth_ratio > MOUTH_OPEN_THRESHOLD
                is_choking_mouth_open = mouth_ratio > CHOKING_MOUTH_THRESHOLD    
                            
                # AI Check 2: Respiratory Distress
                if ai_enabled:
                    # Choking requires a significantly wider mouth open than simple scrolling
                    if is_choking_mouth_open:
                        if mouth_open_start is None:
                            mouth_open_start = now
                        elif now - mouth_open_start > CHOKING_TIME_THRESHOLD:
                            trigger_auto_sos("Respiratory Distress / Choking")
                            mouth_open_start = now # reset
                            
                        # Debug text for user when mouth is wide
                        status_text = f"CHOKING WARNING: {int(now - mouth_open_start)}s"
                        status_color = (0, 0, 255)
                    else:
                        mouth_open_start = None

                if not is_paused:
                    if is_mouth_open:
                        if not is_choking_mouth_open:
                            status_text = "SCROLL MODE"
                            status_color = (255, 0, 255)
    
                        if dy != 0:
                            # Boosted scroll speed for better OS compatibility
                            scroll_amount = int(-dy * SCROLL_SPEED * 3)
                            pyautogui.scroll(scroll_amount)
    
                    else: # Standard move
                        if abs(smooth_x) > 0.1 or abs(smooth_y) > 0.1:
                            curr_x, curr_y = pyautogui.position()
                            new_x = curr_x + int(smooth_x)
                            new_y = curr_y + int(smooth_y)
                            safe_move(new_x, new_y)
                            status_text = "Moving cursor"
                            status_color = (0, 255, 0)
                        else:
                            status_text = "Ready"
                            status_color = (0, 255, 0)
                else:
                    status_text = "PAUSED (Close eyes for 2s to resume)"
                    status_color = (128, 128, 128)

                left_top = lm[159]
                left_bottom = lm[145]
                left_ratio = get_eye_aspect_ratio([(left_top.x, left_top.y),
                                                   (left_bottom.x, left_bottom.y)])

                right_top = lm[386]
                right_bottom = lm[374]
                right_ratio = get_eye_aspect_ratio([(right_top.x, right_top.y),
                                                    (right_bottom.x, right_bottom.y)])

                both_eyes_closed = (left_ratio < EYE_BLINK_THRESHOLD and right_ratio < EYE_BLINK_THRESHOLD)
                now = time.time()
                
                # Handle Long-Close to Pause
                if both_eyes_closed:
                    if pause_gesture_start is None:
                        pause_gesture_start = now
                    elif now - pause_gesture_start > PAUSE_GESTURE_DURATION:
                        # Toggle pause state
                        is_paused = not is_paused
                        print(f"⏸️ Mouse tracking {'PAUSED' if is_paused else 'RESUMED'}")
                        # Force a long reset to prevent rapid toggling
                        pause_gesture_start = now + 1.0 
                        # Play a tiny alert sound using winsound locally
                        try:
                            import winsound
                            winsound.Beep(1000 if not is_paused else 500, 200)
                        except:
                            pass
                else:
                    pause_gesture_start = None
                    
                # Handle Fast Blicks for clicks
                if not is_paused and detect_double_blink(both_eyes_closed, now):
                    pyautogui.click()
                    status_text = "CLICK!"
                    status_color = (0, 255, 255)
                    print("👁️👁️ Double blink detected - CLICK!")

                blink_count = len(blink_times)
                if blink_count > 0:
                    cv2.putText(frame, f"Blinks: {blink_count}/2", (10, 90),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)

                cv2.putText(frame, f"L: {left_ratio:.4f} R: {right_ratio:.4f}", (10, 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

                eye_status = "CLOSED" if both_eyes_closed else "OPEN"
                cv2.putText(frame, f"Eyes: {eye_status}", (10, 120),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                            (0, 0, 255) if both_eyes_closed else (0, 255, 0), 2)

        # AI Check 4: DeepFace Pain/Emotion Detection
        if HAS_DEEPFACE and ai_enabled and results.multi_face_landmarks:
            # Only put if the thread is ready to process a new frame (queue empty)
            if emotion_queue.empty():
                try:
                    emotion_queue.put_nowait(rgb)
                except queue.Full:
                    pass
            
            # Show Emotion on screen top right
            cv2.putText(frame, f"Emotion: {current_emotion.upper()}", (frame.shape[1] - 180, 40),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
                        
            # Trigger if bad emotion persists 
            bad_emotions = ['fear', 'sad', 'angry']
            if current_emotion in bad_emotions:
                if pain_start is None:
                    pain_start = now
                elif now - pain_start > PAIN_TIME_THRESHOLD:
                    trigger_auto_sos(f"Facial Distress Detected: {current_emotion.upper()}")
                    pain_start = now
            else:
                pain_start = None
                
        # --- UI Overlay ---
        cv2.putText(frame, status_text, (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, status_color, 2)
                    
        cv2.putText(frame, f"AI Auto-SOS: {'ON' if is_ai_sos_enabled() else 'OFF'}", (frame.shape[1] - 180, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0) if is_ai_sos_enabled() else (0, 0, 255), 1)

        cv2.putText(frame, "ESC to exit | Blink both eyes 2x fast to click",
                    (10, frame.shape[0] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

        cv2.imshow("Assistive Face Mouse Control", frame)

        key = cv2.waitKey(1) & 0xFF
        if key == 27:  # ESC key
            break

        # Check if window was closed by clicking X button
        try:
            if cv2.getWindowProperty("Assistive Face Mouse Control", cv2.WND_PROP_VISIBLE) < 1:
                break
        except:
            break

except KeyboardInterrupt:
    print("\n⚠️ Interrupted")
except Exception as e:
    print(f"\n❌ Error: {e}")
finally:
    # Always release camera when exiting
    cap.release()
    cv2.destroyAllWindows()
    print("\n👋 Face mouse control stopped. Camera released.")