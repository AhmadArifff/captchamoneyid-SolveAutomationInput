# generate_bulk_captcha.py
from PIL import Image, ImageDraw, ImageFont
import random, os, csv, string

# ----------------- CONFIG -----------------
WIDTH = 220
HEIGHT = 80
FONT_PATH = r"C:\Users\HP\Downloads\Odisseia-Test\Odisseia Test\OdisseiaTest-Light.otf"
FONT_SIZE = 14
SPACING = 6
LINE_COUNT = 4
DOT_COUNT = 16

OUT_DIR = "GenerateCaptcha"
CSV_FILE = os.path.join(OUT_DIR, "labels.csv")
TOTAL_IMAGES = 100000   # semua kemungkinan 2176782336 (2.176.782.336)
MAX_PER_FOLDER = 50000
# ------------------------------------------

os.makedirs(OUT_DIR, exist_ok=True)

def measure_text(draw, text, font):
    try:
        bbox = draw.textbbox((0, 0), text, font=font)
        return bbox[2] - bbox[0], bbox[3] - bbox[1]
    except AttributeError:
        return font.getsize(text)

def random_color(minv=40, maxv=200):
    return (random.randint(minv, maxv), random.randint(minv, maxv), random.randint(minv, maxv))

def generate_captcha(text, out_file):
    bg_color = (240, 242, 247)
    base = Image.new("RGB", (WIDTH, HEIGHT), bg_color)
    draw = ImageDraw.Draw(base)

    for _ in range(LINE_COUNT):
        x1, y1 = random.randint(0, WIDTH), random.randint(0, HEIGHT)
        x2, y2 = random.randint(0, WIDTH), random.randint(0, HEIGHT)
        draw.line(((x1, y1), (x2, y2)), fill=random_color(90, 200), width=1)

    for _ in range(DOT_COUNT):
        x, y = random.randint(0, WIDTH-1), random.randint(0, HEIGHT-1)
        r = 1
        draw.ellipse((x-r, y-r, x+r, y+r), fill=random_color(90, 200))

    try:
        font = ImageFont.truetype(FONT_PATH, FONT_SIZE)
    except Exception:
        font = ImageFont.load_default()

    char_sizes = [measure_text(draw, ch, font) for ch in text]
    total_chars_w = sum(w for w, h in char_sizes)
    total_spacing = SPACING * (len(text) - 1)
    total_w = total_chars_w + total_spacing
    start_x = max(4, (WIDTH - total_w) // 2)

    palette = [
        (6, 120, 200), (0, 150, 130),
        (70, 10, 170), (20, 20, 20),
        (0, 110, 230), (120, 20, 140)
    ]

    x = start_x
    for i, ch in enumerate(text):
        cw, ch_h = char_sizes[i]
        color = random.choice(palette)
        char_img = Image.new("RGBA", (cw*3, HEIGHT), (0, 0, 0, 0))
        char_draw = ImageDraw.Draw(char_img)
        base_y = (HEIGHT - ch_h) // 2
        offset_y = random.randint(-3, 3)
        char_draw.text((cw, base_y + offset_y), ch, font=font, fill=color)
        rotated = char_img.rotate(0, expand=1, resample=Image.BICUBIC)
        base.paste(rotated, (x, 0), rotated)
        x += cw + SPACING

    base.save(out_file)

# ---------------- MAIN ----------------
if __name__ == "__main__":
    # --- load history ---
    seen = set()
    start_index = 0
    mode = "w"

    if os.path.exists(CSV_FILE):
        with open(CSV_FILE, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader, None)  # skip header
            for row in reader:
                if row:
                    seen.add(row[1])  # label
            start_index = len(seen)
        mode = "a"  # append

    # --- open CSV ---
    with open(CSV_FILE, mode, newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if mode == "w":
            writer.writerow(["filename", "label"])  # tulis header baru

        for i in range(TOTAL_IMAGES):
            global_idx = start_index + i
            folder_idx = global_idx // MAX_PER_FOLDER
            start = folder_idx * MAX_PER_FOLDER + 1
            end = (folder_idx + 1) * MAX_PER_FOLDER
            subdir = os.path.join(OUT_DIR, f"captcha{start}-{end}")
            os.makedirs(subdir, exist_ok=True)

            while True:
                txt = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
                if txt not in seen:
                    seen.add(txt)
                    break

            filename = f"captcha_{txt}_{global_idx+1}.png"
            filepath = os.path.join(subdir, filename)

            generate_captcha(text=txt, out_file=filepath)
            writer.writerow([os.path.join(f"captcha{start}-{end}", filename), txt])

            if (i+1) % 100 == 0:
                print(f"✅ Generated {i+1}/{TOTAL_IMAGES} (Total index {global_idx+1})")

    print("🎉 Selesai generate", TOTAL_IMAGES, "captcha tambahan")
    print("📄 Labels ada di:", CSV_FILE)
