import errno
import hashlib
import os

import pytest

from h3studio import downloads as D
from fake_http import FakeFiles

DATA = os.urandom(300_000)
SHA = hashlib.sha256(DATA).hexdigest()


def asset(url, sha=SHA, size=len(DATA)):
    return D.Asset("t", "試験ファイル", url, "t.bin", size, sha)


def test_fixed_assets():
    assert D.COMFY.size == 2085169944
    assert D.SEVEN_ZIP.url.endswith("/26.06/7zr.exe")
    assert [a.key for a in D.MODELS] == ["diffusion", "text_encoder", "video_vae", "audio_vae"]
    assert all(len(a.sha256) == 64 for a in D.MODELS + [D.COMFY, D.SEVEN_ZIP, D.FFMPEG])
    assert "/releases/download/8.1.2/" in D.FFMPEG.url and "latest" not in D.FFMPEG.url
    assert D.FFMPEG.size == 109728040
    assert all(f"/resolve/{D.HF_COMMIT}/" in a.url and "/resolve/main/" not in a.url for a in D.MODELS)
    assert len(D.HF_COMMIT) == 40
    assert D.by_key("video_vae").filename == "minimax_h3_video_vae_fp16.safetensors"
    assert D.size_of(D.FFMPEG) == D.FFMPEG_APPROX


def test_fresh_download(tmp_path):
    seen = []
    with FakeFiles({"a": DATA}) as srv:
        dest = str(tmp_path / "out" / "a.bin")
        D.download(asset(srv.url("a")), dest, progress=lambda d, t: seen.append((d, t)), chunk=50_000)
    assert open(dest, "rb").read() == DATA
    assert not os.path.exists(dest + ".part")
    assert seen[-1] == (len(DATA), len(DATA))


def test_resume_from_part(tmp_path):
    dest = str(tmp_path / "a.bin")
    open(dest + ".part", "wb").write(DATA[:100_000])
    with FakeFiles({"a": DATA}) as srv:
        D.download(asset(srv.url("a")), dest)
        assert srv.ranges == ["bytes=100000-"]
    assert open(dest, "rb").read() == DATA


def test_server_without_range_restarts(tmp_path):
    dest = str(tmp_path / "a.bin")
    open(dest + ".part", "wb").write(b"x" * 100_000)
    with FakeFiles({"a": DATA}, support_range=False) as srv:
        D.download(asset(srv.url("a")), dest)
    assert open(dest, "rb").read() == DATA


def test_cut_connection_then_resume(tmp_path):
    dest = str(tmp_path / "a.bin")
    with FakeFiles({"a": DATA}, cut_after=120_000) as srv:
        with pytest.raises(D.DownloadError):
            D.download(asset(srv.url("a")), dest, chunk=10_000)
        assert os.path.getsize(dest + ".part") == 120_000
        D.download(asset(srv.url("a")), dest)
    assert open(dest, "rb").read() == DATA


def test_truncated_unknown_size_is_not_accepted(tmp_path):
    dest = str(tmp_path / "f.zip")
    with FakeFiles({"f": DATA}, cut_after=120_000) as srv:
        with pytest.raises(D.DownloadError, match="途中で切れました"):
            D.download(D.Asset("f", "道具", srv.url("f"), "f.zip"), dest, chunk=10_000)
        assert not os.path.exists(dest)
        assert os.path.getsize(dest + ".part") == 120_000
        D.download(D.Asset("f", "道具", srv.url("f"), "f.zip"), dest)
    assert open(dest, "rb").read() == DATA


def test_corrupt_file_is_removed(tmp_path):
    dest = str(tmp_path / "a.bin")
    with FakeFiles({"a": DATA}) as srv:
        with pytest.raises(D.DownloadError, match="壊れて"):
            D.download(asset(srv.url("a"), sha="0" * 64), dest)
    assert not os.path.exists(dest + ".part")
    assert not os.path.exists(dest)


def test_stop_keeps_part(tmp_path):
    dest = str(tmp_path / "a.bin")
    calls = {"n": 0}

    def stop():
        calls["n"] += 1
        return calls["n"] > 3

    with FakeFiles({"a": DATA}) as srv:
        with pytest.raises(D.DownloadStopped):
            D.download(asset(srv.url("a")), dest, stop=stop, chunk=10_000)
    assert 0 < os.path.getsize(dest + ".part") < len(DATA)


def test_already_downloaded_is_skipped(tmp_path):
    dest = str(tmp_path / "a.bin")
    open(dest, "wb").write(DATA)
    D.download(asset("http://127.0.0.1:9/never"), dest)   # 通信しない
    assert open(dest, "rb").read() == DATA


def test_unknown_size_and_hash(tmp_path):
    dest = str(tmp_path / "f.zip")
    with FakeFiles({"f": DATA}) as srv:
        D.download(D.Asset("f", "道具", srv.url("f"), "f.zip"), dest)
    assert open(dest, "rb").read() == DATA


def test_404_message(tmp_path):
    with FakeFiles({}) as srv:
        with pytest.raises(D.DownloadError, match="HTTP 404"):
            D.download(asset(srv.url("nothing")), str(tmp_path / "x"))


def test_416_on_resume_restarts_from_zero(tmp_path):
    dest = str(tmp_path / "a.bin")
    open(dest + ".part", "wb").write(b"x" * 100_000)     # 相手のファイルと合わない途中のファイル
    with FakeFiles({"a": DATA}, range_mode="416") as srv:
        D.download(asset(srv.url("a")), dest)
        assert srv.ranges == ["bytes=100000-", None]       # 2回目は最初から
    assert open(dest, "rb").read() == DATA


def test_wrong_content_range_start_restarts(tmp_path):
    dest = str(tmp_path / "a.bin")
    open(dest + ".part", "wb").write(DATA[:100_000])
    with FakeFiles({"a": DATA}, range_mode="wrong_start") as srv:
        D.download(asset(srv.url("a")), dest)
        assert srv.ranges == ["bytes=100000-", None]
    assert open(dest, "rb").read() == DATA


def test_disk_full_keeps_part_with_japanese_message(tmp_path, monkeypatch):
    dest = str(tmp_path / "a.bin")
    real_open = open

    class FullDisk:
        def __init__(self, f):
            self.f, self.n = f, 0

        def write(self, b):
            if self.n >= 50_000:
                raise OSError(errno.ENOSPC, "No space left on device")
            self.n += len(b)
            return self.f.write(b)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

    monkeypatch.setattr(D, "open", lambda *a, **k: FullDisk(real_open(*a, **k)), raising=False)
    with FakeFiles({"a": DATA}) as srv:
        with pytest.raises(D.DownloadError) as e:
            D.download(asset(srv.url("a")), dest, chunk=10_000)
    assert str(e.value) == ("ディスクの空きが足りません。空きを増やしてから"
                            "『続きから始める』を押してください。")
    assert os.path.getsize(dest + ".part") == 50_000              # 続きから取れるよう残す


def test_v12_assets_are_pinned():
    from h3studio.scripts import h3s_modes as M
    assert D.COMFY_TAG == "v0.46.0"
    assert D.COMFY.url == ("https://github.com/Comfy-Org/ComfyUI/releases/download/v0.46.0/"
                           "ComfyUI_windows_portable_nvidia.7z")
    assert (D.COMFY.size, D.COMFY.sha256) == (
        2085169944, "6a5255c7ec01fdc54bdbd8e4507073cf6acda2fbeea74ae1829a50681af5fac6")
    assert D.PIFLOW.url.endswith("/archive/f259c78d494b16536626617104383ec0d88c0960.zip")
    assert (D.PIFLOW.size, D.PIFLOW.sha256) == (
        10855526, "ae2048aab618b5c84096019aad3a7b5538c5998fd4eb27f58fb085d192e0b947")
    names = {a.key: a.filename for a in D.ADAPTERS}
    assert names == {"adapter_4step": M.ADAPTERS["fast"], "adapter_2step": M.ADAPTERS["fastest"]}
    for a in D.ADAPTERS:
        assert a.url.startswith("https://huggingface.co/Lakonik/pi-H3/resolve/"
                                "dc5e89e06d898f014f705e6b1108fa5b25f3b396/")
        assert a.size == 2192176240 and len(a.sha256) == 64
        assert D.MODEL_SUBDIR[a.key] == "loras"
        assert D.by_key(a.key) is a
    assert D.by_key("piflow") is D.PIFLOW
