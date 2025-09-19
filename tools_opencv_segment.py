"""
tools_opencv_segment.py
Automasi: ambil captcha (base64) dari page, preprocess + segment huruf pakai OpenCV,
OCR tiap huruf dengan pytesseract, isi input dan klik submit via Selenium.
"""
import base64
import io
import time
from pathlib import Path

import numpy as np
import cv2
from PIL import Image
import pytesseract

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service as ChromeService

# ------------- CONFIG -------------
URL = "http://localhost:5173"
TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"  # sesuaikan di Windows
ITERATIONS = 1
WAIT_TIMEOUT = 8
DEBUG_SAVE = True  # simpan gambar intermediate untuk debugging
# whitelist karakter (sesuaikan dengan captcha yang dipakai)
WHITELIST = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
# -----------------------------------

# set tesseract path (Windows)
pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

def decode_base64_image(data_uri: str) -> np.ndarray:
    """Decode data:image/png;base64,... -> OpenCV image (BGR)"""
    assert data_uri.startswith("data:image")
    base64_data = data_uri.split(",", 1)[1]
    img_bytes = base64.b64decode(base64_data)
    nparr = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    return img

def remove_lines(img_gray: np.ndarray) -> np.ndarray:
    """
    Try to remove long horizontal and vertical lines using morphological ops:
    - detect horizontal/vertical line structures via large kernels
    - subtract them from thresholded image
    """
    # adaptive threshold to binary
    thr = cv2.adaptiveThreshold(img_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                cv2.THRESH_BINARY_INV, 15, 9)

    # horizontal kernel -> detect horizontal lines
    horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 1))
    detect_h = cv2.morphologyEx(thr, cv2.MORPH_OPEN, horiz_kernel, iterations=1)

    # vertical kernel -> detect vertical lines
    vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 25))
    detect_v = cv2.morphologyEx(thr, cv2.MORPH_OPEN, vert_kernel, iterations=1)

    # combine detected lines
    lines_mask = cv2.bitwise_or(detect_h, detect_v)

    # dilate mask a bit to cover line thickness
    lines_mask = cv2.dilate(lines_mask, cv2.getStructuringElement(cv2.MORPH_RECT, (3,3)), iterations=1)

    # subtract lines from thr (we want characters left)
    cleaned = cv2.bitwise_and(thr, cv2.bitwise_not(lines_mask))

    # small morphological closing to join char pieces
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3,3))
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, kernel, iterations=1)

    return cleaned

def segment_characters(binary_img: np.ndarray):
    """Find contours and return bounding boxes for possible characters sorted left->right"""
    contours, _ = cv2.findContours(binary_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    h_img = binary_img.shape[0]
    for cnt in contours:
        x,y,w,h = cv2.boundingRect(cnt)
        area = w*h
        # filter by reasonable size (tune these thresholds)
        if area < 80:  # too small
            continue
        if h < h_img * 0.3:  # too short
            continue
        # plausible character
        boxes.append((x,y,w,h))
    # sort by x (left to right)
    boxes = sorted(boxes, key=lambda b: b[0])
    return boxes

def ocr_char(img_char):
    """OCR single character image (PIL/np) using tesseract single-char config"""
    # ensure image is PIL grayscale
    if isinstance(img_char, np.ndarray):
        img_pil = Image.fromarray(img_char)
    else:
        img_pil = img_char
    # config: psm 10 = treat as single char, whitelist
    config = f"--psm 10 -c tessedit_char_whitelist={WHITELIST}"
    txt = pytesseract.image_to_string(img_pil, config=config)
    txt = txt.strip()
    # keep only alnum
    txt = "".join(ch for ch in txt if ch.isalnum())
    return txt

def preprocess_for_segmentation(img_bgr):
    """Full preprocessing pipeline: grayscale, denoise, remove lines, return binary image"""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    # slight bilateral/median to reduce noise while keeping edges
    gray = cv2.medianBlur(gray, 3)

    # remove background variations (normalize)
    gray = cv2.equalizeHist(gray)

    cleaned = remove_lines(gray)

    # optional: remove small speckles
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT,(2,2)), iterations=1)
    return gray, cleaned

def expand_box(x,y,w,h, img_w, img_h, pad=4):
    x1 = max(0, x-pad)
    y1 = max(0, y-pad)
    x2 = min(img_w, x+w+pad)
    y2 = min(img_h, y+h+pad)
    return x1,y1,x2-x1,y2-y1

def main():
    # start chromedriver
    options = webdriver.ChromeOptions()
    # options.add_argument("--headless=new")
    driver = webdriver.Chrome(service=ChromeService(ChromeDriverManager().install()), options=options)
    wait = WebDriverWait(driver, WAIT_TIMEOUT)
    driver.get(URL)

    try:
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[placeholder='Masukkan Captcha']")))
    except Exception as e:
        print("Input captcha tidak ditemukan:", e)
        driver.quit()
        return

    for iter_i in range(ITERATIONS):
        print(f"\n=== Iterasi {iter_i+1}/{ITERATIONS} ===")
        # find captcha image (alt='captcha' recommended)
        try:
            img_el = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "img[alt='captcha']")))
        except Exception:
            img_el = driver.find_element(By.TAG_NAME, "img")

        src = img_el.get_attribute("src")
        if not src:
            print("Gagal ambil src gambar")
            continue

        # decode image
        try:
            img_bgr = decode_base64_image(src)
        except Exception as e:
            print("Non-base64 src atau decode gagal:", e)
            # try element screenshot fallback
            png = img_el.screenshot_as_png
            img_bgr = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)

        if DEBUG_SAVE:
            cv2.imwrite(f"debug_iter{iter_i+1}_orig.png", img_bgr)

        gray, cleaned = preprocess_for_segmentation(img_bgr)
        if DEBUG_SAVE:
            cv2.imwrite(f"debug_iter{iter_i+1}_gray.png", gray)
            cv2.imwrite(f"debug_iter{iter_i+1}_cleaned.png", cleaned)

        # find boxes
        boxes = segment_characters(cleaned)
        print("Detected boxes:", boxes)

        img_h, img_w = cleaned.shape
        chars = []
        if not boxes:
            print("Tidak terdeteksi kontur karakter — coba OCR full image fallback")
            # fallback: try OCR on whole cleaned image
            pil_whole = Image.fromarray(cleaned)
            whole_text = pytesseract.image_to_string(pil_whole, config=f"--psm 7 -c tessedit_char_whitelist={WHITELIST}")
            whole_text = "".join(ch for ch in whole_text if ch.isalnum())
            print("Fallback whole OCR:", repr(whole_text))
            predicted = whole_text
        else:
            # maybe boxes include extra small pieces; try to merge boxes that are very close horizontally
            merged = []
            if boxes:
                cur = list(boxes[0])
                for b in boxes[1:]:
                    x,y,w,h = b
                    if x <= cur[0] + cur[2] + 8:  # overlap/close -> merge
                        # extend width
                        new_x = cur[0]
                        new_w = max(cur[2], (x+ w) - cur[0])
                        new_y = min(cur[1], y)
                        new_h = max(cur[3], h + (cur[1]-new_y))
                        cur = [new_x, new_y, new_w, new_h]
                    else:
                        merged.append(tuple(cur))
                        cur = list(b)
                merged.append(tuple(cur))
            else:
                merged = boxes

            # final filter & sort
            merged = sorted(merged, key=lambda b: b[0])
            print("Merged boxes:", merged)

            for idx, (x,y,w,h) in enumerate(merged):
                ex,ey,ew,eh = expand_box(x,y,w,h,img_w,img_h,pad=4)
                roi = cleaned[ey:ey+eh, ex:ex+ew]
                # invert back to normal (white text on black -> black text on white) for PIL
                roi_inv = cv2.bitwise_not(roi)
                # resize to standard height
                h_std = 40
                scale = h_std / max(1, roi_inv.shape[0])
                new_w = max(10, int(roi_inv.shape[1] * scale))
                roi_resized = cv2.resize(roi_inv, (new_w, h_std), interpolation=cv2.INTER_LINEAR)
                if DEBUG_SAVE:
                    cv2.imwrite(f"debug_iter{iter_i+1}_char{idx+1}.png", roi_resized)
                # OCR char
                pil_char = Image.fromarray(roi_resized)
                ch = ocr_char(pil_char)
                print(f"Char {idx+1} -> '{ch}'")
                if ch:
                    chars.append(ch)

            predicted = "".join(chars)

        print("Predicted captcha:", repr(predicted))

        # isi ke input dan submit
        try:
            input_el = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "input[placeholder='Masukkan Captcha']")))
            input_el.clear()
            input_el.send_keys(predicted)
            # click submit button
            submit_btn = driver.find_element(By.XPATH, "//button[contains(normalize-space(.),'Submit')]")
            submit_btn.click()
        except Exception as e:
            print("Gagal isi/klik:", e)

        # tunggu modal/response
        time.sleep(1)
        # small wait logic to allow modal to appear
        try:
            wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "div.fixed.inset-0")), timeout=3)
        except Exception:
            pass

        time.sleep(1)
        # continue loop
    driver.quit()

if __name__ == "__main__":
    main()
