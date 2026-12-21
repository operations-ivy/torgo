"""torgo.metrics: torgo-face's state as a textfile for node-exporter."""

import os
from pathlib import Path

import pytest

from torgo.face import State
from torgo.metrics import Textfile, render


def samples(text: str) -> dict[str, str]:
    return dict(line.rsplit(" ", 1) for line in text.splitlines() if not line.startswith("#"))


def test_one_state_at_a_time():
    values = samples(render(State.LISTENING, 80, True))
    states = {name: value for name, value in values.items() if name.startswith("torgo_face_state")}
    assert len(states) == len(State)
    assert [name for name, value in states.items() if value == "1"] == ['torgo_face_state{state="listening"}']
    assert values["torgo_face_backlight_percent"] == "80"
    assert values["torgo_bubble_connected"] == "1"


def test_writes_on_a_change_and_every_30_s(tmp_path: Path):
    path = tmp_path / "torgo.prom"
    textfile = Textfile(path)
    textfile.update(State.IDLE, 80, True, now=100.0)
    assert 'state="idle"} 1' in path.read_text()
    path.unlink()
    textfile.update(State.IDLE, 80, True, now=110.0)
    assert not path.exists()  # nothing new
    textfile.update(State.THINKING, 80, True, now=111.0)
    assert 'state="thinking"} 1' in path.read_text()
    path.unlink()
    textfile.update(State.THINKING, 80, True, now=141.0)
    assert path.exists()  # 30 s on
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["torgo.prom"]


def test_no_directory_no_file(tmp_path: Path):
    textfile = Textfile(tmp_path / "missing" / "torgo.prom")
    textfile.update(State.IDLE, 80, True, now=0.0)
    assert not (tmp_path / "missing").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes to a read-only directory anyway")
def test_an_unwritable_directory_is_given_up_on(tmp_path: Path):
    folder = tmp_path / "textfile"
    folder.mkdir()
    folder.chmod(0o555)
    try:
        textfile = Textfile(folder / "torgo.prom")
        textfile.update(State.IDLE, 80, True, now=0.0)
        folder.chmod(0o755)
        textfile.update(State.SPEAKING, 80, True, now=1.0)
        assert not (folder / "torgo.prom").exists()
    finally:
        folder.chmod(0o755)
