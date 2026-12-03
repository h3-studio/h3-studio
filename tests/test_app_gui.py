"""画面の確認。テスト用のホーム・偽の生成処理で、本物の設定や生成には触らない。"""
import io
import json
import os
import time
import tkinter as tk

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
        app.status.set("使えます")
        app.start_batch()
        spin(root, 0.8)
        cmd, kw = calls[0]
        assert cmd[0] == h.python and cmd[3] == h.batch_script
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
        app.status.set("使えます")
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
        app.status.set("使えます")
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
        app.status.set("使えます")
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
        app.parse_progress("作る動画 1 本")
        app.parse_progress("[1/1] a.png  seed=1  A calm lake.")
        app.tick()
        assert "読み込み" in app.eta_text.get()
        app.parse_progress("  完了 21.7分")
        assert app.models_warm is True
        assert app.durations == []                    # 読み込み込みの1本は平均に入れない
        assert app.estimate_one() == pytest.approx(BASE_SECONDS)
        app.parse_progress("作る動画 2 本")
        app.parse_progress("[1/2] a.png  seed=1  A calm lake.")
        app.parse_progress("  完了 3.5分")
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
        app.status.set("使えます")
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
        app.status.set("使えます")
        app.start_batch()
        spin(root, 1.0)
        cmd = calls[-1][0]
        assert cmd[cmd.index("--suffix") + 1] == "Full body shot."
    finally:
        root.destroy()
