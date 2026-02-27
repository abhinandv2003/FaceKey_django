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
import warnings
import asyncio
import websockets
import numpy as np
from aiortc import RTCPeerConnection, RTCSessionDescription, RTCIceCandidate, VideoStreamTrack
from av import VideoFrame

os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
warnings.filterwarnings('ignore')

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

def safe_move(x, y, screen_w, screen_h):
    """Ensure cursor stays within screen boundaries"""
    x = max(10, min(screen_w - 10, x))
    y = max(10, min(screen_h - 10, y))
    pyautogui.moveTo(x, y, _pause=False)

SOSERVER_IP = "http://127.0.0.1:8000"
SOS_URL = f"{SOSERVER_IP}/myapp/TriggerSOS/"
WS_URL = f"ws://127.0.0.1:8000/ws/node/{PATIENT_ID}/"
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "ai_sos_config.json")

def is_ai_sos_enabled():
    if not os.path.exists(CONFIG_PATH):
        return True
    try:
        with open(CONFIG_PATH, 'r') as f:
            data = json.load(f)
            return data.get("ai_sos_enabled", True)
    except Exception:
        return True

class CustomVideoTrack(VideoStreamTrack):
    def __init__(self, tracker):
        super().__init__()
        self.tracker = tracker

    async def recv(self):
        pts, time_base = await self.next_timestamp()
        
        frame = None
        # Get latest frame safely from the tracker without locking up the loop
        with self.tracker.frame_lock:
            if self.tracker.latest_frame is not None:
                frame = self.tracker.latest_frame.copy()
                
        if frame is None:
            # If no frame yet, just send a blank black frame
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
        else:
            # Convert OpenCV BGR to RGB
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        video_frame = VideoFrame.from_ndarray(frame, format="rgb24")
        video_frame.pts = pts
        video_frame.time_base = time_base
        return video_frame

class FaceMouseTracker:
    def __init__(self):
        self.screen_w, self.screen_h = pyautogui.size()
        pyautogui.FAILSAFE = False

        self.HEAD_DEAD_ZONE = 0.010
        self.BASE_HEAD_SENSITIVITY = 35
        self.ACCELERATION_FACTOR = 60
        self.MAX_SPEED = 70
        self.EYE_BLINK_THRESHOLD = 0.018
        self.DOUBLE_BLINK_TIME_WINDOW = 0.6
        self.MIN_BLINK_DURATION = 0.05
        self.MAX_BLINK_DURATION = 0.4
        self.CLICK_COOLDOWN = 0.8
        self.MOUTH_OPEN_THRESHOLD = 0.03
        self.SCROLL_SPEED = 30
        self.SMOOTHING_FACTOR = 0.45
        self.PAUSE_GESTURE_DURATION = 2.0

        self.FALL_TIME_THRESHOLD = 20.0
        self.CHOKING_TIME_THRESHOLD = 3.5
        self.CHOKING_MOUTH_THRESHOLD = 0.10
        self.SEIZURE_DISTANCE_THRESHOLD = 3.0
        self.SEIZURE_TIME_WINDOW = 3.0
        self.PAIN_TIME_THRESHOLD = 6.0

        self.SOS_COOLDOWN = 60.0
        self.last_auto_sos_time = 0

        self.running = True
        
        self.latest_frame = None
        self.display_frame = None
        self.frame_lock = threading.Lock()
        
        self.target_dx = 0
        self.target_dy = 0
        self.target_scroll = 0
        self.do_click = False
        self.mouse_lock = threading.Lock()

        self.emotion_queue = queue.Queue(maxsize=1)
        self.current_emotion = "neutral"

        if HAS_DEEPFACE:
            self.emotion_thread = threading.Thread(target=self.emotion_worker, daemon=True)
            self.emotion_thread.start()

        self.camera_thread = threading.Thread(target=self.camera_loop, daemon=True)
        self.ai_thread = threading.Thread(target=self.ai_loop, daemon=True)
        self.mouse_thread = threading.Thread(target=self.mouse_loop, daemon=True)
        
        # WebRTC Asyncio Loop Thread
        self.webrtc_thread = threading.Thread(target=self.start_webrtc_loop, daemon=True)

    def start_webrtc_loop(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self.webrtc_signaling_loop())
        
    async def webrtc_signaling_loop(self):
        self.pc = None
        while self.running:
            try:
                async with websockets.connect(WS_URL) as websocket:
                    print(f"📡 WebRTC Node Connected: {WS_URL}")
                    async for message in websocket:
                        data = json.loads(message)
                        source_caretaker = data.get('source_caretaker')
                        payload = data.get('payload', {})
                        type = payload.get('type')
                        
                        if type == 'offer':
                            if self.pc:
                                await self.pc.close()
                                
                            self.pc = RTCPeerConnection()
                            video_track = CustomVideoTrack(self)
                            self.pc.addTrack(video_track)
                            
                            # Add ICE Candidate Trickle handler
                            @self.pc.on("icecandidate")
                            async def on_icecandidate(candidate):
                                if candidate:
                                    response = {
                                        "type": "webrtc_signal",
                                        "target_caretaker_channel": source_caretaker,
                                        "payload": {
                                            "type": "candidate",
                                            "sdpMid": candidate.sdpMid,
                                            "sdpMLineIndex": candidate.sdpMLineIndex,
                                            "candidate": candidate.candidate
                                        }
                                    }
                                    await websocket.send(json.dumps(response))
                                    
                            offer = RTCSessionDescription(sdp=payload['sdp'], type=payload['type'])
                            await self.pc.setRemoteDescription(offer)
                            
                            answer = await self.pc.createAnswer()
                            await self.pc.setLocalDescription(answer)
                            
                            response = {
                                "type": "webrtc_signal",
                                "target_caretaker_channel": source_caretaker,
                                "payload": {
                                    "type": "answer",
                                    "sdp": self.pc.localDescription.sdp
                                }
                            }
                            await websocket.send(json.dumps(response))
                            print("🎥 Sent WebRTC Answer. Streaming Started.")
                            
                        elif type == 'candidate':
                            if self.pc:
                                candidate = RTCIceCandidate(
                                    candidate=payload['candidate'],
                                    sdpMid=payload['sdpMid'],
                                    sdpMLineIndex=payload['sdpMLineIndex']
                                )
                                await self.pc.addIceCandidate(candidate)
                                
                        elif type == 'stop':
                            if self.pc:
                                await self.pc.close()
                                self.pc = None
                                print("🛑 WebRTC Stream Stopped by Caretaker.")
                                
            except Exception as e:
                print(f"⚠️ WebRTC Signaling Error: {e}")
                await asyncio.sleep(3) # Reconnect delay

    def trigger_auto_sos(self, reason):
        now = time.time()
        if now - self.last_auto_sos_time < self.SOS_COOLDOWN:
            return 
            
        print(f"\n🚨🚨 AI AUTO-SOS TRIGGERED: {reason} 🚨🚨")
        self.last_auto_sos_time = now
        
        def post_req():
            try:
                requests.post(SOS_URL, data={'pid': PATIENT_ID, 'reason': reason}, timeout=5)
                import winsound
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
            except Exception as e:
                print(f"Failed to send Auto-SOS: {e}")
                
        threading.Thread(target=post_req, daemon=True).start()
        
    def emotion_worker(self):
        while self.running:
            try:
                frame = self.emotion_queue.get(timeout=1)
                results = DeepFace.analyze(frame, actions=['emotion'], enforce_detection=False, silent=True)
                if isinstance(results, list) and len(results) > 0:
                    self.current_emotion = results[0]['dominant_emotion']
                else:
                    self.current_emotion = "neutral"
            except queue.Empty:
                continue
            except Exception:
                self.current_emotion = "neutral"

    def camera_loop(self):
        cap = cv2.VideoCapture(0)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        
        while self.running:
            ret, frame = cap.read()
            if not ret:
                time.sleep(0.01)
                continue
            
            frame = cv2.flip(frame, 1)
            with self.frame_lock:
                self.latest_frame = frame.copy()
                
        cap.release()

    def get_eye_aspect_ratio(self, eye_landmarks):
        return abs(eye_landmarks[0][1] - eye_landmarks[1][1])

    def get_mouth_aspect_ratio(self, mouth_landmarks):
        return abs(mouth_landmarks[0][1] - mouth_landmarks[1][1])

    def detect_double_blink(self, both_eyes_closed, current_time, blink_times, eyes_currently_closed, eye_close_start_time, last_click_time):
        do_click = False
        if both_eyes_closed and not eyes_currently_closed:
            eyes_currently_closed = True
            eye_close_start_time = current_time

        elif not both_eyes_closed and eyes_currently_closed:
            eyes_currently_closed = False

            if eye_close_start_time is not None:
                blink_duration = current_time - eye_close_start_time

                if self.MIN_BLINK_DURATION <= blink_duration <= self.MAX_BLINK_DURATION:
                    blink_times.append(current_time)
                    blink_times[:] = [t for t in blink_times if current_time - t <= self.DOUBLE_BLINK_TIME_WINDOW]

                    if len(blink_times) >= 2:
                        time_between_blinks = blink_times[-1] - blink_times[-2]

                        if time_between_blinks <= self.DOUBLE_BLINK_TIME_WINDOW:
                            if current_time - last_click_time > self.CLICK_COOLDOWN:
                                blink_times.clear()
                                last_click_time = current_time
                                do_click = True
                                
        return do_click, blink_times, eyes_currently_closed, eye_close_start_time, last_click_time

    def ai_loop(self):
        mp_face_mesh = mp.solutions.face_mesh
        mp_draw = mp.solutions.drawing_utils
        
        face_mesh = mp_face_mesh.FaceMesh(
            refine_landmarks=True,
            max_num_faces=1,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.7
        )
        
        neutral_nose_x = None
        neutral_nose_y = None
        calibration_frames = 30
        frame_count = 0
        
        blink_times = []
        last_click_time = 0
        eyes_currently_closed = False
        eye_close_start_time = None
        
        seizure_history = []
        prev_nose_x = None
        prev_nose_y = None
        
        face_absence_start = None
        mouth_open_start = None
        pain_start = None
        
        pause_gesture_start = None
        is_paused = False

        while self.running:
            frame = None
            with self.frame_lock:
                if self.latest_frame is not None:
                    frame = self.latest_frame.copy()
            
            if frame is None:
                time.sleep(0.01)
                continue
                
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = face_mesh.process(rgb)
            
            status_text = "No face detected"
            status_color = (0, 0, 255)
            ai_enabled = is_ai_sos_enabled()
            now = time.time()
            
            if not results.multi_face_landmarks:
                if ai_enabled:
                    if face_absence_start is None:
                        face_absence_start = now
                    elif now - face_absence_start > self.FALL_TIME_THRESHOLD:
                        self.trigger_auto_sos("Patient Out of Bed / Possible Fall")
                        face_absence_start = now
            else:
                face_absence_start = None
                face = results.multi_face_landmarks[0]
                lm = face.landmark
                
                mp_draw.draw_landmarks(
                    frame, face, mp_face_mesh.FACEMESH_TESSELATION,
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

                    if abs(dx) < self.HEAD_DEAD_ZONE: dx = 0
                    if abs(dy) < self.HEAD_DEAD_ZONE: dy = 0

                    accel_x = 1.0 + (abs(dx) * self.ACCELERATION_FACTOR)
                    accel_y = 1.0 + (abs(dy) * self.ACCELERATION_FACTOR)

                    move_x = dx * self.BASE_HEAD_SENSITIVITY * accel_x
                    move_y = dy * self.BASE_HEAD_SENSITIVITY * accel_y

                    move_x = max(-self.MAX_SPEED, min(self.MAX_SPEED, move_x))
                    move_y = max(-self.MAX_SPEED, min(self.MAX_SPEED, move_y))

                    mouth_top = lm[13]
                    mouth_bottom = lm[14]
                    mouth_ratio = self.get_mouth_aspect_ratio([(mouth_top.x, mouth_top.y), (mouth_bottom.x, mouth_bottom.y)])

                    if ai_enabled:
                        if prev_nose_x is not None:
                            inst_dist = math.hypot(nose.x - prev_nose_x, nose.y - prev_nose_y)
                            seizure_history.append((now, inst_dist))
                            
                        seizure_history[:] = [(t, v) for t, v in seizure_history if now - t <= self.SEIZURE_TIME_WINDOW]
                        total_dist = sum(v for t, v in seizure_history)
                        
                        if total_dist >= self.SEIZURE_DISTANCE_THRESHOLD:
                            self.trigger_auto_sos("Seizure & Erratic Head Movement")
                            seizure_history.clear()
                            total_dist = 0
                            
                        cv2.putText(frame, f"Seizure Activity: {total_dist:.1f}/{self.SEIZURE_DISTANCE_THRESHOLD}", (10, 150),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 165, 255), 2)

                    prev_nose_x = nose.x
                    prev_nose_y = nose.y

                    is_mouth_open = mouth_ratio > self.MOUTH_OPEN_THRESHOLD
                    is_choking_mouth_open = mouth_ratio > self.CHOKING_MOUTH_THRESHOLD
                    
                    if ai_enabled:
                        if is_choking_mouth_open:
                            if mouth_open_start is None:
                                mouth_open_start = now
                            elif now - mouth_open_start > self.CHOKING_TIME_THRESHOLD:
                                self.trigger_auto_sos("Respiratory Distress / Choking")
                                mouth_open_start = now
                            status_text = f"CHOKING WARNING: {int(now - mouth_open_start)}s"
                            status_color = (0, 0, 255)
                        else:
                            mouth_open_start = None

                    left_top = lm[159]
                    left_bottom = lm[145]
                    left_ratio = self.get_eye_aspect_ratio([(left_top.x, left_top.y), (left_bottom.x, left_bottom.y)])

                    right_top = lm[386]
                    right_bottom = lm[374]
                    right_ratio = self.get_eye_aspect_ratio([(right_top.x, right_top.y), (right_bottom.x, right_bottom.y)])

                    both_eyes_closed = (left_ratio < self.EYE_BLINK_THRESHOLD and right_ratio < self.EYE_BLINK_THRESHOLD)
                    
                    if both_eyes_closed:
                        if pause_gesture_start is None:
                            pause_gesture_start = now
                        elif now - pause_gesture_start > self.PAUSE_GESTURE_DURATION:
                            is_paused = not is_paused
                            print(f"⏸️ Mouse tracking {'PAUSED' if is_paused else 'RESUMED'}")
                            pause_gesture_start = now + 1.0
                            try:
                                import winsound
                                winsound.Beep(1000 if not is_paused else 500, 200)
                            except: pass
                    else:
                        pause_gesture_start = None

                    do_click, blink_times, eyes_currently_closed, eye_close_start_time, last_click_time = \
                        self.detect_double_blink(both_eyes_closed, now, blink_times, eyes_currently_closed, eye_close_start_time, last_click_time)

                    target_dx_local = 0
                    target_dy_local = 0
                    target_scroll_local = 0

                    if is_paused:
                        status_text = "PAUSED (Close eyes for 2s to resume)"
                        status_color = (128, 128, 128)
                        do_click = False
                    else:
                        if is_mouth_open:
                            if not is_choking_mouth_open:
                                status_text = "SCROLL MODE"
                                status_color = (255, 0, 255)
                            if dy != 0:
                                target_scroll_local = int(-dy * self.SCROLL_SPEED * 3)
                        else:
                            target_dx_local = move_x
                            target_dy_local = move_y
                            if do_click:
                                status_text = "CLICK!"
                                status_color = (0, 255, 255)
                            elif abs(move_x) > 0.1 or abs(move_y) > 0.1:
                                status_text = "Moving cursor"
                                status_color = (0, 255, 0)
                            else:
                                status_text = "Ready"
                                status_color = (0, 255, 0)

                    with self.mouse_lock:
                        self.target_dx = target_dx_local
                        self.target_dy = target_dy_local
                        if do_click:
                            self.do_click = True
                        if target_scroll_local != 0:
                            self.target_scroll = target_scroll_local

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

            if HAS_DEEPFACE and ai_enabled and results.multi_face_landmarks:
                if self.emotion_queue.empty():
                    try: self.emotion_queue.put_nowait(rgb)
                    except queue.Full: pass
                
                cv2.putText(frame, f"Emotion: {self.current_emotion.upper()}", (frame.shape[1] - 180, 40),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
                            
                bad_emotions = ['fear', 'sad', 'angry']
                if self.current_emotion in bad_emotions:
                    if pain_start is None:
                        pain_start = now
                    elif now - pain_start > self.PAIN_TIME_THRESHOLD:
                        self.trigger_auto_sos(f"Facial Distress Detected: {self.current_emotion.upper()}")
                        pain_start = now
                else:
                    pain_start = None

            cv2.putText(frame, status_text, (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, status_color, 2)
                        
            cv2.putText(frame, f"AI Auto-SOS: {'ON' if is_ai_sos_enabled() else 'OFF'}", (frame.shape[1] - 180, 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0) if is_ai_sos_enabled() else (0, 0, 255), 1)

            cv2.putText(frame, "ESC to exit | Blink both eyes 2x fast to click",
                        (10, frame.shape[0] - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

            with self.frame_lock:
                self.display_frame = frame

    def mouse_loop(self):
        smooth_x = 0
        smooth_y = 0
        fps_target = 60
        sleep_duration = 1.0 / fps_target
        
        while self.running:
            start_t = time.time()
            
            with self.mouse_lock:
                tx = self.target_dx
                ty = self.target_dy
                do_click = self.do_click
                scroll = self.target_scroll
                self.do_click = False
                self.target_scroll = 0
            
            smooth_x = smooth_x * (1 - self.SMOOTHING_FACTOR) + tx * self.SMOOTHING_FACTOR
            smooth_y = smooth_y * (1 - self.SMOOTHING_FACTOR) + ty * self.SMOOTHING_FACTOR
            
            if abs(smooth_x) > 0.1 or abs(smooth_y) > 0.1:
                curr_x, curr_y = pyautogui.position()
                new_x = curr_x + int(smooth_x)
                new_y = curr_y + int(smooth_y)
                safe_move(new_x, new_y, self.screen_w, self.screen_h)

            if do_click:
                pyautogui.click()
                
            if scroll != 0:
                pyautogui.scroll(scroll)
                
            elapsed = time.time() - start_t
            if elapsed < sleep_duration:
                time.sleep(sleep_duration - elapsed)

    def main_loop(self):
        self.camera_thread.start()
        self.ai_thread.start()
        self.mouse_thread.start()
        self.webrtc_thread.start()
        
        print("\n⏳ Calibrating... Keep your head straight!\n")
        
        window_created = False
        while self.running:
            df = None
            with self.frame_lock:
                df = self.display_frame
                
            if df is not None:
                if not window_created:
                    cv2.namedWindow("Assistive Face Mouse Control")
                    window_created = True
                cv2.imshow("Assistive Face Mouse Control", df)
                
            key = cv2.waitKey(1) & 0xFF
            if key == 27:
                self.running = False
                break
                
            if window_created:
                try:
                    if cv2.getWindowProperty("Assistive Face Mouse Control", cv2.WND_PROP_VISIBLE) < 1:
                        self.running = False
                        break
                except cv2.error:
                    pass
                
        self.running = False
        cv2.destroyAllWindows()
        print("\n👋 Face mouse control stopped.")

if __name__ == "__main__":
    print("🎮 Assistive Face Mouse Control (Multi-threaded AI)")
    print("=" * 50)
    print("Controls:")
    print("  • Tilt head to move cursor")
    print("  • BLINK BOTH EYES TWICE QUICKLY to CLICK")
    print("  • Open MOUTH + tilt head to SCROLL")
    print("  • Press ESC to exit")
    print("=" * 50)
    try:
        tracker = FaceMouseTracker()
        tracker.main_loop()
    except KeyboardInterrupt:
        print("\n⚠️ Interrupted")
        tracker.running = False
        cv2.destroyAllWindows()
    except Exception as e:
        print(f"\n❌ Error: {e}")