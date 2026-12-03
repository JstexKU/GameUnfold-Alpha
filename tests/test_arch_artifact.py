import pytest

from scripts.finalize_arch_artifact import expected_files, finalize, verify

VERSION = "0.0.30"
REVISION = "a" * 40


@pytest.fixture
def bundle(tmp_path):
    for name in expected_files(VERSION):
        (tmp_path / name).write_text("fixture\n", encoding="utf-8")
    (tmp_path / "source-revision.txt").write_text(REVISION + "\n", encoding="ascii")
    (tmp_path / "lifecycle.txt").write_text(
        "PASS: install, pkgrel upgrade, uninstall, reinstall; six XDG/game fixtures preserved.\n",
        encoding="utf-8",
    )
    return tmp_path


def test_finalize_and_verify(bundle):
    finalize(bundle, VERSION, REVISION)
    verify(bundle, VERSION, REVISION)
    assert len((bundle / "SHA256SUMS").read_text().splitlines()) == 8


@pytest.mark.parametrize("name", ["package-info.txt", "INSTALL.md", "gameunfold-0.0.30-1-x86_64.pkg.tar.zst"])
def test_reject_modified_files(bundle, name):
    finalize(bundle, VERSION, REVISION)
    (bundle / name).write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        verify(bundle, VERSION, REVISION)


def test_reject_wrong_revision(bundle):
    with pytest.raises(ValueError, match="revision"):
        finalize(bundle, VERSION, "b" * 40)


def test_reject_extra_package(bundle):
    (bundle / "gameunfold-0.0.30-2-x86_64.pkg.tar.zst").touch()
    with pytest.raises(ValueError, match="Unexpected"):
        finalize(bundle, VERSION, REVISION)


def test_reject_missing_lifecycle_success(bundle):
    (bundle / "lifecycle.txt").write_text("failed")
    with pytest.raises(ValueError, match="lifecycle"):
        finalize(bundle, VERSION, REVISION)


def test_reject_symlink(bundle):
    (bundle / "INSTALL.md").unlink()
    (bundle / "INSTALL.md").symlink_to(bundle / "package-info.txt")
    with pytest.raises(ValueError, match="entry"):
        finalize(bundle, VERSION, REVISION)


def test_reject_extra_checksum_entry(bundle):
    finalize(bundle, VERSION, REVISION)
    with (bundle / "SHA256SUMS").open("a") as handle:
        handle.write("0" * 64 + "  ../../outside\n")
    with pytest.raises(ValueError, match="checksum"):
        verify(bundle, VERSION, REVISION)


@pytest.mark.parametrize("version", ["0.1.0-alpha.1", "0.1.0a0", "0.1.0a01", "0.1.0+local", "../x"])
def test_reject_noncanonical_version(version):
    with pytest.raises(ValueError):
        expected_files(version)


def test_alpha_artifact_version():
    assert "gameunfold-0.1.0a1-1-x86_64.pkg.tar.zst" in expected_files("0.1.0a1")
