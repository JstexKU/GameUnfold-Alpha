import hashlib
import io
import tarfile

import pytest

from gameunfold.runners import providers
from gameunfold.runners.proton import valid_proton

TAG = "UMU-Proton-11.0-2e"


def payload(provider, tag, stem, extension=".tar.gz", checksum=".sha512sum", data=b"test"):
    base = providers.base_url(provider, tag)
    name = stem + extension
    return {"tag_name": tag, "assets": [
        {"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
         "browser_download_url": base + name},
        {"name": stem + checksum, "browser_download_url": base + stem + checksum},
    ]}


def test_modern_ge_and_umu_catalog():
    for provider, tag in (("ge", "GE-Proton11-14"), ("umu", TAG)):
        good = payload(provider, tag, tag + "-x86_64")
        bad = payload(provider, tag, tag + "-aarch64")
        found = providers.parse_provider([good, bad, {**good, "prerelease": True}], provider)
        assert len(found) == 1
        assert found[0].installable
        assert found[0].directory == tag + "-x86_64"
        assert providers.validate_release(found[0]).endswith(found[0].archive)


def test_em_is_catalog_only():
    tag = "EM-10.0-37-HDR"
    row, = providers.parse_provider([
        payload("em", tag, "proton-" + tag, ".tar.xz", ".sha256sum"),
    ], "em")
    assert not row.installable
    with pytest.raises(ValueError, match="unsupported"):
        providers.validate_release(row)


@pytest.mark.parametrize("archive_root", [TAG, TAG + "-x86_64"])
def test_verified_umu_install(tmp_path, monkeypatch, archive_root):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for suffix in ("/proton", "/files/bin/wine"):
            data = b"fixture"
            member = tarfile.TarInfo(archive_root + suffix)
            member.mode = 0o755
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    raw = stream.getvalue()
    row, = providers.parse_provider([payload("umu", TAG, TAG + "-x86_64", data=raw)], "umu")
    digest = hashlib.sha512(raw).hexdigest()
    monkeypatch.setattr(providers, "small_download", lambda *_: f"{digest}  {row.archive}".encode())
    monkeypatch.setattr(providers, "supports_architecture", lambda *_: True)

    def download(release, url, path, expected, cancel, progress):
        assert expected == digest and release == row and url.endswith(row.archive)
        path.write_bytes(raw)

    monkeypatch.setattr(providers, "download_verified", download)
    root = tmp_path / "managed"
    installed = providers.install_provider(row, root, lambda: False, lambda _: None)
    assert installed.name == TAG + "-x86_64"
    assert valid_proton(installed)


def test_reject_foreign_archive_root(tmp_path):
    archive = tmp_path / "wrong.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("foreign")
        info.type = tarfile.DIRTYPE
        tar.addfile(info)
    row, = providers.parse_provider([payload("umu", TAG, TAG + "-x86_64")], "umu")
    with pytest.raises(ValueError, match="Unexpected"):
        providers.extract_provider(archive, tmp_path, row, lambda: False)
