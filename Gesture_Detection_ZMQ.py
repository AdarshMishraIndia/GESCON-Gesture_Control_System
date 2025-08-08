import cv2
import mediapipe as mp
import zmq
import subprocess
import time
import os
import threading
import signal
import AI 
import STT


def run_ai_thread():
    try:
        AI.listen_for_wake_word()
    except Exception as e:
        print(f"[AI Thread Error] {e}")

# Start AI.py in a separate thread
ai_thread = threading.Thread(target=run_ai_thread, daemon=True)
ai_thread.start()

# Path to the backend executable
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
GESCON_BACKEND_PATH = os.path.join(SCRIPT_DIR, "GESCON_Backend.exe")
# Start GESCON_Backend.exe
backend_process = subprocess.Popen(GESCON_BACKEND_PATH)

# Initialize ZeroMQ context and DEALER socket
context = zmq.Context()
socket = context.socket(zmq.DEALER)
socket.identity = f"gesture-{os.getpid()}".encode("ascii")  # Unique identity for DEALER
socket.connect("tcp://127.0.0.1:5555")

# Set video resolution
VIDEO_WIDTH = 1280
VIDEO_HEIGHT = 720

# Initialize webcam
cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, VIDEO_WIDTH)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, VIDEO_HEIGHT)

# Screen setup
screen_width, screen_height = 1920, 1080
screen_aspect_ratio = screen_width / screen_height

# Interaction and gesture zones
interaction_box_margin = 240
gesture_box_margin = max(VIDEO_WIDTH, VIDEO_HEIGHT)

box_width = VIDEO_WIDTH - interaction_box_margin
box_height = int(box_width / screen_aspect_ratio)
if box_height > (VIDEO_HEIGHT - interaction_box_margin):
    box_height = VIDEO_HEIGHT - interaction_box_margin
    box_width = int(box_height * screen_aspect_ratio)

x1, y1 = (VIDEO_WIDTH - box_width) // 2, (VIDEO_HEIGHT - box_height) // 2
x2, y2 = x1 + box_width, y1 + box_height

gesture_x1 = max(0, x1 - gesture_box_margin)
gesture_y1 = max(0, y1 - gesture_box_margin)
gesture_x2 = min(VIDEO_WIDTH, x2 + gesture_box_margin)
gesture_y2 = min(VIDEO_HEIGHT, y2 + gesture_box_margin)

# Initialize Mediapipe hand tracking
hand_detector = mp.solutions.hands.Hands(max_num_hands=1)
drawing_utils = mp.solutions.drawing_utils

# Variables
smooth_x, smooth_y = 0, 0
smoothing_factor = 0.35
dragging = False
last_action_time = 0
recent_apps_open = False
action_delay = 1
gesture_start_time = None
last_double_click_time = 0

# Function to count raised fingers
def count_fingers(landmarks):
    fingers = []
    fingers.append(landmarks[4].x < landmarks[3].x)  # Thumb
    fingers.extend([landmarks[i].y < landmarks[i - 2].y for i in [8, 12, 16, 20]])
    return fingers

# Function to send commands to the backend using DEALER
def send_command(command):
    socket.send_string(command)
    poller = zmq.Poller()
    poller.register(socket, zmq.POLLIN)
    socks = dict(poller.poll(1000))  # Wait up to 1000ms
    if socket in socks:
        response = socket.recv_string()
        return response
    else:
        print("[Warning] No response from backend.")
        return None

# Function to perform action with cooldown
def perform_action(action_command, gesture_time):
    global last_action_time
    if time.time() - last_action_time > action_delay:
        send_command(action_command)
        last_action_time = gesture_time

while True:
    _, frame = cap.read()
    frame = cv2.flip(frame, 1)
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    results = hand_detector.process(rgb_frame)
    hands = results.multi_hand_landmarks

    if hands:
        hand = hands[0]
        drawing_utils.draw_landmarks(frame, hand)
        landmarks = hand.landmark

        # Calculate median point between landmarks 9 and 13
        median_x = int((landmarks[9].x + landmarks[13].x) / 2 * VIDEO_WIDTH)
        median_y = int((landmarks[9].y + landmarks[13].y) / 2 * VIDEO_HEIGHT)

        # Check if median point is inside the interaction box
        if x1 <= median_x <= x2 and y1 <= median_y <= y2:
            target_x = (median_x - x1) * (screen_width / box_width)
            target_y = (median_y - y1) * (screen_height / box_height)
            smooth_x += (target_x - smooth_x) * smoothing_factor
            smooth_y += (target_y - smooth_y) * smoothing_factor
            send_command(f"move {int(smooth_x)} {int(smooth_y)}")

        fingers = count_fingers(landmarks)
        gesture_time = time.time()

        # Single/Double Click Gesture
        if fingers[1] and fingers[2] and not fingers[3] and not fingers[4]:
            if gesture_start_time is None:
                send_command("click")
                gesture_start_time = time.time()
            elif time.time() - gesture_start_time > 0.5:
                if time.time() - last_double_click_time > 1:
                    send_command("double_click")
                    last_double_click_time = time.time()
                    gesture_start_time = None
        else:
            if gesture_start_time is not None and time.time() - gesture_start_time <= 0.5:
                pass
            gesture_start_time = None

        # Right Click Gesture
        if fingers.count(True) == 3 and fingers[1] and fingers[2] and fingers[3]:
            perform_action("right_click", gesture_time)

        # Five Finger Gesture for Recent Apps
        if fingers.count(True) == 5 and all(fingers):
            if time.time() - last_action_time > 1.5:
                perform_action("recent_apps_toggle", gesture_time)
                recent_apps_open = not recent_apps_open
            last_action_time = time.time()
        
        # Four Fingers to Trigger STT
        # Four Fingers to Trigger STT (now called in the main thread)
        if fingers.count(True) == 4 and all(fingers[1:5]):
            if time.time() - last_action_time > 1.0:  # Add slight cooldown
                STT.main()  # Directly call STT.main() in the main thread
                last_action_time = time.time()


        # Drag Gesture
        if fingers.count(True) == 0:
            if not dragging:
                send_command("drag_start")
                dragging = True
        else:
            if dragging:
                send_command("drag_stop")
                dragging = False

    # Draw interaction and gesture boxes
    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
    cv2.rectangle(frame, (gesture_x1, gesture_y1), (gesture_x2, gesture_y2), (0, 255, 255), 1)

    cv2.imshow("Gesture Controlled Mouse", frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

# Cleanup
backend_process.terminate()
try:
    backend_process.wait(timeout=2)
except subprocess.TimeoutExpired:
    os.kill(backend_process.pid, signal.SIGTERM)

socket.close()
context.term()
cap.release()
cv2.destroyAllWindows()