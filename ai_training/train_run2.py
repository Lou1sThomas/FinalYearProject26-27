"""Train the Food-101 classifier.

Saves after every epoch. If it is interrupted, run it again and it carries on
from the last finished epoch.

To stop early: press Ctrl+C, set EPOCHS to the number of epochs already
finished, and run it again. It will skip straight to the final test.
"""
import csv
import os
import time

import matplotlib
matplotlib.use("Agg")  # save graphs to file without opening a window
import matplotlib.pyplot as plt
import torch
import torch.nn as nn
import torch.optim as optim
import torchvision.transforms as transforms
from torch.utils.data import DataLoader, Subset
from torchvision.datasets import ImageFolder

from model import create_model

# ── SETTINGS ──
RUN_NUMBER = 2          # change this for each new run
BATCH_SIZE = 32         # same as Run 1
EPOCHS = 10             # same as Run 1
LEARNING_RATE = 0.001   # same as Run 1
NUM_CLASSES = 101
VAL_FRACTION = 0.1      # part of the official training set kept for validation
SEED = 42
NUM_WORKERS = 4         # set to 0 if you get a "worker" or "paging file" error

# ── PATHS ──
DATASET_PATH = "dataset/food-101/images"
META_PATH = "dataset/food-101/meta"
CHECKPOINT_PATH = f"checkpoint_run{RUN_NUMBER}.pth"
MODEL_SAVE_PATH = f"model_run{RUN_NUMBER}.pth"
CSV_PATH = f"training_log_run{RUN_NUMBER}.csv"
PLOT_PATH = f"training_results_run{RUN_NUMBER}.png"


def load_split(dataset, filename):
    """Return the positions in the dataset of the images listed in filename."""
    with open(os.path.join(META_PATH, filename)) as f:
        wanted = {line.strip() for line in f if line.strip()}  # "apple_pie/1005649"

    indices = []
    for i, (path, _) in enumerate(dataset.samples):
        food = os.path.basename(os.path.dirname(path))
        image_id = os.path.splitext(os.path.basename(path))[0]
        if f"{food}/{image_id}" in wanted:
            indices.append(i)

    if len(indices) != len(wanted):
        raise RuntimeError(
            f"{filename} lists {len(wanted)} images but {len(indices)} were found"
        )
    return indices


def evaluate(model, loader, device):
    """Return accuracy (%) on the given images."""
    model.eval()
    correct = 0
    total = 0
    with torch.no_grad():
        for images, labels in loader:
            images = images.to(device)
            labels = labels.to(device)
            predicted = model(images).argmax(dim=1)
            total += labels.size(0)
            correct += (predicted == labels).sum().item()
    return 100 * correct / total


def save_checkpoint(model, optimizer, history):
    """Write to a temporary file first, so a crash cannot damage the last save."""
    temp_path = CHECKPOINT_PATH + ".tmp"
    torch.save(
        {
            "model": model.state_dict(),
            "optimizer": optimizer.state_dict(),
            "history": history,
        },
        temp_path,
    )
    os.replace(temp_path, CHECKPOINT_PATH)


def save_log_and_plot(history):
    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["epoch", "train_loss", "val_accuracy", "minutes"])
        writer.writerows(history)

    epochs = [row[0] for row in history]
    plt.figure(figsize=(12, 4))
    plt.subplot(1, 2, 1)
    plt.plot(epochs, [row[1] for row in history], marker="o")
    plt.title("Training Loss")
    plt.xlabel("Epoch")
    plt.ylabel("Loss")
    plt.subplot(1, 2, 2)
    plt.plot(epochs, [row[2] for row in history], marker="o")
    plt.title("Validation Accuracy")
    plt.xlabel("Epoch")
    plt.ylabel("Accuracy %")
    plt.tight_layout()
    plt.savefig(PLOT_PATH)
    plt.close()


def main():
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")
    torch.manual_seed(SEED)

    # ── LOAD DATASET ──
    print("Loading dataset...")
    transform = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406],
                             std=[0.229, 0.224, 0.225]),
    ])
    full_dataset = ImageFolder(root=DATASET_PATH, transform=transform)

    # Official split. The test images are only used once, at the very end.
    official_train = load_split(full_dataset, "train.txt")
    test_indices = load_split(full_dataset, "test.txt")

    # Hold back part of the training images for validation. The fixed seed
    # gives the same split every time the script is restarted.
    order = torch.randperm(len(official_train),
                           generator=torch.Generator().manual_seed(SEED)).tolist()
    val_size = int(VAL_FRACTION * len(official_train))
    val_indices = [official_train[i] for i in order[:val_size]]
    train_indices = [official_train[i] for i in order[val_size:]]

    def make_loader(indices, shuffle):
        return DataLoader(Subset(full_dataset, indices), batch_size=BATCH_SIZE,
                          shuffle=shuffle, num_workers=NUM_WORKERS,
                          pin_memory=device.type == "cuda")

    train_loader = make_loader(train_indices, shuffle=True)
    val_loader = make_loader(val_indices, shuffle=False)
    test_loader = make_loader(test_indices, shuffle=False)

    print(f"Training images: {len(train_indices)}")
    print(f"Validation images: {len(val_indices)}")
    print(f"Test images: {len(test_indices)}")
    print(f"Classes: {len(full_dataset.classes)}")

    # ── LOAD MODEL ──
    print("Loading model...")
    model = create_model(num_classes=NUM_CLASSES).to(device)
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.fc.parameters(), lr=LEARNING_RATE)

    # ── CARRY ON FROM THE LAST SAVE, IF THERE IS ONE ──
    history = []  # one [epoch, train_loss, val_accuracy, minutes] per epoch
    if os.path.exists(CHECKPOINT_PATH):
        checkpoint = torch.load(CHECKPOINT_PATH, map_location=device)
        model.load_state_dict(checkpoint["model"])
        optimizer.load_state_dict(checkpoint["optimizer"])
        history = checkpoint["history"]
        print(f"Found a checkpoint: {len(history)} epoch(s) already finished")

    # ── TRAINING LOOP ──
    for epoch in range(len(history) + 1, EPOCHS + 1):
        start = time.time()
        model.train()
        running_loss = 0.0

        for i, (images, labels) in enumerate(train_loader):
            images = images.to(device)
            labels = labels.to(device)

            optimizer.zero_grad()
            loss = criterion(model(images), labels)
            loss.backward()
            optimizer.step()
            running_loss += loss.item()

            if i % 50 == 0:
                print(f"Epoch {epoch}/{EPOCHS} | Batch {i}/{len(train_loader)} "
                      f"| Loss: {loss.item():.4f}")

        avg_loss = running_loss / len(train_loader)
        accuracy = evaluate(model, val_loader, device)
        minutes = (time.time() - start) / 60
        history.append([epoch, round(avg_loss, 4), round(accuracy, 2),
                        round(minutes, 1)])

        save_checkpoint(model, optimizer, history)
        try:
            save_log_and_plot(history)
        except PermissionError:
            print("Could not update the CSV or graph. Close them if they are open.")

        print(f"Epoch {epoch} complete | Loss: {avg_loss:.4f} | "
              f"Validation accuracy: {accuracy:.2f}% | {minutes:.1f} min | Saved")

    # ── FINAL TEST ──
    save_log_and_plot(history)
    torch.save(model.state_dict(), MODEL_SAVE_PATH)
    print("Testing on the official Food-101 test set...")
    test_accuracy = evaluate(model, test_loader, device)
    result = (f"Run {RUN_NUMBER}: {len(history)} epochs, "
              f"official test accuracy {test_accuracy:.2f}%")
    with open(f"test_result_run{RUN_NUMBER}.txt", "w") as f:
        f.write(result + "\n")
    print(result)
    print("Training complete!")


if __name__ == "__main__":
    main()