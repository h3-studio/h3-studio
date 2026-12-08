import hashlib
import os
import shutil
import subprocess
import sys
import time
import zipfile

import pytest

from h3studio import downloads as D
from h3studio import installer as I
from h3studio.paths import Home
from fake_comfy import FakeComfy
from fake_http import FakeFiles

DEV_7ZR = os.environ.get("H3S_TEST_7ZR") or shutil.which("7zr") or ""   # 無ければその試験は飛ばす


def home(tmp_path):
    h = Home(str(tmp_path / "home"))
    h.ensure_dirs()
    return h


def fake_portable(h):
    os.makedirs(os.path.dirname(h.python), exist_ok=True)
    open(h.python, "wb").write(b"")
    os.makedirs(h.comfy_dir, exist_ok=True)
    open(os.path.join(h.comfy_dir, "main.py"), "w").write("")
    open(I.comfy_marker(h), "w").write(D.COMFY_TAG)


def fake_piflow(h):
    d = I.piflow_dir(h)
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "__init__.py"), "w").write("")
    open(os.path.join(d, I.READY_MARKER), "w").write(D.PIFLOW_COMMIT)


def piflow_zip(path):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("ComfyUI-piFlow-abc/__init__.py", "NODE_CLASS_MAPPINGS = {}\n")
        zf.writestr("ComfyUI-piFlow-abc/modules/x.py", "")
    return path


def test_targets(tmp_path):
    h = home(tmp_path)
    assert I.asset_target(h, D.SEVEN_ZIP) == h.seven_zip
    assert I.asset_target(h, D.COMFY) == os.path.join(h.downloads, D.COMFY.filename)
    assert I.asset_target(h, D.FFMPEG) == os.path.join(h.downloads, "ffmpeg.zip")
    assert I.asset_target(h, D.by_key("text_encoder")) == os.path.join(
        h.models_dir, "text_encoders", "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors")


def test_missing_steps_fresh_and_partial(tmp_path):
    h = home(tmp_path)
    assert I.missing_steps(h) == ["7zr", "comfyui", "piflow", "ffmpeg", "diffusion", "text_encoder",
                                  "video_vae", "audio_vae", "adapter_4step", "adapter_2step"]
    fake_portable(h)
    fake_piflow(h)
    os.makedirs(h.ffbin)
    open(h.ffmpeg, "wb").close()
    open(h.ffprobe, "wb").close()
    a = D.by_key("audio_vae")
    os.makedirs(os.path.dirname(I.asset_target(h, a)), exist_ok=True)
    with open(I.asset_target(h, a), "wb") as f:
        f.truncate(a.size)                    # 大きさが合えばそろっている扱い
    assert I.missing_steps(h) == ["diffusion", "text_encoder", "video_vae",
                                  "adapter_4step", "adapter_2step"]


def test_extract_ffmpeg(tmp_path):
    h = home(tmp_path)
    z = tmp_path / "ff.zip"
    with zipfile.ZipFile(z, "w") as zf:
        # 配る zip（ffmpeg-8.1.2-essentials_build.zip）と同じ並び
        zf.writestr("ffmpeg-8.1.2-essentials_build/bin/", b"")
        zf.writestr("ffmpeg-8.1.2-essentials_build/bin/ffmpeg.exe", b"ff")
        zf.writestr("ffmpeg-8.1.2-essentials_build/bin/ffplay.exe", b"fy")
        zf.writestr("ffmpeg-8.1.2-essentials_build/bin/ffprobe.exe", b"fp")
        zf.writestr("ffmpeg-8.1.2-essentials_build/doc/readme.txt", b"x")
    I.extract_ffmpeg(h, str(z), check=lambda home: True)
    assert open(h.ffmpeg, "rb").read() == b"ff"
    assert open(h.ffprobe, "rb").read() == b"fp"


def test_extract_ffmpeg_broken(tmp_path):
    h = home(tmp_path)
    z = tmp_path / "ff.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("x/bin/ffmpeg.exe", b"ff")
        zf.writestr("x/bin/ffprobe.exe", b"fp")
    with pytest.raises(I.InstallError):
        I.extract_ffmpeg(h, str(z), check=lambda home: False)


def test_extract_ffmpeg_corrupt_zip_is_removed(tmp_path):
    h = home(tmp_path)
    z = tmp_path / "ff.zip"
    z.write_bytes(b"this is not a zip")
    with pytest.raises(I.InstallError, match="もう一度"):
        I.extract_ffmpeg(h, str(z))
    assert not z.exists()                         # 次はダウンロードからやり直せる


def test_extract_ffmpeg_check_failure_cleans_up(tmp_path):
    h = home(tmp_path)
    z = tmp_path / "ff.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("x/bin/ffmpeg.exe", b"ff")
        zf.writestr("x/bin/ffprobe.exe", b"fp")
    with pytest.raises(I.InstallError):
        I.extract_ffmpeg(h, str(z), check=lambda home: False)
    assert not z.exists() and not os.path.exists(h.ffmpeg) and not os.path.exists(h.ffprobe)


def test_comfy_without_marker_is_not_ready(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    os.remove(I.comfy_marker(h))
    assert not I.is_comfy_ready(h)
    assert "comfyui" in I.missing_steps(h)


@pytest.mark.skipif(not os.path.isfile(DEV_7ZR), reason="開発用の 7zr が無い")
def test_extract_comfy_with_real_7zr(tmp_path):
    h = home(tmp_path)
    src = tmp_path / "src" / "ComfyUI_windows_portable"
    (src / "python_embeded").mkdir(parents=True)
    (src / "python_embeded" / "python.exe").write_bytes(b"")
    (src / "ComfyUI").mkdir()
    (src / "ComfyUI" / "main.py").write_text("")
    os.makedirs(h.tools, exist_ok=True)
    import shutil
    shutil.copy(DEV_7ZR, h.seven_zip)
    arc = tmp_path / "c.7z"
    subprocess.run([DEV_7ZR, "a", str(arc), str(src)], check=True, capture_output=True)
    I.extract_comfy(h, str(arc))
    assert I.is_comfy_ready(h)


def test_extract_comfy_failure(tmp_path):
    h = home(tmp_path)

    def run(*a, **k):
        return subprocess.CompletedProcess(a, 2, stdout="", stderr="Data Error")
    with pytest.raises(I.InstallError, match="展開"):
        I.extract_comfy(h, "x.7z", run=run)


def test_deploy_scripts(tmp_path):
    h = home(tmp_path)
    I.deploy_scripts(h)
    assert os.path.isfile(h.batch_script) and os.path.isfile(h.join_script)
    open(h.batch_script, "w").write("old")
    I.deploy_scripts(h)
    assert "H3S_SERVER" in open(h.batch_script, encoding="utf-8").read()
    assert os.path.isfile(os.path.join(h.scripts, "h3s_i18n.py"))
    for name in ("en.py", "zh_CN.py", "ko.py"):
        assert os.path.isfile(os.path.join(h.scripts, "h3s_locales", name))


def test_run_install_with_fake_assets(tmp_path, monkeypatch):
    h = home(tmp_path)
    blobs = {k: os.urandom(1000 + i) for i, k in enumerate(
        ["7zr", "comfyui", "piflow", "ffmpeg", "diffusion", "text_encoder", "video_vae",
         "audio_vae", "adapter_4step", "adapter_2step"])}
    blobs["piflow"] = open(piflow_zip(str(tmp_path / "p.zip")), "rb").read()

    with FakeFiles(blobs) as srv:
        def fake(a):
            b = blobs[a.key]
            return D.Asset(a.key, a.label, srv.url(a.key), a.filename,
                           0 if a.key == "ffmpeg" else len(b),
                           "" if a.key == "ffmpeg" else hashlib.sha256(b).hexdigest())
        monkeypatch.setattr(D, "SEVEN_ZIP", fake(D.SEVEN_ZIP))
        monkeypatch.setattr(D, "COMFY", fake(D.COMFY))
        monkeypatch.setattr(D, "FFMPEG", fake(D.FFMPEG))
        monkeypatch.setattr(D, "MODELS", [fake(a) for a in D.MODELS])
        monkeypatch.setattr(D, "PIFLOW", fake(D.PIFLOW))
        monkeypatch.setattr(D, "ADAPTERS", [fake(a) for a in D.ADAPTERS])

        def fake_extract_comfy(home, archive):
            fake_portable(home)

        def fake_extract_ffmpeg(home, z):
            os.makedirs(home.ffbin, exist_ok=True)
            open(home.ffmpeg, "wb").close()
            open(home.ffprobe, "wb").close()

        events = []
        I.run_install(h, lambda *e: events.append(e), lambda: False,
                      extract_comfy_fn=fake_extract_comfy, extract_ffmpeg_fn=fake_extract_ffmpeg)
    assert I.missing_steps(h) == []
    assert not os.path.exists(os.path.join(h.downloads, D.COMFY.filename))   # 展開後に消す
    steps = [e[1] for e in events if e[0] == "step"]
    assert steps[0] == "展開用の道具（7-Zip）" and len(steps) == 10
    last = [e for e in events if e[0] == "progress"][-1]
    assert last[1] == last[2]


def test_trial_run_with_fake_comfy(tmp_path):
    h = home(tmp_path)
    os.makedirs(os.path.dirname(h.python), exist_ok=True)
    I.deploy_scripts(h)
    lines = []
    events = []

    seen = []

    def popen(cmd, **kw):
        seen.append(list(cmd))
        cmd = [sys.executable] + cmd[1:]          # 試験では ComfyUI 付属の Python の代わり
        return subprocess.Popen(cmd, **kw)

    with FakeComfy(h.comfy_dir) as comfy:
        mp4 = I.trial_run(h, comfy.url, lambda k, t: (events.append((k, t)), lines.append(t)),
                          lambda: False, popen=popen)
    assert mp4.endswith(".mp4") and os.path.isfile(mp4)
    assert "--mode" in seen[0] and seen[0][seen[0].index("--mode") + 1] == "fastest"
    assert "--steps" not in seen[0]
    assert any("完了 1 本" in l for l in lines)
    shown = [e[1] for e in events if e[0] == "line"]
    assert not any(ln.startswith(("[TOTAL]", "[DONE]", "[ACTIVE]", "[JOB]", "[WORKING]"))
                   for ln in shown)


def test_trial_stop_is_honoured_while_child_is_silent(tmp_path):
    """子が何も出さない間でも、「止める」から約2秒以内に止まり、子も終わる。"""
    h = home(tmp_path)
    started = []

    def popen(cmd, **kw):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"], **kw)
        started.append(p)
        return p

    t0 = []

    def stop():
        if not t0:
            t0.append(time.time())
        return time.time() - t0[0] > 0.3

    with pytest.raises(D.DownloadStopped):
        I.trial_run(h, "http://127.0.0.1:9", lambda *e: None, stop, popen=popen)
    assert time.time() - t0[0] < 2.5
    assert started[0].wait(timeout=5) is not None


class SlowServer:
    """起動を待っている間に「止める」が押される ComfyUI の代わり。"""
    url = "http://127.0.0.1:9"
    stopped = []

    def __init__(self, home, log_path=None):
        pass

    def start(self):
        pass

    def wait_ready(self, stop=None):
        return False if stop() else True

    def stop(self):
        SlowServer.stopped.append(1)


def test_stop_during_comfyui_startup_is_not_an_error(tmp_path):
    h = home(tmp_path)
    SlowServer.stopped.clear()
    with pytest.raises(D.DownloadStopped):
        I.trial_with_server(h, lambda *e: None, lambda: True, server_cls=SlowServer)
    assert SlowServer.stopped == [1]


def test_comfyui_not_starting_is_an_error(tmp_path):
    h = home(tmp_path)

    class DeadServer(SlowServer):
        def wait_ready(self, stop=None):
            return False
    with pytest.raises(I.InstallError, match="起動しませんでした"):
        I.trial_with_server(h, lambda *e: None, lambda: False, server_cls=DeadServer)


def test_need_disk_fresh_install_is_the_flat_amount(tmp_path):
    h = home(tmp_path)
    assert I.need_disk_gb(h) == I.hardware.NEED_DISK_GB


def test_need_disk_when_resuming_counts_only_what_is_missing(tmp_path, monkeypatch):
    h = home(tmp_path)
    fake_portable(h)                                        # ComfyUI は展開済み
    fake_piflow(h)
    os.makedirs(h.ffbin, exist_ok=True)
    open(h.ffmpeg, "wb").close()
    open(h.ffprobe, "wb").close()
    gb = 1024 ** 3
    big = D.by_key("diffusion")
    part = I.asset_target(h, big) + ".part"
    os.makedirs(os.path.dirname(part), exist_ok=True)
    done = 1_000_000
    open(part, "wb").write(b"\0" * done)                    # 本体が少し取れている（大きな物は作らない）
    # ほかのモデルは取り終えている、ことにする
    monkeypatch.setattr(I, "is_model_ready", lambda home, asset: asset is not big)
    rest = big.size - done
    expect = -(-(rest / gb + I.RESUME_MARGIN_GB) // 1)
    assert I.need_disk_gb(h) == expect
    assert I.need_disk_gb(h) < I.hardware.NEED_DISK_GB


def test_need_disk_includes_comfy_expansion_until_extracted(tmp_path):
    h = home(tmp_path)
    open(h.seven_zip, "wb").write(b"x")                     # 少しだけ始めている
    gb = 1024 ** 3
    rest = sum(D.size_of(D.by_key(k)) for k in I.missing_steps(h))
    expect = -(-(rest / gb + I.RESUME_MARGIN_GB + I.COMFY_EXPANDED_GB) // 1)
    assert I.need_disk_gb(h) == expect


def test_check_pc_uses_need_disk(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(I.hardware, "check_all", lambda d, need: seen.append(need) or [])
    monkeypatch.setattr(I, "need_disk_gb", lambda h: 23)
    I.check_pc(str(tmp_path / "h"))
    assert seen == [23]


def test_old_marker_means_upgrade(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    assert I.is_comfy_ready(h) and not I.is_upgrade(h)
    open(I.comfy_marker(h), "w").write("ok")             # v1.1 までの印
    assert not I.is_comfy_ready(h)
    assert I.is_upgrade(h)
    assert "comfyui" in I.missing_steps(h)


def test_extract_piflow(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    z = piflow_zip(str(tmp_path / "p.zip"))
    I.extract_piflow(h, z)
    assert os.path.isfile(os.path.join(I.piflow_dir(h), "__init__.py"))
    assert os.path.isfile(os.path.join(I.piflow_dir(h), "modules", "x.py"))
    assert I.is_piflow_ready(h)


def test_extract_piflow_broken_zip(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    z = tmp_path / "p.zip"
    z.write_bytes(b"not a zip")
    with pytest.raises(I.InstallError):
        I.extract_piflow(h, str(z))
    assert not z.exists() and not I.is_piflow_ready(h)


def tools_ready(h):
    """7zr と FFmpeg はあることにする（版上げの人は持っている）。"""
    open(h.seven_zip, "wb").write(b"x")
    os.makedirs(h.ffbin, exist_ok=True)
    open(h.ffmpeg, "wb").close()
    open(h.ffprobe, "wb").close()


def _models_with_files(h):
    """モデル4つを、大きさの合う小さなファイルとして置く（Asset の大きさも合わせる）。"""
    fakes = []
    for i, a in enumerate(D.MODELS):
        b = bytes([i]) * (100 + i)
        p = I.asset_target(h, a)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(b)
        fakes.append(D.Asset(a.key, a.label, a.url, a.filename, len(b), ""))
    return fakes


def test_upgrade_keeps_models_and_removes_old(tmp_path, monkeypatch):
    h = home(tmp_path)
    fake_portable(h)
    tools_ready(h)
    open(I.comfy_marker(h), "w").write("ok")
    monkeypatch.setattr(D, "MODELS", _models_with_files(h))
    open(os.path.join(h.comfy_dir, "old_only.txt"), "w").write("x")
    blobs = {"comfyui": os.urandom(500), "adapter_4step": os.urandom(300),
             "adapter_2step": os.urandom(301)}
    blobs["piflow"] = open(piflow_zip(str(tmp_path / "p.zip")), "rb").read()
    with FakeFiles(blobs) as srv:
        def fake(a):
            b = blobs[a.key]
            return D.Asset(a.key, a.label, srv.url(a.key), a.filename, len(b),
                           hashlib.sha256(b).hexdigest())
        monkeypatch.setattr(D, "COMFY", fake(D.COMFY))
        monkeypatch.setattr(D, "PIFLOW", fake(D.PIFLOW))
        monkeypatch.setattr(D, "ADAPTERS", [fake(a) for a in D.ADAPTERS])
        assert I.missing_steps(h) == ["comfyui", "piflow", "adapter_4step", "adapter_2step"]

        def fake_extract(home_, archive):
            assert os.path.isdir(I.old_portable(home_))          # 古い方は退けてある
            for a in D.MODELS:                                    # モデルは先に新しい方へ
                assert os.path.isfile(I.asset_target(home_, a))
            fake_portable(home_)

        events = []
        I.run_install(h, lambda *e: events.append(e), lambda: False, extract_comfy_fn=fake_extract)
    assert I.missing_steps(h) == []
    assert not os.path.exists(I.old_portable(h))
    assert not os.path.exists(os.path.join(h.comfy_dir, "old_only.txt"))
    labels = [e[1] for e in events if e[0] == "step"]
    assert not any("H3 モデル本体" in s for s in labels)          # モデルは取り直さない


def test_recover_after_stop_in_the_middle(tmp_path, monkeypatch):
    h = home(tmp_path)
    fake_portable(h)
    tools_ready(h)
    open(I.comfy_marker(h), "w").write("ok")
    monkeypatch.setattr(D, "MODELS", _models_with_files(h))
    os.rename(h.comfy_portable, I.old_portable(h))               # 退けたところで止まった
    assert I.is_upgrade(h)
    I.recover_upgrade(h)
    for a in D.MODELS:
        assert os.path.isfile(I.asset_target(h, a))               # モデルは新しい方へ移った
    assert os.path.isdir(I.old_portable(h))                       # まだ展開していないので残す
    assert I.missing_steps(h)[:1] == ["comfyui"]
    assert not any(a.key in I.missing_steps(h) for a in D.MODELS)
    fake_portable(h)                                              # 展開まで済んだ
    I.recover_upgrade(h)
    assert not os.path.exists(I.old_portable(h))


def test_download_gb_for_upgrade(tmp_path, monkeypatch):
    h = home(tmp_path)
    fake_portable(h)
    tools_ready(h)
    open(I.comfy_marker(h), "w").write("ok")
    monkeypatch.setattr(D, "MODELS", _models_with_files(h))
    expect = (D.COMFY.size + D.PIFLOW.size + sum(a.size for a in D.ADAPTERS)) / 1024 ** 3
    assert I.download_gb(h) == pytest.approx(expect)
    assert 6 < I.download_gb(h) < 7


def _old_with_models(h, files):
    """_old/ComfyUI/models/<相対パス> にファイルを置いて、_old の場所を返す。"""
    old_models = os.path.join(I.old_portable(h), "ComfyUI", "models")
    for rel, data in files.items():
        p = os.path.join(old_models, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(data)
    return old_models


def test_finish_upgrade_keeps_old_when_a_file_is_left(tmp_path):
    h = home(tmp_path)
    fake_portable(h)                                   # 新しい版は展開済み
    old_models = _old_with_models(h, {os.path.join("loras", "mine.safetensors"): b"precious"})
    assert I.finish_upgrade(h) is False
    assert os.path.isfile(os.path.join(old_models, "loras", "mine.safetensors"))


def test_finish_upgrade_removes_old_with_only_empty_folders(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    os.makedirs(os.path.join(I.old_portable(h), "ComfyUI", "models", "vae"))
    open(os.path.join(I.old_portable(h), "ComfyUI", "main.py"), "w").write("")
    assert I.finish_upgrade(h) is True
    assert not os.path.exists(I.old_portable(h))


def _dir_link(link, target):
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("シンボリックリンクを作れない環境")


def test_move_models_moves_a_linked_folder_itself(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    other = tmp_path / "other_drive"
    other.mkdir()
    (other / "big.safetensors").write_bytes(b"keep me")
    src.mkdir()
    _dir_link(str(src / "checkpoints"), str(other))
    I.move_models(str(src), str(dst))
    assert os.path.islink(str(dst / "checkpoints"))
    assert (dst / "checkpoints" / "big.safetensors").read_bytes() == b"keep me"
    assert not os.path.lexists(str(src / "checkpoints"))
    assert (other / "big.safetensors").read_bytes() == b"keep me"


def test_finish_upgrade_does_not_delete_through_a_link(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    other = tmp_path / "other_drive"
    other.mkdir()
    (other / "big.safetensors").write_bytes(b"keep me")
    old_models = os.path.join(I.old_portable(h), "ComfyUI", "models")
    os.makedirs(old_models)
    _dir_link(os.path.join(old_models, "checkpoints"), str(other))
    assert I.finish_upgrade(h) is False                # リンクが残っているので消さない
    assert (other / "big.safetensors").read_bytes() == b"keep me"


def test_move_models_error_is_not_swallowed(tmp_path, monkeypatch):
    src = tmp_path / "src"
    (src / "a").mkdir(parents=True)
    real = os.walk

    def walk(top, **kw):
        assert kw.get("onerror") is not None           # 読めない所を黙って飛ばさない
        kw["onerror"](PermissionError("denied"))
        return real(top, **kw)
    monkeypatch.setattr(I.os, "walk", walk)
    with pytest.raises(PermissionError):
        I.move_models(str(src), str(tmp_path / "dst"))


def test_begin_upgrade_wraps_model_move_errors(tmp_path, monkeypatch):
    h = home(tmp_path)
    fake_portable(h)

    def boom(src, dst):
        raise OSError("locked")
    monkeypatch.setattr(I, "move_models", boom)
    with pytest.raises(I.InstallError) as ei:
        I.begin_upgrade(h)
    assert "locked" in str(ei.value)


def test_resume_with_partial_new_folder_and_old_models(tmp_path, monkeypatch):
    h = home(tmp_path)
    fake_portable(h)
    tools_ready(h)
    open(I.comfy_marker(h), "w").write("ok")
    fakes = _models_with_files(h)
    monkeypatch.setattr(D, "MODELS", fakes)
    original = {a.key: open(I.asset_target(h, a), "rb").read() for a in fakes}
    os.rename(h.comfy_portable, I.old_portable(h))       # 古い方を退けた
    os.makedirs(os.path.join(h.comfy_portable, "python_embeded"))   # 新しい方は途中まで・印なし
    open(os.path.join(h.comfy_portable, "partial.txt"), "w").write("x")
    blobs = {"comfyui": os.urandom(500), "adapter_4step": os.urandom(300),
             "adapter_2step": os.urandom(301)}
    blobs["piflow"] = open(piflow_zip(str(tmp_path / "p.zip")), "rb").read()
    with FakeFiles(blobs) as srv:
        def fake(a):
            b = blobs[a.key]
            return D.Asset(a.key, a.label, srv.url(a.key), a.filename, len(b),
                           hashlib.sha256(b).hexdigest())
        monkeypatch.setattr(D, "COMFY", fake(D.COMFY))
        monkeypatch.setattr(D, "PIFLOW", fake(D.PIFLOW))
        monkeypatch.setattr(D, "ADAPTERS", [fake(a) for a in D.ADAPTERS])
        renamed = []
        real_rename = os.rename
        monkeypatch.setattr(I.os, "rename", lambda a, b: (renamed.append((a, b)), real_rename(a, b)))

        def fake_extract(home_, archive):
            fake_portable(home_)

        events = []
        I.run_install(h, lambda *e: events.append(e), lambda: False, extract_comfy_fn=fake_extract)
    assert renamed == []                                   # _old を二重に退けない
    for a in fakes:
        assert open(I.asset_target(h, a), "rb").read() == original[a.key]
    assert not os.path.exists(I.old_portable(h))
    assert I.missing_steps(h) == []
    labels = [e[1] for e in events if e[0] == "step"]
    assert not any(a.label in labels for a in fakes)


def _junction(link, target):
    """mklink /J でジャンクションを作る（Windows 以外・作れないときは skip）。"""
    if sys.platform != "win32":
        pytest.skip("ジャンクションは Windows のみ")
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(str(link)):
        pytest.skip("ジャンクションを作れない環境")


def _readonly_tree(root):
    """git の pack のような読み取り専用のファイルとフォルダを作る。"""
    import stat as st
    pack_dir = os.path.join(root, "ComfyUI", ".git", "objects", "pack")
    os.makedirs(pack_dir)
    f = os.path.join(pack_dir, "a.pack")
    open(f, "wb").write(b"x")
    try:
        os.chmod(f, st.S_IREAD)
        os.chmod(pack_dir, st.S_IREAD)
    except OSError:
        pytest.skip("読み取り専用を設定できない環境")
    if os.access(f, os.W_OK):
        pytest.skip("読み取り専用が効かない環境")


def test_finish_upgrade_removes_old_with_read_only_files(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    _readonly_tree(I.old_portable(h))
    assert I.finish_upgrade(h) is True
    assert not os.path.lexists(I.old_portable(h))


def test_recover_upgrade_cleans_old_with_read_only_files(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    _readonly_tree(I.old_portable(h))
    I.recover_upgrade(h)
    assert not os.path.lexists(I.old_portable(h))


def test_force_rmtree_does_not_enter_a_junction(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "keep.bin").write_bytes(b"keep")
    tree = tmp_path / "tree"
    tree.mkdir()
    _junction(tree / "link", other)
    assert I.force_rmtree(str(tree)) is True
    assert not os.path.lexists(str(tree))
    assert (other / "keep.bin").read_bytes() == b"keep"


def test_move_models_moves_a_junction_itself(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    other = tmp_path / "other"
    other.mkdir()
    (other / "big.safetensors").write_bytes(b"keep me")
    src.mkdir()
    _junction(src / "checkpoints", other)
    I.move_models(str(src), str(dst))
    assert (other / "big.safetensors").read_bytes() == b"keep me"
    assert I._is_link(str(dst / "checkpoints"))
    assert not os.path.lexists(str(src / "checkpoints"))


def test_finish_upgrade_keeps_old_while_a_junction_is_left(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    other = tmp_path / "other"
    other.mkdir()
    (other / "big.safetensors").write_bytes(b"keep me")
    old_models = os.path.join(I.old_portable(h), "ComfyUI", "models")
    os.makedirs(old_models)
    _junction(os.path.join(old_models, "checkpoints"), other)
    assert I.finish_upgrade(h) is False
    assert (other / "big.safetensors").read_bytes() == b"keep me"


def test_missing_steps_adds_piflow_after_comfyui_even_if_piflow_exists(tmp_path):
    h = home(tmp_path)
    fake_portable(h)
    fake_piflow(h)
    open(I.comfy_marker(h), "w").write("old-tag")         # 古い印（版上げ）
    steps = I.missing_steps(h)
    assert "comfyui" in steps and "piflow" in steps
    assert steps.index("piflow") > steps.index("comfyui")
