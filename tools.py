import base64
import io
import time
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps, ImageEnhance
import pytesseract

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# Optional: use webdriver-manager to auto-download chromedriver
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service as ChromeService

# ====== KONFIGURASI ======
URL = "http://localhost:5173"   # ganti kalau alamat frontendmu berbeda
ITERATIONS = 10                 # jumlah pengisian otomatis
WAIT_TIMEOUT = 8                # timeout WebDriverWait (detik)

# Jika Windows dan tesseract tidak di PATH, set path absolut di sini:
# contoh default: r"C:\Program Files\Tesseract-OCR\tesseract.exe"
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
# =========================

def preprocess_image(pil_img: Image.Image) -> Image.Image:
    """
    Preprocessing sederhana untuk meningkatkan akurasi OCR:
    - convert ke grayscale
    - tingkatkan kontras
    - thresholding (biner)
    - diberi sedikit blur/median untuk menghilangkan noise kecil
    """
    img = pil_img.convert("L")  # grayscale
    # optional: resize sedikit lebih besar supaya OCR lebih bagus
    w, h = img.size
    img = img.resize((int(w * 2), int(h * 2)), Image.BILINEAR)

    # enhance contrast
    enhancer = ImageEnhance.Contrast(img)
    img = enhancer.enhance(1.8)

    # apply a median filter to reduce salt-and-pepper noise
    img = img.filter(ImageFilter.MedianFilter(size=3))

    # simple threshold
    img = img.point(lambda p: 255 if p > 140 else 0)

    return img

def get_image_from_src(src: str) -> Image.Image:
    """
    Accept src either as data:image/png;base64,... or a http(s) url.
    If url, we fallback to Selenium screenshot (handled externally).
    """
    if src.startswith("data:image"):
        base64_data = src.split(",", 1)[1]
        img_bytes = base64.b64decode(base64_data)
        return Image.open(io.BytesIO(img_bytes))
    else:
        # If it's a remote URL, you could fetch with requests.
        # But to avoid extra deps, raise and let caller handle (or use driver.get)
        raise ValueError("Non-base64 src encountered. Handle separately.")

def main():
    # start browser (chromedriver auto-managed)
    options = webdriver.ChromeOptions()
    options.add_argument("--start-maximized")
    # options.add_argument("--headless=new")  # kalau mau headless, uncomment (tapi modal reading may differ)
    driver = webdriver.Chrome(service=ChromeService(ChromeDriverManager().install()), options=options)

    wait = WebDriverWait(driver, WAIT_TIMEOUT)
    driver.get(URL)

    # tunggu page load element utama (input)
    try:
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[placeholder='Masukkan Captcha']")))
    except Exception as e:
        print("Halaman tidak memuat elemen input captcha:", e)
        driver.quit()
        return

    results = []

    for i in range(ITERATIONS):
        print(f"\n=== Iterasi {i+1}/{ITERATIONS} ===")

        # tunggu image muncul
        try:
            img_el = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "img[alt='captcha']")))
        except Exception:
            # fallback: cari first <img> di halaman
            img_el = driver.find_element(By.TAG_NAME, "img")

        src = img_el.get_attribute("src")
        print("src:", src[:80] + ("..." if len(src) > 80 else ""))

        # Ambil gambar, decode base64 (jika data uri)
        try:
            pil_img = get_image_from_src(src)
        except ValueError:
            # jika bukan base64 (misal URL), coba screenshot elemen
            print("Non-base64 image source. Mengambil screenshot element sebagai fallback.")
            img_bytes = img_el.screenshot_as_png
            pil_img = Image.open(io.BytesIO(img_bytes))

        # preprocessing
        proc = preprocess_image(pil_img)
        # simpan sementara untuk debugging
        tmp_path = Path(f"captcha_iter{i+1}.png")
        proc.save(tmp_path)
        print("Saved preprocessed image to", tmp_path)

        # OCR dengan pytesseract (gunakan konfigurasi yang ketat: hanya alfanumerik)
        try:
            raw_text = pytesseract.image_to_string(proc, config="--psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
            # bersihkan hasil
            text = "".join(ch for ch in raw_text if ch.isalnum()).strip()
        except Exception as e:
            print("Error saat OCR:", e)
            text = ""

        print("OCR hasil:", repr(raw_text), "=> cleaned:", repr(text))

        # isi input
        try:
            input_el = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "input[placeholder='Masukkan Captcha']")))
            input_el.clear()
            input_el.send_keys(text)
        except Exception as e:
            print("Gagal menemukan/isi input:", e)
            # lanjut ke iterasi berikutnya
            results.append({"iteration": i+1, "ocr": text, "status": "input_failed"})
            continue

        # klik submit (cari tombol yang mengandung teks Submit)
        try:
            submit_btn = driver.find_element(By.XPATH, "//button[contains(normalize-space(.),'Submit')]")
            submit_btn.click()
        except Exception as e:
            print("Gagal klik tombol submit:", e)
            results.append({"iteration": i+1, "ocr": text, "status": "submit_failed"})
            continue

        # tunggu modal muncul (modal overlay pada kode frontend kita punya class fixed inset-0)
        modal_msg = None
        modal_type = None
        try:
            # tunggu overlay muncul (fixed inset-0)
            wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "div.fixed.inset-0")))
            # setelah muncul, ambil teks di dalam modal (p tag di modal)
            # modal container: div.bg-white.rounded-2xl ... -> ambil p children
            time.sleep(0.3)  # sedikit delay biar animasi modal selesai
            modal_container = driver.find_element(By.CSS_SELECTOR, "div.fixed.inset-0 div.bg-white.rounded-2xl")
            modal_msg_el = modal_container.find_element(By.CSS_SELECTOR, "p")
            modal_msg = modal_msg_el.text.strip()
            # get icon class to classify success/error (atau cek warna)
            icon_el = modal_container.find_element(By.CSS_SELECTOR, "div.text-3xl")
            icon_classes = icon_el.get_attribute("class")
            # basic classification by icon content: check for check or xmark inside innerHTML
            modal_html = icon_el.get_attribute("innerHTML")
            if "circle-check" in modal_html or "check" in modal_html:
                modal_type = "success"
            else:
                modal_type = "error"
            print("Modal:", modal_type, "|", modal_msg)

            # klik tombol Tutup di modal
            try:
                close_btn = modal_container.find_element(By.XPATH, ".//button[normalize-space(.)='Tutup']")
                close_btn.click()
            except Exception:
                # jika tombol Tutup tidak ketemu, klik overlay untuk menutup
                driver.execute_script("document.querySelector('div.fixed.inset-0').click()")
        except Exception as e:
            print("Modal tidak muncul/di-detect:", e)
            # mungkin verifikasi langsung tanpa modal -> tunggu beberapa detik dan cek elemen poin/feedback
            modal_msg = None
            modal_type = "unknown"

        results.append({"iteration": i+1, "ocr": text, "modal_msg": modal_msg, "modal_type": modal_type})
        # tunggu sedikit sebelum iterasi selanjutnya supaya captcha baru siap
        time.sleep(1.0)

    print("\n=== Ringkasan hasil ===")
    for r in results:
        print(r)

    driver.quit()

if __name__ == "__main__":
    main()
