# ==========================================
# FILE 1: myapp/camera_service.py
# Shared camera service - both files use this
# ==========================================
import cv2
import threading
import time


class CameraService:
    """Singleton camera service - shares ONE camera between multiple apps"""
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, 'initialized'):
            print("📷 Starting camera service...")
            self.cap = cv2.VideoCapture(0)
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

            # Add DirectShow backend for Windows (fixes the grab error)
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))

            self.frame = None
            self.ret = False
            self.running = True
            self.frame_lock = threading.Lock()
            self.last_read_time = time.time()

            # Start background capture thread
            self.thread = threading.Thread(target=self._capture_loop, daemon=True)
            self.thread.start()

            # Wait for first frame
            time.sleep(0.5)

            self.initialized = True
            print("✅ Camera service ready!")

    def _capture_loop(self):
        """Background thread that continuously reads from camera"""
        while self.running:
            ret, frame = self.cap.read()

            if ret:
                with self.frame_lock:
                    self.ret = ret
                    self.frame = frame
                    self.last_read_time = time.time()

            # Small delay to prevent CPU overload
            time.sleep(0.01)  # ~100 FPS max

    def get_frame(self):
        """Get the latest frame (thread-safe)"""
        with self.frame_lock:
            if self.frame is not None:
                return self.ret, self.frame.copy()
            return False, None

    def is_opened(self):
        """Check if camera is working"""
        return self.cap.isOpened()

    def release(self):
        """Release camera (call on shutdown)"""
        print("📷 Stopping camera service...")
        self.running = False
        if self.thread.is_alive():
            self.thread.join(timeout=1.0)
        self.cap.release()
        print("✅ Camera released")