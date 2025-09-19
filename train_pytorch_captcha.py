"""
train_pytorch_captcha.py

Usage:
  - pastikan path OUT_DIR dan CSV_FILE sesuai
  - jalankan: python train_pytorch_captcha.py
"""

import os
import csv
import random
from pathlib import Path
from typing import Tuple, List

import numpy as np
from PIL import Image
from tqdm import tqdm

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader, random_split
import torchvision.transforms as transforms

# ----------------- CONFIG -----------------
OUT_DIR = r"D:\MATA KULIAH ONLINE\Tools Aplication\captchamoney-id\captcha-backend\GenerateCaptcha"
CSV_FILE = os.path.join(OUT_DIR, "labels.csv")

IMG_W = 220   # lebar (sesuai generator)
IMG_H = 80    # tinggi
NUM_CHARS = 6
CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
NUM_CLASSES = len(CHARS)

BATCH_SIZE = 64
NUM_EPOCHS = 30
LR = 1e-3
VAL_SPLIT = 0.1
NUM_WORKERS = 4 if torch.cuda.is_available() else 0
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
MODEL_OUT = "best_captcha_model.pth"
SEED = 42
# -------------------------------------

random.seed(SEED)
torch.manual_seed(SEED)
np.random.seed(SEED)

# ---------------- Dataset ----------------
class CaptchaDataset(Dataset):
    def __init__(self, csv_file: str, root_dir: str, transform=None):
        self.root_dir = Path(root_dir)
        self.transform = transform
        self.samples = []  # list of (img_path, label_str)

        # read csv (expects header filename,label)
        with open(csv_file, newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            header = next(reader, None)
            for row in reader:
                if not row:
                    continue
                fname, label = row[0], row[1]
                # if filename contains subfolder, join appropriately
                img_path = self.root_dir / fname
                if not img_path.exists():
                    # try fallback: maybe path columns not include OUT_DIR prefix
                    alt = self.root_dir / os.path.basename(fname)
                    if alt.exists():
                        img_path = alt
                    else:
                        # skip missing file
                        # print("Missing:", img_path)
                        continue
                # normalize label
                label = "".join(ch for ch in label.upper() if ch.isalnum())
                if len(label) != NUM_CHARS:
                    # skip inconsistent labels
                    continue
                self.samples.append((str(img_path), label))

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        img_path, label = self.samples[idx]
        img = Image.open(img_path).convert("L")  # grayscale
        if self.transform:
            img = self.transform(img)
        else:
            img = transforms.ToTensor()(img)
        # normalize label to integers
        label_idx = torch.tensor([CHARS.index(c) for c in label], dtype=torch.long)
        return img, label_idx

# ---------------- Preprocess / transforms ----------------
train_transform = transforms.Compose([
    transforms.Resize((IMG_H, IMG_W)),
    transforms.ToTensor(),                  # [0..1]
    transforms.Normalize(mean=[0.5], std=[0.5])  # -> [-1,1]
])
val_transform = transforms.Compose([
    transforms.Resize((IMG_H, IMG_W)),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.5], std=[0.5])
])

# ---------------- Model ----------------
class CNNMultiOutput(nn.Module):
    def __init__(self, num_chars: int = NUM_CHARS, num_classes: int = NUM_CLASSES):
        super().__init__()
        # simple conv backbone
        self.features = nn.Sequential(
            nn.Conv2d(1, 32, kernel_size=3, padding=1), nn.ReLU(), nn.MaxPool2d(2),  # 40x110
            nn.Conv2d(32, 64, kernel_size=3, padding=1), nn.ReLU(), nn.MaxPool2d(2), # 20x55
            nn.Conv2d(64, 128, kernel_size=3, padding=1), nn.ReLU(), nn.MaxPool2d(2),# 10x27
            nn.Conv2d(128, 256, kernel_size=3, padding=1), nn.ReLU(), nn.MaxPool2d(2) # 5x13
        )
        # adaptive pooling + classifier
        self.pool = nn.AdaptiveAvgPool2d((1,1))
        self.fc = nn.Linear(256, 512)
        # create one head per character
        self.heads = nn.ModuleList([nn.Linear(512, num_classes) for _ in range(num_chars)])

    def forward(self, x):
        # x: (B,1,H,W)
        f = self.features(x)
        p = self.pool(f).view(x.size(0), -1)  # (B,256)
        h = torch.relu(self.fc(p))            # (B,512)
        outs = [head(h) for head in self.heads]  # list of (B,num_classes)
        # return tensor shaped (B, num_chars, num_classes)
        out = torch.stack(outs, dim=1)
        return out

# ---------------- Utilities ----------------
def split_dataset(dataset, val_split=VAL_SPLIT):
    n = len(dataset)
    n_val = max(1, int(n * val_split))
    n_train = n - n_val
    return random_split(dataset, [n_train, n_val])

def compute_loss_and_acc(outputs, targets, criterion):
    # outputs: (B, num_chars, num_classes)
    # targets: (B, num_chars)
    loss = 0.0
    correct = 0
    total = targets.numel()
    B = outputs.size(0)
    num_chars = outputs.size(1)
    for i in range(num_chars):
        logits = outputs[:, i, :]            # (B, num_classes)
        t = targets[:, i]                   # (B,)
        loss += criterion(logits, t)
        preds = logits.argmax(dim=1)
        correct += (preds == t).sum().item()
    loss = loss / num_chars
    acc = correct / total
    return loss, acc

def predict_batch(model, images):
    model.eval()
    with torch.no_grad():
        out = model(images.to(DEVICE))
        preds = out.argmax(dim=2).cpu().numpy()  # (B, num_chars)
        texts = []
        for row in preds:
            texts.append("".join(CHARS[i] for i in row))
    return texts

# ---------------- Main training ----------------
def main():
    print("Device:", DEVICE)
    # dataset
    ds = CaptchaDataset(CSV_FILE, OUT_DIR, transform=train_transform)
    if len(ds) == 0:
        raise SystemExit("No samples found. Check CSV_FILE and OUT_DIR paths.")
    print("Samples:", len(ds))

    train_ds, val_ds = split_dataset(ds, val_split=VAL_SPLIT)
    # replace transform for val_ds
    val_ds.dataset.transform = val_transform  # both subsets share dataset, so adjust

    train_loader = DataLoader(train_ds, batch_size=BATCH_SIZE, shuffle=True, num_workers=NUM_WORKERS, pin_memory=True)
    val_loader = DataLoader(val_ds, batch_size=BATCH_SIZE, shuffle=False, num_workers=NUM_WORKERS, pin_memory=True)

    model = CNNMultiOutput().to(DEVICE)
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=LR)

    best_val_loss = float("inf")

    for epoch in range(1, NUM_EPOCHS+1):
        model.train()
        running_loss = 0.0
        running_acc = 0.0
        pbar = tqdm(train_loader, desc=f"Epoch {epoch}/{NUM_EPOCHS} train")
        for imgs, labels in pbar:
            imgs = imgs.to(DEVICE)
            labels = labels.to(DEVICE)
            optimizer.zero_grad()
            outputs = model(imgs)  # (B,num_chars,num_classes)
            loss, acc = compute_loss_and_acc(outputs, labels, criterion)
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * imgs.size(0)
            running_acc += acc * imgs.size(0)
            pbar.set_postfix({"loss": loss.item(), "acc": acc})

        epoch_loss = running_loss / len(train_loader.dataset)
        epoch_acc = running_acc / len(train_loader.dataset)

        # validation
        model.eval()
        val_loss = 0.0
        val_acc = 0.0
        with torch.no_grad():
            for imgs, labels in val_loader:
                imgs = imgs.to(DEVICE)
                labels = labels.to(DEVICE)
                outputs = model(imgs)
                loss, acc = compute_loss_and_acc(outputs, labels, criterion)
                val_loss += loss.item() * imgs.size(0)
                val_acc += acc * imgs.size(0)
        val_loss = val_loss / len(val_loader.dataset)
        val_acc = val_acc / len(val_loader.dataset)

        print(f"Epoch {epoch}  train_loss={epoch_loss:.4f} train_acc={epoch_acc:.4f}  val_loss={val_loss:.4f} val_acc={val_acc:.4f}")

        # save best
        if val_loss < best_val_loss:
            best_val_loss = val_loss
            torch.save(model.state_dict(), MODEL_OUT)
            print("Saved best model ->", MODEL_OUT)

    print("Training finished. Best val loss:", best_val_loss)

    # quick test on a few validation samples
    model.load_state_dict(torch.load(MODEL_OUT))
    model.to(DEVICE)
    model.eval()
    sample_loader = DataLoader(val_ds, batch_size=8, shuffle=True, num_workers=0)
    batch = next(iter(sample_loader))
    imgs, labels = batch
    preds = predict_batch(model, imgs)
    print("Sample predictions:")
    for i in range(min(8, len(preds))):
        lab = "".join(CHARS[int(x)] for x in labels[i].tolist())
        print(f" GT: {lab}  -> PRED: {preds[i]}")

if __name__ == "__main__":
    main()
