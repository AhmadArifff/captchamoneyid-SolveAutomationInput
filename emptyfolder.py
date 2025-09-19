# fast_delete_all.py
import os
import shutil
from pathlib import Path

# Path folder yang ingin dihapus
TARGET_DIR = Path(r"D:\MATA KULIAH ONLINE\Tools Aplication\captchamoney-id\captcha-backend\GenerateCaptcha")

if not TARGET_DIR.exists():
    raise SystemExit(f"❌ Direktori tidak ditemukan: {TARGET_DIR}")

try:
    print(f"🚀 Menghapus semua isi folder: {TARGET_DIR}")
    shutil.rmtree(TARGET_DIR)   # hapus semua file + subfolder
    print("✅ Semua file & folder berhasil dihapus.")

    # buat ulang folder kosong
    os.makedirs(TARGET_DIR, exist_ok=True)
    print(f"📂 Folder dibuat ulang: {TARGET_DIR}")

except Exception as e:
    print(f"⚠️ Gagal menghapus: {e}")
