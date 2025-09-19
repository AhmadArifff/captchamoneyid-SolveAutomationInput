# collect_labels.py
import os, csv, time, base64, requests
from io import BytesIO
from PIL import Image
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# Optional: load TF model to auto-predict (for AUTO_SUBMIT mode)
USE_MODEL = False   # set True kalau mau pakai model untuk coba submit otomatis
MODEL_PATH = "best_finetune.h5"  # ganti kalau punya model fine-tuned

AUTO_SUBMIT = False   # jika True, script akan memasukkan prediksi & klik submit; jika modal sukses -> label otomatis
MANUAL_LABEL = True   # jika True, minta user input label ketika AUTO_SUBMIT gagal/disabled
SAMPLES_TO_COLLECT = 2000

OUT_DIR = "real_captchas"
CSV_FILE = os.path.join(OUT_DIR, "labels.csv")
os.makedirs(OUT_DIR, exist_ok=True)

# Selenium profile (pakai profile-mu agar sudah login)
chrome_options = Options()
chrome_options.add_argument(r"--user-data-dir=C:\Users\HP\AppData\Local\Google\Chrome\User~2")
chrome_options.add_argument(r"--profile-directory=Default")

driver = webdriver.Chrome(options=chrome_options)
wait = WebDriverWait(driver, 12)
driver.get("https://captchamoney.id/index.html")
time.sleep(2)

# load model only if needed
model = None
if USE_MODEL:
    import tensorflow as tf
    model = tf.keras.models.load_model(MODEL_PATH)
    IMG_W, IMG_H = 160, 60
    CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

def ocr_predict_bytes(img_bytes):
    """Return predicted string using TF model (must match train preprocess)."""
    from io import BytesIO
    import numpy as np
    img = Image.open(BytesIO(img_bytes)).convert("RGB")
    img = img.resize((IMG_W, IMG_H))
    X = np.array(img) / 255.0
    X = X[None,...]
    preds = model.predict(X, verbose=0)
    return "".join([CHARS[int(p.argmax())] for p in preds])

def wait_for_modal_text(timeout=6):
    try:
        el = WebDriverWait(driver, timeout).until(EC.presence_of_element_located((By.CSS_SELECTOR, ".success-modal-box")))
        time.sleep(0.5)
        return el.text.strip()
    except:
        return None

# prepare CSV
if not os.path.exists(CSV_FILE):
    with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["filename","label","auto","timestamp"])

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

collected = 0
while collected < SAMPLES_TO_COLLECT:
    try:
        # Ambil gambar captcha
        img_el = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#captchaImg")))
        src = img_el.get_attribute("src")
        if src.startswith("data:image"):
            b64 = src.split(",")[1]
            img_bytes = base64.b64decode(b64)
        else:
            if src.startswith("/"):
                src = "https://captchamoney.id" + src
            img_bytes = requests.get(src).content

        ts = int(time.time() * 1000)
        fname = f"captcha_{ts}.png"
        path = os.path.join(OUT_DIR, fname)
        with open(path, "wb") as f:
            f.write(img_bytes)
        print(f"[SAVED] {path}")

        # === User submit captcha manual di browser ===
        print("⏳ Tunggu Anda submit captcha manual di browser... (ENTER jika sudah)")
        input()  # tekan ENTER setelah klik submit di browser

        # ambil teks dari input field
        try:
            inp = driver.find_element(By.CSS_SELECTOR, "#captchaInput")
            label = inp.get_attribute("value").strip().upper()
        except:
            label = ""

        if not label:
            print("⚠️ Tidak ada input, sample dilewati.")
            os.remove(path)
            continue

        # cek modal hasil (success/fail)
        status = wait_for_modal_text(5)
        print("Modal status:", status)

        # simpan ke CSV
        with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([fname, label, status, int(time.time())])

        collected += 1
        print(f"[COLLECTED {collected}/{SAMPLES_TO_COLLECT}] {fname} -> {label} ({status})")

        time.sleep(1.0)  # jangan spam

    except KeyboardInterrupt:
        print("⏹️ Dihentikan user.")
        break
    except Exception as e:
        print("⚠️ Error:", e)
        time.sleep(2)


print("Done. Collected:", collected)
driver.quit()
