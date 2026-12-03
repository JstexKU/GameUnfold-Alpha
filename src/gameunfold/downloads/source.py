"""Read-only classification of one explicitly selected source file."""
import os
import stat

from gameunfold.downloads.analysis import classify


def detect_source(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Source must be a regular file")
        finding = classify(fd, os.path.basename(path), info)
    finally:
        os.close(fd)
    if finding is None:
        return None, "Unknown signature"
    kind, detail = finding[:2]
    route = {
        "windows": "exe", "installer": "installer", "archive": "archive", "iso": "archive",
    }.get(kind)
    if len(finding) == 4 and finding[3].technology.endswith(" SFX"):
        route = "archive"
    return route, detail
