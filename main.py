"""H3 動画スタジオの入口。準備が済んでいなければ準備画面、済んでいれば ComfyUI を起動して画面を出す。"""
import ctypes
import os
import subprocess
import sys
import time
import traceback
import tkinter as tk
from tkinter import messagebox, ttk

from h3studio import APP_NAME, installer, runtime
from h3studio.comfy_server import ComfyServer
from h3studio.paths import Home, find_home, lang_path
from h3studio.scripts import h3s_i18n as I
from h3studio.scripts.h3s_i18n import _
from h3studio.ui.fonts import apply_fonts

_mutexes = []
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


RESTART_FLAG = "--restarted"


def acquire_single_instance(name="H3VideoStudio_single_instance", wait=0.0, poll=0.5):
    """2つ目を開くと ComfyUI が2つ動いてメモリが足りなくなるので、1つだけにする。
    wait 秒までは、前のアプリが閉じるのを待つ（言語を変えて開き直すとき）。"""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    deadline = time.time() + wait
    while True:
        ctypes.set_last_error(0)
        h = kernel32.CreateMutexW(None, False, name)
        if ctypes.get_last_error() != 183:                # ERROR_ALREADY_EXISTS でなければ取れた
            _mutexes.append(h)
            return True
        kernel32.CloseHandle(h)
        if time.time() >= deadline:
            return False
        time.sleep(poll)


def relaunch_command():
    if getattr(sys, "frozen", False):
        return [sys.executable, RESTART_FLAG]
    return [sys.executable, os.path.abspath(__file__), RESTART_FLAG]


def relaunch(popen=subprocess.Popen):
    """同じアプリをもう一度起動する。PyInstaller の EXE は、自分の展開先を使い回さず作り直させる。"""
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    popen(relaunch_command(), env=env, close_fds=True)


def after_close(app, relaunch_fn=relaunch):
    """画面を閉じたあと、言語を変えるための開き直しが頼まれていれば起動する。"""
    if app is not None and getattr(app, "restart_requested", False):
        relaunch_fn()
        return True
    return False


def decide(home_dir):
    if not home_dir or not os.path.isdir(home_dir):
        return "setup"
    home = Home(home_dir)
    installer.recover_upgrade(home)
    return "setup" if installer.missing_steps(home) else "app"


def kill_tree(proc):
    """プロセスを子ごと強制終了する（窓は出さない）。"""
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                   capture_output=True, creationflags=NO_WINDOW)


def shutdown(app, server, wait=10.0, poll=0.2, kill=kill_tree):
    """窓を閉じたあとの後始末。生成中の処理が残っていれば少し待ち、まだ生きていれば止めてから ComfyUI を止める。
    （窓を閉じると root.after の強制終了は動かないので、ここで見届ける）
    生成処理の後始末で例外が出ても、ComfyUI は必ず止める。"""
    try:
        proc = getattr(app, "proc", None) if app is not None else None
        if proc is not None and proc.poll() is None:
            t0 = time.time()
            while proc.poll() is None and time.time() - t0 < wait:
                time.sleep(poll)
            if proc.poll() is None:
                kill(proc)
    except Exception:
        pass
    finally:
        server.stop()


def _log_startup_error(home, text):
    try:
        os.makedirs(home.logs, exist_ok=True)
        with open(os.path.join(home.logs, "startup.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + text + "\n")
    except OSError:
        pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    I.set_language(I.choose_language(lang_path()))
    if not acquire_single_instance(wait=60.0 if RESTART_FLAG in argv else 0.0):
        tk.Tk().withdraw()
        messagebox.showinfo(_(APP_NAME), _("{app} はもう開いています。", app=_(APP_NAME)))
        return 0
    home_dir = find_home()
    if decide(home_dir) == "setup":
        from h3studio.ui.setup_window import run_setup
        home = run_setup(home_dir)
        if home is None:
            return 0
    else:
        home = Home(home_dir)
    server = None
    app = None
    code = 0
    try:
        home.ensure_dirs()                    # フォルダやスクリプトの失敗も、画面で知らせる
        installer.deploy_scripts(home)
        server = ComfyServer(home, log_path=os.path.join(home.logs, "comfyui.log"))
        server.start()
        runtime.configure(home, server.url)
        from h3studio.ui.app import App
        root = tk.Tk()
        apply_fonts(root)
        try:
            ttk.Style().theme_use("vista")
        except tk.TclError:
            pass
        app = App(root, server=server)
        root.mainloop()
    except Exception as e:
        _log_startup_error(home, traceback.format_exc())
        code = 1
        try:
            messagebox.showerror(
                _(APP_NAME),
                _("ComfyUI を起動できませんでした。\n\n{e}\n\n"
                  "詳しくは {logs} のログを見てください。"
                  "もう一度うまくいかないときは、準備をやり直してください。",
                  e=e, logs=home.logs))
        except Exception:
            pass
    finally:
        if server is not None:
            shutdown(app, server)
            try:
                after_close(app)
            except Exception:
                _log_startup_error(home, traceback.format_exc())
    return code


if __name__ == "__main__":
    sys.exit(main())
