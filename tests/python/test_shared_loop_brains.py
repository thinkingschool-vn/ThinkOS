"""Loops run in brains where an owner made or switched on a loop, also after another server took over, and nowhere else.

    python -m pytest tests/python/test_shared_loop_brains.py
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server"))

import self_improve  # noqa: E402
import shared_loop_brains  # noqa: E402

LOOP = "---\nname: l\nenabled: true\ninterval_min: 5\n---\n\ndo it\n"


def _write(path, text):
    Path(path).write_text(text, "utf-8")


def _server(tmp_path, name):
    state = tmp_path / name
    state.mkdir()
    brains = tmp_path / "brains"
    (brains / "Brain Default").mkdir(parents=True, exist_ok=True)
    root = lambda b: str(brains / "Brain Default") if b in ("", "brain") else str(b)  # noqa: E731
    return self_improve.LoopFeature(self_improve.LoopDeps(
        build_system_prompt=lambda *a, **k: "", brain_root=root, aux_model=lambda: None, aux_swap=lambda *a, **k: None,
        atomic_write_text=_write, project_root=tmp_path, state_dir=state, safe_tools=[], readonly_tools=[],
        brains_dir=str(brains)))


def _brain(tmp_path, name) -> str:
    folder = tmp_path / "brains" / name / "Javis" / "loops"
    folder.mkdir(parents=True)
    (folder / "l.md").write_text(LOOP, "utf-8")
    return str(tmp_path / "brains" / name)


def _names(feature) -> set:
    return {Path(b).name for b in feature.visited_brains()} - {"brain"}


def test_a_server_that_takes_over_knows_the_loops_of_the_other(tmp_path):
    first, second, shop = _server(tmp_path, "a"), _server(tmp_path, "b"), _brain(tmp_path, "Shop")
    first.register_brain(shop)
    assert "Shop" in _names(first)
    assert "Shop" in _names(second)
    assert second._pick_due()[0] == shop


def test_a_folder_that_is_put_there_starts_no_loop(tmp_path):
    server = _server(tmp_path, "a")
    brought = Path(_brain(tmp_path, "Brought"))
    (brought / shared_loop_brains.NAME).write_text(json.dumps({"brains": ["Brought"]}), "utf-8")
    assert "Brought" not in _names(server)
    assert server._pick_due() is None


def test_a_strange_list_names_only_folders_beside_it(tmp_path):
    server = _server(tmp_path, "a")
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "brains" / shared_loop_brains.NAME).write_text(json.dumps({"brains": ["../outside", str(outside), "gone", 7]}))
    assert shared_loop_brains.read(tmp_path / "brains") == []
    (tmp_path / "brains" / shared_loop_brains.NAME).write_text("not json")
    assert server.visited_brains()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
