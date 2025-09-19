# delete_files_permanently.py
import os
from pathlib import Path
import stat

# direktori target
TARGET_DIR = Path(r"D:\MATA KULIAH ONLINE\Tools Aplication\captchamoney-id\captcha-backend\GenerateCaptcha")

if not TARGET_DIR.exists():
    raise SystemExit(f"Direktori tidak ditemukan: {TARGET_DIR}")

# ambil semua file, urutkan berdasarkan nama (atau waktu modifikasi kalau mau)
files = sorted([p for p in TARGET_DIR.iterdir() if p.is_file()], key=lambda x: x.name)

# hanya ambil 10.000 file pertama
batch = files[:10000]

if not batch:
    print("Tidak ada file di direktori. Tidak ada yang dihapus.")
else:
    print(f"Ditemukan {len(files)} file total.")
    print(f"Menghapus {len(batch)} file pertama (batch).")

    deleted = 0
    failed = []

    for f in batch:
        try:
            # pastikan bisa dihapus walau read-only
            os.chmod(f, stat.S_IWRITE)
            f.unlink()
            deleted += 1
            print(f"→ Dihapus: {f.name}")
        except Exception as e:
            failed.append((f.name, str(e)))
            print(f"!! Gagal hapus {f.name}: {e}")

    print(f"Selesai batch. Terhapus: {deleted}. Gagal: {len(failed)}")
    if failed:
        print("Detail kegagalan:")
        for name, err in failed:
            print(" -", name, ":", err)
