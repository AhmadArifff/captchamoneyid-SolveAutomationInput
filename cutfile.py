import os
import shutil
from pathlib import Path

BASE_DIR = Path(r"D:\MATA KULIAH ONLINE\Tools Aplication\captchamoney-id\captcha-backend\GenerateCaptcha")
OUTPUT_BASE = BASE_DIR / "split_files"
FILES_PER_FOLDER = 10000

os.makedirs(OUTPUT_BASE, exist_ok=True)

# Lebih cepat pakai os.scandir daripada Path.iterdir()
def list_files(path):
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.is_file():
                yield Path(entry.path)

files = list_files(BASE_DIR)

count = 0
folder_index = 1
current_folder = OUTPUT_BASE / f"file{(folder_index-1)*FILES_PER_FOLDER+1}-{folder_index*FILES_PER_FOLDER}"
os.makedirs(current_folder, exist_ok=True)

for file in files:
    if count > 0 and count % FILES_PER_FOLDER == 0:
        folder_index += 1
        current_folder = OUTPUT_BASE / f"file{(folder_index-1)*FILES_PER_FOLDER+1}-{folder_index*FILES_PER_FOLDER}"
        os.makedirs(current_folder, exist_ok=True)
    shutil.move(str(file), str(current_folder / file.name))
    count += 1

print(f"✅ Selesai! {count} file dipindahkan ke {folder_index} folder.")
