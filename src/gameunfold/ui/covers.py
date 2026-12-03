"""Decode bounded remote raster images in the worker, never create QPixmap there."""
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImageReader

from gameunfold.library.covers import JPEG, MAX_DOWNLOAD, PNG, thumbnail_size

MAX_PIXELS = 8_000_000


def normalize_cover(data):
    if not 0 < len(data) <= MAX_DOWNLOAD:
        raise ValueError("Invalid cover size")
    if data.startswith(PNG):
        fmt = b"png"
    elif data.startswith(JPEG):
        fmt = b"jpeg"
    else:
        raise ValueError("Unsupported raster image")
    source = QBuffer()
    source.setData(QByteArray(data))
    source.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(source, QByteArray(fmt))
    reader.setDecideFormatFromContent(False)
    reader.setAutoTransform(False)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > MAX_PIXELS:
        raise ValueError("Cover dimensions are too large or invalid")
    image = reader.read()
    if image.isNull() or image.width() * image.height() > MAX_PIXELS:
        raise ValueError("Cover decoding failed")
    image = image.scaled(QSize(360, 540), Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    output = QBuffer()
    output.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(output, "PNG"):
        raise ValueError("Cover encoding failed")
    result = bytes(output.data())
    thumbnail_size(result)
    return result
