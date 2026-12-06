import os

from h3studio import paths
from h3studio.paths import Home


def test_home_layout(tmp_path):
    h = Home(str(tmp_path))
    assert h.comfy_portable == os.path.join(str(tmp_path), "ComfyUI_windows_portable")
    assert h.python == os.path.join(h.comfy_portable, "python_embeded", "python.exe")
    assert h.comfy_dir == os.path.join(h.comfy_portable, "ComfyUI")
    assert h.models_dir == os.path.join(h.comfy_dir, "models")
    assert h.ffmpeg == os.path.join(str(tmp_path), "tools", "ffmpeg", "bin", "ffmpeg.exe")
    assert h.seven_zip == os.path.join(str(tmp_path), "tools", "7zr.exe")
    assert h.batch_script == os.path.join(str(tmp_path), "scripts", "batch_i2v.py")
    assert h.settings == os.path.join(str(tmp_path), "data", "settings.json")


def test_ensure_dirs(tmp_path):
    h = Home(str(tmp_path / "home"))
    h.ensure_dirs()
    for d in (h.data, h.logs, h.downloads, h.tools, h.scripts, h.paste_root, h.out_root):
        assert os.path.isdir(d)


def test_find_home_prefers_env(monkeypatch, tmp_path):
    monkeypatch.setenv("H3S_HOME", str(tmp_path))
    assert paths.find_home() == str(tmp_path)


def test_remember_and_find(monkeypatch, tmp_path):
    monkeypatch.delenv("H3S_HOME", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(paths, "exe_dir", lambda: str(tmp_path / "exe"))
    assert paths.find_home() is None
    paths.remember_home(str(tmp_path / "H3動画スタジオ"))
    assert paths.find_home() == str(tmp_path / "H3動画スタジオ")


def test_pointer_next_to_exe_wins(monkeypatch, tmp_path):
    monkeypatch.delenv("H3S_HOME", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    exe = tmp_path / "exe"
    exe.mkdir()
    (exe / "h3studio_home.txt").write_text(r"D:\どこか", encoding="utf-8")
    monkeypatch.setattr(paths, "exe_dir", lambda: str(exe))
    paths.remember_home(str(tmp_path / "other"))
    assert paths.find_home() == r"D:\どこか"


def test_suggest_home_uses_most_free_drive(monkeypatch):
    monkeypatch.setattr(paths, "fixed_drives", lambda: ["C:\\", "D:\\"])
    monkeypatch.setattr(paths, "_free_bytes", lambda d: {"C:\\": 10, "D:\\": 99}[d])
    assert paths.suggest_home() == "D:\\H3VideoStudio"


def test_lang_path_is_next_to_home_pointer(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert paths.lang_path() == str(tmp_path / "H3動画スタジオ" / "lang.txt")
