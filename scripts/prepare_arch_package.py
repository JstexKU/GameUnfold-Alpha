"""Prepare an Arch source package from an exact committed Git snapshot.

No system installation, pip invocation, network access or untracked data.
"""
import argparse
import hashlib
import re
import subprocess
import tomllib
from pathlib import Path


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def prepare(repo, destination):
    repo = Path(repo).resolve()
    destination = Path(destination).resolve()
    revision = git(repo, "rev-parse", "HEAD").decode("ascii").strip()
    metadata = tomllib.loads(git(repo, "show", f"{revision}:pyproject.toml").decode("utf-8"))
    version = metadata["project"]["version"]
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:a[1-9][0-9]*)?", version):
        raise ValueError("Expected canonical numeric or alpha version; review Arch version mapping")
    template = git(repo, "show", f"{revision}:packaging/arch/PKGBUILD.in").decode("utf-8")
    if template.count("@VERSION@") != 1 or template.count("@SHA256@") != 1:
        raise ValueError("Invalid PKGBUILD template")
    destination.mkdir(parents=True, exist_ok=False)
    stem = f"gameunfold-{version}"
    archive = destination / f"{stem}.tar.gz"
    with archive.open("xb") as output:
        subprocess.run(
            ["git", "-C", str(repo), "archive", "--format=tar.gz", f"--prefix={stem}/", revision],
            stdout=output, check=True,
        )
    with archive.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    recipe = template.replace("@VERSION@", version).replace("@SHA256@", checksum)
    (destination / "PKGBUILD").write_text(recipe, encoding="utf-8")
    (destination / "source-revision.txt").write_text(revision + "\n", encoding="ascii")
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New, non-existing staging directory")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    print(prepare(args.repo, args.destination))


if __name__ == "__main__":
    main()
