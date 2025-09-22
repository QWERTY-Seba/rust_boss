import cv2
import numpy as np
import mss
import win32gui
import time
from pynput import mouse

# === CONFIGURACIÓN ===
WINDOW_TITLE = "Rust"
SIGNATURE_BOX_SIZE = 200
MIN_MATCHES = 10
MAX_SECONDS = 30

akaze = cv2.AKAZE_create()

# === FUNCIONES ===

def find_window(title):
    def enum_handler(hwnd, result):
        if win32gui.IsWindowVisible(hwnd) and title in win32gui.GetWindowText(hwnd):
            result.append(hwnd)
    result = []
    win32gui.EnumWindows(enum_handler, result)
    return result[0] if result else None

def capture_window_center(hwnd, size):
    rect = win32gui.GetClientRect(hwnd)
    left, top = win32gui.ClientToScreen(hwnd, (0, 0))
    w, h = rect[2], rect[3]
    cx, cy = left + w // 2, top + h // 2
    bbox = {"top": cy - size // 2, "left": cx - size // 2, "width": size, "height": size}
    with mss.mss() as sct:
        img = np.array(sct.grab(bbox))
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

def capture_window_full(hwnd):
    rect = win32gui.GetClientRect(hwnd)
    left, top = win32gui.ClientToScreen(hwnd, (0, 0))
    bbox = {"top": top, "left": left, "width": rect[2], "height": rect[3]}
    with mss.mss() as sct:
        img = np.array(sct.grab(bbox))
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

def detect_boss(frame, des_ref, kp_ref, min_matches=10):
    kp_frame, des_frame = akaze.detectAndCompute(frame, None)
    if des_frame is None or kp_frame is None:
        return None, []
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
    matches = matcher.match(des_ref, des_frame)
    matches = sorted(matches, key=lambda x: x.distance)
    best_matches = matches[:30]
    if len(best_matches) >= min_matches:
        pts_frame = np.float32([kp_frame[m.trainIdx].pt for m in best_matches]).reshape(-1, 2)
        center = np.mean(pts_frame, axis=0)
        distances = np.linalg.norm(pts_frame - center, axis=1)
        filtered_pts = pts_frame[distances < 100]
        if len(filtered_pts) >= min_matches:
            x, y, w, h = cv2.boundingRect(filtered_pts)
            return (x, y, w, h), best_matches
    return None, []

# === ESPERA DE CLICK ===
def wait_for_click():
    print("[INFO] Esperando click izquierdo para capturar imagen...")
    clicked = [False]

    def on_click(x, y, button, pressed):
        if pressed and button.name == "left":
            clicked[0] = True
            return False  # Detener listener

    with mouse.Listener(on_click=on_click) as listener:
        listener.join()
    print("[INFO] Click detectado. Capturando firma...")

# === MAIN ===
print("[INFO] Buscando ventana del juego...")
hwnd = find_window(WINDOW_TITLE)
if hwnd is None:
    print("[ERROR] No se encontró la ventana del juego.")
    exit()

wait_for_click()
signature_img = capture_window_center(hwnd, SIGNATURE_BOX_SIZE)
kp_ref, des_ref = akaze.detectAndCompute(signature_img, None)
if des_ref is None:
    print("[ERROR] No se pudieron extraer características del jefe.")
    exit()

print("[INFO] Iniciando detección en tiempo real...")
start_time = time.time()

while True:
    elapsed = time.time() - start_time
    if elapsed > MAX_SECONDS:
        print("[INFO] Tiempo máximo alcanzado.")
        break

    frame = capture_window_full(hwnd)
    bbox, matches = detect_boss(frame, des_ref, kp_ref)

    output = frame.copy()
    if bbox:
        x, y, w, h = bbox
        cv2.rectangle(output, (x, y), (x + w, y + h), (0, 255, 0), 2)
        cv2.putText(output, "Jefe detectado", (x, y - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    else:
        cv2.putText(output, "No detectado", (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)

    cv2.imshow("Detector AKAZE - Rust", output)
    key = cv2.waitKey(1)
    if key == 27:  # ESC
        print("[INFO] Usuario cerró manualmente.")
        break

cv2.destroyAllWindows()
