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
    open(I.comfy_marker(h), "w").write("ok")


def test_targets(tmp_path):
    h = home(tmp_path)
    assert I.asset_target(h, D.SEVEN_ZIP) == h.seven_zip
    assert I.asset_target(h, D.COMFY) == os.path.join(h.downloads, D.COMFY.filename)
    assert I.asset_target(h, D.FFMPEG) == os.path.join(h.downloads, "ffmpeg.zip")
    assert I.asset_target(h, D.by_key("text_encoder")) == os.path.join(
        h.models_dir, "text_encoders", "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors")


def test_missing_steps_fresh_and_partial(tmp_path):
    h = home(tmp_path)
    assert I.missing_steps(h) == ["7zr", "comfyui", "ffmpeg", "diffusion", "text_encoder",
                                  "video_vae", "audio_vae"]
    fake_portable(h)
    os.makedirs(h.ffbin)
    open(h.ffmpeg, "wb").close()
    open(h.ffprobe, "wb").close()
    a = D.by_key("audio_vae")
    os.makedirs(os.path.dirname(I.asset_target(h, a)), exist_ok=True)
    with open(I.asset_target(h, a), "wb") as f:
        f.truncate(a.size)                    # 大きさが合えばそろっている扱い
    assert I.missing_steps(h) == ["diffusion", "text_encoder", "video_vae"]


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
        ["7zr", "comfyui", "ffmpeg", "diffusion", "text_encoder", "video_vae", "audio_vae"])}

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
    assert steps[0] == "展開用の道具（7-Zip）" and len(steps) == 7
    last = [e for e in events if e[0] == "progress"][-1]
    assert last[1] == last[2]


def test_trial_run_with_fake_comfy(tmp_path):
    h = home(tmp_path)
    os.makedirs(os.path.dirname(h.python), exist_ok=True)
    I.deploy_scripts(h)
    lines = []
    events = []

    def popen(cmd, **kw):
        cmd = [sys.executable] + cmd[1:]          # 試験では ComfyUI 付属の Python の代わり
        return subprocess.Popen(cmd, **kw)

    with FakeComfy(h.comfy_dir) as comfy:
        mp4 = I.trial_run(h, comfy.url, lambda k, t: (events.append((k, t)), lines.append(t)),
                          lambda: False, popen=popen)
    assert mp4.endswith(".mp4") and os.path.isfile(mp4)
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
