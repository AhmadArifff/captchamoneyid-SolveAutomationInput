import os
import string
import random
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import tensorflow as tf
from tensorflow.keras import layers, models

# === Konfigurasi ===
FONT_PATH = r"C:\Users\HP\Downloads\Odisseia-Test\Odisseia Test\OdisseiaTest-Regular.otf"  # ganti sesuai fontmu
IMG_WIDTH, IMG_HEIGHT = 160, 60
CHARS = string.ascii_uppercase + string.digits  # huruf A-Z + angka 0-9
CAPTCHA_LEN = 6
DATASET_SIZE = 5000  # jumlah data untuk training

# === Fungsi buat generate 1 captcha ===
def generate_captcha(text=None):
    if text is None:
        text = "".join(random.choices(CHARS, k=CAPTCHA_LEN))

    img = Image.new("RGB", (IMG_WIDTH, IMG_HEIGHT), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT_PATH, 42)

    # tulis teks ke gambar
    draw.text((10, 5), text, font=font, fill="black")

    # tambahkan noise biar lebih mirip captcha asli
    img = img.filter(ImageFilter.GaussianBlur(1))

    return img, text

# === Dataset generator ===
def create_dataset(n):
    X = []
    y = []
    for _ in range(n):
        img, text = generate_captcha()
        X.append(np.array(img) / 255.0)
        y.append([CHARS.index(c) for c in text])
    return np.array(X), np.array(y)

# === Training model ===
def train_model():
    print("📌 Membuat dataset training...")
    X, y = create_dataset(DATASET_SIZE)

    # Label diubah jadi one-hot untuk setiap karakter
    y_split = [tf.keras.utils.to_categorical(y[:, i], num_classes=len(CHARS)) for i in range(CAPTCHA_LEN)]

    # === Model CNN sederhana ===
    inputs = layers.Input(shape=(IMG_HEIGHT, IMG_WIDTH, 3))

    x = layers.Conv2D(32, (3,3), activation="relu")(inputs)
    x = layers.MaxPooling2D((2,2))(x)
    x = layers.Conv2D(64, (3,3), activation="relu")(x)
    x = layers.MaxPooling2D((2,2))(x)
    x = layers.Flatten()(x)
    x = layers.Dense(128, activation="relu")(x)

    # Output 6 huruf
    outputs = [layers.Dense(len(CHARS), activation="softmax", name=f"char_{i}")(x) for i in range(CAPTCHA_LEN)]

    model = models.Model(inputs=inputs, outputs=outputs)
    model.compile(loss="categorical_crossentropy",
              optimizer="adam",
              metrics=["accuracy"] * CAPTCHA_LEN)


    print(model.summary())

    # === Training ===
    model.fit(X, y_split, epochs=15, batch_size=64, validation_split=0.1)

    # Simpan model
    model.save("captcha_model.h5")
    print("✅ Model selesai dilatih & disimpan ke captcha_model.h5")


# === Prediksi 1 captcha ===
def predict_captcha(model):
    img, text = generate_captcha()  # buat captcha baru untuk diuji
    X = np.array(img) / 255.0
    X = np.expand_dims(X, axis=0)

    preds = model.predict(X)
    pred_text = "".join([CHARS[np.argmax(p)] for p in preds])

    img.show()  # tampilkan captcha
    print(f"🔹 Asli   : {text}")
    print(f"🔹 Prediksi: {pred_text}")

# === Main program ===
if __name__ == "__main__":
    if not os.path.exists("captcha_model.h5"):
        print("⚡ Belum ada model, training dulu...")
        train_model()

    print("📌 Load model...")
    model = tf.keras.models.load_model("captcha_model.h5")

    # Test prediksi 5 captcha
    for _ in range(5):
        predict_captcha(model)
