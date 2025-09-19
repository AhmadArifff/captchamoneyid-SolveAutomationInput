# collect_labels_auto.py
import os, csv, time, base64, requests
from io import BytesIO
from PIL import Image
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

SAMPLES_TO_COLLECT = 2000
OUT_DIR = "crawlled_captchas"
CSV_FILE = os.path.join(OUT_DIR, "labels.csv")
os.makedirs(OUT_DIR, exist_ok=True)

# Selenium profile (agar login tersimpan)
chrome_options = Options()
chrome_options.add_argument(r"--user-data-dir=C:\Users\HP\AppData\Local\Google\Chrome\User~2")
chrome_options.add_argument(r"--profile-directory=Default")

driver = webdriver.Chrome(options=chrome_options)
wait = WebDriverWait(driver, 12)
driver.get("https://captchamoney.id/index.html")
time.sleep(2)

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

# prepare CSV header
if not os.path.exists(CSV_FILE):
    with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["filename", "label", "status", "timestamp"])

def wait_for_modal(timeout=6):
    """Deteksi modal success/fail dengan ID yang benar."""
    try:
        # Tunggu salah satu modal muncul
        WebDriverWait(driver, timeout).until(
            EC.any_of(
                EC.visibility_of_element_located((By.ID, "captchaSuccessModal")),
                EC.visibility_of_element_located((By.ID, "captchaFailModal"))
            )
        )
        # cek success
        if driver.find_element(By.ID, "captchaSuccessModal").is_displayed():
            return "success"
        # cek fail
        if driver.find_element(By.ID, "captchaFailModal").is_displayed():
            return "fail"
        return "unknown"
    except:
        return "none"

def close_upgrade_popup(timeout=3):
    """Jika popup upgrade muncul, otomatis klik tombol X"""
    try:
        modal = WebDriverWait(driver, timeout).until(
            EC.visibility_of_element_located((By.ID, "upgradeAjakanModal"))
        )
        if modal.is_displayed():
            close_btn = driver.find_element(By.ID, "upgradeAjakanClose")
            driver.execute_script("arguments[0].click();", close_btn)
            print("🔒 Popup upgrade akun tertutup otomatis.")
            time.sleep(1)  # beri jeda biar modal bener2 tertutup
    except:
        pass


collected = 0
submit_counter = 0   # hitung submit captcha

while collected < SAMPLES_TO_COLLECT:
    try:
        # ambil captcha image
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

        # tunggu input user sampai 6 karakter
        inp = wait.until(EC.presence_of_element_located((By.ID, "captchaInput")))
        try:
            WebDriverWait(driver, 40).until(lambda d: len(inp.get_attribute("value").strip()) == 6)
            label = inp.get_attribute("value").strip().upper()
        except:
            print("⏩ Timeout, captcha tidak diisi lengkap. Skip sample.")
            os.remove(path)
            continue

        # klik submit
        submit_btn = wait.until(EC.element_to_be_clickable((By.ID, "submitCaptcha")))
        driver.execute_script("arguments[0].click();", submit_btn)

        # cek modal hasil
        status = wait_for_modal(6)
        print(f"Modal status: {status}")

        # simpan ke CSV
        with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([fname, label, status, int(time.time())])

        collected += 1
        submit_counter += 1
        print(f"[COLLECTED {collected}/{SAMPLES_TO_COLLECT}] {fname} -> {label} ({status})")

        # tutup modal OK sukses/fail kalau ada
        try:
            ok_btn = driver.find_element(By.CSS_SELECTOR, ".success-modal-box .modal-btn")
            driver.execute_script("arguments[0].click();", ok_btn)
        except:
            pass

        # === cek apakah sudah submit 3 kali ===
        if submit_counter % 3 == 0:
            print("⚡ Sudah 3 kali submit, cek popup upgrade...")
            close_upgrade_popup()

        time.sleep(2.5)  # jeda agar captcha refresh

    except KeyboardInterrupt:
        print("⏹️ Interrupted by user.")
        break
    except Exception as e:
        print("⚠️ Error in loop:", e)
        time.sleep(2)



print("Done. Collected:", collected)
driver.quit()
