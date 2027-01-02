"""Two servers of one run never get the same port (harness.free_port)."""
import harness


def test_a_port_is_given_once(monkeypatch):
    named = iter([50001, 50001, 50001, 50002])
    monkeypatch.setattr(harness, "_unused_port", lambda: next(named))
    monkeypatch.setattr(harness, "_given", set())
    assert [harness.free_port(), harness.free_port()] == [50001, 50002]
