import cv2
import numpy as np
import pytesseract
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException
import base64
from io import BytesIO
from PIL import Image, ImageFilter
import time
import requests
import os

# === Konfigurasi Tesseract ===
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# === Konfigurasi Chrome pakai profile ===
chrome_options = Options()
chrome_options.add_argument(r"--user-data-dir=C:\Users\HP\AppData\Local\Google\Chrome\User~2")
chrome_options.add_argument(r"--profile-directory=Default")

driver = webdriver.Chrome(options=chrome_options)
driver.get("https://captchamoney.id/index.html")
wait = WebDriverWait(driver, 10)

# === LOGIN HANDLER ===
print("🔑 Cek login...")

try:
    email_input = wait.until(EC.element_to_be_clickable((By.ID, "email")))
    email_input.clear()
    email_input.send_keys("example@gmail.com")

    password_input = wait.until(EC.element_to_be_clickable((By.ID, "password")))
    password_input.clear()
    password_input.send_keys("examplepassword")

    remember_checkbox = driver.find_element(By.ID, "rememberMe")
    if not remember_checkbox.is_selected():
        remember_checkbox.click()

    terms_checkbox = driver.find_element(By.ID, "agreeTerms")
    if not terms_checkbox.is_selected():
        terms_checkbox.click()

    login_btn = driver.find_element(By.ID, "loginBtn")
    login_btn.click()
    print("✅ Login form diisi, menunggu captcha...")
except Exception:
    print("ℹ️ Login form tidak ditemukan — tampaknya sudah login.")

# === Tunggu captcha muncul ===
wait.until(EC.presence_of_element_located((By.ID, "captchaImg")))
print("✅ Halaman captcha siap...")

# === Helper OCR ===
def clean_text(text: str) -> str:
    return "".join(ch for ch in text.upper() if ch.isalnum())

def try_fix_ambiguous(text: str) -> str:
    fix_map = {
        # "O": "0", "Q": "0",
        # "I": "1", "L": "1",
        # "Z": "2",
        # "S": "5",
        # "A": "4",
        # "4": "A",
        # "B": "8"
    }
    return "".join(fix_map.get(ch, ch) for ch in text)

def pick_best_length6(candidates):
    cleaned = [c for c in candidates if c]
    if not cleaned:
        return ""
    sixes = [c for c in cleaned if len(c) == 6]
    if sixes:
        return sixes[0]
    return max(cleaned, key=len)  # ambil terpanjang

def ocr_image(img_bytes, iter_num=0, save_dir="captcha_samples"):
    os.makedirs(save_dir, exist_ok=True)

    img = Image.open(BytesIO(img_bytes)).convert("L")  # langsung grayscale
    np_gray = np.array(img)

    # Resize lebih halus (jangan terlalu besar)
    np_gray = cv2.resize(np_gray, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)

    candidates = []

    # === 1. Fixed threshold (150) → versi lama
    _, th1 = cv2.threshold(np_gray, 150, 255, cv2.THRESH_BINARY)
    text1 = pytesseract.image_to_string(
        th1, config="--psm 7 --oem 3 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    )
    candidates.append(text1)

    # === 2. Otsu threshold
    _, th2 = cv2.threshold(np_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    text2 = pytesseract.image_to_string(
        th2, config="--psm 7 --oem 3 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    )
    candidates.append(text2)

    # === 3. Adaptive threshold (mean)
    th3 = cv2.adaptiveThreshold(np_gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                cv2.THRESH_BINARY, 11, 2)
    text3 = pytesseract.image_to_string(
        th3, config="--psm 7 --oem 3 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    )
    candidates.append(text3)

    # === 4. Morphological closing di atas Otsu
    kernel = np.ones((2, 2), np.uint8)
    morph = cv2.morphologyEx(th2, cv2.MORPH_CLOSE, kernel)
    text4 = pytesseract.image_to_string(
        morph, config="--psm 7 --oem 3 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    )
    candidates.append(text4)

    # === 5. Blur tipis + threshold ulang
    blur = cv2.medianBlur(np_gray, 3)
    _, th5 = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    text5 = pytesseract.image_to_string(
        th5, config="--psm 7 --oem 3 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    )
    candidates.append(text5)

    # === Clean hasil ===
    cleaned = [clean_text(c) for c in candidates if c.strip()]
    if not cleaned:
        return ""

    best = pick_best_length6(cleaned)
    best = try_fix_ambiguous(best)
    return clean_text(best)


# === Modal wait helper ===
def wait_for_modal(driver, timeout=15):
    try:
        elem = WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".success-modal-box"))
        )
        start = time.time()
        while time.time() - start < timeout:
            if elem.is_displayed():
                return elem
            time.sleep(0.2)
        return None
    except TimeoutException:
        return None

# === Loop captcha ===
for i in range(100):
    print(f"\n=== Iterasi {i+1}/10 ===")

    # Tunggu captcha baru
    img_el = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#captchaImg")))
    src = img_el.get_attribute("src")

    if src.startswith("data:image"):
        b64_data = src.split(",")[1]
        img_bytes = base64.b64decode(b64_data)
    else:
        if src.startswith("/"):
            src = "https://captchamoney.id" + src
        img_bytes = requests.get(src).content

    predicted = ocr_image(img_bytes, iter_num=i+1)
    print(f"OCR hasil: '{predicted}'")

    if predicted == "" or len(predicted) != 6:
        print(f"⚠️ OCR tidak valid (len={len(predicted)}) → pause manual.")
        input("Tekan ENTER setelah cek captcha manual...")
        continue

    # input captcha
    input_el = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "#captchaInput")))
    input_el.clear()
    input_el.send_keys(predicted)

    # tombol submit → pakai force click bypass overlay
    submit_btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "#submitCaptcha")))
    driver.execute_script("arguments[0].click();", submit_btn)

    # tunggu modal muncul
    modal = wait_for_modal(driver, 12)
    if modal:
        modal_text = modal.text.strip()
        if "Mohon maaf" in modal_text or "salah" in modal_text:
            print("❌ Captcha salah!")
            try:
                modal.find_element(By.ID, "captchaFailRetry").click()
            except:
                modal.find_element(By.CSS_SELECTOR, ".modal-btn").click()
        elif "Selamat" in modal_text or "+250 Point" in modal_text:
            print("🎉 Captcha benar → reward!")
            try:
                modal.find_element(By.ID, "captchaSuccessNext").click()
            except:
                modal.find_element(By.CSS_SELECTOR, ".modal-btn").click()
        else:
            print("⚠️ Modal muncul tapi teks tidak dikenali:", modal_text)
            input("Silakan handle modal manual, lalu ENTER untuk lanjut...")
    else:
        print("⚠️ Modal tidak muncul → script pause.")
        input("Tekan ENTER setelah modal muncul/ditutup...")

    # === Tambahkan delay agar captcha baru sempat refresh ===
    time.sleep(2)


driver.quit()
