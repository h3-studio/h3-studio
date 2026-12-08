import sys
import time

import main as M
from h3studio import installer


def test_decide_setup_when_no_home():
    assert M.decide(None) == "setup"


def test_decide_setup_when_missing(tmp_path):
    assert M.decide(str(tmp_path)) == "setup"


def test_decide_app_when_ready(tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "missing_steps", lambda home: [])
    assert M.decide(str(tmp_path)) == "app"


def test_single_instance():
    assert M.acquire_single_instance("H3VideoStudio_test_lock") is True
    assert M.acquire_single_instance("H3VideoStudio_test_lock") is False


class FakeProc:
    def __init__(self, exits_after=None):
        self.polls = 0
        self.exits_after = exits_after      # 何回目の poll で終わるか。None は終わらない
        self.pid = 4242

    def poll(self):
        self.polls += 1
        if self.exits_after is not None and self.polls > self.exits_after:
            return 0
        return None


class FakeServer:
    def __init__(self, events):
        self.events = events

    def stop(self):
        self.events.append("server_stop")


class FakeApp:
    def __init__(self, proc):
        self.proc = proc


def test_shutdown_no_batch_just_stops_server():
    ev = []
    M.shutdown(FakeApp(None), FakeServer(ev), kill=lambda p: ev.append("kill"))
    assert ev == ["server_stop"]


def test_shutdown_app_never_created_stops_server():
    ev = []
    M.shutdown(None, FakeServer(ev), kill=lambda p: ev.append("kill"))
    assert ev == ["server_stop"]


def test_shutdown_waits_for_batch_to_exit_without_kill():
    ev = []
    M.shutdown(FakeApp(FakeProc(exits_after=3)), FakeServer(ev), wait=5, poll=0,
               kill=lambda p: ev.append("kill"))
    assert ev == ["server_stop"]


def test_shutdown_kills_stuck_batch_before_server_stop():
    ev = []
    proc = FakeProc()
    M.shutdown(FakeApp(proc), FakeServer(ev), wait=0.05, poll=0.01,
               kill=lambda p: ev.append(("kill", p.pid)))
    assert ev == [("kill", 4242), "server_stop"]


def test_shutdown_stops_server_even_if_kill_raises():
    ev = []

    def bad_kill(p):
        raise OSError("boom")
    M.shutdown(FakeApp(FakeProc()), FakeServer(ev), wait=0.02, poll=0.01, kill=bad_kill)
    assert ev == ["server_stop"]


def test_main_start_failure_shows_japanese_error(tmp_path, monkeypatch):
    ev = []
    shown = []

    class BadServer:
        url = "http://127.0.0.1:1"

        def __init__(self, home, **kw):
            pass

        def start(self):
            raise FileNotFoundError("python.exe がありません")

        def stop(self):
            ev.append("server_stop")

    monkeypatch.setattr(M, "acquire_single_instance", lambda *a, **k: True)
    monkeypatch.setattr(M, "find_home", lambda: str(tmp_path))
    monkeypatch.setattr(M, "decide", lambda d: "app")
    monkeypatch.setattr(M.installer, "deploy_scripts", lambda home: None)
    monkeypatch.setattr(M, "ComfyServer", BadServer)
    monkeypatch.setattr(M.messagebox, "showerror", lambda title, msg: shown.append(msg))
    assert M.main() != 0
    assert ev == ["server_stop"]
    assert len(shown) == 1 and "ComfyUI を起動できませんでした" in shown[0]
    assert "python.exe がありません" in shown[0]
    assert (tmp_path / "logs" / "startup.log").exists() or any(tmp_path.rglob("startup.log"))


def test_main_deploy_failure_shows_japanese_error(tmp_path, monkeypatch):
    shown = []
    made = []

    def bad_deploy(home):
        raise PermissionError("書き込めません")

    monkeypatch.setattr(M, "acquire_single_instance", lambda *a, **k: True)
    monkeypatch.setattr(M, "find_home", lambda: str(tmp_path))
    monkeypatch.setattr(M, "decide", lambda d: "app")
    monkeypatch.setattr(M.installer, "deploy_scripts", bad_deploy)
    monkeypatch.setattr(M, "ComfyServer", lambda *a, **k: made.append(1))
    monkeypatch.setattr(M.messagebox, "showerror", lambda title, msg: shown.append(msg))
    assert M.main() != 0
    assert len(shown) == 1 and "書き込めません" in shown[0]
    assert made == []                                   # ComfyUI は起動しない


def test_relaunch_command_dev_and_frozen(monkeypatch):
    cmd = M.relaunch_command()
    assert cmd[0] == sys.executable and cmd[1].endswith("main.py") and cmd[-1] == M.RESTART_FLAG
    monkeypatch.setattr(M.sys, "frozen", True, raising=False)
    assert M.relaunch_command() == [sys.executable, M.RESTART_FLAG]


def test_relaunch_resets_pyinstaller_environment():
    got = []
    M.relaunch(popen=lambda cmd, **kw: got.append((cmd, kw)))
    assert got[0][1]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_after_close_relaunches_only_when_asked():
    calls = []

    class A:
        restart_requested = False
    assert M.after_close(A(), relaunch_fn=lambda: calls.append(1)) is False
    A.restart_requested = True
    assert M.after_close(A(), relaunch_fn=lambda: calls.append(1)) is True
    assert M.after_close(None, relaunch_fn=lambda: calls.append(1)) is False
    assert calls == [1]


def test_single_instance_waits_for_previous():
    assert M.acquire_single_instance("H3VideoStudio_test_wait") is True
    t0 = time.time()
    assert M.acquire_single_instance("H3VideoStudio_test_wait", wait=0.6, poll=0.2) is False
    assert time.time() - t0 >= 0.5


def test_main_uses_saved_language(tmp_path, monkeypatch):
    from h3studio.scripts import h3s_i18n as I
    I.write_language_file(M.lang_path(), "en")
    monkeypatch.setattr(M, "acquire_single_instance", lambda *a, **k: False)
    shown = []
    monkeypatch.setattr(M.messagebox, "showinfo", lambda title, msg: shown.append(title))
    monkeypatch.setattr(M.tk, "Tk", lambda: type("R", (), {"withdraw": lambda self: None})())
    M.main([])
    assert I.current_language() == "en"
    assert shown == ["H3 Video Studio"]


def test_decide_finishes_a_stopped_upgrade_first(tmp_path, monkeypatch):
    import os
    seen = []
    monkeypatch.setattr(installer, "recover_upgrade", lambda home: seen.append(home.root))
    monkeypatch.setattr(installer, "missing_steps", lambda home: [])
    assert M.decide(str(tmp_path)) == "app"
    assert seen == [os.path.abspath(str(tmp_path))]
