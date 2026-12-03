"""画面が使う場所と接続先。起動時に configure() で決める（元のアプリの定数の代わり）。"""
from h3studio.comfy_server import child_env as _child_env

HOME = None
PY = BATCH = JOIN = FFMPEG = FFPROBE = None
SETTINGS = LIBRARY = RATINGS = PASTE_ROOT = OUT_ROOT = LOGS = BASE = None
SERVER = "http://127.0.0.1:8188"


def configure(home, server_url):
    global HOME, PY, BATCH, JOIN, FFMPEG, FFPROBE, SETTINGS, LIBRARY, RATINGS
    global PASTE_ROOT, OUT_ROOT, LOGS, BASE, SERVER
    HOME = home
    PY, BATCH, JOIN = home.python, home.batch_script, home.join_script
    FFMPEG, FFPROBE = home.ffmpeg, home.ffprobe
    SETTINGS, LIBRARY, RATINGS = home.settings, home.library, home.ratings
    PASTE_ROOT, OUT_ROOT, LOGS, BASE = home.paste_root, home.out_root, home.logs, home.root
    SERVER = server_url


def child_env():
    return _child_env(HOME, SERVER)
