from gameunfold.runners.launch import file_identity
from gameunfold.runners.trust import environment_trust_signature, trust_signature


def test_trust_changes_on_file_replacement_and_configuration(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    prefix = tmp_path / "prefix"
    def signature():
        return trust_signature(((exe, file_identity(exe)),), prefix, "")
    original = signature()
    assert signature() == original
    assert trust_signature(((exe, file_identity(exe)),), prefix, "--new") != original
    assert trust_signature(((exe, file_identity(exe)),), tmp_path / "other", "") != original
    replacement = tmp_path / "new.exe"
    replacement.write_bytes(b"MZ")
    replacement.replace(exe)
    assert signature() != original

def test_environment_trust_signature_changes_without_exposing_values():
    original = environment_trust_signature("files", {"WINEDLLOVERRIDES": "winmm=n,b"})
    assert "winmm=n,b" not in original
    assert original == environment_trust_signature("files", {"WINEDLLOVERRIDES": "winmm=n,b"})
    assert original != environment_trust_signature("files", {"WINEDLLOVERRIDES": "winmm=b,n"})
    assert original != environment_trust_signature("other-files", {"WINEDLLOVERRIDES": "winmm=n,b"})
