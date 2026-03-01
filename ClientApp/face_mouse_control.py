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
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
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
        while self.running:
            try:
                frame = self.emotion_queue.get(timeout=1)
                res = DeepFace.analyze(frame, actions=['emotion'], enforce_detection=False, silent=True)
                self.current_emotion = (res[0] if isinstance(res, list) else res).get('dominant_emotion', 'neutral')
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
                                
                    # Drop old blinks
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
                async with websockets.connect(WS_URL) as ws:
                    print(f"ðŸ“¡ WebRTC Node Connected: {WS_URL}")
                    async for raw in ws:
                        data = json.loads(raw)
                        src = data.get('source_caretaker')
                        payload = data.get('payload', {})
                        ptype = payload.get('type')
                        
                        if ptype == 'offer':
                            if pc: await pc.close()
                            pc = RTCPeerConnection()
                            pc.addTrack(CustomVideoTrack(self))
                            
                            @pc.on("icecandidate")
                            async def on_ice(c):
                                if c:
                                    await ws.send(json.dumps({"type": "webrtc_signal", "target_caretaker_channel": src, "payload": {"type": "candidate", "sdpMid": c.sdpMid, "sdpMLineIndex": c.sdpMLineIndex, "candidate": c.candidate}}))
                            
                            await pc.setRemoteDescription(RTCSessionDescription(sdp=payload['sdp'], type='offer'))
                            ans = await pc.createAnswer()
                            await pc.setLocalDescription(ans)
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
            except:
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


'''
--- OLD BACKUP CODE ---

"""
Assistive Face Mouse Control â€” Production-Ready Rewrite
=======================================================
Architecture:
  camera_loop  â†’ captures frames at 30fps
  ai_loop      â†’ processes frames: MediaPipe FaceMesh, gesture FSM, state updates
  mouse_loop   â†’ applies smoothed cursor movement at 60fps
  webrtc_loop  â†’ streams video to Flutter app via WebRTC

Gesture FSM (Finite State Machine):
  NORMAL  â”€â”€[sustained eye close â‰¥ 2s]â”€â”€â–¶  PAUSED
  PAUSED  â”€â”€[sustained eye close â‰¥ 2s]â”€â”€â–¶  NORMAL
  NORMAL  â”€â”€[double blink < 0.6s]       â”€â”€â–¶  CLICK  (momentary)
  
  âš  During PAUSE HOLD (counting towards toggle), blink accumulation is FROZEN.
  âš  500ms blackout after pause toggle prevents phantom clicks.

EAR Calibration:
  First 60 frames: collect open-eye EAR samples.
  BLINK_THRESHOLD = mean(samples) * 0.60   (60% of natural open-eye EAR)
  This is user-adaptive â€” no hardcoded value.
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
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
from aiortc.sdp import candidate_from_sdp
from av import VideoFrame

os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
warnings.filterwarnings('ignore')

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
#  Optional DeepFace (emotion-based pain detection)
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
try:
    from deepface import DeepFace
    HAS_DEEPFACE = True
except ImportError:
    print("âš ï¸  DeepFace not found. Facial Pain Detection disabled.")
    HAS_DEEPFACE = False

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
#  Patient ID from command line
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
if len(sys.argv) > 1:
    try:
        PATIENT_ID = int(sys.argv[1])
    except ValueError:
        PATIENT_ID = 1
else:
    PATIENT_ID = 1

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
#  Network endpoints
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
SOSERVER_IP = "http://127.0.0.1:8000"
SOS_URL     = f"{SOSERVER_IP}/myapp/TriggerSOS/"
WS_URL      = f"ws://127.0.0.1:8000/ws/node/{PATIENT_ID}/"

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
#  AI-SOS config â€” cached to avoid disk I/O every frame
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
CONFIG_PATH   = os.path.join(os.path.dirname(__file__), "ai_sos_config.json")
_sos_cache    = {'enabled': True, 'mtime': 0}

def is_ai_sos_enabled() -> bool:
    try:
        if not os.path.exists(CONFIG_PATH):
            return True
        mtime = os.path.getmtime(CONFIG_PATH)
        if mtime != _sos_cache['mtime']:
            with open(CONFIG_PATH, 'r') as f:
                _sos_cache['enabled'] = json.load(f).get("ai_sos_enabled", True)
            _sos_cache['mtime'] = mtime
    except Exception:
        pass
    return _sos_cache['enabled']

# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
#  Safe mouse move (keep cursor inside screen bounds)
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def safe_move(x, y, sw, sh):
    pyautogui.moveTo(max(5, min(sw - 5, x)), max(5, min(sh - 5, y)), _pause=False)


# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
#  WebRTC Video Track
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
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


# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
#  Gesture FSM States
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
class GestureState:
    NORMAL     = "NORMAL"      # Fully active
    PAUSE_HOLD = "PAUSE_HOLD"  # Eyes closed, counting towards pause/resume toggle
    PAUSED     = "PAUSED"      # Mouse movement frozen
    BLACKOUT   = "BLACKOUT"    # 500ms after toggle â€” ignore all blinks


# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
#  Main Face Mouse Tracker
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
class FaceMouseTracker:
    # â”€â”€ Tunable parameters â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    HEAD_DEAD_ZONE          = 0.010
    BASE_HEAD_SENSITIVITY   = 35
    ACCELERATION_FACTOR     = 60
    MAX_SPEED               = 70
    SMOOTHING_FACTOR        = 0.45

    # EAR calibration â€” adaptive, set after calibration phase
    EAR_CAL_FRAMES          = 25      # frames to sample (takes ~1s at 25fps)
    EAR_OPEN_RATIO          = 0.55    # blink threshold = open_mean * 0.55
    EAR_FALLBACK_THRESHOLD  = 0.15    # used while calibration is in progress

    # Blink / double-click parameters
    EYE_CONFIRM_FRAMES  = 3       # consecutive frames needed to confirm eye state change
    DOUBLE_BLINK_WINDOW = 1.0     # seconds: time window for double-blink (was 0.6 â€” too tight)
    MIN_BLINK_DURATION  = 0.05    # minimum valid blink duration
    MAX_BLINK_DURATION  = 0.55    # maximum valid blink duration (was 0.4 â€” missed slower blinks)
    CLICK_COOLDOWN      = 0.80    # min time between consecutive clicks

    # Pause gesture
    PAUSE_HOLD_DURATION     = 2.00    # seconds eyes must stay closed to toggle pause
    PAUSE_TOGGLE_COOLDOWN   = 3.00    # min time between two pause toggles
    POST_TOGGLE_BLACKOUT    = 0.50    # seconds after toggle where blinks are ignored

    # Mouth scroll / choking
    # IMPORTANT: _get_mouth_ratio() returns raw normalized Y-distance (|top_y - bot_y|),
    # NOT a ratio, so thresholds are small values in 0.0-0.05 range.
    MOUTH_OPEN_THRESHOLD    = 0.025   # mouth clearly open (scroll trigger)
    CHOKING_MOUTH_THRESHOLD = 0.055   # mouth very wide open (SOS trigger)
    SCROLL_SPEED            = 30
    SCROLL_DEAD_ZONE        = 0.005

    # AI-SOS thresholds
    SOS_COOLDOWN            = 60.0
    FALL_TIME_THRESHOLD     = 20.0
    CHOKING_TIME_THRESHOLD  = 3.5
    SEIZURE_DISTANCE_THRESH = 3.0
    SEIZURE_TIME_WINDOW     = 3.0
    PAIN_TIME_THRESHOLD     = 6.0

    def __init__(self):
        self.screen_w, self.screen_h = pyautogui.size()
        pyautogui.FAILSAFE = False

        # Adaptive EAR threshold (set after calibration)
        self.ear_threshold        = self.EAR_FALLBACK_THRESHOLD
        self.ear_calibrated       = False
        self._ear_cal_samples     = []

        # Head position calibration
        self.neutral_nose_x       = None
        self.neutral_nose_y       = None
        self._head_cal_frames     = 0
        self._head_cal_target     = 25   # ~1 second at 25fps

        # Gesture FSM state
        self.gesture_state        = GestureState.NORMAL
        self._pause_hold_start    = None
        self._last_toggle_time    = 0
        self._blackout_start      = None

        # EAR hysteresis counters â€” require N consecutive frames to confirm state change.
        # This prevents a single noisy MediaPipe frame from triggering false blinks
        # or resetting the pause hold timer during sustained eye closure.
        self._consec_closed       = 0   # consecutive frames where both EARs < threshold
        self._consec_open         = 0   # consecutive frames where any EAR >= threshold

        # Blink / click tracking
        self._blink_times         = []
        self._eye_confirmed_closed = False  # debounced eye state (True = confirmed closed)
        self._eye_close_start     = None
        self._last_click_time     = 0

        # SOS state
        self.last_auto_sos_time   = 0

        # Shared state between ai_loop â†’ mouse_loop (protected by mouse_lock)
        self.target_dx            = 0.0
        self.target_dy            = 0.0
        self.target_scroll        = 0
        self.do_click             = False
        self.is_paused_flag       = False     # readable by mouse_loop
        self.mouse_lock           = threading.Lock()

        # Shared frame buffers (protected by frame_lock)
        self.latest_frame         = None
        self.display_frame        = None
        self.frame_lock           = threading.Lock()

        # Running flag
        self.running              = True

        # DeepFace emotion queue
        self.emotion_queue        = queue.Queue(maxsize=1)
        self.current_emotion      = "neutral"
        if HAS_DEEPFACE:
            threading.Thread(target=self._emotion_worker, daemon=True).start()

        # Threads
        self._cam_thread    = threading.Thread(target=self._camera_loop,   daemon=True)
        self._ai_thread     = threading.Thread(target=self._ai_loop,       daemon=True)
        self._mouse_thread  = threading.Thread(target=self._mouse_loop,    daemon=True)
        self._webrtc_thread = threading.Thread(target=self._start_webrtc,  daemon=True)

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  EAR â€” 6-Landmark Standard Formula
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _ear6(self, lm, p1, p2, p3, p4, p5, p6):
        """Standard 6-point Eye Aspect Ratio (Soukupova & Cech, 2016).
        Indices map to: outer-left, top-outer, top-inner, outer-right, bot-inner, bot-outer.
        """
        pt = lambda i: np.array([lm[i].x, lm[i].y])
        v1 = np.linalg.norm(pt(p2) - pt(p6))
        v2 = np.linalg.norm(pt(p3) - pt(p5))
        h  = np.linalg.norm(pt(p1) - pt(p4))
        return (v1 + v2) / (2.0 * h) if h > 1e-6 else 0.0

    def _get_both_ear(self, lm):
        """Returns (left_ear, right_ear) using 6 landmarks each."""
        # Left eye  â€” MediaPipe 468-landmark map
        L = self._ear6(lm, 33, 160, 158, 133, 153, 144)
        # Right eye
        R = self._ear6(lm, 362, 385, 387, 263, 373, 380)
        return L, R

    def _update_ear_calibration(self, left_ear, right_ear):
        """Collect open-eye EAR samples and set adaptive threshold once done."""
        if self.ear_calibrated:
            return
        avg = (left_ear + right_ear) / 2.0
        if avg > 0.10:  # Only record plausible open-eye values
            self._ear_cal_samples.append(avg)
        if len(self._ear_cal_samples) >= self.EAR_CAL_FRAMES:
            mean_open = float(np.mean(self._ear_cal_samples))
            self.ear_threshold = round(mean_open * self.EAR_OPEN_RATIO, 4)
            self.ear_calibrated = True
            print(f"âœ… EAR Calibrated: open_mean={mean_open:.4f}  threshold={self.ear_threshold:.4f}")

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Mouth Aspect Ratio (simple vertical/horizontal)
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _get_mouth_ratio(self, lm):
        """Returns the vertical gap between inner lips (landmark 13=upper, 14=lower).
        This is a raw normalized Y-distance, same scale as the original implementation.
        Range: ~0.002 (closed) to ~0.060 (wide open).
        """
        return abs(lm[14].y - lm[13].y)

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Gesture FSM â€” called every AI frame
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _process_eye_gestures(self, left_ear, right_ear, now):
        """
        Hysteresis-based eye gesture FSM.
        Uses frame-count confirmation before accepting eye state changes, so a
        single noisy MediaPipe frame cannot reset the pause timer or fake a blink.

        Pause gesture:  both eyes confirmed CLOSED for >= PAUSE_HOLD_DURATION seconds
        Double-blink:   two quick blinks (each 0.05â€“0.55s), both within 1.0s of each other
        """
        raw_closed = (left_ear < self.ear_threshold and right_ear < self.ear_threshold)
        do_click   = False
        gs         = self.gesture_state

        # â”€â”€ Update hysteresis counters â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        if raw_closed:
            self._consec_closed += 1
            self._consec_open    = 0
        else:
            self._consec_open   += 1
            self._consec_closed  = 0

        # State is only confirmed after EYE_CONFIRM_FRAMES consecutive frames
        confirmed_closed = (self._consec_closed >= self.EYE_CONFIRM_FRAMES)
        confirmed_open   = (self._consec_open   >= self.EYE_CONFIRM_FRAMES)

        # â”€â”€ BLACKOUT: ignore all gestures for POST_TOGGLE_BLACKOUT after toggle â”€â”€
        if gs == GestureState.BLACKOUT:
            if now - self._blackout_start >= self.POST_TOGGLE_BLACKOUT:
                self._blink_times.clear()
                self._eye_confirmed_closed = False
                self._eye_close_start      = None
                self._consec_closed        = 0
                self._consec_open          = 0
                self.gesture_state = (
                    GestureState.PAUSED if self.is_paused_flag else GestureState.NORMAL
                )
            return do_click

        # â”€â”€ PAUSE HOLD: start/stop timer using confirmed (debounced) state â”€â”€
        # Using confirmed_closed means a 1-2 frame EAR spike does NOT reset the timer.
        if confirmed_closed:
            if self._pause_hold_start is None:
                self._pause_hold_start = now
            else:
                hold_duration = now - self._pause_hold_start
                cooldown_ok   = (now - self._last_toggle_time) >= self.PAUSE_TOGGLE_COOLDOWN
                if hold_duration >= self.PAUSE_HOLD_DURATION and cooldown_ok:
                    self.is_paused_flag    = not self.is_paused_flag
                    self._last_toggle_time  = now
                    self._pause_hold_start  = None
                    self._blackout_start    = now
                    self.gesture_state      = GestureState.BLACKOUT
                    print(f"â¸ï¸  Mouse {'PAUSED' if self.is_paused_flag else 'RESUMED'}")
                    try:
                        import winsound
                        winsound.Beep(500 if self.is_paused_flag else 1200, 300)
                    except Exception:
                        pass
                    return do_click
        elif confirmed_open:
            # Only reset pause hold timer once eyes are CONFIRMED open (not on a noisy frame)
            self._pause_hold_start = None

        # â”€â”€ DOUBLE-BLINK: only in NORMAL state, using confirmed eye transitions â”€â”€
        if self.gesture_state == GestureState.NORMAL:
            # Rising edge: eyes confirmed closed and were NOT previously confirmed closed
            if confirmed_closed and not self._eye_confirmed_closed:
                self._eye_confirmed_closed = True
                self._eye_close_start      = now

            # Falling edge: eyes confirmed open and were previously confirmed closed
            elif confirmed_open and self._eye_confirmed_closed:
                self._eye_confirmed_closed = False
                if self._eye_close_start is not None:
                    duration              = now - self._eye_close_start
                    self._eye_close_start = None

                    if self.MIN_BLINK_DURATION <= duration <= self.MAX_BLINK_DURATION:
                        self._blink_times.append(now)
                        # Drop stale blinks outside the window
                        self._blink_times = [
                            t for t in self._blink_times
                            if now - t <= self.DOUBLE_BLINK_WINDOW
                        ]
                        # Fire click on 2nd valid blink within the window
                        if len(self._blink_times) >= 2:
                            if now - self._last_click_time >= self.CLICK_COOLDOWN:
                                do_click               = True
                                self._last_click_time  = now
                                self._blink_times.clear()

        return do_click

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Camera Loop
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _camera_loop(self):
        cap = cv2.VideoCapture(0)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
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

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  AI Loop â€” Face + Gesture processing
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _ai_loop(self):
        face_mesh = mp.solutions.face_mesh.FaceMesh(
            refine_landmarks         = True,
            max_num_faces            = 1,
            min_detection_confidence = 0.5,   # lower = less 'no face' flicker
            min_tracking_confidence  = 0.5,
        )
        draw_spec_mesh = mp.solutions.drawing_utils.DrawingSpec(color=(0,255,0), thickness=1, circle_radius=0)
        draw_spec_conn = mp.solutions.drawing_utils.DrawingSpec(color=(0,100,0), thickness=1)

        # Local state for AI features
        prev_nose        = None
        seizure_hist     = []
        face_absent_t    = None
        mouth_open_t     = None
        pain_t           = None

        last_frame_id = None   # for deduplication â€” skip if same frame as last tick

        while self.running:
            frame = None
            with self.frame_lock:
                if self.latest_frame is not None:
                    # Only process if the camera has delivered a new frame
                    if id(self.latest_frame) != last_frame_id:
                        frame = self.latest_frame.copy()
                        last_frame_id = id(self.latest_frame)
            if frame is None:
                time.sleep(0.005)
                continue

            now  = time.time()
            rgb  = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res  = face_mesh.process(rgb)
            ai   = is_ai_sos_enabled()

            # â”€â”€ Default status â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
            st_text  = "No face detected"
            st_color = (0, 0, 255)

            # â”€â”€ Face absent â†’ fall detection â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
            if not res.multi_face_landmarks:
                if ai:
                    face_absent_t = face_absent_t or now
                    absent = now - face_absent_t
                    if absent > self.FALL_TIME_THRESHOLD:
                        self._trigger_sos("Patient Out of Bed / Possible Fall")
                        face_absent_t = now
                    pct = min(absent / self.FALL_TIME_THRESHOLD * 100, 100)
                    cv2.putText(frame, f"Face absent: {absent:.0f}s ({pct:.0f}% to SOS)",
                                (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 165, 255), 1)
            else:
                face_absent_t = None
                face = res.multi_face_landmarks[0]
                lm   = face.landmark

                mp.solutions.drawing_utils.draw_landmarks(
                    frame, face,
                    mp.solutions.face_mesh.FACEMESH_TESSELATION,
                    draw_spec_mesh, draw_spec_conn
                )

                nose = lm[1]

                # â”€â”€ Head calibration phase â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                # EAR calibration and gesture FSM run during head-cal too,
                # so gestures are available even before the cursor activates.
                left_ear, right_ear = self._get_both_ear(lm)
                self._update_ear_calibration(left_ear, right_ear)

                if self.neutral_nose_x is None:
                    self._head_cal_frames += 1
                    st_text  = f"Calibrating... {self._head_cal_frames}/{self._head_cal_target} (keep head still)"
                    st_color = (255, 165, 0)
                    if self._head_cal_frames >= self._head_cal_target:
                        self.neutral_nose_x = nose.x
                        self.neutral_nose_y = nose.y
                        print("\u2705 Head calibration done. Cursor active!")
                    # Process eye gestures even during calibration (blink/pause still work)
                    self._process_eye_gestures(left_ear, right_ear, now)
                else:
                    # â”€â”€ Compute head movement â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    dx = nose.x - self.neutral_nose_x
                    dy = nose.y - self.neutral_nose_y
                    if abs(dx) < self.HEAD_DEAD_ZONE: dx = 0
                    if abs(dy) < self.HEAD_DEAD_ZONE: dy = 0

                    accel_x = 1.0 + abs(dx) * self.ACCELERATION_FACTOR
                    accel_y = 1.0 + abs(dy) * self.ACCELERATION_FACTOR
                    move_x  = max(-self.MAX_SPEED, min(self.MAX_SPEED, dx * self.BASE_HEAD_SENSITIVITY * accel_x))
                    move_y  = max(-self.MAX_SPEED, min(self.MAX_SPEED, dy * self.BASE_HEAD_SENSITIVITY * accel_y))

                    # â”€â”€ Seizure detection â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    if ai and prev_nose is not None:
                        dist = math.hypot(nose.x - prev_nose[0], nose.y - prev_nose[1])
                        seizure_hist.append((now, dist))
                    seizure_hist = [(t, v) for t, v in seizure_hist if now - t <= self.SEIZURE_TIME_WINDOW]
                    total_dist   = sum(v for _, v in seizure_hist)
                    if ai and total_dist >= self.SEIZURE_DISTANCE_THRESH:
                        self._trigger_sos("Seizure & Erratic Head Movement")
                        seizure_hist.clear()
                    prev_nose = (nose.x, nose.y)

                    # â”€â”€ Mouth / scroll detection â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    mouth_ratio = self._get_mouth_ratio(lm)
                    is_mouth_open    = mouth_ratio > self.MOUTH_OPEN_THRESHOLD
                    is_choking_mouth = mouth_ratio > self.CHOKING_MOUTH_THRESHOLD

                    if ai and is_choking_mouth:
                        mouth_open_t = mouth_open_t or now
                        choke_dur    = now - mouth_open_t
                        if choke_dur > self.CHOKING_TIME_THRESHOLD:
                            self._trigger_sos("Respiratory Distress / Choking")
                            mouth_open_t = now
                        st_text  = f"CHOKING WARNING: {choke_dur:.1f}s"
                        st_color = (0, 0, 255)
                    elif not is_choking_mouth:
                        mouth_open_t = None

                    # â”€â”€ EAR + gesture FSM â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    # left_ear/right_ear already computed at top of face-detected block
                    if not self.ear_calibrated:
                        ear_st = f"EAR cal: {len(self._ear_cal_samples)}/{self.EAR_CAL_FRAMES}"
                    else:
                        ear_st = f"Th:{self.ear_threshold:.3f}"

                    both_eyes_closed = (left_ear < self.ear_threshold and right_ear < self.ear_threshold)

                    # Run gesture FSM â€” returns whether a click should fire
                    do_click = self._process_eye_gestures(left_ear, right_ear, now)

                    is_paused = self.is_paused_flag
                    gs        = self.gesture_state

                    # â”€â”€ Determine cursor / scroll targets â”€â”€â”€
                    target_dx     = 0.0
                    target_dy_val = 0.0
                    target_scroll = 0

                    if is_paused or gs == GestureState.BLACKOUT:
                        st_text  = "PAUSED  |  close eyes 2s to resume"
                        st_color = (128, 128, 128)
                        do_click = False
                    elif is_mouth_open:
                        # Scroll mode: head Y controls direction, not cursor
                        if abs(dy) > self.SCROLL_DEAD_ZONE:
                            target_scroll = int(-dy * self.SCROLL_SPEED * 3)
                        if not is_choking_mouth:
                            st_text  = "SCROLL MODE  (open mouth + tilt head)"
                            st_color = (255, 0, 255)
                    else:
                        # Normal cursor mode
                        target_dx     = move_x
                        target_dy_val = move_y
                        if do_click:
                            st_text  = "CLICK!"
                            st_color = (0, 255, 255)
                        elif abs(move_x) > 0.1 or abs(move_y) > 0.1:
                            st_text  = "Moving"
                            st_color = (0, 255, 0)
                        else:
                            st_text  = "Ready"
                            st_color = (0, 200, 0)

                    # â”€â”€ Push to shared state â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    with self.mouse_lock:
                        self.target_dx     = target_dx
                        self.target_dy     = target_dy_val
                        self.is_paused_flag = is_paused or (gs == GestureState.BLACKOUT)
                        if do_click:
                            self.do_click = True
                        if target_scroll != 0:
                            self.target_scroll = target_scroll

                    # â”€â”€ DeepFace emotion / pain SOS â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    if HAS_DEEPFACE and ai:
                        if self.emotion_queue.empty():
                            try: self.emotion_queue.put_nowait(rgb)
                            except queue.Full: pass
                        cv2.putText(frame, f"Emotion: {self.current_emotion.upper()}",
                                    (frame.shape[1] - 200, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0,255,255), 1)
                        if self.current_emotion in ['fear', 'sad', 'angry']:
                            pain_t = pain_t or now
                            if now - pain_t > self.PAIN_TIME_THRESHOLD:
                                self._trigger_sos(f"Facial Distress: {self.current_emotion.upper()}")
                                pain_t = now
                        else:
                            pain_t = None

                    # â”€â”€ HUD overlays â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    # EAR values row (raw_closed = instant reading, confirmed = debounced)
                    raw_closed_now = (left_ear < self.ear_threshold and right_ear < self.ear_threshold)
                    ear_color = (0, 0, 255) if self._eye_confirmed_closed else (200, 200, 200)
                    cv2.putText(frame,
                                f"L-EAR:{left_ear:.3f}  R-EAR:{right_ear:.3f}  {ear_st}  [{self._consec_closed}f]",
                                (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.45, ear_color, 1)

                    # Mouth ratio (helps tune threshold)
                    m_color = (255, 0, 255) if is_mouth_open else (200, 200, 200)
                    cv2.putText(frame,
                                f"Mouth:{mouth_ratio:.4f} (th:{self.MOUTH_OPEN_THRESHOLD:.3f})",
                                (10, 165), cv2.FONT_HERSHEY_SIMPLEX, 0.45, m_color, 1)

                    # Eye state (use raw for display, confirmed for action)
                    cv2.putText(frame, "Eyes: CLOSED" if raw_closed_now else "Eyes: open",
                                (10, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                                (0, 0, 255) if self._eye_confirmed_closed else (0, 200, 0), 2)

                    # Blink counter
                    if len(self._blink_times) > 0:
                        cv2.putText(frame, f"Blinks: {len(self._blink_times)}/2  (double-blink to click)",
                                    (10, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1)

                    # Pause hold progress bar (show as soon as raw eye is closed)
                    if raw_closed_now and self._pause_hold_start is not None:
                        held     = now - self._pause_hold_start
                        progress = min(held / self.PAUSE_HOLD_DURATION, 1.0)
                        bw       = frame.shape[1] - 20
                        by       = frame.shape[0] - 10
                        cv2.rectangle(frame, (10, by - 8), (10 + bw, by), (40, 40, 40), -1)
                        bar_col  = (0, 100, 255) if is_paused else (0, 220, 0)
                        cv2.rectangle(frame, (10, by - 8), (10 + int(progress * bw), by), bar_col, -1)
                        action   = "resume" if is_paused else "pause"
                        cv2.putText(frame, f"Hold to {action}: {held:.1f}/{self.PAUSE_HOLD_DURATION}s",
                                    (10, by - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.52, bar_col, 2)

                    # PAUSED banner
                    if is_paused or gs == GestureState.BLACKOUT:
                        ov = frame.copy()
                        cv2.rectangle(ov, (0, 0), (frame.shape[1], 54), (20, 20, 180), -1)
                        cv2.addWeighted(ov, 0.65, frame, 0.35, 0, frame)
                        cv2.putText(frame, "MOUSE PAUSED  |  Close eyes 2s to resume",
                                    (8, 37), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (255, 255, 255), 2)

                    # Seizure progress
                    if ai:
                        cv2.putText(frame, f"Motion:{total_dist:.2f}/{self.SEIZURE_DISTANCE_THRESH}",
                                    (10, 140), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 165, 255), 1)

            # â”€â”€ Main status line (always rendered) â”€â”€â”€â”€â”€â”€â”€â”€â”€
            cv2.putText(frame, st_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, st_color, 2)
            cv2.putText(frame, f"AI-SOS: {'ON' if ai else 'OFF'}",
                        (frame.shape[1] - 120, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (0, 200, 0) if ai else (0, 0, 200), 1)
            cv2.putText(frame, "ESC: exit  |  Double-blink: click  |  Mouth open + tilt: scroll",
                        (10, frame.shape[0] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (180, 180, 180), 1)

            with self.frame_lock:
                self.display_frame = frame

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Mouse Loop â€” 60 Hz smoothed cursor movement
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _mouse_loop(self):
        smooth_x = 0.0
        smooth_y = 0.0
        target_fps    = 60
        frame_time    = 1.0 / target_fps

        while self.running:
            t0 = time.time()

            with self.mouse_lock:
                tx          = self.target_dx
                ty          = self.target_dy
                do_click    = self.do_click
                scroll      = self.target_scroll
                is_paused   = self.is_paused_flag
                self.do_click      = False
                self.target_scroll = 0

            if is_paused:
                # Instantly stop any cursor drift
                smooth_x = 0.0
                smooth_y = 0.0
            else:
                smooth_x = smooth_x * (1 - self.SMOOTHING_FACTOR) + tx * self.SMOOTHING_FACTOR
                smooth_y = smooth_y * (1 - self.SMOOTHING_FACTOR) + ty * self.SMOOTHING_FACTOR

                if abs(smooth_x) > 0.1 or abs(smooth_y) > 0.1:
                    cx, cy = pyautogui.position()
                    safe_move(cx + int(smooth_x), cy + int(smooth_y), self.screen_w, self.screen_h)

                if do_click:
                    pyautogui.click()

                if scroll != 0:
                    pyautogui.scroll(scroll)

            elapsed = time.time() - t0
            if elapsed < frame_time:
                time.sleep(frame_time - elapsed)

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Auto-SOS trigger (rate-limited)
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _trigger_sos(self, reason: str):
        now = time.time()
        if now - self.last_auto_sos_time < self.SOS_COOLDOWN:
            return
        self.last_auto_sos_time = now
        print(f"\nðŸš¨ AI AUTO-SOS: {reason}")
        def _post():
            try:
                requests.post(SOS_URL, data={'pid': PATIENT_ID, 'reason': reason}, timeout=5)
                import winsound
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
            except Exception as e:
                print(f"SOS post failed: {e}")
        threading.Thread(target=_post, daemon=True).start()

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Emotion Worker (DeepFace, runs in background thread)
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _emotion_worker(self):
        while self.running:
            try:
                frame = self.emotion_queue.get(timeout=1)
                res = DeepFace.analyze(frame, actions=['emotion'],
                                       enforce_detection=False, silent=True)
                self.current_emotion = (res[0] if isinstance(res, list) else res).get(
                    'dominant_emotion', 'neutral')
            except (queue.Empty, Exception):
                pass

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  WebRTC Signaling Loop
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _start_webrtc(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._webrtc_loop())

    async def _webrtc_loop(self):
        pc           = None
        retry_delay  = 3
        while self.running:
            try:
                async with websockets.connect(WS_URL) as ws:
                    retry_delay = 3
                    print(f"ðŸ“¡ WebRTC Node Connected: {WS_URL}")
                    async for raw in ws:
                        data    = json.loads(raw)
                        src     = data.get('source_caretaker')
                        payload = data.get('payload', {})
                        ptype   = payload.get('type')

                        if ptype == 'offer':
                            if pc:
                                await pc.close()
                            pc = RTCPeerConnection()
                            pc.addTrack(CustomVideoTrack(self))

                            @pc.on("icecandidate")
                            async def on_ice(c):
                                if c:
                                    await ws.send(json.dumps({
                                        "type": "webrtc_signal",
                                        "target_caretaker_channel": src,
                                        "payload": {
                                            "type": "candidate",
                                            "sdpMid": c.sdpMid,
                                            "sdpMLineIndex": c.sdpMLineIndex,
                                            "candidate": c.candidate,
                                        }
                                    }))

                            await pc.setRemoteDescription(
                                RTCSessionDescription(sdp=payload['sdp'], type='offer'))
                            ans = await pc.createAnswer()
                            await pc.setLocalDescription(ans)
                            await ws.send(json.dumps({
                                "type": "webrtc_signal",
                                "target_caretaker_channel": src,
                                "payload": {"type": "answer", "sdp": pc.localDescription.sdp}
                            }))
                            print("ðŸŽ¥ WebRTC Answer sent. Streaming.")

                        elif ptype == 'candidate' and pc:
                            try:
                                cs = payload.get('candidate', '')
                                if cs.startswith('candidate:'):
                                    cs = cs[10:]
                                cand = candidate_from_sdp(cs)
                                cand.sdpMid        = payload.get('sdpMid')
                                cand.sdpMLineIndex = payload.get('sdpMLineIndex')
                                await pc.addIceCandidate(cand)
                            except Exception as ce:
                                print(f"ICE error (ignored): {ce}")

                        elif ptype == 'stop' and pc:
                            await pc.close()
                            pc = None
                            print("ðŸ›‘ WebRTC stopped by caretaker.")

            except Exception as e:
                print(f"âš ï¸  WebRTC error: {e}. Retry in {retry_delay}s")
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 60)

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Main Entry Point
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def main_loop(self):
        self._cam_thread.start()
        self._ai_thread.start()
        self._mouse_thread.start()
        self._webrtc_thread.start()

        print("\nâ³ Calibrating... Keep head straight and eyes naturally open.\n")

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
            if key == 27:   # ESC
                break

            if window_created:
                try:
                    if cv2.getWindowProperty("Assistive Face Mouse Control", cv2.WND_PROP_VISIBLE) < 1:
                        break
                except cv2.error:
                    pass

        self.running = False
        cv2.destroyAllWindows()
        print("\nðŸ‘‹ Face Mouse Control stopped.")


# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
#  Entry point
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
if __name__ == "__main__":
    print("ðŸŽ® Assistive Face Mouse Control  (Patient ID:", PATIENT_ID, ")")
    print("=" * 60)
    print("  â€¢ Tilt head          â†’ move cursor")
    print("  â€¢ Double-blink       â†’ left click")
    print("  â€¢ Mouth open + tilt  â†’ scroll")
    print("  â€¢ Hold eyes closed â‰¥ 2s â†’ pause / resume mouse")
    print("  â€¢ ESC                â†’ exit")
    print("=" * 60)
    try:
        t = FaceMouseTracker()
        t.main_loop()
    except KeyboardInterrupt:
        print("\nâš ï¸  Interrupted")
        t.running = False
        cv2.destroyAllWindows()
    except Exception as ex:
        print(f"\nâŒ Error: {ex}")
        import traceback
        traceback.print_exc()
'''

