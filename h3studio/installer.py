"""初回の準備: 足りない物の判定・ダウンロード・展開・配置・試しの1本。"""
import glob
import math
import os
import queue
import shutil
import stat
import subprocess
import sys
import threading
import zipfile
import zlib

from h3studio import downloads as D
from h3studio import hardware
from h3studio.comfy_server import NO_WINDOW, ComfyServer, child_env, kill_tree
from h3studio.paths import Home
from h3studio.scripts import h3s_names as NM
from h3studio.scripts.h3s_i18n import _

TRIAL_PROMPT = "A calm lake at sunrise, gentle ripples on the water. Audio: soft wind."


class InstallError(Exception):
    """準備が続けられない（画面にそのまま出せる日本語の説明つき）。"""


def asset_target(home, asset):
    if asset.key == "7zr":
        return home.seven_zip
    if asset.key in ("comfyui", "ffmpeg", "piflow"):
        return os.path.join(home.downloads, asset.filename)
    return os.path.join(home.models_dir, D.MODEL_SUBDIR[asset.key], asset.filename)


READY_MARKER = ".h3s_ready"


def comfy_marker(home):
    return os.path.join(home.comfy_portable, READY_MARKER)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def is_comfy_ready(home):
    """展開が最後まで終わり、印がいまの版のときだけ True（v1.1 までの印「ok」は古い版）。"""
    return (os.path.isfile(home.python) and os.path.isfile(os.path.join(home.comfy_dir, "main.py"))
            and _read(comfy_marker(home)) == D.COMFY_TAG)


PIFLOW_DIRNAME = "ComfyUI-piFlow"


def piflow_dir(home):
    return os.path.join(home.comfy_dir, "custom_nodes", PIFLOW_DIRNAME)


def is_piflow_ready(home):
    d = piflow_dir(home)
    return (os.path.isfile(os.path.join(d, "__init__.py"))
            and _read(os.path.join(d, READY_MARKER)) == D.PIFLOW_COMMIT)


def is_ffmpeg_ready(home):
    return os.path.isfile(home.ffmpeg) and os.path.isfile(home.ffprobe)


def is_model_ready(home, asset):
    p = asset_target(home, asset)
    return os.path.isfile(p) and os.path.getsize(p) == asset.size


def missing_steps(home):
    steps = []
    if not is_comfy_ready(home):
        if not os.path.isfile(home.seven_zip):
            steps.append("7zr")
        steps.append("comfyui")
    if "comfyui" in steps or not is_piflow_ready(home):
        steps.append("piflow")
    if not is_ffmpeg_ready(home):
        steps.append("ffmpeg")
    for a in [*D.MODELS, *D.ADAPTERS]:
        if not is_model_ready(home, a):
            steps.append(a.key)
    return steps


RESUME_MARGIN_GB = 10        # 続きからのときに、残りの分に足す余裕
COMFY_EXPANDED_GB = 8        # ComfyUI を展開したあとの大きさ（展開が済むまでは別に要る）


def _have_bytes(path):
    """取れている量。出来上がったファイルか、途中のファイル（.part）の大きい方。"""
    return max((os.path.getsize(p) for p in (path, path + ".part") if os.path.isfile(p)), default=0)


def need_disk_gb(home):
    """準備に要るディスクの空き（GB）。初めてなら NEED_DISK_GB、続きからなら
    まだ取れていない量（ComfyUI が未展開なら展開の分も）＋余裕。"""
    keys = missing_steps(home)
    assets = [D.SEVEN_ZIP, D.COMFY, D.PIFLOW, D.FFMPEG, *D.MODELS, *D.ADAPTERS]
    started = len(keys) < len(assets) or any(_have_bytes(asset_target(home, a)) for a in assets)
    if not started:
        return hardware.NEED_DISK_GB
    rest = sum(max(0, D.size_of(D.by_key(k)) - _have_bytes(asset_target(home, D.by_key(k))))
               for k in keys)
    gb = rest / 1024 ** 3 + RESUME_MARGIN_GB
    if "comfyui" in keys:
        gb += COMFY_EXPANDED_GB
    return math.ceil(gb)


def download_gb(home):
    """これから取る量（GB）。途中まで取れている分は引く。"""
    rest = sum(max(0, D.size_of(D.by_key(k)) - _have_bytes(asset_target(home, D.by_key(k))))
               for k in missing_steps(home))
    return rest / 1024 ** 3


def check_pc(target_dir):
    """PC を調べる。ディスクの空きは、続きからなら残りの分で判定する。"""
    return hardware.check_all(target_dir, need_disk_gb(Home(target_dir)))


def extract_comfy(home, archive, run=subprocess.run):
    r = run([home.seven_zip, "x", archive, f"-o{home.root}", "-y", "-aoa"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW)
    files_ok = os.path.isfile(home.python) and os.path.isfile(os.path.join(home.comfy_dir, "main.py"))
    if r.returncode != 0 or not files_ok:
        tail = (r.stderr or r.stdout or "").strip()[-300:]
        raise InstallError(_("ComfyUI の展開に失敗しました。ディスクの空きを確かめて、もう一度始めてください。\n{tail}", tail=tail))
    with open(comfy_marker(home), "w", encoding="utf-8") as f:    # 最後まで終わった印
        f.write(D.COMFY_TAG)


def old_portable(home):
    return home.comfy_portable + "_old"


def is_upgrade(home):
    """前の版の ComfyUI がある（印が今の版でない）か、版上げの途中。"""
    if os.path.isdir(old_portable(home)):
        return True
    mark = _read(comfy_marker(home))
    return mark is not None and mark != D.COMFY_TAG


def _is_link(path):
    """シンボリックリンク・ジャンクションなど、ほかの場所を指すフォルダか（3.10 でも分かるように属性で見る）。"""
    if os.path.islink(path):
        return True
    try:
        return bool(os.lstat(path).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except (OSError, AttributeError):
        return False


def _retry_writable(func, path):
    """消せなかったのが読み取り専用のせいなら、書き込みを許して1回だけやり直す。"""
    if func not in (os.unlink, os.remove, os.rmdir):
        return                      # os.scandir / os.lstat / islink などは、やり直さない
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def force_rmtree(path):
    """フォルダを丸ごと消す（git の pack などの読み取り専用も）。消えたら True。
    リンク・ジャンクションの先には入らない（shutil.rmtree と同じ）。"""
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=lambda func, p, _exc: _retry_writable(func, p))
    else:
        shutil.rmtree(path, onerror=lambda func, p, _info: _retry_writable(func, p))
    return not os.path.lexists(path)


def _raise(e):
    raise e


def move_models(src, dst):
    """src（古い models）の中身を dst（新しい models）へ移す。同じディスクなので一瞬で済む。

    読めない所があれば OSError を出す（黙って飛ばさない）。リンク・ジャンクションは
    中へ入らず、リンクそのものを移す。"""
    if not os.path.isdir(src):
        return
    for base, dirs, files in os.walk(src, onerror=_raise):
        rel = os.path.relpath(base, src)
        for name in list(dirs):
            path = os.path.join(base, name)
            if _is_link(path):
                dirs.remove(name)              # 中へ入らず、リンクごと移す
                files.append(name)
        for name in files:
            to = os.path.normpath(os.path.join(dst, rel, name))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            os.replace(os.path.join(base, name), to)


def _models_left(models):
    """古い models に、ファイルかリンクが残っているか（空のフォルダだけなら False）。
    調べられないときも「残っている」と見る。"""
    if not os.path.isdir(models):
        return False
    try:
        for base, dirs, files in os.walk(models, onerror=_raise):
            if files or any(_is_link(os.path.join(base, d)) for d in dirs):
                return True
    except OSError:
        return True
    return False


def begin_upgrade(home):
    """古い ComfyUI を _old へ退け、モデルを新しい場所へ移す（展開の前に行う）。"""
    old = old_portable(home)
    if os.path.isdir(home.comfy_portable) and not os.path.isdir(old):
        try:
            os.rename(home.comfy_portable, old)
        except OSError as e:
            raise InstallError(_("ComfyUI のフォルダを動かせませんでした。ほかのソフトで開いていないか確かめて、"
                                 "もう一度始めてください。\n{e}", e=e)) from e
    try:
        os.makedirs(home.models_dir, exist_ok=True)
        move_models(os.path.join(old, "ComfyUI", "models"), home.models_dir)
    except OSError as e:
        raise InstallError(_("モデルを新しい ComfyUI へ移せませんでした。ほかのソフトで開いていないか確かめて、"
                             "もう一度始めてください。\n{e}", e=e)) from e


def finish_upgrade(home):
    """新しい版の展開が済み、モデルが全部移ってあれば _old を消す。消せたら（または無ければ）True。
    古い models にファイルやリンクが残っているときは、モデルを失わないよう消さない。"""
    old = old_portable(home)
    if os.path.isdir(old) and is_comfy_ready(home):
        if _models_left(os.path.join(old, "ComfyUI", "models")):
            return False
        force_rmtree(old)
    return not os.path.isdir(old)


def recover_upgrade(home):
    """版上げの途中で止まっていたら、モデルを新しい方へ移し、済んでいれば _old を片付ける。"""
    if not os.path.isdir(old_portable(home)):
        return
    try:
        os.makedirs(home.models_dir, exist_ok=True)
        move_models(os.path.join(old_portable(home), "ComfyUI", "models"), home.models_dir)
        finish_upgrade(home)
    except OSError:
        pass                  # 次の準備（begin_upgrade）でもう一度行う


def extract_piflow(home, zip_path):
    """zip の一番上のフォルダ（ComfyUI-piFlow-<commit>）の中身を custom_nodes/ComfyUI-piFlow に置く。"""
    dst = piflow_dir(home)
    tmp = dst + ".part"
    force_rmtree(tmp)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for name in zf.namelist():
                parts = name.split("/")
                rel = parts[1:]
                if len(parts) < 2 or not rel[-1] or ".." in rel:
                    continue
                out = os.path.join(tmp, *rel)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with zf.open(name) as src, open(out, "wb") as f:
                    shutil.copyfileobj(src, f)
        if not os.path.isfile(os.path.join(tmp, "__init__.py")):
            raise zipfile.BadZipFile("__init__.py")
        force_rmtree(dst)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.replace(tmp, dst)
        with open(os.path.join(dst, READY_MARKER), "w", encoding="utf-8") as f:
            f.write(D.PIFLOW_COMMIT)
    except (zipfile.BadZipFile, OSError, EOFError, zlib.error) as e:
        force_rmtree(tmp)
        _remove(zip_path)
        raise InstallError(_("部品の展開に失敗しました。ディスクの空きを確かめて、もう一度始めてください。\n{e}",
                             e=e)) from e


def check_ffmpeg(home):
    try:
        r = subprocess.run([home.ffmpeg, "-version"], capture_output=True, timeout=30,
                           creationflags=NO_WINDOW)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def extract_ffmpeg(home, zip_path, check=None):
    """失敗したら壊れた zip と中途半端な exe を消す（次の開始でダウンロードからやり直せる）。"""
    os.makedirs(home.ffbin, exist_ok=True)
    tmps = []
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for name in zf.namelist():
                if name.endswith("/bin/ffmpeg.exe") or name.endswith("/bin/ffprobe.exe"):
                    dst = os.path.join(home.ffbin, name.rsplit("/", 1)[1])
                    tmp = dst + ".part"
                    tmps.append((tmp, dst))
                    with zf.open(name) as src, open(tmp, "wb") as out:
                        shutil.copyfileobj(src, out)
        for tmp, dst in tmps:
            os.replace(tmp, dst)                  # 書き終えてから本来の名前にする
        if not is_ffmpeg_ready(home) or not (check or check_ffmpeg)(home):
            raise InstallError(_("FFmpeg を準備できませんでした。もう一度始めてください。"))
    except (InstallError, zipfile.BadZipFile, OSError, EOFError, zlib.error) as e:
        for tmp, _dst in tmps:
            _remove(tmp)
        for path in (home.ffmpeg, home.ffprobe, zip_path):
            _remove(path)
        if isinstance(e, InstallError):
            raise
        raise InstallError(_("FFmpeg のファイルが壊れていました。もう一度始めてください。\n{e}", e=e)) from e


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def scripts_source_dir():
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "h3studio", "scripts")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts")


SCRIPT_FILES = ("batch_i2v.py", "join_videos.py", "h3s_i18n.py", "h3s_names.py",
                "h3s_modes.py", "prompt_wrap.py")
LOCALE_DIRNAME = "h3s_locales"


def _copy_if_changed(src, dst):
    new = open(src, "rb").read()
    if not os.path.isfile(dst) or open(dst, "rb").read() != new:
        with open(dst, "wb") as f:
            f.write(new)


def deploy_scripts(home):
    """生成処理のスクリプトと、文言・名前の部品と辞書をホームに置く（アプリを更新したら入れ替わる）。"""
    src_dir = scripts_source_dir()
    os.makedirs(home.scripts, exist_ok=True)
    for name in SCRIPT_FILES:
        src = os.path.join(src_dir, name)
        _copy_if_changed(src, os.path.join(home.scripts, name))
    loc_src = os.path.join(src_dir, LOCALE_DIRNAME)
    loc_dst = os.path.join(home.scripts, LOCALE_DIRNAME)
    os.makedirs(loc_dst, exist_ok=True)
    for name in sorted(os.listdir(loc_src)):
        if name.endswith(".py"):
            _copy_if_changed(os.path.join(loc_src, name), os.path.join(loc_dst, name))


def run_install(home, emit, stop, download=D.download, extract_comfy_fn=None,
                extract_ffmpeg_fn=None):
    """足りない物を順に取ってきて置く。途中で止めても、次は続きから。"""
    home.ensure_dirs()
    recover_upgrade(home)
    keys = missing_steps(home)
    grand = sum(D.size_of(D.by_key(k)) for k in keys)
    base = 0
    for key in keys:
        asset = D.by_key(key)
        target = asset_target(home, asset)
        emit("step", _(asset.label))

        def progress(n, total, base=base):
            emit("progress", base + n, grand, n, total)

        download(asset, target, progress=progress, stop=stop,
                 verify_progress=lambda n, t: emit("verify", n, t))
        if key == "comfyui":
            if os.path.isdir(home.comfy_portable) or os.path.isdir(old_portable(home)):
                emit("status", _("前の版の ComfyUI を片付けています（モデルはそのまま使います）"))
                begin_upgrade(home)
            emit("status", _("ComfyUI を展開しています（数分かかります）"))
            (extract_comfy_fn or extract_comfy)(home, target)
            os.remove(target)
            if not finish_upgrade(home):
                emit("line", _("前の版の ComfyUI のフォルダを消せませんでした。次に開いたときにもう一度消します: {path}",
                               path=old_portable(home)))
        elif key == "piflow":
            emit("status", _("高速モードの部品を置いています"))
            extract_piflow(home, target)
            os.remove(target)
        elif key == "ffmpeg":
            emit("status", _("FFmpeg を展開しています"))
            (extract_ffmpeg_fn or extract_ffmpeg)(home, target)
            os.remove(target)
        base += D.size_of(asset)
        emit("progress", base, grand, D.size_of(asset), D.size_of(asset))
    emit("status", _("必要なファイルがそろいました"))


def make_trial_folder(home):
    from PIL import Image, ImageDraw
    work = os.path.join(home.data, NM.TRIAL_DIR)
    os.makedirs(work, exist_ok=True)
    img = Image.new("RGB", (832, 480), "#87b5d6")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 300, 832, 480], fill="#3f6f8f")       # 湖
    d.ellipse([360, 120, 470, 230], fill="#f6d27a")        # 朝日
    img.save(os.path.join(work, "lake.png"))
    with open(os.path.join(work, "prompts.txt"), "w", encoding="utf-8") as f:
        f.write(TRIAL_PROMPT + "\n")
    return work


def trial_run(home, server_url, emit, stop, popen=subprocess.Popen, poll=0.5, kill=kill_tree):
    """試しに1本作る。出力が出ない間も poll 秒ごとに「止める」を見て、押されたら子ごと止める。"""
    work = make_trial_folder(home)
    out = os.path.join(work, NM.VIDEOS_DIR)
    cmd = [home.python, "-u", "-s", home.batch_script, work, "--mp", "0.4", "--seconds", "5",
           "--mode", "fastest", "--redo", "--outdir", out]
    p = popen(cmd, cwd=home.root, env=child_env(home, server_url), stdout=subprocess.PIPE,
              stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
              errors="replace", creationflags=NO_WINDOW)
    lines = queue.Queue()

    def pump():                      # 読むのは別のスレッド（出力が無くても止められるように）
        try:
            for line in p.stdout:
                lines.put(line)
        finally:
            lines.put(None)
    threading.Thread(target=pump, daemon=True).start()
    while True:
        if stop():
            kill(p)
            raise D.DownloadStopped()
        try:
            line = lines.get(timeout=poll)
        except queue.Empty:
            continue
        if line is None:
            break
        mark, payload = NM.split_marker(line.rstrip("\r\n"))
        if mark in NM.HIDDEN_MARKERS:
            continue
        if mark == "WORKING":                 # 数秒ごとの経過は記録に残さず、状態の欄に出す
            emit("status", payload.strip())
            continue
        emit("line", payload)
    rc = p.wait()
    vids = sorted(glob.glob(os.path.join(out, "*.mp4")), key=os.path.getmtime)
    if rc != 0 or not vids:
        raise InstallError(_("試しの1本が作れませんでした。logs フォルダの記録を見てください。"))
    return vids[-1]


def trial_with_server(home, emit, stop, server_cls=ComfyServer):
    server = server_cls(home, log_path=os.path.join(home.logs, "comfyui.log"))
    emit("step", _("ComfyUI を起動しています"))
    server.start()
    try:
        if not server.wait_ready(stop=stop):
            if stop():                    # 起動を待つ間に「止める」が押された（エラーではない）
                raise D.DownloadStopped()
            raise InstallError(_("ComfyUI が起動しませんでした。logs フォルダの comfyui.log を見てください。"))
        emit("step", _("試しに1本作っています（初回はモデルの読み込みで10分ほどかかります）"))
        return trial_run(home, server.url, emit, stop)
    finally:
        server.stop()
