from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, ImageDraw, ImageFont
import random, string, io, base64

app = FastAPI()

# Izinkan frontend (React) akses ke backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # nanti bisa dibatasi ke http://localhost:5173
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simpan captcha sementara (sebaiknya di Redis/DB di production)
captcha_store = {}  # {id: text}

def generate_captcha_text(length=5):
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # tanpa 0,O,1,I biar jelas
    return ''.join(random.choice(chars) for _ in range(length))

def generate_captcha_image(text: str) -> str:
    """Generate captcha image pakai Pillow dan return dalam bentuk Base64 string"""
    width, height = 200, 80
    img = Image.new("RGB", (width, height), (230, 230, 230))
    draw = ImageDraw.Draw(img)

    # Font: default Pillow (bisa pakai .ttf custom kalau ada)
    font = ImageFont.load_default()

    # Gambar text (acak posisinya dikit)
    for i, ch in enumerate(text):
        x = 30 + i * 30 + random.randint(-3, 3)
        y = 20 + random.randint(-5, 5)
        draw.text((x, y), ch, font=font, fill=(0, 0, 0))

    # Tambah noise garis
    for _ in range(5):
        x1, y1 = random.randint(0, width), random.randint(0, height)
        x2, y2 = random.randint(0, width), random.randint(0, height)
        draw.line(((x1, y1), (x2, y2)), fill=(100, 100, 100), width=1)

    # Simpan ke buffer -> base64
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")

@app.get("/captcha")
def get_captcha():
    text = generate_captcha_text()
    img_base64 = generate_captcha_image(text)
    captcha_id = str(random.randint(1000, 9999))
    captcha_store[captcha_id] = text
    return {
        "id": captcha_id,
        "image": f"data:image/png;base64,{img_base64}"
    }

@app.post("/verify")
def verify_captcha(captcha_id: str, answer: str):
    real = captcha_store.get(captcha_id)
    if not real:
        return JSONResponse({"success": False, "msg": "Captcha expired"}, status_code=400)
    if answer.strip().upper() == real:
        return {"success": True, "msg": "Captcha benar ✅"}
    return {"success": False, "msg": "Captcha salah ❌"}
