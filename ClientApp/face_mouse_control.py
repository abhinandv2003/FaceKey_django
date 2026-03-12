"""
Assistive Face Mouse Control â€” Fresh Rewrite
=======================================================
Simplified Architecture:
  1. camera_loop  â†’ 30fps capture
  2. ai_loop      â†’ MediaPipe tracking, Simple Gesture Logic
  3. mouse_loop   â†’ 60fps smoothed cursor movement
  4. webrtc_loop  â†’ WebRTC streaming

Robust Gesture Engine (No complex FSM):
  - Tracks raw EAR and applies 3-frame hysteresis to prevent noise.
  - While eyes are confirmed closed, timer starts.
  - If timer reaches 2.0s, Pause is toggled IMMEDIATELY and blink tracking is blocked for that closure.
  - When eyes open, if timer was < 0.6s and pause wasn't triggered, it registers a blink.
  - Two blinks within 1.0s trigger a click.
"""

import sys
import subprocess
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
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack, RTCConfiguration, RTCIceServer
from aiortc.sdp import candidate_from_sdp
from av import VideoFrame
from config import get_server_url, get_ws_url_base

os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
warnings.filterwarnings('ignore')

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
#  DeepFace (emotion-based pain detection)
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
try:
    from deepface import DeepFace
    HAS_DEEPFACE = True
except ImportError:
    print("âš ï¸  DeepFace not found. Facial Pain Detection disabled.")
    HAS_DEEPFACE = False

PATIENT_ID = int(sys.argv[1]) if len(sys.argv) > 1 else 1

# Resolved once at startup from config.py
SOSERVER_IP = get_server_url()
SOS_URL     = f"{SOSERVER_IP}/myapp/TriggerSOS/"
WS_URL      = f"{get_ws_url_base()}/ws/node/{PATIENT_ID}/"

CONFIG_PATH   = os.path.join(os.path.dirname(__file__), "ai_sos_config.json")
_sos_cache    = {'enabled': True, 'mtime': 0}

def is_ai_sos_enabled() -> bool:
    try:
        if not os.path.exists(CONFIG_PATH): return True
        mtime = os.path.getmtime(CONFIG_PATH)
        if mtime != _sos_cache['mtime']:
            with open(CONFIG_PATH, 'r') as f:
                _sos_cache['enabled'] = json.load(f).get("ai_sos_enabled", True)
            _sos_cache['mtime'] = mtime
    except: pass
    return _sos_cache['enabled']

def safe_move(x, y, sw, sh):
    pyautogui.moveTo(max(5, min(sw - 5, x)), max(5, min(sh - 5, y)), _pause=False)

class CustomVideoTrack(VideoStreamTrack):
    def __init__(self, tracker):
        super().__init__()
        self.tracker = tracker

    async def recv(self):
        pts, time_base = await self.next_timestamp()
        frame = None
        with self.tracker.frame_lock:
            if self.tracker.latest_frame is not None:
                frame = self.tracker.latest_frame.copy()
        if frame is None:
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
        else:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        vf = VideoFrame.from_ndarray(frame, format="rgb24")
        vf.pts, vf.time_base = pts, time_base
        return vf

class FaceMouseTracker:
    # Tunable parameters
    HEAD_DEAD_ZONE          = 0.010
    BASE_HEAD_SENSITIVITY   = 35
    ACCELERATION_FACTOR     = 60
    MAX_SPEED               = 70
    SMOOTHING_FACTOR        = 0.45

    EAR_CAL_FRAMES          = 25
    EAR_OPEN_RATIO          = 0.60
    EAR_FALLBACK            = 0.15

    EYE_CONFIRM_FRAMES      = 3
    PAUSE_HOLD_DUR          = 2.0
    DOUBLE_BLINK_WINDOW     = 1.5
    MIN_BLINK_DUR           = 0.01
    MAX_BLINK_DUR           = 1.50
    TRIPLE_BLINK_WAIT       = 0.6   # seconds after 2nd blink to wait for a 3rd
    CLICK_COOLDOWN          = 0.8

    MOUTH_OPEN_THRESH       = 0.025
    CHOKING_MOUTH_THRESH    = 0.060
    SCROLL_DEAD_ZONE        = 0.005
    SCROLL_SPEED            = 30

    SOS_COOLDOWN            = 60.0
    FALL_TIME_THRESHOLD     = 20.0
    CHOKING_TIME_THRESHOLD  = 3.5
    SEIZURE_DISTANCE_THRESH = 3.0
    PAIN_TIME_THRESHOLD     = 6.0

    def __init__(self):
        self.screen_w, self.screen_h = pyautogui.size()
        pyautogui.FAILSAFE = False

        self.ear_threshold = self.EAR_FALLBACK
        self.ear_calibrated = False
        self._ear_cal_samples = []

        self.neutral_nose_x = None
        self.neutral_nose_y = None
        self._head_cal_frames = 0

        # Debounce and basic gesture tracking
        self.consec_closed = 0
        self.consec_open = 0
        self.eye_state_closed = False
        self.close_start_time = 0
        self.toggled_this_close = False

        self.blinks = []
        self.last_click_time = 0

        # Triple-blink â†’ floating keyboard
        self._pending_click_time = 0.0   # >0 = deferred click waiting
        self._kb_proc = None             # subprocess handle for floating keyboard
        TRIPLE_BLINK_WAIT = 0.35         # seconds to wait for 3rd blink after 2nd
        self.TRIPLE_BLINK_WAIT = TRIPLE_BLINK_WAIT

        self.is_paused = False

        # Shared targets for mouse loop
        self.target_dx = 0.0
        self.target_dy = 0.0
        self.target_scroll = 0
        self.do_click = False
        self.mouse_lock = threading.Lock()

        self.latest_frame = None
        self.display_frame = None
        self.frame_lock = threading.Lock()
        self.running = True
        self.last_auto_sos_time = 0

        self.emotion_queue = queue.Queue(maxsize=1)
        self.current_emotion = "neutral"
        if HAS_DEEPFACE:
            threading.Thread(target=self._emotion_worker, daemon=True).start()

        self.threads = [
            threading.Thread(target=self._camera_loop, daemon=True),
            threading.Thread(target=self._ai_loop, daemon=True),
            threading.Thread(target=self._mouse_loop, daemon=True),
            threading.Thread(target=self._start_webrtc, daemon=True)
        ]

    def _ear6(self, lm, p1, p2, p3, p4, p5, p6):
        pt = lambda i: np.array([lm[i].x, lm[i].y])
        v1 = np.linalg.norm(pt(p2) - pt(p6))
        v2 = np.linalg.norm(pt(p3) - pt(p5))
        h  = np.linalg.norm(pt(p1) - pt(p4))
        return (v1 + v2) / (2.0 * h) if h > 1e-6 else 0.0

    def _get_both_ear(self, lm):
        L = self._ear6(lm, 33, 160, 158, 133, 153, 144)
        R = self._ear6(lm, 362, 385, 387, 263, 373, 380)
        return L, R

    def _get_mouth_ratio(self, lm):
        return abs(lm[14].y - lm[13].y)

    def _camera_loop(self):
        cap = cv2.VideoCapture(0)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 30)
        while self.running:
            ret, frame = cap.read()
            if not ret:
                time.sleep(0.01)
                continue
            frame = cv2.flip(frame, 1)
            with self.frame_lock:
                self.latest_frame = frame
        cap.release()

    def _toggle_keyboard(self):
        """Spawn or kill the floating keyboard subprocess on triple blink."""
        if self._kb_proc and self._kb_proc.poll() is None:
            # Keyboard is running â†’ close it
            try:
                self._kb_proc.terminate()
                self._kb_proc.wait(timeout=2)
            except Exception:
                try: self._kb_proc.kill()
                except: pass
            self._kb_proc = None
            print("âŒ¨ï¸ Floating keyboard closed")
            try:
                import winsound; winsound.Beep(700, 80)
            except: pass
        else:
            # Keyboard not running â†’ launch it
            kb_script = os.path.join(os.path.dirname(__file__), "floating_keyboard.py")
            self._kb_proc = subprocess.Popen(
                [sys.executable, kb_script],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            print("âŒ¨ï¸ Floating keyboard opened")
            try:
                import winsound; winsound.Beep(1100, 80)
            except: pass

    def _trigger_sos(self, reason):

        now = time.time()
        if now - self.last_auto_sos_time < self.SOS_COOLDOWN: return
        self.last_auto_sos_time = now
        print(f"\nðŸš¨ AI AUTO-SOS: {reason}")
        def _post():
            try:
                requests.post(SOS_URL, data={'pid': PATIENT_ID, 'reason': reason}, timeout=5)
                import winsound
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
            except: pass
        threading.Thread(target=_post, daemon=True).start()

    def _emotion_worker(self):
        import collections
        history = collections.deque(maxlen=15)
        while self.running:
            try:
                frame = self.emotion_queue.get(timeout=1)
                res = DeepFace.analyze(frame, actions=['emotion'], enforce_detection=False, silent=True)
                res_obj = res[0] if isinstance(res, list) else res
                
                dom = res_obj.get('dominant_emotion', 'neutral')
                confidence = res_obj.get('emotion', {}).get(dom, 0)
                
                # Filter low confidence negative emotions
                if confidence < 65.0 and dom in ['sad', 'fear', 'angry']:
                    dom = 'neutral'
                    
                history.append(dom)
                
                if len(history) >= 5:
                    c = collections.Counter(history)
                    most_common, count = c.most_common(1)[0]
                    if count / len(history) >= 0.7:
                        self.current_emotion = most_common
                else:
                    self.current_emotion = dom
            except: pass

    def _ai_loop(self):
        face_mesh = mp.solutions.face_mesh.FaceMesh(
            refine_landmarks=True, max_num_faces=1,
            min_detection_confidence=0.5, min_tracking_confidence=0.5
        )
        draw_spec_mesh = mp.solutions.drawing_utils.DrawingSpec(color=(0,255,0), thickness=1, circle_radius=0)
        draw_spec_conn = mp.solutions.drawing_utils.DrawingSpec(color=(0,100,0), thickness=1)

        last_frame_id = None
        face_absent_t = None
        mouth_open_t = None
        pain_t = None
        prev_nose = None
        seizure_hist = []

        while self.running:
            frame = None
            with self.frame_lock:
                if self.latest_frame is not None and id(self.latest_frame) != last_frame_id:
                    frame = self.latest_frame.copy()
                    last_frame_id = id(self.latest_frame)
            if frame is None:
                time.sleep(0.005)
                continue

            now = time.time()
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = face_mesh.process(rgb)
            ai = is_ai_sos_enabled()

            st_text = "No face detected"
            st_color = (0, 0, 255)

            if not res.multi_face_landmarks:
                if ai:
                    face_absent_t = face_absent_t or now
                    if now - face_absent_t > 20.0:
                        self._trigger_sos("Patient Out of Bed / Possible Fall")
                        face_absent_t = now
                    cv2.putText(frame, f"Face absent: {now - face_absent_t:.0f}s", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 165, 255), 1)
            else:
                face_absent_t = None
                face = res.multi_face_landmarks[0]
                lm = face.landmark
                mp.solutions.drawing_utils.draw_landmarks(frame, face, mp.solutions.face_mesh.FACEMESH_TESSELATION, draw_spec_mesh, draw_spec_conn)
                
                nose = lm[1]
                left_ear, right_ear = self._get_both_ear(lm)

                # 1. Calibration
                if not self.ear_calibrated:
                    avg = (left_ear + right_ear) / 2.0
                    if avg > 0.10: self._ear_cal_samples.append(avg)
                    if len(self._ear_cal_samples) >= self.EAR_CAL_FRAMES:
                        self.ear_threshold = round(np.mean(self._ear_cal_samples) * self.EAR_OPEN_RATIO, 4)
                        self.ear_calibrated = True

                if self.neutral_nose_x is None:
                    self._head_cal_frames += 1
                    st_text = f"Calibrating... {self._head_cal_frames}/25"
                    st_color = (255, 165, 0)
                    if self._head_cal_frames >= 25:
                        self.neutral_nose_x, self.neutral_nose_y = nose.x, nose.y
                else:
                    # 2. Track Head
                    dx = nose.x - self.neutral_nose_x
                    dy = nose.y - self.neutral_nose_y
                    if abs(dx) < self.HEAD_DEAD_ZONE: dx = 0
                    if abs(dy) < self.HEAD_DEAD_ZONE: dy = 0

                    move_x = max(-self.MAX_SPEED, min(self.MAX_SPEED, dx * self.BASE_HEAD_SENSITIVITY * (1.0 + abs(dx) * self.ACCELERATION_FACTOR)))
                    move_y = max(-self.MAX_SPEED, min(self.MAX_SPEED, dy * self.BASE_HEAD_SENSITIVITY * (1.0 + abs(dy) * self.ACCELERATION_FACTOR)))

                    # 3. Simple Gesture Engine (Robust)
                    avg_ear = (left_ear + right_ear) / 2.0
                    raw_closed = (avg_ear < self.ear_threshold)
                    
                    if raw_closed:
                        self.consec_closed += 1
                        self.consec_open = 0
                    else:
                        self.consec_open += 1
                        self.consec_closed = 0

                    local_click = False

                    # Rising edge: immediately closed (catches fast blinks)
                    if not self.eye_state_closed and self.consec_closed >= 1:
                        self.eye_state_closed = True
                        self.close_start_time = now
                        self.toggled_this_close = False

                    # Falling edge: confirmed open after a tiny delay (2 frames)
                    # This prevents 1-frame camera noise from breaking a 2-second pause hold
                    elif self.eye_state_closed and self.consec_open >= 2:
                        self.eye_state_closed = False
                        duration = now - self.close_start_time
                        
                        # Only check for blinks if we DID NOT trigger pause
                        if not self.toggled_this_close:
                            if self.MIN_BLINK_DUR <= duration <= self.MAX_BLINK_DUR:
                                self.blinks.append(now)
                                print(f"ðŸ‘ï¸ Blink detected! Duration: {duration:.3f}s (Blinks in queue: {len(self.blinks)})")
                            else:
                                print(f"   [Ignored Blink] Duration: {duration:.3f}s (Out of bounds)")
                                
                    # Drop old blinks — but NOT while waiting for a triple blink,
                    # otherwise the 1st blink expires before the 3rd can arrive.
                    if self._pending_click_time == 0:
                        self.blinks = [t for t in self.blinks if now - t <= self.DOUBLE_BLINK_WINDOW]

                    # â”€â”€ Triple-blink / Double-blink logic â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    # After 2nd blink, wait TRIPLE_BLINK_WAIT seconds.
                    # 3rd blink in that window â†’ toggle keyboard (cancel click).
                    # No 3rd blink â†’ fire normal click.

                    local_click = False

                    if self._pending_click_time > 0:
                        if len(self.blinks) >= 3:
                            # Triple blink â†’ toggle floating keyboard
                            self._pending_click_time = 0.0
                            self.blinks.clear()
                            self._toggle_keyboard()
                        elif now >= self._pending_click_time:
                            # Timeout: fire the deferred click
                            if now - self.last_click_time > self.CLICK_COOLDOWN:
                                local_click = True
                                self.last_click_time = now
                                print("ðŸ–±ï¸ MOUSE CLICK TRIGGERED!")
                            self._pending_click_time = 0.0
                            self.blinks.clear()
                    else:
                        if len(self.blinks) >= 2:
                            # Start deferred window â€” don't click yet
                            self._pending_click_time = now + self.TRIPLE_BLINK_WAIT
                    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

                    # Check for pause hold WHILE eyes are closed
                    if self.eye_state_closed and not self.toggled_this_close:
                        duration = now - self.close_start_time
                        if duration >= self.PAUSE_HOLD_DUR:
                            self.is_paused = not self.is_paused
                            self.toggled_this_close = True
                            self.blinks.clear()
                            try:
                                import winsound
                                winsound.Beep(500 if self.is_paused else 1200, 300)
                            except: pass

                    # 4. Scroll vs Cursor
                    mouth_gap = self._get_mouth_ratio(lm)
                    is_scrolling = (mouth_gap > self.MOUTH_OPEN_THRESH)

                    target_sx, target_sy, target_sc = 0.0, 0.0, 0

                    if self.is_paused:
                        st_text = "PAUSED (Close eyes 2s to resume)"
                        st_color = (128, 128, 128)
                        local_click = False
                    elif is_scrolling:
                        if abs(dy) > self.SCROLL_DEAD_ZONE:
                            target_sc = int(-dy * self.SCROLL_SPEED * 3)
                        st_text = "SCROLL MODE"
                        st_color = (255, 0, 255)
                    else:
                        target_sx, target_sy = move_x, move_y
                        if local_click: st_text, st_color = "CLICK!", (0, 255, 255)
                        elif abs(move_x) > 0.1 or abs(move_y) > 0.1: st_text, st_color = "Moving", (0, 255, 0)
                        else: st_text, st_color = "Ready", (0, 200, 0)

                    with self.mouse_lock:
                        self.target_dx = target_sx
                        self.target_dy = target_sy
                        self.target_scroll = target_sc
                        if local_click: self.do_click = True

                    # 5. AI SOS logic
                    if ai:
                        if prev_nose:
                            seizure_hist.append((now, math.hypot(nose.x - prev_nose[0], nose.y - prev_nose[1])))
                        seizure_hist = [t for t in seizure_hist if now - t[0] <= 3.0]
                        tot_dist = sum(v for _, v in seizure_hist)
                        if tot_dist >= self.SEIZURE_DISTANCE_THRESH:
                            self._trigger_sos("Seizure & Erratic Motion")
                            seizure_hist.clear()
                        prev_nose = (nose.x, nose.y)

                        if mouth_gap > self.CHOKING_MOUTH_THRESH:
                            mouth_open_t = mouth_open_t or now
                            if now - mouth_open_t > self.CHOKING_TIME_THRESHOLD:
                                self._trigger_sos("Choking / Emergency")
                                mouth_open_t = now
                        else: mouth_open_t = None

                        if HAS_DEEPFACE:
                            if self.emotion_queue.empty():
                                try: self.emotion_queue.put_nowait(rgb)
                                except: pass
                            cv2.putText(frame, f"Emotion: {self.current_emotion}", (450, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,255,255), 1)
                            if self.current_emotion in ['fear', 'sad', 'angry']:
                                pain_t = pain_t or now
                                if now - pain_t > self.PAIN_TIME_THRESHOLD:
                                    self._trigger_sos(f"Facial Distress: {self.current_emotion}")
                                    pain_t = now
                            else: pain_t = None

                    # HUD
                    cv2.putText(frame, f"EAR: L {left_ear:.3f} R {right_ear:.3f} Th: {self.ear_threshold:.3f}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200,200,200), 1)
                    cv2.putText(frame, f"Blinks: {len(self.blinks)}/2 (Double blink: Click)", (10, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,0), 1)
                    cv2.putText(frame, f"Mouth: {mouth_gap:.4f} Th: {self.MOUTH_OPEN_THRESH:.3f}", (10, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200,200,200), 1)
                    
                    if self.eye_state_closed and not self.toggled_this_close:
                        held = min(1.0, (now - self.close_start_time) / self.PAUSE_HOLD_DUR)
                        cv2.rectangle(frame, (10, 450), (10 + int(held * 600), 460), (0,100,255) if self.is_paused else (0,255,0), -1)
                        cv2.putText(frame, f"Holding for {'Resume' if self.is_paused else 'Pause'}", (10, 440), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)

            cv2.putText(frame, st_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, st_color, 2)
            cv2.putText(frame, "ESC to exit", (10, 470), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200,200,200), 1)
            with self.frame_lock: self.display_frame = frame

    def _mouse_loop(self):
        smooth_x, smooth_y = 0.0, 0.0
        frame_time = 1.0 / 60.0
        while self.running:
            t0 = time.time()
            with self.mouse_lock:
                tx, ty = self.target_dx, self.target_dy
                do_click = self.do_click
                scroll = self.target_scroll
                pause = self.is_paused
                self.do_click = False
                self.target_scroll = 0

            if pause:
                smooth_x, smooth_y = 0.0, 0.0
            else:
                smooth_x = smooth_x * (1 - self.SMOOTHING_FACTOR) + tx * self.SMOOTHING_FACTOR
                smooth_y = smooth_y * (1 - self.SMOOTHING_FACTOR) + ty * self.SMOOTHING_FACTOR
                if abs(smooth_x) > 0.1 or abs(smooth_y) > 0.1:
                    cx, cy = pyautogui.position()
                    safe_move(cx + int(smooth_x), cy + int(smooth_y), self.screen_w, self.screen_h)
                if do_click: pyautogui.click()
                if scroll != 0: pyautogui.scroll(scroll)
            
            elapsed = time.time() - t0
            if elapsed < frame_time: time.sleep(frame_time - elapsed)

    def _start_webrtc(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._webrtc_loop())

    async def _webrtc_loop(self):
        pc = None
        while self.running:
            try:
                if pc: 
                    try: await pc.close()
                    except: pass
                    pc = None
                    
                async with websockets.connect(WS_URL, ping_interval=20, ping_timeout=20) as ws:
                    print(f"📡 WebRTC Node Connected: {WS_URL}")
                    async for raw in ws:
                        data = json.loads(raw)
                        src = data.get('source_caretaker')
                        payload = data.get('payload', {})
                        ptype = payload.get('type')
                        
                        if ptype == 'offer':
                            if pc: await pc.close()
                            
                            # Use Google STUN servers so aiortc generates reflexive (public) IP candidates
                            config = RTCConfiguration(iceServers=[
                                RTCIceServer(urls=["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"])
                            ])
                            pc = RTCPeerConnection(configuration=config)
                            pc.addTrack(CustomVideoTrack(self))
                            
                            # aiortc handles ICE gathering automatically when createAnswer is called.
                            # We don't need a separate icecandidate event listener in Python for trickle ICE 
                            # because aiortc currently just bundles candidates in the SDP answer.
                            
                            await pc.setRemoteDescription(RTCSessionDescription(sdp=payload['sdp'], type='offer'))
                            ans = await pc.createAnswer()
                            await pc.setLocalDescription(ans)
                            # The full SDP (including gathered STUN candidates) will be sent back
                            await ws.send(json.dumps({"type": "webrtc_signal", "target_caretaker_channel": src, "payload": {"type": "answer", "sdp": pc.localDescription.sdp}}))
                        elif ptype == 'candidate' and pc:
                            try:
                                cs = payload.get('candidate', '')
                                if cs.startswith('candidate:'): cs = cs[10:]
                                cand = candidate_from_sdp(cs)
                                cand.sdpMid = payload.get('sdpMid')
                                cand.sdpMLineIndex = payload.get('sdpMLineIndex')
                                await pc.addIceCandidate(cand)
                            except: pass
                        elif ptype == 'stop' and pc:
                            await pc.close()
                            pc = None
            except Exception as e:
                # Release old connection on WebSocket drop
                if pc:
                    try: await pc.close()
                    except: pass
                    pc = None
                print(f"WebRTC Loop disconnect, reconnecting... ({e})")
                await asyncio.sleep(3)

    def main_loop(self):
        for thr in self.threads: thr.start()
        print("\nâ³ Calibrating... Keep head straight.\n")
        win = False
        while self.running:
            df = None
            with self.frame_lock: df = self.display_frame
            if df is not None:
                if not win:
                    cv2.namedWindow("Face Mouse")
                    win = True
                cv2.imshow("Face Mouse", df)
            
            if cv2.waitKey(1) & 0xFF == 27: break
            if win:
                try:
                    if cv2.getWindowProperty("Face Mouse", cv2.WND_PROP_VISIBLE) < 1: break
                except: pass
        self.running = False
        cv2.destroyAllWindows()

if __name__ == "__main__":
    try:
        t = FaceMouseTracker()
        t.main_loop()
    except KeyboardInterrupt:
        t.running = False
        cv2.destroyAllWindows()

