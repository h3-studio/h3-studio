"""画面の確認。テスト用のホーム・偽の生成処理で、本物の設定や生成には触らない。"""
import io
import json
import os
import time
import tkinter as tk
from tkinter import ttk

import pytest
from PIL import Image

from banned import EMAIL, OTHER_DRIVE, USER_FOLDER, find_banned
from h3studio import runtime
from h3studio.paths import Home


class FakeProc:
    stdout = io.StringIO("")
    stdin = None
    pid = 0
    returncode = 0

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def env(tmp_path, monkeypatch):
    h = Home(str(tmp_path / "home"))
    h.ensure_dirs()
    runtime.configure(h, "http://127.0.0.1:9")
    from h3studio.ui import app as appmod
    from h3studio.ui import mixin_run
    calls = []
    monkeypatch.setattr(mixin_run.subprocess, "Popen",
                        lambda cmd, **kw: (calls.append((cmd, kw)), FakeProc())[1])
    for fn in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(appmod.messagebox, fn, lambda *a, **k: None)
    monkeypatch.setattr(appmod.messagebox, "askyesnocancel", lambda *a, **k: False)
    monkeypatch.setattr(appmod.messagebox, "askyesno", lambda *a, **k: True)
    notes = []
    monkeypatch.setattr(appmod, "notify", lambda t, b: notes.append((t, b)))
    folder = tmp_path / "画像"
    folder.mkdir()
    Image.new("RGB", (64, 48), "red").save(folder / "a.png")
    json.dump({"folder": str(folder), "prompts": ["A calm lake."], "show_thumbs": False,
               "inside": True}, open(h.settings, "w", encoding="utf-8"), ensure_ascii=False)
    return h, appmod, calls, notes


def make(appmod):
    root = tk.Tk()
    root.geometry("960x900+20+10")
    return root, appmod.App(root, server=None)


def spin(root, sec):
    t0 = time.time()
    while time.time() - t0 < sec:
        root.update()
        time.sleep(0.02)


def test_builds_without_removed_features(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        spin(root, 0.8)
        for gone in ("notify_to", "neg_box", "show_ja", "open_translate", "test_mail",
                     "start_comfy", "use_negative"):
            assert not hasattr(app, gone), gone
        assert app.pbox.raw() == ["A calm lake."]
        assert "H3 動画スタジオ" in root.title()
    finally:
        root.destroy()


def test_start_batch_command(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        spin(root, 0.5)
        app.server_ready = True
        app.start_batch()
        spin(root, 0.8)
        cmd, kw = calls[0]
        assert cmd[0] == h.python and cmd[3] == h.batch_script
        assert cmd[cmd.index("--mode") + 1] == "normal" and "--steps" not in cmd
        for gone in ("--negative", "--notify-email"):
            assert gone not in cmd
        assert kw["env"]["H3S_SERVER"] == "http://127.0.0.1:9"
        assert kw["cwd"] == h.root
        assert notes, "終わったら通知する"
        assert os.path.isfile(os.path.join(app.folder.get(), "prompts.txt"))
    finally:
        root.destroy()


def test_settings_roundtrip_has_no_removed_options(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    app.save_settings()
    assert not hasattr(app, "redo")          # 「毎回新しく作る」のチェックは無い（いつも作る）
    root.destroy()
    d = json.load(open(h.settings, encoding="utf-8"))
    for gone in ("notify", "notify_to", "negative", "use_negative", "show_ja", "redo"):
        assert gone not in d


def test_no_personal_strings_in_ui():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths = [os.path.join(root, "main.py")]
    for dirpath, _, files in os.walk(os.path.join(root, "h3studio")):
        paths += [os.path.join(dirpath, f) for f in files if f.endswith(".py")]
    for path in paths:
        src = open(path, encoding="utf-8").read()
        words = ["MiniMax H3 スタジオ", "aws ses", "run_h3"]
        if os.path.basename(path) != "translate.py":      # 翻訳の窓口は translate.py にだけ書く
            words += ["translate.google", "mymemory"]
        assert find_banned(src, words, (USER_FOLDER, OTHER_DRIVE, EMAIL)) == [], path


def test_translate_setting_roundtrip(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    assert app.translate.get() is False
    app.translate.set(True)
    app.save_settings()
    root.destroy()
    assert json.load(open(h.settings, encoding="utf-8"))["translate"] is True
    root, app = make(appmod)
    try:
        assert app.translate.get() is True
    finally:
        root.destroy()


def test_translate_on_writes_english_and_starts(env, monkeypatch):
    h, appmod, calls, notes = env
    from h3studio.ui import mixin_run
    got = []
    monkeypatch.setattr(mixin_run, "to_english",
                        lambda t, cache_path=None, **k: (got.append(cache_path), "A calm lake.")[1])
    root, app = make(appmod)
    try:
        spin(root, 0.5)
        app.pbox.set_list(["静かな湖"])
        app.translate.set(True)
        app.server_ready = True
        app.start_batch()
        app.start_batch()                     # 訳している最中の二重押しは無視される
        spin(root, 1.0)
        assert len(calls) == 1
        txt = open(os.path.join(app.folder.get(), "prompts.txt"), encoding="utf-8").read()
        assert txt.strip() == "A calm lake."
        assert app.pbox.raw() == ["静かな湖"]
        assert got and got[0].endswith("ja_cache.json")
    finally:
        root.destroy()


def test_korean_prompt_is_translated_too(env, monkeypatch):
    h, appmod, calls, notes = env
    from h3studio.ui import mixin_run
    seen = []
    monkeypatch.setattr(mixin_run, "to_english",
                        lambda text, cache_path=None, fallback_source=None: (seen.append(text), "A red umbrella.")[1])
    root, app = make(appmod)
    try:
        app.server_ready = True
        app.translate.set(True)
        app.pbox.set_list(["빨간 우산"])
        app.start_batch()
        spin(root, 1.0)
        assert seen and seen[0] == "빨간 우산"
        assert len(calls) == 1
    finally:
        root.destroy()


def test_translate_failure_blocks_start(env, monkeypatch):
    h, appmod, calls, notes = env
    from h3studio.translate import TranslateError
    from h3studio.ui import mixin_run
    warns = []
    monkeypatch.setattr(appmod.messagebox, "showwarning", lambda *a, **k: warns.append(a))

    def fail(t, cache_path=None, **k):
        raise TranslateError("offline")
    monkeypatch.setattr(mixin_run, "to_english", fail)
    root, app = make(appmod)
    try:
        spin(root, 0.5)
        app.pbox.set_list(["静かな湖"])
        app.translate.set(True)
        app.server_ready = True
        app.start_batch()
        spin(root, 1.0)
        assert not calls
        assert warns and "翻訳できませんでした" in warns[-1][1]
        assert app.translating is False
    finally:
        root.destroy()


def test_finish_message_distinguishes_abort_and_error(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        spin(root, 0.5)
        app.server_ready = True
        app.start_batch()
        spin(root, 0.8)
        notes.clear()
        app.proc = FakeProc()
        app.stopfile = os.path.join(app.folder.get(), "stop.txt")
        app.stop_batch()
        app.msgs.put(("done", ""))
        spin(root, 0.6)
        assert notes[-1][1] == "中止しました"
        assert app.aborted is False

        partial = FakeProc()
        partial.returncode = 2
        app.proc = partial
        app.msgs.put(("done", ""))
        spin(root, 0.6)
        assert notes[-1][1] == "終わりました（失敗した動画があります。ログを見てください）"

        bad = FakeProc()
        bad.returncode = 1
        app.proc = bad
        app.msgs.put(("done", ""))
        spin(root, 0.6)
        assert "エラーで止まりました" in notes[-1][1]
    finally:
        root.destroy()


def test_library_stats_include_cached_english(env):
    h, appmod, calls, notes = env
    from h3studio.translate import to_english
    to_english("静かな湖", cache_path=os.path.join(h.data, "ja_cache.json"),
               fetch=lambda u: ["A calm lake."])
    root, app = make(appmod)
    try:
        ps = {"A calm lake.": (2, 1), "静かな湖": (1, 0), "other": (5, 5)}
        assert app.item_stats(ps, "静かな湖") == (3, 1)
        assert app.item_stats(ps, "A calm lake.") == (2, 1)    # 二重に数えない
        assert app.item_stats(ps, "未知の山") is None
    finally:
        root.destroy()


def test_join_dialog_starts_in_this_folders_output(env, monkeypatch):
    """「動画を繋げる」は、今のフォルダの動画の保存先から選び始める。"""
    h, appmod, calls, notes = env
    from h3studio.ui import mixin_run
    seen = []
    monkeypatch.setattr(mixin_run.filedialog, "askdirectory",
                        lambda **k: seen.append(k.get("initialdir")) or "")
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        out = app.out_dir_for(app.folder.get())
        base = app.base_out_dir(app.folder.get())
        os.makedirs(base)
        app.join_videos()
        assert seen[-1] == os.path.normpath(base)                                  # まだ日付フォルダが無い
        os.makedirs(out)
        app.join_videos()
        assert seen[-1] == os.path.normpath(out)                                   # 今日の保存先があればそこ
    finally:
        root.destroy()


def test_join_dialog_falls_back_to_out_root(env, monkeypatch, tmp_path):
    h, appmod, calls, notes = env
    from h3studio.ui import mixin_run
    seen = []
    monkeypatch.setattr(mixin_run.filedialog, "askdirectory",
                        lambda **k: seen.append(k.get("initialdir")) or "")
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        app.folder.set(str(tmp_path / "無いフォルダ"))
        app.inside.set(False)
        app.join_videos()
        assert seen[-1] == app.out_root()
    finally:
        root.destroy()


def test_first_job_estimate_includes_model_loading(env):
    """その日（アプリを開いてから）最初の1本は、モデルの読み込み分を見込みに足す。"""
    h, appmod, calls, notes = env
    from h3studio.ui.constants import BASE_SECONDS, FIRST_LOAD_SECONDS
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        assert app.models_warm is False
        assert app.estimate_one() == pytest.approx(BASE_SECONDS + FIRST_LOAD_SECONDS)
        app.proc = object()
        app.handle_marker("TOTAL", "1")
        app.parse_progress("[1/1] a.png  seed=1  A calm lake.")
        app.tick()
        assert "読み込み" in app.eta_text.get()
        app.handle_marker("DONE", "21.7")
        assert app.models_warm is True
        assert app.durations == []                    # 読み込み込みの1本は平均に入れない
        assert app.estimate_one() == pytest.approx(BASE_SECONDS)
        app.handle_marker("TOTAL", "2")
        app.parse_progress("[1/2] a.png  seed=1  A calm lake.")
        app.handle_marker("DONE", "3.5")
        assert app.durations == [pytest.approx(210)]  # 2本目からは実測
        app.proc = None
    finally:
        root.destroy()


def test_done_mark_only_for_this_output_folder_and_image_folder(env, tmp_path):
    """「作成済み」の緑は、今回の保存先に、この画像フォルダから作った動画があるときだけ。"""
    import csv as _csv
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        folder = app.folder.get()
        base = app.base_out_dir(folder)
        out = app.out_dir_for(folder)

        def put(d, image_folder):
            os.makedirs(d, exist_ok=True)
            mp4 = os.path.join(d, "a_00001_.mp4")
            open(mp4, "wb").close()
            with open(os.path.join(d, "batch_log.csv"), "w", newline="", encoding="utf-8-sig") as f:
                w = _csv.writer(f)
                w.writerow(["日時", "画像", "プロンプト番号", "プロンプト", "seed", "プロンプト元",
                            "結果", "所要秒", "出力/エラー", "案", "元の画像", "画像フォルダ"])
                w.writerow(["2026-11-23 10:00", "a.png", 1, "x", 1, "画面", "成功", 60, mp4, 1,
                            "画像", image_folder])

        put(os.path.join(base, "20200101"), folder)        # 前の日付フォルダにある
        app.mark_existing_outputs(folder)
        assert app.done_names == set()
        put(out, str(tmp_path / "別の画像フォルダ"))         # 今日の保存先だが、別の画像フォルダから
        app.mark_existing_outputs(folder)
        assert app.done_names == set()
        put(out, folder)                                    # 今日の保存先・この画像フォルダ
        app.mark_existing_outputs(folder)
        assert app.done_names == {"a.png"}
    finally:
        root.destroy()


def test_suffix_is_passed_saved_and_can_be_turned_off(env):
    """「全部のプロンプトの末尾に足す文」は --suffix で渡し、設定に残る。チェックを外すと渡さない。"""
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        spin(root, 0.5)
        app.suffix.set("Full body shot,\n fixed camera.")
        app.server_ready = True
        app.start_batch()
        spin(root, 0.8)
        cmd = calls[-1][0]
        assert cmd[cmd.index("--suffix") + 1] == "Full body shot, fixed camera."
        app.proc = None
        app.use_suffix.set(False)
        app.start_batch()
        spin(root, 0.8)
        assert "--suffix" not in calls[-1][0]
    finally:
        root.destroy()
    d = json.load(open(h.settings, encoding="utf-8"))
    assert d["suffix"] == "Full body shot,\n fixed camera." and d["use_suffix"] is False
    root, app = make(appmod)
    try:
        assert app.suffix.get() == "Full body shot,\n fixed camera." and app.use_suffix.get() is False
    finally:
        root.destroy()


def test_japanese_suffix_is_translated_too(env, monkeypatch):
    h, appmod, calls, notes = env
    from h3studio.ui import mixin_run
    monkeypatch.setattr(mixin_run, "to_english",
                        lambda t, cache_path=None, **k: {"全身を映す": "Full body shot."}.get(t, t))
    root, app = make(appmod)
    try:
        spin(root, 0.5)
        app.pbox.set_list(["A calm lake."])
        app.suffix.set("全身を映す")
        app.translate.set(True)
        app.server_ready = True
        app.start_batch()
        spin(root, 1.0)
        cmd = calls[-1][0]
        assert cmd[cmd.index("--suffix") + 1] == "Full body shot."
    finally:
        root.destroy()


def test_old_japanese_folders_keep_being_used(env, tmp_path):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        folder = app.folder.get()
        assert app.base_out_dir(folder) == os.path.join(folder, "videos")
        os.makedirs(os.path.join(folder, "動画", "まとめ"))
        assert app.base_out_dir(folder) == os.path.join(folder, "動画")
        assert app.merge_base_dir(folder) == os.path.join(folder, "動画", "まとめ")
    finally:
        root.destroy()


def test_paste_numbers_continue_after_old_names(env, tmp_path):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        d = tmp_path / "paste"
        d.mkdir()
        (d / "貼り付け_001.png").write_bytes(b"x")
        (d / "貼り付け_002.png").write_bytes(b"x")
        assert os.path.basename(app.unique_path(str(d), ".png")) == "pasted_003.png"
    finally:
        root.destroy()


def test_markers_drive_progress_and_are_hidden(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        app.proc = FakeProc()
        for ln in ["[TOTAL] 2", "[1/2] a.png  seed=1  A calm lake.", "[ACTIVE] a.png",
                   "\r[WORKING]   [1/2] a.png 生成中… 0分03秒",
                   "[WORKING]   [1/2] a.png 生成中… 0分06秒",
                   "  完了 4.1分", "[DONE] 4.1", "[JOB] abc"]:
            app.msgs.put(("line", ln))
        spin(root, 0.6)
        log = app.log.get("1.0", "end")
        for mark in ("[TOTAL]", "[ACTIVE]", "[DONE]", "[JOB]", "[WORKING]"):
            assert mark not in log
        assert log.count("生成中…") == 1                 # 同じ行を上書きしている
        assert app.total_jobs == 2 and app.done_jobs == 1
        assert app.cur_job_id == "abc"
        app.msgs.put(("line", "[FAILED]"))
        spin(root, 0.4)
        assert app.active_name is None or app.active_name not in app.done_names
    finally:
        app.proc = None
        root.destroy()


def test_old_display_values_in_settings_are_read_as_values(env):
    h, appmod, calls, notes = env
    d = json.load(open(h.settings, encoding="utf-8"))
    d.update({"mp": "0.6 (きれい)", "steps": "12 (試作)"})
    json.dump(d, open(h.settings, "w", encoding="utf-8"), ensure_ascii=False)
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        app.save_settings()
        saved = json.load(open(h.settings, encoding="utf-8"))
        assert saved["mp"] == "0.6" and "steps" not in saved and saved["mode"] == "normal"
        assert app.mp.get() == "0.6 (きれい)"
    finally:
        root.destroy()


def test_sort_key_of_labels():
    from h3studio.ui import constants as C
    assert C.sort_key_of("古い順") == "old"
    assert C.sort_key_of("何か") == "new"
    assert C.mp_choices()[2] == "0.4 (標準)"
    assert C.mode_choices() == ["ふつう", "高速", "最速"]
    assert C.mode_of_label("最速") == "fastest" and C.mode_of_label("???") == "normal"


def test_start_needs_server_ready_flag(env, monkeypatch):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        app.server_ready = False
        app.start_batch()
        assert calls == []
        app.server_ready = True
        app.start_batch()
        assert len(calls) == 1
        assert calls[0][0][calls[0][0].index("--mp") + 1] == "0.4"
    finally:
        root.destroy()


def test_language_menu_saves_and_restarts(env, monkeypatch):
    h, appmod, calls, notes = env
    from h3studio.paths import lang_path
    from h3studio.scripts import h3s_i18n as I
    root, app = make(appmod)
    destroyed = []
    monkeypatch.setattr(app.root, "destroy", lambda: destroyed.append(1))
    try:
        app.change_language("en")
        assert I.read_language_file(lang_path()) == "en"
        assert app.restart_requested is True and destroyed == [1]
    finally:
        tk.Tk.destroy(root)


def test_language_change_while_running_waits_for_next_start(env, monkeypatch):
    h, appmod, calls, notes = env
    from h3studio.paths import lang_path
    from h3studio.scripts import h3s_i18n as I
    root, app = make(appmod)
    try:
        app.proc = FakeProc()
        app.change_language("ko")
        assert I.read_language_file(lang_path()) == "ko"
        assert not getattr(app, "restart_requested", False)
        assert I.current_language() == "ja"
    finally:
        app.proc = None
        root.destroy()


def test_menu_has_language_entries(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        bar = root.nametowidget(root.cget("menu"))
        labels = [bar.entrycget(i, "label") for i in range(bar.index("end") + 1)
                  if bar.type(i) != "tearoff"]
        assert "言語 / Language" in labels
        idx = [i for i in range(bar.index("end") + 1) if bar.type(i) != "tearoff"]
        lm = bar.nametowidget(bar.entrycget(idx[labels.index("言語 / Language")], "menu"))
        names = [lm.entrycget(i, "label") for i in range(lm.index("end") + 1)]
        assert names == ["日本語", "English", "简体中文", "한국어"]
    finally:
        root.destroy()


def test_language_change_cancelled_while_running_is_saved(env):
    h, appmod, calls, notes = env
    from h3studio.paths import lang_path
    from h3studio.scripts import h3s_i18n as I
    root, app = make(appmod)
    try:
        app.proc = FakeProc()
        app.change_language("ko")
        assert app.lang_var.get() == "ja"
        assert I.read_language_file(lang_path()) == "ko"
        app.change_language("ja")
        assert I.read_language_file(lang_path()) == "ja"
    finally:
        app.proc = None
        root.destroy()


@pytest.mark.parametrize("code,title", [("en", "H3 Video Studio"), ("zh-CN", "H3 视频工作室"),
                                        ("ko", "H3 동영상 스튜디오")])
def test_main_window_has_no_japanese_in_other_languages(env, tmp_path, code, title):
    from gui_texts import leftovers
    from h3studio.scripts import h3s_i18n as I
    h, appmod, calls, notes = env
    folder = tmp_path / "images"
    folder.mkdir()
    Image.new("RGB", (64, 48), "red").save(folder / "a.png")
    d = json.load(open(h.settings, encoding="utf-8"))
    d["folder"] = str(folder)
    json.dump(d, open(h.settings, "w", encoding="utf-8"))
    I.set_language(code)
    root, app = make(appmod)
    try:
        spin(root, 0.8)
        assert title in root.title()
        assert leftovers(root, code) == []
    finally:
        root.destroy()


@pytest.mark.parametrize("code", ["en", "zh-CN", "ko"])
def test_label_widgets_have_no_clipping_fixed_width(env, code):
    from h3studio.scripts import h3s_i18n as I
    h, appmod, calls, notes = env
    I.set_language(code)
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        bad = []

        def walk(w):
            for c in w.winfo_children():
                if c.winfo_class() in ("TButton", "TLabel"):
                    try:
                        txt = str(c.cget("text"))
                        if 0 < int(c.cget("width") or 0) < len(txt):
                            bad.append(str(c.cget("text")))
                    except (tk.TclError, ValueError):
                        pass
                walk(c)
        walk(root)
        assert bad == []
    finally:
        root.destroy()


@pytest.mark.parametrize("code", ["en", "ko"])
def test_folder_and_output_messages_in_other_languages(env, tmp_path, monkeypatch, code):
    pytest.importorskip("PIL.ImageGrab")
    from gui_texts import JP
    from h3studio.scripts import h3s_i18n as I
    h, appmod, calls, notes = env
    from h3studio.ui import mixin_folder, mixin_output
    shown = []
    for fn in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(mixin_folder.messagebox, fn,
                            lambda title, msg, **k: shown.append(title + msg))
    monkeypatch.setattr(mixin_output.messagebox, "showerror",
                        lambda title, msg, **k: shown.append(title + msg))
    monkeypatch.setattr(mixin_folder, "ImageGrab",
                        type("G", (), {"grabclipboard": staticmethod(lambda: None)}))
    dialogs = []
    monkeypatch.setattr(mixin_folder.filedialog, "askopenfilename",
                        lambda **k: dialogs.append(str(k["title"]) + str(k["filetypes"])) or "")
    monkeypatch.setattr(mixin_folder.filedialog, "askdirectory",
                        lambda **k: dialogs.append(str(k["title"])) or "")
    monkeypatch.setattr(mixin_output.filedialog, "askdirectory",
                        lambda **k: dialogs.append(str(k["title"])) or "")
    I.set_language(code)
    root, app = make(appmod)
    try:
        app.folder.set(str(tmp_path))
        app.update_outdir_note()
        app.paste_images()                       # クリップボードが空 → 知らせが出る
        app.on_datefolder()
        app.on_inside()
        app.on_show_thumbs()
        app.on_show_thumbs()
        app.reset_outdir()
        app.pick_by_image()
        app.pick_folder()
        app.pick_outdir()
        app.pick_merge_dir()
        app.proc = object()
        app.paste_images()                       # 生成中 → 知らせが出る
        app.proc = None
        texts = shown + dialogs + [app.outdir_note.get(), app.merge_note.get(),
                                   app.where_note.get(), app.log.get("1.0", "end")]
        assert len(shown) >= 2
        assert [t for t in texts if JP.search(t.replace(str(tmp_path), ""))] == []
    finally:
        root.destroy()


def test_speed_choice_note_command_and_settings(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        assert app.mode.get() == "ふつう" and app.mode_note.cget("text") == ""
        app.mode.set("高速")
        app.update_mode_note()
        assert "写真向けです" in app.mode_note.cget("text")
        app.server_ready = True
        app.start_batch()
        spin(root, 0.8)
        cmd, kw = calls[0]
        assert cmd[cmd.index("--mode") + 1] == "fast"
        app.save_settings()
        assert json.load(open(h.settings, encoding="utf-8"))["mode"] == "fast"
    finally:
        root.destroy()
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        assert app.mode.get() == "高速" and "写真向けです" in app.mode_note.cget("text")
    finally:
        root.destroy()


def test_estimate_uses_mode_factor(env):
    h, appmod, calls, notes = env
    from h3studio.ui.constants import BASE_SECONDS, FIRST_LOAD_SECONDS
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        app.mode.set("最速")
        assert app.estimate_one() == pytest.approx(BASE_SECONDS * 0.15 + FIRST_LOAD_SECONDS)
    finally:
        root.destroy()


def test_stats_show_mode_or_old_steps(env):
    h, appmod, calls, notes = env
    root, app = make(appmod)
    try:
        spin(root, 0.3)
        app.save_ratings({
            "k1": {"prompt": "A.", "rating": "good", "mp": 0.4, "seconds": 5, "steps": 4,
                   "mode": "fast", "image": "a.png"},
            "k2": {"prompt": "B.", "rating": "bad", "mp": 0.4, "seconds": 5, "steps": 20,
                   "image": "a.png"}})
        app.open_stats()
        spin(root, 0.5)
        vals = [v for w in app.windows.values() if w is not None and w.winfo_exists()
                for v in _tree_values(w)]
        assert any("0.4MP / 5秒 / 高速" in v for v in vals)
        assert any("0.4MP / 5秒 / 20ステップ" in v for v in vals)
    finally:
        root.destroy()


OPENERS = ("open_library", "open_videos", "open_stats")


def _tree_values(w):
    out = []
    if isinstance(w, ttk.Treeview):
        for iid in w.get_children():
            out += [str(x) for x in w.item(iid)["values"]]
    for c in w.winfo_children():
        out += _tree_values(c)
    return out


def _comboboxes(w):
    out = [w] if isinstance(w, ttk.Combobox) else []
    for c in w.winfo_children():
        out += _comboboxes(c)
    return out


def _listbox_rows(w):
    rows = []
    if isinstance(w, tk.Listbox):
        rows += [str(x) for x in w.get(0, "end")]
    for c in w.winfo_children():
        rows += _listbox_rows(c)
    return rows


@pytest.mark.parametrize("code", ["en", "zh-CN", "ko"])
def test_library_and_rating_windows_in_other_languages(env, tmp_path, monkeypatch, code):
    from gui_texts import JP, KANA, leftovers
    from h3studio.scripts import h3s_i18n as I
    from h3studio.ui import mixin_ratings
    h, appmod, calls, notes = env
    monkeypatch.setattr(mixin_ratings.filedialog, "askdirectory",
                        lambda **k: str(tmp_path / "vids"))
    shim = type("ThreadShim", (), {"Thread": staticmethod(
        lambda *a, **k: type("T", (), {"start": lambda self: None})())})
    monkeypatch.setattr(mixin_ratings, "threading", shim)
    vids = tmp_path / "vids"
    vids.mkdir()
    for n in ("a_001.mp4", "a_002.mp4"):
        (vids / n).write_bytes(b"x" * 2048)
    I.set_language(code)
    root, app = make(appmod)
    try:
        spin(root, 0.5)
        app.save_library([{"text": "A calm lake.", "saved": "2026-12-01 10:00", "count": 3},
                          {"text": "A busy street.", "saved": "2026-12-02 11:00", "count": 1}])
        app.save_ratings({
            "k1": {"prompt": "A calm lake.", "rating": "good", "mp": 0.4, "seconds": 5,
                   "steps": 20, "image": "a.png"},
            "k2": {"prompt": "A calm lake.", "rating": "bad", "mp": 0.4, "seconds": 5,
                   "steps": 20, "image": "a.png"}})
        app.open_library()
        app.open_videos(folder=str(vids))
        app.open_stats()
        spin(root, 0.5)
        old_combo_width = ttk.Combobox(root, values=["x"], width=12).winfo_reqwidth()
        pat = JP if code != "zh-CN" else KANA
        seen = 0
        for win in app.windows.values():
            if win is not None and win.winfo_exists():
                seen += 1
                assert leftovers(win, code) == [], win.title()
                assert [r for r in _listbox_rows(win) if pat.search(r)] == [], win.title()
                assert [v for v in _tree_values(win) if pat.search(v)] == [], win.title()
                for cb in _comboboxes(win):
                    assert cb.winfo_reqwidth() >= old_combo_width, win.title()
        assert seen == 3
        app.set_rating(str(vids / "a_001.mp4"), "good")
        saved = json.load(open(runtime.RATINGS, encoding="utf-8"))
        assert {e["rating"] for e in saved.values()} <= {"good", "bad"}
    finally:
        root.destroy()


@pytest.mark.parametrize("code", ["en", "ko"])
def test_run_messages_in_other_languages(env, tmp_path, monkeypatch, code):
    from gui_texts import JP
    from h3studio.scripts import h3s_i18n as I
    h, appmod, calls, notes = env
    from h3studio.ui import mixin_run
    shown = []
    for fn in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(mixin_run.messagebox, fn,
                            lambda title, msg, **k: shown.append(title + msg))
    I.set_language(code)
    root, app = make(appmod)
    try:
        app.server_ready = False
        app.start_batch()                          # 「準備ができるまで待って」の窓
        app.server_ready = True
        app.start_batch()                          # 生成を始める（偽物の Popen）
        app.toggle_stop_after()
        app.toggle_stop_after()
        app.skip_current()
        app.msgs.put(("done", ""))
        spin(root, 0.8)
        log = app.log.get("1.0", "end").replace(app.folder.get(), "")
        texts = shown + [log, app.eta_text.get()] + [b for t, b in notes]
        bad = [t for t in texts if JP.search(t.replace(str(tmp_path), ""))]
        assert bad == []
    finally:
        app.proc = None
        root.destroy()


@pytest.mark.parametrize("code", ["ja", "en", "zh-CN", "ko"])
def test_main_window_widgets_are_not_squeezed(env, code):
    """狭い画面（976px幅）でも、ボタン・ラベル・プルダウンの文字が切れない。"""
    from h3studio.scripts import h3s_i18n as I
    from h3studio.ui.constants import text_width
    h, appmod, calls, notes = env
    I.set_language(code)
    root, app = make(appmod)
    try:
        root.geometry("976x1300+0+0")
        spin(root, 0.5)
        squeezed = []

        def walk(w):
            for c in w.winfo_children():
                cls = c.winfo_class()
                if c.winfo_ismapped():
                    if cls in ("TButton", "TCheckbutton", "TLabel"):
                        if str(c.cget("text")) and c.winfo_width() < c.winfo_reqwidth() - 2:
                            squeezed.append((str(c.cget("text")), c.winfo_width(),
                                             c.winfo_reqwidth()))
                    elif cls == "TCombobox":
                        longest = max((text_width(str(v)) for v in c.cget("values")), default=0)
                        if int(c.cget("width")) < longest:
                            squeezed.append(("combobox", int(c.cget("width")), longest))
                walk(c)
        walk(root)
        assert squeezed == []
    finally:
        root.destroy()
