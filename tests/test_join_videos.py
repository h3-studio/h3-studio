import os
import shutil
import subprocess
import sys

import pytest

from banned import ANY_DRIVE, EMAIL, USER_FOLDER, find_banned

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "h3studio", "scripts", "join_videos.py")


def dev_ffbin():
    """試しに使う ffmpeg のフォルダ。H3S_TEST_FFBIN か、PATH の ffmpeg。無ければ None。"""
    d = os.environ.get("H3S_TEST_FFBIN")
    if d:
        return d
    exe = shutil.which("ffmpeg")
    return os.path.dirname(exe) if exe else None


DEV_FFBIN = dev_ffbin()


def test_no_personal_strings():
    src = open(SCRIPT, encoding="utf-8").read()
    assert find_banned(src, patterns=(USER_FOLDER, ANY_DRIVE, EMAIL)) == []


@pytest.mark.skipif(not DEV_FFBIN or not os.path.isfile(os.path.join(DEV_FFBIN, "ffmpeg.exe")),
                    reason="開発用の ffmpeg が無い（H3S_TEST_FFBIN か PATH で指定）")
def test_join_two_clips(tmp_path):
    ff = os.path.join(DEV_FFBIN, "ffmpeg.exe")
    for i, color in enumerate(("red", "blue"), 1):
        subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s=64x48:d=1",
                        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        str(tmp_path / f"clip{i}.mp4")], check=True)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", H3S_FFBIN=DEV_FFBIN,
               PATH=os.environ.get("SystemRoot", r"C:\Windows") + r"\System32")
    r = subprocess.run([sys.executable, SCRIPT, str(tmp_path)], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    out = [f for f in os.listdir(tmp_path) if f.startswith("_連結_")]
    assert len(out) == 1
