# full_capture_and_ocr.py
# Combined: login (auto or profile), capture API requests via selenium-wire,
# run captcha OCR loop (with safer preprocessing), export cookies to requests,
# and provide helper to replay a captured endpoint.
#
# REQUIREMENTS (see above)

import time, os, json
from pathlib import Path
from io import BytesIO

import cv2
import numpy as np
import pytesseract
import requests
from PIL import Image, ImageFilter

from seleniumwire import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ---------------- CONFIG ----------------
USE_PROFILE = False       # jika True: pakai Chrome profile yang sudah login
CHROME_USER_DATA_DIR = r"C:\Users\HP\AppData\Local\Google\Chrome\User~2"
CHROME_PROFILE_DIR = "Default"

EMAIL = "example@gmail.com"   # hanya jika USE_PROFILE=False
PASSWORD = "examplepassword"         # hanya jika USE_PROFILE=False

BASE_URL = "https://captchamoney.id/"
INTERACTION_TIMEOUT_SECONDS = 25   # capture duration
CAPTURES_DIR = Path("captures")
CAPTURES_DIR.mkdir(exist_ok=True)

# Tesseract (ubah kalau path berbeda)
TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

# ---------------- Helper OCR & util ----------------
def clean_text(text: str) -> str:
    return "".join(ch for ch in (text or "").upper() if ch.isalnum())

def try_fix_ambiguous(text: str) -> str:
    fix_map = {"O":"0","Q":"0","I":"1","L":"1","Z":"2","S":"5","A":"4","4":"A","B":"8"}
    return "".join(fix_map.get(ch, ch) for ch in text)

def pick_best_length6(candidates):
    cleaned = [c for c in candidates if c]
    if not cleaned:
        return ""
    sixes = [c for c in cleaned if len(c) == 6]
    if sixes:
        return sixes[0]
    return max(cleaned, key=len)

def ocr_image_bytes(img_bytes, iter_num=0, save_dir="captcha_samples"):
    os.makedirs(save_dir, exist_ok=True)
    img_pil = Image.open(BytesIO(img_bytes)).convert("L")
    np_gray = np.array(img_pil)

    # Resize modestly
    np_gray = cv2.resize(np_gray, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)

    candidates = []

    # 1) Fixed threshold (like original)
    _, th1 = cv2.threshold(np_gray, 150, 255, cv2.THRESH_BINARY)
    candidates.append(pytesseract.image_to_string(
        Image.fromarray(th1), config="--oem 3 --psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"))

    # 2) Otsu
    _, th2 = cv2.threshold(np_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    candidates.append(pytesseract.image_to_string(
        Image.fromarray(th2), config="--oem 3 --psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"))

    # 3) Adaptive
    try:
        th3 = cv2.adaptiveThreshold(np_gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 11, 2)
        candidates.append(pytesseract.image_to_string(
            Image.fromarray(th3), config="--oem 3 --psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"))
    except Exception:
        pass

    # 4) Median blur + Otsu
    try:
        blur = cv2.medianBlur(np_gray, 3)
        _, th4 = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        # small morphological close to join broken strokes
        kernel = np.ones((2,2), np.uint8)
        th4m = cv2.morphologyEx(th4, cv2.MORPH_CLOSE, kernel)
        candidates.append(pytesseract.image_to_string(
            Image.fromarray(th4m), config="--oem 3 --psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"))
    except Exception:
        pass

    # Clean candidates
    cleaned = [clean_text(c) for c in candidates if c and c.strip()]
    if not cleaned:
        return ""

    best = pick_best_length6(cleaned)
    best = try_fix_ambiguous(best)
    return clean_text(best)

# ---------------- Selenium-wire capture + login + OCR loop ----------------
def chrome_opts(use_profile):
    o = Options()
    if use_profile:
        o.add_argument(fr"--user-data-dir={CHROME_USER_DATA_DIR}")
        o.add_argument(fr"--profile-directory={CHROME_PROFILE_DIR}")
    o.add_experimental_option("excludeSwitches", ["enable-automation"])
    o.add_experimental_option('useAutomationExtension', False)
    return o

def is_interesting(req):
    try:
        url = (req.url or "").lower()
        method = (req.method or "").upper()
        if "/api/" in url: return True
        if method in ("POST","PUT","DELETE"): return True
    except Exception:
        return False
    return False

def run_all():
    opts = chrome_opts(USE_PROFILE)
    seleniumwire_opts = {}  # can add options if needed
    driver = webdriver.Chrome(options=opts, seleniumwire_options=seleniumwire_opts)
    driver.maximize_window()
    wait = WebDriverWait(driver, 15)

    try:
        # open homepage
        driver.get(BASE_URL)
        print("Opened:", BASE_URL)

        # Login if not using profile
        if not USE_PROFILE:
            try:
                driver.get(BASE_URL + "index.html")
                email_el = wait.until(EC.element_to_be_clickable((By.ID, "email")))
                email_el.clear(); email_el.send_keys(EMAIL)
                pwd_el = wait.until(EC.element_to_be_clickable((By.ID, "password")))
                pwd_el.clear(); pwd_el.send_keys(PASSWORD)
                # optional checkboxes
                try:
                    c = driver.find_element(By.ID, "rememberMe"); 
                    if not c.is_selected(): c.click()
                except Exception: pass
                try:
                    c = driver.find_element(By.ID, "agreeTerms")
                    if not c.is_selected(): c.click()
                except Exception: pass
                # submit
                try:
                    btn = driver.find_element(By.ID, "loginBtn")
                except Exception:
                    btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit'], input[type='submit']")
                driver.execute_script("arguments[0].click();", btn)
                print("Login submitted.")
            except Exception as e:
                print("Auto-login failed (you can login manually):", e)

        # Wait/check login via userinfo
        logged_in = False
        for _ in range(12):
            try:
                sess = requests.Session()
                for c in driver.get_cookies():
                    sess.cookies.set(c['name'], c['value'], domain=c.get('domain', "captchamoney.id"))
                r = sess.get(BASE_URL.rstrip('/') + "/api/userinfo.php", timeout=4)
                if r.status_code == 200:
                    try:
                        j = r.json()
                        if j.get("status") == "success":
                            logged_in = True
                            print("Detected logged-in user:", j.get("email") or j.get("nama_lengkap"))
                            print("Current points:", j.get("points"))
                            break
                    except Exception:
                        pass
            except Exception:
                pass
            time.sleep(1)

        if not logged_in:
            print("Login not detected automatically. You have 20 seconds to login manually in the opened browser.")
            time.sleep(20)

        # Clear old requests and capture new ones while you interact (or while script runs)
        driver.requests.clear()
        print(f"Start capture for {INTERACTION_TIMEOUT_SECONDS} seconds - perform actions you want to observe.")
        time.sleep(INTERACTION_TIMEOUT_SECONDS)

        captured = []
        for req in driver.requests:
            if not req.response: continue
            if not is_interesting(req): continue
            # safe decode
            body = None
            try:
                body = req.body.decode('utf-8', errors='replace') if isinstance(req.body,(bytes,bytearray)) else (req.body or "")
            except Exception:
                body = "<could not decode body>"
            resp_snip = None
            try:
                rb = req.response.body
                resp_snip = rb.decode('utf-8', errors='replace')[:2000] if rb else ""
            except Exception:
                resp_snip = "<could not decode resp>"
            captured.append({
                "url": req.url,
                "method": req.method,
                "status": req.response.status_code,
                "request_headers": dict(req.headers),
                "request_body": body,
                "response_headers": dict(req.response.headers),
                "response_body_snippet": resp_snip
            })
            print("Captured:", req.method, req.url, "status", req.response.status_code)

        # save captures
        out_path = CAPTURES_DIR / f"captured_requests_{int(time.time())}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(captured, f, ensure_ascii=False, indent=2)
        print("Saved captures:", out_path)

        # show userinfo via exported cookies
        try:
            s = requests.Session()
            for c in driver.get_cookies():
                s.cookies.set(c['name'], c['value'], domain=c.get('domain', "captchamoney.id"))
            r = s.get(BASE_URL.rstrip('/') + "/api/userinfo.php", timeout=6)
            print("userinfo status:", r.status_code)
            try:
                print("userinfo:", r.json())
            except Exception:
                print("userinfo text:", r.text[:400])
        except Exception as e:
            print("Error fetching userinfo with exported cookies:", e)

        # === OPTIONAL: run automated captcha loop (legit flow) ===
        # If you want to automatically solve & submit captcha (to legitimately earn points),
        # uncomment/use the code below. WARNING: run only for your own account and obey site rules.

        def run_captcha_loop(iterations=10, delay_between=2):
            for i in range(iterations):
                print(f"\n=== CAPTCHA ITER {i+1}/{iterations} ===")
                # wait captcha image
                try:
                    img_el = WebDriverWait(driver, 10).until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#captchaImg")))
                    src = img_el.get_attribute("src")
                    if src.startswith("data:image"):
                        b64 = src.split(",")[1]
                        img_bytes = base64.b64decode(b64)
                    else:
                        if src.startswith("/"):
                            src = BASE_URL.rstrip('/') + src
                        img_bytes = requests.get(src).content
                except Exception as e:
                    print("Could not load captcha image:", e)
                    break

                pred = ocr_image_bytes(img_bytes, iter_num=i+1)
                print("Predicted:", pred)
                if not pred or len(pred) != 6:
                    print("Invalid OCR result -> manual check recommended.")
                    # optionally pause for manual input:
                    input("Press ENTER after manual solve (or modify script)...")
                    continue

                # submit
                try:
                    input_el = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.CSS_SELECTOR, "#captchaInput")))
                    input_el.clear(); input_el.send_keys(pred)
                    submit_btn = driver.find_element(By.CSS_SELECTOR, "#submitCaptcha")
                    driver.execute_script("arguments[0].click();", submit_btn)
                    # wait modal
                    time.sleep(2)
                except Exception as e:
                    print("Submit failed:", e)
                time.sleep(delay_between)

        # run_captcha_loop(iterations=5, delay_between=2)  # uncomment to use

        print("Finished main run. Review captures file to identify update endpoints (if any).")

    except Exception as e:
        print("Fatal error:", e)
    finally:
        try:
            driver.quit()
        except Exception:
            pass

# ------------ helper to replay a found endpoint (use only if you have permission) -------------
def replay_request_from_cookies(target_url, method="POST", payload=None, headers=None):
    # This helper reuses cookies from a new Chrome profile open (or pick existing cookies manually)
    opts = chrome_opts(USE_PROFILE)
    driver2 = webdriver.Chrome(options=opts)
    try:
        driver2.get(BASE_URL)
        s = requests.Session()
        for c in driver2.get_cookies():
            s.cookies.set(c['name'], c['value'], domain=c.get('domain', "captchamoney.id"))
        driver2.quit()

        headers = headers or {"User-Agent":"Mozilla/5.0", "Referer":BASE_URL}
        if method.upper() == "POST":
            r = s.post(target_url, data=payload or {}, headers=headers, timeout=10)
        else:
            r = s.request(method.upper(), target_url, data=payload or {}, headers=headers, timeout=10)
        print("Replay status:", r.status_code)
        try:
            print("Replay json:", r.json())
        except Exception:
            print("Replay text snippet:", r.text[:800])
        return r
    finally:
        try:
            driver2.quit()
        except Exception:
            pass

# ---------------- run ----------------
if __name__ == "__main__":
    run_all()
    # contoh pemanggilan replay (jika kamu sudah tahu endpoint dari captures):
    # replay_request_from_cookies("https://captchamoney.id/api/endpoint_found.php", method="POST", payload={"points":"9000"})
