import csv
import glob
import os
import re
import subprocess
import sys

from PIL import Image

from banned import ANY_DRIVE, EMAIL, USER_FOLDER, find_banned
from fake_comfy import FakeComfy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "h3studio", "scripts", "batch_i2v.py")


def make_folder(tmp_path, prompts):
    folder = tmp_path / "画像"
    folder.mkdir()
    Image.new("RGB", (64, 48), "blue").save(folder / "a.png")
    (folder / "prompts.txt").write_text("\n".join(prompts), encoding="utf-8")
    return folder


def run(tmp_path, comfy, folder, *extra):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               H3S_SERVER=comfy.url, H3S_COMFY_DIR=comfy.comfy_dir,
               H3S_FFBIN=str(tmp_path / "noffmpeg"))
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, "-u", SCRIPT, str(folder), "--outdir", str(out), *extra],
                       capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
    return r, out


def test_two_prompts_then_again_with_new_numbers(tmp_path):
    folder = make_folder(tmp_path, ["A calm lake.", "A windy hill."])
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        r, out = run(tmp_path, comfy, folder)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "作る動画 2 本" in r.stdout
        assert "[TOTAL] 2" in r.stdout
        assert r.stdout.count("[ACTIVE] a.png") == 2
        assert len([ln for ln in r.stdout.splitlines() if ln.startswith("[DONE] ")]) == 2
        assert len(glob.glob(str(out / "*.mp4"))) == 2
        rows = list(csv.reader(open(out / "batch_log.csv", encoding="utf-8-sig")))
        assert len(rows[0]) == 13 and rows[0][-1] == "suffix"
        assert [x[6] for x in rows[1:]] == ["ok", "ok"]
        assert "Negative" not in comfy.prompts[0]["104"]["inputs"]["prompt"]

        # 出来ていても飛ばさず、もう一度作る（上書きせず番号を進める）
        r, out = run(tmp_path, comfy, folder)
        assert r.returncode == 0
        assert "完了 2 本 / スキップ 0 本" in r.stdout
        assert len(glob.glob(str(out / "*.mp4"))) == 4

        r, out = run(tmp_path, comfy, folder, "--redo")     # 前の呼び出し方も通る
        assert r.returncode == 0
        assert len(glob.glob(str(out / "*.mp4"))) == 6


def test_no_server_message(tmp_path):
    folder = make_folder(tmp_path, ["x"])
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               H3S_SERVER="http://127.0.0.1:9", H3S_COMFY_DIR=str(tmp_path / "c"))
    r = subprocess.run([sys.executable, SCRIPT, str(folder)], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 1
    assert "ComfyUI に接続できません" in r.stdout
    assert "run_h3.bat" not in r.stdout


def test_no_personal_strings():
    src = open(SCRIPT, encoding="utf-8").read()
    assert find_banned(src, words=("aws", "negative", "notify-email", "run_h3"),
                       patterns=(USER_FOLDER, ANY_DRIVE, EMAIL)) == []


def test_works_with_system_proxy_set(tmp_path, monkeypatch):
    """PC にプロキシが設定されていても、この PC の ComfyUI へは直接つなぐ。"""
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    folder = make_folder(tmp_path, ["A calm lake."])
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        r, out = run(tmp_path, comfy, folder)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(glob.glob(str(out / "*.mp4"))) == 1


def test_new_output_or_image_folder_makes_again(tmp_path):
    """同じ画像・同じプロンプトでも、保存先や画像フォルダが同じでも違っても、毎回作る。"""
    folder = make_folder(tmp_path, ["A calm lake."])
    other = tmp_path / "別の画像"
    other.mkdir()
    Image.new("RGB", (64, 48), "blue").save(other / "a.png")
    (other / "prompts.txt").write_text("A calm lake.", encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               H3S_FFBIN=str(tmp_path / "noffmpeg"))
    base = tmp_path / "out"

    def go(f, day):
        r = subprocess.run([sys.executable, "-u", SCRIPT, str(f), "--outdir", str(base / day),
                            "--basedir", str(base)], capture_output=True, text=True,
                           encoding="utf-8", env=env, timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        env.update(H3S_SERVER=comfy.url, H3S_COMFY_DIR=comfy.comfy_dir)
        assert "完了 1 本 / スキップ 0 本" in go(folder, "20261123")
        assert "完了 1 本 / スキップ 0 本" in go(folder, "20261123")   # 同じ保存先・同じフォルダでも作る
        assert "完了 1 本 / スキップ 0 本" in go(folder, "20261124")   # 日付フォルダが変わった
        assert "完了 1 本 / スキップ 0 本" in go(other, "20261124")    # 画像フォルダが変わった
    rows = list(csv.reader(open(base / "20261124" / "batch_log.csv", encoding="utf-8-sig")))
    assert rows[0][11] == "image_folder"
    assert rows[1][11] == str(folder) and rows[2][11] == str(other)


def test_suffix_is_added_to_every_prompt(tmp_path):
    folder = make_folder(tmp_path, ["A calm lake.", "A windy hill."])
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        r, out = run(tmp_path, comfy, folder, "--suffix", "Full body shot,\n fixed camera.")
        assert r.returncode == 0, r.stdout + r.stderr
        texts = [p["104"]["inputs"]["prompt"] for p in comfy.prompts]
    assert texts == ["A calm lake.\nFull body shot, fixed camera.",
                     "A windy hill.\nFull body shot, fixed camera."]
    assert "Negative" not in texts[0]
    rows = list(csv.reader(open(out / "batch_log.csv", encoding="utf-8-sig")))
    assert rows[0][-1] == "suffix"
    assert rows[1][3] == "A calm lake." and rows[1][12] == "Full body shot, fixed camera."


def test_log_is_english_and_old_japanese_log_still_counts(tmp_path):
    folder = make_folder(tmp_path, ["A calm lake."])
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        r, out = run(tmp_path, comfy, folder)
        assert r.returncode == 0, r.stdout + r.stderr
        rows = list(csv.reader(open(out / "batch_log.csv", encoding="utf-8-sig")))
        assert rows[0][6] == "result" and rows[1][6] == "ok" and rows[1][10] == "image"
        # 昔の日本語の記録に書き換えても「作成済み」と分かる
        rows[0] = ["日時", "画像", "プロンプト番号", "プロンプト", "seed", "プロンプト元", "結果",
                   "所要秒", "出力/エラー", "案", "元の画像", "画像フォルダ", "末尾に足した文"]
        rows[1][6], rows[1][10] = "成功", "画像"
        with open(out / "batch_log.csv", "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows(rows)
        sys.path.insert(0, os.path.dirname(SCRIPT))
        try:
            import batch_i2v as B
        finally:
            sys.path.remove(os.path.dirname(SCRIPT))
        assert len(B.load_done([str(out)], str(folder))) == 1


def test_english_output_when_h3s_lang_is_en(tmp_path):
    folder = tmp_path / "images"                    # 場所の名前に日本語を入れない
    folder.mkdir()
    Image.new("RGB", (64, 48), "blue").save(folder / "a.png")
    (folder / "prompts.txt").write_text("A calm lake.", encoding="utf-8")
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", H3S_LANG="en",
                   H3S_SERVER=comfy.url, H3S_COMFY_DIR=comfy.comfy_dir,
                   H3S_FFBIN=str(tmp_path / "noffmpeg"))
        r = subprocess.run([sys.executable, "-u", SCRIPT, str(folder),
                            "--outdir", str(tmp_path / "out")],
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "[TOTAL] 1" in r.stdout
    jp = re.compile(r"[぀-ヿ一-鿿]")
    assert [ln for ln in r.stdout.splitlines() if jp.search(ln)] == []


import json


def test_fast_mode_builds_pi_workflow_and_wraps_prompt(tmp_path):
    folder = make_folder(tmp_path, ["A calm lake. Sound: wind"])
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        r, out = run(tmp_path, comfy, folder, "--mode", "fast", "--suffix", "Fixed camera.")
        assert r.returncode == 0, r.stdout + r.stderr
        wf = comfy.prompts[0]
    kinds = {v["class_type"] for v in wf.values()}
    assert {"Load LakonLab Adapter", "MiniMaxH3SigmaShift", "pi-Flow Scheduler", "DWD Decode"} <= kinds
    assert "BasicScheduler" not in kinds and "VAEDecode" not in kinds
    adapter = next(v for v in wf.values() if v["class_type"] == "Load LakonLab Adapter")
    assert adapter["inputs"]["adapter_name"] == "pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors"
    assert adapter["inputs"]["adapter_strength"] == 1.0
    sched = next(v for v in wf.values() if v["class_type"] == "pi-Flow Scheduler")
    assert sched["inputs"]["steps"] == 4 and sched["inputs"]["final_step_size_scale"] == 0.5
    shift = next(v for v in wf.values() if v["class_type"] == "MiniMaxH3SigmaShift")
    assert (shift["inputs"]["shift_video"], shift["inputs"]["shift_audio"]) == (12.0, 3.0)
    assert wf["17"]["inputs"]["sampler_name"] == "euler"
    text = wf["104"]["inputs"]["prompt"]
    assert text.startswith("integrated_multimodal_description: [Shot 1]")
    assert "A calm lake. Fixed camera." in text and "overall_soundscape: wind." in text
    assert "高速用に整えた文" in r.stdout and "高速（4ステップ）" in r.stdout
    st = json.load(open(out / "run_settings.json", encoding="utf-8"))
    assert st["mode"] == "fast" and st["steps"] == 4
    rows = list(csv.reader(open(out / "batch_log.csv", encoding="utf-8-sig")))
    assert rows[1][3] == "A calm lake. Sound: wind"           # 記録は元の文


def test_fastest_silent_has_no_audio_nodes(tmp_path):
    folder = make_folder(tmp_path, ["A calm lake."])
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        r, out = run(tmp_path, comfy, folder, "--mode", "fastest", "--silent")
        assert r.returncode == 0, r.stdout + r.stderr
        wf = comfy.prompts[0]
    kinds = [v["class_type"] for v in wf.values()]
    assert "VAEDecodeAudio" not in kinds and "audio" not in wf["91"]["inputs"]
    sched = next(v for v in wf.values() if v["class_type"] == "pi-Flow Scheduler")
    assert sched["inputs"]["steps"] == 2
    adapter = next(v for v in wf.values() if v["class_type"] == "Load LakonLab Adapter")
    assert adapter["inputs"]["adapter_name"].startswith("pi_h3_1_5_2step")


def test_normal_mode_is_unchanged(tmp_path):
    folder = make_folder(tmp_path, ["A calm lake."])
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI")) as comfy:
        r, out = run(tmp_path, comfy, folder)
        assert r.returncode == 0, r.stdout + r.stderr
        wf = comfy.prompts[0]
    assert wf["9"]["class_type"] == "BasicScheduler" and wf["9"]["inputs"]["steps"] == 20
    assert wf["10"]["class_type"] == "VAEDecode"
    assert wf["104"]["inputs"]["prompt"] == "A calm lake."
    st = json.load(open(out / "run_settings.json", encoding="utf-8"))
    assert st["mode"] == "normal" and st["steps"] == 20


def test_fast_mode_stops_when_pi_nodes_are_missing(tmp_path):
    folder = make_folder(tmp_path, ["A calm lake."])
    with FakeComfy(str(tmp_path / "comfy" / "ComfyUI"), pi_nodes=False) as comfy:
        r, out = run(tmp_path, comfy, folder, "--mode", "fast")
        assert r.returncode == 1
        assert comfy.prompts == []
    assert "高速モードの部品が読み込めませんでした" in r.stdout
