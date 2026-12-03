"""Bounded, versioned theme documents and named local profiles."""
import json
from pathlib import Path

from gameunfold.ui.theme import validate_custom

MAX_BYTES = 64 * 1024
MAX_THEMES = 64


def validate_name(name):
    if not isinstance(name, str):
        raise TypeError("Theme name must be text")
    name = name.strip()
    if not name or len(name) > 80 or any(not char.isprintable() for char in name):
        raise ValueError("Invalid theme name")
    return name


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def encode_theme(name, colors):
    return json.dumps({
        "format": "gameunfold-theme", "version": 1,
        "name": validate_name(name), "colors": validate_custom(colors),
    }, ensure_ascii=False, indent=2) + "\n"


def decode_theme(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Theme file too large")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    if (not isinstance(data, dict) or set(data) != {"format", "version", "name", "colors"}
            or data["format"] != "gameunfold-theme" or type(data["version"]) is not int
            or data["version"] != 1):
        raise ValueError("Unsupported theme document")
    return validate_name(data["name"]), validate_custom(data["colors"])


def read_theme(path):
    with Path(path).open("rb") as handle:
        return decode_theme(handle.read(MAX_BYTES + 1))


def write_theme(path, name, colors):
    # Exclusive creation avoids silently overwriting an existing file.
    document = encode_theme(name, colors)
    with Path(path).open("x", encoding="utf-8") as handle:
        handle.write(document)


def load_collection(settings):
    raw = str(settings.value("theme/collection", "{}"))
    if len(raw) > MAX_BYTES * MAX_THEMES:
        return {}
    try:
        data = json.loads(raw, object_pairs_hook=unique_object)
        if not isinstance(data, dict) or len(data) > MAX_THEMES:
            return {}
        return {validate_name(name): validate_custom(colors) for name, colors in data.items()}
    except (ValueError, TypeError, RecursionError):
        return {}


def save_collection(settings, themes):
    if len(themes) > MAX_THEMES:
        raise ValueError("Theme collection is full")
    checked = {validate_name(name): validate_custom(colors) for name, colors in themes.items()}
    settings.setValue("theme/collection", json.dumps(checked, ensure_ascii=False))
    settings.sync()
