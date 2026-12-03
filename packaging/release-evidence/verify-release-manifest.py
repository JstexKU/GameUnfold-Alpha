"""Verify a detached OpenPGP-signed manifest against an independently pinned key.

Use only in an owner-controlled staging directory. This does not install a package.
"""
import argparse
import hashlib
import json
import re
import stat
import subprocess
import tempfile
from pathlib import Path

MANIFEST = "release-manifest.json"
SIGNATURE = MANIFEST + ".sig"
MAX_MANIFEST = 1024 * 1024
MAX_SIGNATURE = 64 * 1024
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,199}")
CHANNELS = {"ci-test", "private-preview", "release"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def regular(path):
    mode = path.lstat().st_mode
    require(stat.S_ISREG(mode), f"Not a regular file: {path.name}")
    return path


def limited(path, maximum):
    regular(path)
    with path.open("rb") as handle:
        content = handle.read(maximum + 1)
    require(0 < len(content) <= maximum, f"Invalid size: {path.name}")
    return content


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def verified_manifest(manifest, signature, keyring, fingerprint):
    require(re.fullmatch(r"[A-F0-9]{40}", fingerprint), "Invalid pinned fingerprint")
    regular(keyring)
    # Explicit external keyring, empty temporary GnuPG home, no key import,
    # no user keyring or automatic retrieval. Verify exactly the bytes parsed.
    with tempfile.TemporaryDirectory(prefix="gu-gpgv-") as directory:
        home = Path(directory)
        data = home / MANIFEST
        sig = home / SIGNATURE
        data.write_bytes(manifest)
        sig.write_bytes(signature)
        result = subprocess.run(
            ["gpgv", "--homedir", directory, "--keyring", str(keyring.absolute()),
             "--status-fd", "1", str(sig), str(data)],
            capture_output=True, text=True, timeout=20, check=False,
        )
    require(result.returncode == 0, "Detached signature verification failed")
    statuses = [line.split() for line in result.stdout.splitlines()
                if line.startswith("[GNUPG:] ")]
    rejected = {"BADSIG", "ERRSIG", "NO_PUBKEY", "EXPSIG", "EXPKEYSIG",
                "REVKEYSIG", "KEYEXPIRED", "SIGEXPIRED", "KEYREVOKED"}
    require(not any(s[1] in rejected for s in statuses), "Rejected signature status")
    valid = [s for s in statuses if s[1] == "VALIDSIG"]
    # This version pins the exact signing key, not an arbitrary certified
    # subkey or any other key present in the independently provided keyring.
    require(len(valid) == 1 and len(valid[0]) >= 11 and valid[0][2] == fingerprint,
            "Signer does not match pinned fingerprint")
    # OpenPGP hash algorithm IDs 8/9/10 = SHA-256/384/512.
    require(valid[0][9] in {"8", "9", "10"}, "Disallowed signature hash")


def verify(root, keyring, fingerprint, revision, version, channel):
    require(not root.is_symlink() and root.is_dir(), "Invalid staging directory")
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Invalid expected revision")
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]+)+(?:a[1-9][0-9]*)?", version), "Invalid expected version")
    require(channel in CHANNELS, "Invalid expected channel")
    manifest = limited(root / MANIFEST, MAX_MANIFEST)
    signature = limited(root / SIGNATURE, MAX_SIGNATURE)
    verified_manifest(manifest, signature, keyring, fingerprint)
    data = json.loads(manifest.decode("utf-8"), object_pairs_hook=strict_object)
    require(isinstance(data, dict), "Invalid manifest object")
    require(set(data) == {"schema", "project", "version", "source_revision", "channel", "files"},
            "Unexpected manifest fields")
    require(type(data["schema"]) is int and data["schema"] == 1, "Unsupported schema")
    require(data["project"] == "GameUnfold", "Unexpected project")
    require(data["source_revision"] == revision and data["version"] == version
            and data["channel"] == channel, "Unexpected revision, version or channel")
    entries = data["files"]
    require(isinstance(entries, list) and 0 < len(entries) <= 2048, "Invalid file list")
    names = {MANIFEST, SIGNATURE}
    for entry in entries:
        require(isinstance(entry, dict) and set(entry) == {"name", "size", "sha256"},
                "Invalid file entry")
        name, size, digest = entry["name"], entry["size"], entry["sha256"]
        require(isinstance(name, str) and NAME.fullmatch(name) and name not in names,
                "Unsafe or duplicate filename")
        require(type(size) is int and size > 0, "Invalid file size")
        require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest),
                "Invalid file digest")
        names.add(name)
        path = regular(root / name)
        with path.open("rb") as handle:
            require(path.stat().st_size == size, f"Size mismatch: {name}")
            require(hashlib.file_digest(handle, "sha256").hexdigest() == digest,
                    f"Digest mismatch: {name}")
    require({path.name for path in root.iterdir()} == names, "Unexpected staging entries")
    return len(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--keyring", type=Path, required=True)
    parser.add_argument("--fingerprint", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--channel", choices=sorted(CHANNELS), required=True)
    args = parser.parse_args()
    try:
        count = verify(args.directory, args.keyring, args.fingerprint,
                       args.revision, args.version, args.channel)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"REJECTED: {error}\n")
    print(f"PASS: pinned OpenPGP signature and {count} exact payload files verified")


if __name__ == "__main__":
    main()
