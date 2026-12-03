from gameunfold.input.controller import ButtonGate


def test_controller_gate_requires_release_and_rejects_chords():
    gate = ButtonGate()
    assert gate.update({"a"}) is None
    assert gate.update(set()) is None
    assert gate.update({"a"}) == "a"
    assert gate.update({"a"}) is None
    assert gate.update({"b"}) is None
    assert gate.update(set()) is None
    assert gate.update({"a", "b"}) is None
    assert gate.update({"a"}) is None
    assert gate.update(None) is None
    assert gate.update({"a"}) is None
    assert gate.update(set()) is None
    assert gate.update({"b"}) == "b"
    gate.reset()
    assert gate.update({"b"}) is None
