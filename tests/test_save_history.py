import json

import pytest

from gameunfold.storage.save_backups import SaveBackups

KEY = "a" * 32


def test_history_does_not_claim_payload_verification(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    (source / "data").write_bytes(b"abc")
    backups = SaveBackups(tmp_path / "backups")
    snapshot = backups.create(KEY, source)
    row, = backups.history(KEY).rows
    assert row.name == snapshot.name and row.source == str(source)
    assert row.size == 3 and row.files == 1 and not row.error
    (snapshot / "files/data").write_bytes(b"bad")
    assert backups.history(KEY).rows == (row,)
    with pytest.raises(ValueError, match="integrity"):
        backups.verify(KEY, row.name)


def test_history_keeps_corrupted_manifest_visible(tmp_path):
    source = tmp_path / "saves"
    source.mkdir()
    backups = SaveBackups(tmp_path / "backups")
    first = backups.create(KEY, source)
    second = backups.create(KEY, source)
    manifest = first / "manifest.json"
    data = json.loads(manifest.read_text())
    data["created_ns"] = -1
    manifest.write_text(json.dumps(data))
    rows = {row.name: row for row in backups.history(KEY).rows}
    assert rows[first.name].error
    assert not rows[second.name].error
    with pytest.raises(ValueError, match="summary"):
        backups.verify(KEY, first.name)
