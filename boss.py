
# Crear carpeta para firmas visuales

import cv2
import numpy as np
import mss
import win32gui
import win32con
import win32api
import time
import keyboard
from pynput import mouse
import os

# --- CONFIGURACIÓN ---
CAPTURE_SIZE = 400

TEMPLATE_WIDTH = 60
TEMPLATE_HEIGHT = 140
STRIDE = 15
SIGNATURE_RES = (60, 140)
PREVIEW_SPACING = 10
NUM_PREVIEW_SIGNATURES = 3#CAPTURE_SIZE // TEMPLATE_WIDTH + PREVIEW_SPACING 
recent_signatures = []

CROSSHAIR_CORE_RADIUS = 2
CROSSHAIR_GAP = 30
CROSSHAIR_LINE_END = 60
CROSSHAIR_THICKNESS = 4

WINDOW_WIDTH = CAPTURE_SIZE
WINDOW_HEIGHT = CAPTURE_SIZE
AUTO_CAPTURE_INTERVAL = 0.5

SAVE_DIR = r"G:\ExtensionChrome\RUSTAUTO\firmas_guardadas"
os.makedirs(SAVE_DIR, exist_ok=True)

signatures = []
left_click_pressed = False
auto_capture_enabled = False
last_auto_capture = 0

def on_click(x, y, button, pressed):
    global left_click_pressed
    if button == mouse.Button.left:
        left_click_pressed = pressed

mouse.Listener(on_click=on_click).start()

def find_window(title_substring):
    def enum_callback(hwnd, results):
        title = win32gui.GetWindowText(hwnd)
        if title_substring.lower() == title.lower():
            results.append(hwnd)
    handles = []
    win32gui.EnumWindows(enum_callback, handles)
    return handles[0] if handles else None

def capture_window_center(hwnd, size):
    rect = win32gui.GetClientRect(hwnd)
    left, top = win32gui.ClientToScreen(hwnd, (0, 0))
    w = rect[2]
    h = rect[3]
    cx = left + w // 2
    cy = top + h // 2
    bbox = {
        "top": cy - size // 2,
        "left": cx - size // 2,
        "width": size,
        "height": size
    }
    with mss.mss() as sct:
        img = np.array(sct.grab(bbox))
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    
def add_signature_preview_bottom(base_img, previews):
    if not previews:
        return base_img

    base_h, base_w = base_img.shape[:2]
    preview_w, preview_h = SIGNATURE_RES
    spacing = PREVIEW_SPACING

    total_w = (preview_w + spacing) * len(previews) - spacing
    total_h = preview_h

    # Crea una imagen negra del alto necesario
    preview_row = np.zeros((preview_h, base_w, 3), dtype=np.uint8)

    x_offset = (base_w - total_w) // 2
    for i, sig in enumerate(previews):
        resized = sig.reshape((preview_h, preview_w, 3)).astype(np.uint8)
        x = x_offset + i * (preview_w + spacing)
        preview_row[:, x:x + preview_w] = resized

    return np.vstack((base_img, preview_row))


def remove_crosshair(img):
    h, w = img.shape[:2]
    cx, cy = w // 2, h // 2

    # Punto central (blur pequeño)
    cv2.circle(img, (cx, cy), CROSSHAIR_CORE_RADIUS, (0, 0, 0), -1)
    img[cy - 2:cy + 2, cx - 2:cx + 2] = cv2.GaussianBlur(img[cy - 2:cy + 2, cx - 2:cx + 2], (5, 5), 0)

    # Líneas horizontales
    for dx in [-1, 1]:
        start = cx + dx * CROSSHAIR_GAP
        end = cx + dx * CROSSHAIR_LINE_END
        left = min(start, end)
        right = max(start, end)
        img[cy - CROSSHAIR_THICKNESS//2 : cy + CROSSHAIR_THICKNESS//2 + 1, left:right] = \
            cv2.GaussianBlur(img[cy - CROSSHAIR_THICKNESS//2 : cy + CROSSHAIR_THICKNESS//2 + 1, left:right], (7, 7), 0)

    # Líneas verticales
    for dy in [-1, 1]:
        start = cy + dy * CROSSHAIR_GAP
        end = cy + dy * CROSSHAIR_LINE_END
        top = min(start, end)
        bottom = max(start, end)
        img[top:bottom, cx - CROSSHAIR_THICKNESS//2 : cx + CROSSHAIR_THICKNESS//2 + 1] = \
            cv2.GaussianBlur(img[top:bottom, cx - CROSSHAIR_THICKNESS//2 : cx + CROSSHAIR_THICKNESS//2 + 1], (7, 7), 0)

    return img

def get_signature(img):
    resized = cv2.resize(img, SIGNATURE_RES)
    return resized.flatten().astype(np.float32)


def is_complex_enough(patch, threshold=10.0):
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    return np.std(gray) > threshold

def is_not_blurry(patch, threshold=100.0):
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    return cv2.Laplacian(gray, cv2.CV_64F).var() > threshold

def find_best_match(img, signatures):
    if not signatures:
        return None, None
    h, w = img.shape[:2]
    best_score = float('inf')
    best_pos = None
    for y in range(0, h - TEMPLATE_HEIGHT + 1, STRIDE):
        for x in range(0, w - TEMPLATE_WIDTH + 1, STRIDE):
            patch = img[y:y+TEMPLATE_HEIGHT, x:x+TEMPLATE_WIDTH]
            sig = get_signature(patch)
            scores = [np.linalg.norm(sig - s) for s in signatures]
            score = np.mean(scores)
            if score < best_score:
                best_score = score
                best_pos = (x, y)
    return best_pos, best_score

def draw_template_guide(img):
    h, w = img.shape[:2]
    cx, cy = w // 2, h // 2
    top_left = (cx - TEMPLATE_WIDTH // 2, cy - TEMPLATE_HEIGHT // 2)
    bottom_right = (cx + TEMPLATE_WIDTH // 2, cy + TEMPLATE_HEIGHT // 2)
    cv2.rectangle(img, top_left, bottom_right, (255, 255, 0), 1)

def show_ontop(img, window_name="Tracking Preview"):
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, img.shape[1], img.shape[0])
    cv2.imshow(window_name, img)
    hwnd = win32gui.FindWindow(None, window_name)
    screen_width = win32api.GetSystemMetrics(0)
    win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST,
                          screen_width - img.shape[1], 0,
                          img.shape[1], img.shape[0], 0)
    cv2.waitKey(1)



# --- MAIN LOOP ---
target_title = "Rust"
hwnd = find_window(target_title)
if not hwnd:
    raise Exception(f"No se encontró ventana con '{target_title}'")

print("F9: Activar/Desactivar captura automática")
print("F10: Guardar firmas y salir")
print("ESC: Salir")

while True:
    frame_raw = capture_window_center(hwnd, CAPTURE_SIZE)
    frame_for_display = remove_crosshair(frame_raw.copy())
    draw_template_guide(frame_for_display)
    frame_for_firma = remove_crosshair(frame_raw.copy())

    best_pos, best_score = find_best_match(frame_for_display, signatures)
    if best_pos:
        x, y = best_pos
        cv2.rectangle(frame_for_display, (x, y), (x + TEMPLATE_WIDTH, y + TEMPLATE_HEIGHT), (0, 0, 255), 2)
        cv2.putText(frame_for_display, f"Score: {best_score:.1f}", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

    if auto_capture_enabled and left_click_pressed:
        now = time.time()
        if now - last_auto_capture > AUTO_CAPTURE_INTERVAL:
            cx = CAPTURE_SIZE // 2
            cy = CAPTURE_SIZE // 2
            sample = frame_for_firma[cy - TEMPLATE_HEIGHT//2:cy + TEMPLATE_HEIGHT//2,
                                    cx - TEMPLATE_WIDTH//2:cx + TEMPLATE_WIDTH//2]
            if is_complex_enough(sample) and is_not_blurry(sample):
                sig = get_signature(sample)
                signatures.append(sig)
                recent_signatures.append(sig)
                if len(recent_signatures) > NUM_PREVIEW_SIGNATURES:
                    recent_signatures.pop(0)
                print(f"[Auto] Firma aceptada ({len(signatures)} total)")
            else:
                print("[Auto] Firma descartada (simple o borrosa)")

            last_auto_capture = now

    if keyboard.is_pressed('f9'):
        auto_capture_enabled = not auto_capture_enabled
        print(">>> Captura automática:", "Activada" if auto_capture_enabled else "Desactivada")
        time.sleep(0.4)

    if keyboard.is_pressed('f10'):
        print(f"Guardando {len(signatures)} firmas...")
        for i, sig in enumerate(signatures):
            img = sig.reshape((SIGNATURE_RES[1], SIGNATURE_RES[0], 3)).astype(np.uint8)
            #img = cv2.resize(img, (TEMPLATE_WIDTH, TEMPLATE_HEIGHT), interpolation=cv2.INTER_NEAREST)
            path = os.path.join(SAVE_DIR, f"firma_{i}.png")
            cv2.imwrite(path, img)
        print("Firmas guardadas. Cerrando programa.")
        break

    if keyboard.is_pressed('esc'):
        break

    frame_with_preview = add_signature_preview_bottom(frame_for_display, recent_signatures)
    show_ontop(frame_with_preview)


    time.sleep(0.1)

cv2.destroyAllWindows()
