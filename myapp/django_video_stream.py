# myapp/views.py

import cv2
import time
import threading
from django.http import StreamingHttpResponse, JsonResponse

# Global camera instance
camera = None
stream_active = False
last_access_time = None
release_timer = None


def get_camera():
    """Get or create camera instance"""
    global camera, last_access_time

    if camera is None or not camera.isOpened():
        print("📷 Opening camera...")
        camera = cv2.VideoCapture(0)
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        time.sleep(0.5)  # Give camera time to initialize
        print("✅ Camera ready")

    last_access_time = time.time()
    return camera


def release_camera():
    """Release camera resources"""
    global camera, stream_active
    stream_active = False

    if camera is not None:
        camera.release()
        camera = None
        print("📷 Camera released")


def schedule_camera_release(delay=10):
    """Schedule camera release after delay"""
    global release_timer, stream_active

    # Cancel any existing timer
    if release_timer is not None:
        release_timer.cancel()

    def delayed_release():
        global last_access_time, stream_active

        # Only release if no activity and stream is not active
        if not stream_active and last_access_time is not None:
            time_since_access = time.time() - last_access_time
            if time_since_access >= delay:
                release_camera()
                print(f"⏰ Camera auto-released after {delay} seconds of inactivity")

    # Schedule the release
    release_timer = threading.Timer(delay, delayed_release)
    release_timer.daemon = True
    release_timer.start()


def gen_frames():
    """Generate frames for streaming"""
    global stream_active, last_access_time

    stream_active = True
    cam = get_camera()

    if not cam.isOpened():
        print("❌ Failed to open camera")
        return

    print("🎥 Streaming started")

    while stream_active:
        success, frame = cam.read()
        if not success:
            print("⚠️ Failed to read frame")
            time.sleep(0.1)
            continue

        last_access_time = time.time()

        # Encode frame as JPEG
        ret, buffer = cv2.imencode('.jpg', frame)
        if not ret:
            continue

        frame_bytes = buffer.tobytes()

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

    print("🎥 Streaming stopped")
    # Schedule camera release after 10 seconds
    schedule_camera_release(10)


def video_feed(request):
    """Django endpoint for video streaming"""
    return StreamingHttpResponse(
        gen_frames(),
        content_type='multipart/x-mixed-replace; boundary=frame'
    )


def stop_stream(request):
    """Endpoint to stop the stream (camera releases after 10 seconds)"""
    global stream_active
    stream_active = False

    # Schedule camera release after 10 seconds
    schedule_camera_release(10)

    return JsonResponse({
        'status': 'success',
        'message': 'Stream stopped, camera will release in 10 seconds'
    })


def release_now(request):
    """Force immediate camera release (optional endpoint)"""
    release_camera()
    return JsonResponse({
        'status': 'success',
        'message': 'Camera released immediately'
    })

