"""Bounded local raster sampling for theme seed suggestions."""
from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QImageReader

MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 25_000_000
FORMATS = {b"png", b"jpeg", b"jpg", b"webp", b"bmp"}


def read_wallpaper(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Image unavailable or too large")
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    if bytes(reader.format()).lower() not in FORMATS:
        raise ValueError("Unsupported raster image")
    dimensions = reader.size()
    if not dimensions.isValid() or dimensions.width() * dimensions.height() > MAX_PIXELS:
        raise ValueError("Invalid or oversized image dimensions")
    reader.setAutoTransform(True)
    reader.setScaledSize(dimensions.scaled(QSize(256, 256), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError("Unable to decode image")
    return image


def image_seeds(image, limit=6):
    if image.isNull():
        raise ValueError("Empty image")
    image = image.scaled(
        128, 128, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_ARGB32)
    buckets = defaultdict(lambda: [0, 0, 0, 0])
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if color.alpha() < 128:
                continue
            rgb = (color.red(), color.green(), color.blue())
            key = tuple(channel // 32 for channel in rgb)
            bucket = buckets[key]
            bucket[0] += 1
            for index, channel in enumerate(rgb, 1):
                bucket[index] += channel
    if not buckets:
        raise ValueError("Image has no opaque colors")
    ranked = []
    for key, (count, red, green, blue) in buckets.items():
        color = QColor(round(red / count), round(green / count), round(blue / count))
        score = count * (0.35 + color.hsvSaturationF())
        ranked.append((score, key, color))
    chosen = []
    for _, _, color in sorted(ranked, key=lambda entry: (-entry[0], entry[1])):
        rgb = (color.red(), color.green(), color.blue())
        if any(sum((a - b) ** 2 for a, b in zip(rgb, previous)) < 48 ** 2 for previous in chosen):
            continue
        chosen.append(rgb)
        if len(chosen) >= limit:
            break
    return [QColor(*rgb).name() for rgb in chosen]
