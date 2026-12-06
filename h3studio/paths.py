"""ホームフォルダ（ComfyUI・モデル・設定などを全部置く場所）と、その中の各ファイルの場所。"""
import ctypes
import os
import shutil
import string
import sys

from h3studio.scripts import h3s_names as NM

HOME_DIRNAME = "H3動画スタジオ"  # %APPDATA% の中の名前（今の利用者の home.txt があるので変えない）  # i18n-ok
POINTER_NAME = "h3studio_home.txt"


def exe_dir():
    """EXE のあるフォルダ（開発中は main.py のあるフォルダ）。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def appdata_pointer():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, HOME_DIRNAME, "home.txt")


def lang_path():
    """選んだ画面の言語を覚えておくファイル（home.txt と同じ場所。準備の前から読める）。"""
    return os.path.join(os.path.dirname(appdata_pointer()), "lang.txt")


def find_home():
    """前に選んだホームフォルダを探す。まだ選んでいなければ None。"""
    env = os.environ.get("H3S_HOME")
    if env:
        return env
    for p in (os.path.join(exe_dir(), POINTER_NAME), appdata_pointer()):
        try:
            with open(p, encoding="utf-8-sig") as f:
                d = f.read().strip()
        except OSError:
            continue
        if d:
            return d
    return None


def remember_home(root):
    p = appdata_pointer()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(os.path.abspath(root))


def fixed_drives():
    """内蔵ディスク（USB メモリやネットワークは除く）の一覧。例: ["C:\\", "D:\\"]"""
    out = []
    try:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
    except Exception:
        return ["C:\\"]
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i):
            d = f"{letter}:\\"
            if ctypes.windll.kernel32.GetDriveTypeW(d) == 3:   # DRIVE_FIXED
                out.append(d)
    return out or ["C:\\"]


def _free_bytes(drive):
    try:
        return shutil.disk_usage(drive).free
    except OSError:
        return 0


def suggest_home():
    best = max(fixed_drives(), key=_free_bytes)
    return os.path.join(best, NM.HOME_DIR_SUGGEST)


class Home:
    """ホームフォルダの中身の場所をまとめたもの。"""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.comfy_portable = os.path.join(self.root, "ComfyUI_windows_portable")
        self.comfy_dir = os.path.join(self.comfy_portable, "ComfyUI")
        self.python = os.path.join(self.comfy_portable, "python_embeded", "python.exe")
        self.models_dir = os.path.join(self.comfy_dir, "models")
        self.data = os.path.join(self.root, "data")
        self.logs = os.path.join(self.root, "logs")
        self.downloads = os.path.join(self.root, "downloads")
        self.tools = os.path.join(self.root, "tools")
        self.seven_zip = os.path.join(self.tools, "7zr.exe")
        self.ffbin = os.path.join(self.tools, "ffmpeg", "bin")
        self.ffmpeg = os.path.join(self.ffbin, "ffmpeg.exe")
        self.ffprobe = os.path.join(self.ffbin, "ffprobe.exe")
        self.scripts = os.path.join(self.root, "scripts")
        self.batch_script = os.path.join(self.scripts, "batch_i2v.py")
        self.join_script = os.path.join(self.scripts, "join_videos.py")
        self.settings = os.path.join(self.data, "settings.json")
        self.library = os.path.join(self.data, "prompt_library.json")
        self.ratings = os.path.join(self.data, "ratings.json")
        self.paste_root = NM.existing_or_new(self.data, NM.PASTE_ROOT_DIR, NM.LEGACY_PASTE_ROOT_DIR)
        self.out_root = NM.existing_or_new(self.root, NM.OUT_ROOT_DIR, NM.LEGACY_OUT_ROOT_DIR)

    def ensure_dirs(self):
        for d in (self.data, self.logs, self.downloads, self.tools, self.scripts,
                  self.paste_root, self.out_root):
            os.makedirs(d, exist_ok=True)
