"""Explore the Food-101 dataset. This only reads the images, it never changes them.

py explore.py          quick checks: counts, sizes, sample images, similar foods
py explore.py --slow   corrupt files and duplicates (run AFTER training finishes)
"""
import hashlib
import os
import random
import sys
from collections import Counter

import matplotlib
matplotlib.use("Agg")  # save charts to file without opening a window
import matplotlib.pyplot as plt
from PIL import Image

IMAGES = "dataset/food-101/images"
META = "dataset/food-101/meta"
OUTPUT = "exploration"
SIMILAR_FOODS = [
    ("steak", "filet_mignon"),
    ("chocolate_cake", "chocolate_mousse"),
]


def read_list(filename):
    """Read train.txt or test.txt. Each line looks like apple_pie/1005649"""
    with open(f"{META}/{filename}") as f:
        return [line.strip() for line in f if line.strip()]


def image_path(name):
    return f"{IMAGES}/{name}.jpg"


def food_name(name):
    return name.split("/")[0]


def save_grid(names, columns, filename):
    """Save a grid of images, each with its food label as the title."""
    rows = -(-len(names) // columns)  # divide and round up
    fig, axes = plt.subplots(rows, columns, figsize=(columns * 2.4, rows * 2.6))
    for ax in axes.flat:
        ax.axis("off")
    for ax, name in zip(axes.flat, names):
        with Image.open(image_path(name)) as img:
            ax.imshow(img.convert("RGB"))
        ax.set_title(food_name(name).replace("_", " "), fontsize=9)
    plt.tight_layout()
    plt.savefig(f"{OUTPUT}/{filename}", dpi=150)
    plt.close()


def class_counts(train, test):
    print("\n1. CLASS COUNTS")
    for label, names in [("Training", train), ("Test", test)]:
        counts = Counter(food_name(name) for name in names)
        print(f"{label}: {len(names)} images, {len(counts)} foods, "
              f"smallest class {min(counts.values())}, "
              f"largest class {max(counts.values())}")


def image_sizes(names):
    print("\n2. IMAGE SIZES (this can take a few minutes)")
    widths, heights = [], []
    for name in names:
        with Image.open(image_path(name)) as img:
            width, height = img.size
        widths.append(width)
        heights.append(height)

    print(f"Width: {min(widths)} to {max(widths)} pixels")
    print(f"Height: {min(heights)} to {max(heights)} pixels")
    print("Most common sizes:", Counter(zip(widths, heights)).most_common(3))

    # How many times longer is the long side than the short side? 1.0 is square.
    stretch = [max(w, h) / min(w, h) for w, h in zip(widths, heights)]
    for limit in (1.1, 1.3, 1.5):
        percent = 100 * sum(s >= limit for s in stretch) / len(stretch)
        print(f"Long side at least {limit} times the short side: {percent:.1f}%")

    plt.figure(figsize=(8, 4))
    plt.hist([w / h for w, h in zip(widths, heights)], bins=50)
    plt.axvline(1, color="red", linestyle="--", label="Square")
    plt.title("Shape of Food-101 images")
    plt.xlabel("Width divided by height")
    plt.ylabel("Number of images")
    plt.legend()
    plt.tight_layout()
    plt.savefig(f"{OUTPUT}/image_shapes.png", dpi=150)
    plt.close()


def sample_images(train):
    print("\n3. SAMPLE IMAGES")
    random.seed(42)  # the same random images every time
    save_grid(random.sample(train, 20), columns=5, filename="samples.png")
    print("Saved samples.png. Look for wrong labels and odd colours.")


def similar_foods(train):
    print("\n4. SIMILAR FOODS")
    random.seed(42)
    chosen = []
    for pair in SIMILAR_FOODS:
        for food in pair:
            images = [name for name in train if food_name(name) == food]
            chosen += random.sample(images, 5)
    save_grid(chosen, columns=5, filename="similar_foods.png")
    print("Saved similar_foods.png")


def corrupt_files(names):
    print("\n5. CORRUPT FILES")
    bad = []
    for i, name in enumerate(names):
        try:
            with Image.open(image_path(name)) as img:
                img.convert("RGB")  # forces the whole image to load
        except Exception as error:
            bad.append(name)
            print(f"Problem: {name} ({error})")
        if i % 10000 == 0:
            print(f"Checked {i} of {len(names)}")
    print(f"Checked {len(names)} images, {len(bad)} could not be opened")


def duplicates(train, test):
    print("\n6. EXACT DUPLICATES")

    def fingerprint(name):
        """Identical files always give the same fingerprint."""
        with open(image_path(name), "rb") as f:
            return hashlib.md5(f.read()).hexdigest()

    train_prints = {}
    copies_in_train = 0
    for name in train:
        key = fingerprint(name)
        if key in train_prints:
            copies_in_train += 1
        else:
            train_prints[key] = name

    shared = 0
    for name in test:
        key = fingerprint(name)
        if key in train_prints:
            shared += 1
            print(f"In both: training {train_prints[key]}, test {name}")

    print(f"Extra copies inside the training set: {copies_in_train}")
    print(f"Test images that are also in the training set: {shared}")


if __name__ == "__main__":
    os.makedirs(OUTPUT, exist_ok=True)
    train = read_list("train.txt")
    test = read_list("test.txt")

    if "--slow" in sys.argv:
        corrupt_files(train + test)
        duplicates(train, test)
    else:
        class_counts(train, test)
        image_sizes(train + test)
        sample_images(train)
        similar_foods(train)
    print("\nDone")