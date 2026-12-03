import tkinter as tk

import pytest

from h3studio import runtime
from h3studio.paths import Home
from h3studio.ui.prompt_boxes import PromptBoxes


@pytest.fixture
def root():
    r = tk.Tk()
    r.withdraw()
    yield r
    r.destroy()


def test_boxes_roundtrip(root):
    changed = []
    pb = PromptBoxes(root, lambda: changed.append(1))
    pb.set_list(["海辺の朝", "山の上\n風が吹く"])
    got = pb.get_list()
    assert len(got) == 2 and got[1] == "山の上 風が吹く"     # 枠の中の改行は空白で1行に
    pb.add_box("追加")
    assert len(pb.raw()) == 3
    pb.take_snapshot()
    pb.set_list([])
    assert pb.is_empty()
    pb.restore()
    assert len(pb.raw()) == 3


def test_no_translation_left(root):
    pb = PromptBoxes(root, lambda: None)
    for name in ("show_ja", "translator", "request_ja", "ja_labels", "set_show_ja"):
        assert not hasattr(pb, name), name


def test_runtime_configure(tmp_path):
    h = Home(str(tmp_path))
    runtime.configure(h, "http://127.0.0.1:9999")
    assert runtime.PY == h.python
    assert runtime.BATCH == h.batch_script
    assert runtime.SETTINGS == h.settings
    assert runtime.FFMPEG == h.ffmpeg
    assert runtime.child_env()["H3S_SERVER"] == "http://127.0.0.1:9999"
