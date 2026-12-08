import re
import time
import tkinter as tk
from tkinter import ttk

import pytest

from h3studio import hardware as hw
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


def test_language_selector_rebuilds_in_place(root, tmp_path):
    from h3studio.paths import lang_path
    from h3studio.scripts import h3s_i18n as I
    w = S.SetupWindow(root, str(tmp_path / "H3VideoStudio"),
                      check_fn=lambda d: [Check("x", "1", True, "")])
    w.do_check()
    w.change_language("en")
    assert I.current_language() == "en"
    assert I.read_language_file(lang_path()) == "en"
    assert w.dir_var.get().endswith("H3VideoStudio")
    assert w.lang_cb.get() == "English"
    assert len(w.tree.get_children()) == 1           # 調べた結果も残る
    assert str(w.start_btn.cget("state")) == "normal"


def test_language_selector_is_disabled_while_running(root, tmp_path, monkeypatch):
    monkeypatch.setattr(S.installer, "deploy_scripts", lambda home: None)
    w = S.SetupWindow(root, str(tmp_path / "H3VideoStudio"),
                      install_fn=lambda home, emit, stop: time.sleep(0.5),
                      trial_fn=lambda home, emit, stop: None)
    w.do_check = lambda: None
    w.do_start()
    assert str(w.lang_cb.cget("state")) == "disabled"
    assert spin(root, lambda: not w.running, sec=5)
    assert str(w.lang_cb.cget("state")) == "readonly"


def test_rebuild_after_finished_keeps_start_disabled(root, tmp_path):
    w = S.SetupWindow(root, str(tmp_path / "H3VideoStudio"),
                      check_fn=lambda d: [Check("x", "1", True, "")])
    w.do_check()
    w.finished = True
    w.change_language("en")
    assert str(w.start_btn.cget("state")) == "disabled"
    assert str(w.finish_btn.cget("state")) == "normal"


def test_language_combobox_ignores_mouse_wheel(root, tmp_path):
    w = S.SetupWindow(root, str(tmp_path / "H3VideoStudio"))
    assert w.lang_cb.bind("<MouseWheel>")


JP = re.compile(r"[぀-ヿ一-鿿]")


def widget_texts(w):
    out = []
    for opt in ("text", "label"):
        try:
            v = w.cget(opt)
        except tk.TclError:
            continue
        if v:
            out.append(str(v))
    try:
        var = w.cget("textvariable")
        if str(var):
            out.append(str(w.getvar(str(var))))
    except tk.TclError:
        pass
    if isinstance(w, ttk.Treeview):
        out += [w.heading(c, "text") for c in ("#0",) + tuple(w.cget("columns"))]
    for c in w.winfo_children():
        out += widget_texts(c)
    return out


@pytest.mark.parametrize("code,title", [("en", "H3 Video Studio"), ("zh-CN", "H3 视频工作室"),
                                        ("ko", "H3 동영상 스튜디오")])
def test_setup_window_has_no_japanese_in_other_languages(root, tmp_path, code, title):
    from h3studio.scripts import h3s_i18n as I
    I.set_language(code)
    w = S.SetupWindow(root, str(tmp_path / "H3VideoStudio"),
                      check_fn=lambda d: [Check("GPU", "x", False, "y")])
    w.do_check()
    assert title in root.title()
    texts = [t for t in widget_texts(root) if t != "日本語"]
    if code != "zh-CN":
        assert [t for t in texts if JP.search(t)] == []
    else:
        assert [t for t in texts if re.search(r"[぀-ヿ]", t)] == []


def test_state_text_is_retranslated_when_language_changes(root, tmp_path):
    from h3studio.scripts import h3s_i18n as I
    w = S.SetupWindow(root, str(tmp_path / "H3VideoStudio"),
                      check_fn=lambda d: [Check("GPU", "x", True)])
    w.handle(("stopped",))
    assert "続きから始める" in w.state_text.get()
    w.change_language("en")
    assert w.state_text.get() == 'Stopped. You can resume with "Resume".'
    assert I.current_language() == "en"


def test_language_change_does_not_rerun_the_pc_check(root, tmp_path):
    calls = []

    def check(d):
        calls.append(d)
        return hw.evaluate([("RTX 3060 Ti", 8192)], 32, 20)

    w = S.SetupWindow(root, str(tmp_path / "H3VideoStudio"), check_fn=check)
    w.do_check()
    assert w.tree.item(w.tree.get_children()[0], "text") == "グラフィックボード"
    w.change_language("en")
    assert len(calls) == 1
    assert w.tree.item(w.tree.get_children()[0], "text") == "Graphics card"
    assert "Insufficient" in w.tree.item(w.tree.get_children()[0], "values")[1]
    assert "Free disk space" in w.advice.cget("text")
    assert str(w.start_btn.cget("state")) == "normal"


def test_status_event_updates_only_status_line(root, tmp_path):
    w = S.SetupWindow(root, str(tmp_path / "h"), check_fn=lambda d: [],
                      install_fn=lambda *a: None, trial_fn=lambda *a: "x")
    before = list(w.log_lines)
    w.handle(("status", "試しの動画を作っています 3秒"))
    assert w.state_text.get() == "試しの動画を作っています 3秒"
    assert w.log_lines == before


def _all_labels(w):
    out = []
    for c in w.winfo_children():
        if isinstance(c, ttk.Label):
            out.append(c)
        out.extend(_all_labels(c))
    return out


def test_upgrade_shows_explanation_and_skips_place(root, tmp_path, monkeypatch):
    from h3studio import installer
    home_dir = tmp_path / "home"
    home_dir.mkdir()
    monkeypatch.setattr(installer, "is_upgrade", lambda home: True)
    monkeypatch.setattr(installer, "download_gb", lambda home: 6.6)
    monkeypatch.setattr(installer, "need_disk_gb", lambda home: 25)
    asked = []
    monkeypatch.setattr(S.messagebox, "askyesno", lambda *a, **k: asked.append(a) or True)
    seen = []
    w = S.SetupWindow(root, str(home_dir), check_fn=lambda d: [],
                      install_fn=lambda home, emit, stop: seen.append(home.root),
                      trial_fn=lambda home, emit, stop: None)
    root.update()
    texts = [c.cget("text") for c in _all_labels(root)]
    assert any("v1.2 では高速モードが使えるようになりました" in t and "6.6GB" in t and "25GB" in t
               for t in texts)
    assert not any(t == "置き場所" for t in texts)
    assert w.tree.winfo_manager() == "" and w.advice.winfo_manager() == ""   # 空の表を出さない
    assert str(w.start_btn.cget("state")) == "normal" and w.start_btn.cget("text") == "始める"
    w.start_btn.invoke()
    assert spin(root, lambda: w.finished)
    assert seen == [str(home_dir)] and asked == []          # 置き場所の確認は出さない


def test_fresh_install_is_not_upgrade(root, tmp_path):
    w = S.SetupWindow(root, str(tmp_path / "new"), check_fn=lambda d: [])
    root.update()
    assert w.upgrade is False
    assert w.tree.winfo_manager() == "pack"
