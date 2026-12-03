import time
import tkinter as tk

import pytest

from h3studio.hardware import Check
from h3studio.ui import setup_window as S


def spin(root, cond, sec=10):
    t0 = time.time()
    while time.time() - t0 < sec:
        root.update()
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def root(monkeypatch):
    r = tk.Tk()
    monkeypatch.setattr(S.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(S.messagebox, "showerror", lambda *a, **k: None)
    monkeypatch.setattr(S, "remember_home", lambda d: None)
    yield r
    try:
        r.destroy()
    except tk.TclError:
        pass


def test_full_flow(root, tmp_path):
    seen = []

    def install(home, emit, stop):
        emit("step", "ComfyUI 本体")
        emit("progress", 50, 100, 50, 100)
        emit("progress", 100, 100, 100, 100)
        seen.append("install")

    def trial(home, emit, stop):
        emit("step", "試しに1本作っています")
        emit("line", "完了 1 本 / スキップ 0 本 / 失敗 0 本")
        seen.append("trial")
        return "x.mp4"

    w = S.SetupWindow(root, str(tmp_path / "H3動画スタジオ"),
                      check_fn=lambda d: [Check("グラフィックボード", "RTX（12GB）", True)],
                      install_fn=install, trial_fn=trial)
    w.do_check()
    assert spin(root, lambda: str(w.start_btn["state"]) == "normal")
    w.do_start()
    assert spin(root, lambda: w.finished)
    assert seen == ["install", "trial"]
    assert "準備ができました" in w.state_text.get()
    w.finish()
    assert w.result is not None and w.result.root.endswith("H3動画スタジオ")


def test_error_then_retry(root, tmp_path):
    calls = {"n": 0}

    def install(home, emit, stop):
        calls["n"] += 1
        if calls["n"] == 1:
            raise S.DownloadError("ComfyUI 本体 のダウンロードが途中で切れました")

    w = S.SetupWindow(root, str(tmp_path / "h"), check_fn=lambda d: [],
                      install_fn=install, trial_fn=lambda h, e, s: "x.mp4")
    w.do_check()
    spin(root, lambda: str(w.start_btn["state"]) == "normal")
    w.do_start()
    assert spin(root, lambda: "途中で切れました" in w.state_text.get())
    assert str(w.start_btn["state"]) == "normal"          # もう一度始められる
    w.do_start()
    assert spin(root, lambda: w.finished)


def test_stop(root, tmp_path):
    def install(home, emit, stop):
        while not stop():
            time.sleep(0.05)
        raise S.DownloadStopped()

    w = S.SetupWindow(root, str(tmp_path / "h"), check_fn=lambda d: [],
                      install_fn=install, trial_fn=lambda h, e, s: "x")
    w.do_check()
    spin(root, lambda: str(w.start_btn["state"]) == "normal")
    w.do_start()
    spin(root, lambda: str(w.stop_btn["state"]) == "normal")
    w.do_stop()
    assert spin(root, lambda: "止めました" in w.state_text.get())


def test_warns_when_check_fails(root, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(S.messagebox, "askyesno", lambda *a, **k: asked.append(a) or False)
    w = S.SetupWindow(root, str(tmp_path / "h"),
                      check_fn=lambda d: [Check("パソコンのメモリ", "32GB", False, "64GB 以上が必要です。")],
                      install_fn=lambda *a: None, trial_fn=lambda *a: "x")
    w.do_check()
    spin(root, lambda: str(w.start_btn["state"]) == "normal")
    w.do_start()
    assert asked and not w.running


def test_failing_check_row_is_red_with_reason(root, tmp_path):
    w = S.SetupWindow(root, str(tmp_path / "h"),
                      check_fn=lambda d: [Check("パソコンのメモリ", "32GB", False, "64GB 以上が必要です。")],
                      install_fn=lambda *a: None, trial_fn=lambda *a: "x")
    w.do_check()
    iid = w.tree.get_children()[0]
    assert "bad" in w.tree.item(iid, "tags")
    assert str(w.tree.tag_configure("bad", "foreground")) == "#c62828"
    assert "動かない可能性が高い" in w.tree.set(iid, "ok")
    text = w.advice.cget("text")
    assert "動かない可能性が高い" in text and "64GB 以上が必要です。" in text


def test_error_message_names_log_path(root, tmp_path):
    def install(home, emit, stop):
        raise S.DownloadError("だめでした")

    w = S.SetupWindow(root, str(tmp_path / "h"), check_fn=lambda d: [],
                      install_fn=install, trial_fn=lambda h, e, s: "x")
    w.do_check()
    w.do_start()
    assert spin(root, lambda: "だめでした" in w.state_text.get())
    assert w.home.logs in w.state_text.get()
    assert "setup.log" in w.state_text.get()


def test_close_waits_for_worker(root, tmp_path, monkeypatch):
    ended = []

    def install(home, emit, stop):
        while not stop():
            time.sleep(0.02)
        time.sleep(0.3)               # 後片付け中
        ended.append(1)
        raise S.DownloadStopped()

    w = S.SetupWindow(root, str(tmp_path / "h"), check_fn=lambda d: [],
                      install_fn=install, trial_fn=lambda h, e, s: "x")
    destroyed = []
    real_destroy = root.destroy
    monkeypatch.setattr(root, "destroy", lambda: (destroyed.append(1), real_destroy()))
    w.do_check()
    w.do_start()
    root.update()
    w.request_close()
    assert not destroyed and not ended                # まだ閉じない
    assert "止まったら閉じます" in w.state_text.get()
    assert spin(root, lambda: destroyed)
    assert ended


def test_eta_uses_only_new_bytes(root, tmp_path, monkeypatch):
    w = S.SetupWindow(root, str(tmp_path / "h"), check_fn=lambda d: [],
                      install_fn=lambda *a: None, trial_fn=lambda *a: "x")
    gb = 1024 ** 3
    now = [1000.0]
    monkeypatch.setattr(S.time, "time", lambda: now[0])
    w.t0 = 1000.0
    w.base_done = None
    w.handle(("progress", 40 * gb, 45 * gb, 0, 0))     # 再開: すでに40GB取れている
    assert w.detail_text.get() == ""                    # 新しい分がまだ無い
    now[0] = 1100.0
    w.handle(("progress", 41 * gb, 45 * gb, 0, 0))     # 100秒で1GB
    assert "残り 約" in w.detail_text.get()
    assert S.fmt_mmss(400) in w.detail_text.get()        # 残り4GB = 400秒


def test_close_gives_up_waiting_after_timeout(root, tmp_path, monkeypatch):
    """作業がいつまでも止まらなくても、決めた時間がたてば窓は閉じる。"""
    release = []

    def install(home, emit, stop):
        while not release:            # 「止める」を無視して動き続ける作業
            time.sleep(0.02)

    w = S.SetupWindow(root, str(tmp_path / "h"), check_fn=lambda d: [],
                      install_fn=install, trial_fn=lambda h, e, s: "x")
    w.CLOSE_WAIT = 0.5
    destroyed = []
    real_destroy = root.destroy
    monkeypatch.setattr(root, "destroy", lambda: (destroyed.append(1), real_destroy()))
    w.do_check()
    w.do_start()
    root.update()
    try:
        w.request_close()
        assert not destroyed
        assert spin(root, lambda: destroyed, sec=5)
        assert w.thread.is_alive()            # 作業はまだ動いていたが、窓は閉じた
    finally:
        release.append(1)


def test_start_confirms_place_and_suggests_ssd(root, tmp_path, monkeypatch):
    """始める前に、入れる場所をはっきり見せて確かめる。SSD をすすめる。"""
    asked = []
    monkeypatch.setattr(S.messagebox, "askyesno",
                        lambda title, msg, **k: asked.append(msg) or False)
    place = str(tmp_path / "H3動画スタジオ")
    w = S.SetupWindow(root, place, check_fn=lambda d: [],
                      install_fn=lambda *a: None, trial_fn=lambda *a: "x")
    w.do_check()
    w.do_start()
    assert asked and place in asked[0] and "SSD" in asked[0]
    assert not w.running                       # 「いいえ」なら始めない
    assert "SSD" in w.place_hint.cget("text")  # 置き場所の下にも案内


def test_resume_does_not_ask_place_again(root, tmp_path, monkeypatch):
    calls = {"n": 0}

    def install(home, emit, stop):
        calls["n"] += 1
        if calls["n"] == 1:
            raise S.DownloadError("切れました")

    asked = []
    monkeypatch.setattr(S.messagebox, "askyesno", lambda title, msg, **k: asked.append(msg) or True)
    w = S.SetupWindow(root, str(tmp_path / "h"), check_fn=lambda d: [],
                      install_fn=install, trial_fn=lambda h, e, s: "x.mp4")
    w.do_check()
    w.do_start()
    assert spin(root, lambda: "切れました" in w.state_text.get())
    w.do_start()                                # 続きから始める
    assert spin(root, lambda: w.finished)
    assert len(asked) == 1
