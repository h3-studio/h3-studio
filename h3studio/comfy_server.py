"""ComfyUI を裏で起動・見張り・停止する。生成処理に渡す環境変数もここで作る。"""
import ctypes
import os
import socket
import subprocess
import time
import urllib.request

from h3studio import APP_NAME
from h3studio.scripts.h3s_i18n import _, current_language

COMFY_ARGS = ["--windows-standalone-build", "--disable-auto-launch",
              "--fast", "fp16_accumulation", "--async-offload"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ComfyUI はこの PC の中にいるので、PC のプロキシ設定を通さない（通すとつながらないことがある）
LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def local_open(url_or_request, timeout):
    """この PC の ComfyUI へ、プロキシを通さずにつなぐ。"""
    return LOCAL_OPENER.open(url_or_request, timeout=timeout)


def find_free_port(start=8188, tries=50):
    for port in range(start, start + tries):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def kill_tree(proc, wait=15):
    """プロセスを子ごと強制終了する（窓は出さない）。"""
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                   capture_output=True, creationflags=NO_WINDOW)
    try:
        proc.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        proc.kill()


def child_env(home, server_url):
    """生成処理（batch_i2v.py・join_videos.py）に、接続先・道具の場所・画面の言語を伝える。"""
    return dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
                H3S_SERVER=server_url, H3S_COMFY_DIR=home.comfy_dir, H3S_FFBIN=home.ffbin,
                H3S_LANG=current_language())


# ---------- アプリが落ちても ComfyUI を残さない（Windows のジョブオブジェクト） ----------
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_EXTENDED_LIMIT_INFORMATION = 9
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BasicLimit(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32)]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BasicLimit),
                ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _kernel32():
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
    k.SetInformationJobObject.restype = w.BOOL
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.restype = w.BOOL
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    k.OpenProcess.restype = w.HANDLE
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.CloseHandle.restype = w.BOOL
    k.CloseHandle.argtypes = [w.HANDLE]
    k.IsProcessInJob.restype = w.BOOL
    k.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)]
    return k


def _fail(k, what):
    err = ctypes.get_last_error()
    return OSError(err, _("{what} に失敗しました（{err}）", what=what, err=ctypes.FormatError(err).strip()))


def kill_on_close_job(pid):
    """pid のプロセスをジョブに入れる。返したハンドルが閉じられる（アプリが落ちる・
    タスクマネージャーで終了される）と、そのプロセスと子もまとめて終わる。失敗は OSError。"""
    k = _kernel32()
    job = k.CreateJobObjectW(None, None)
    if not job:
        raise _fail(k, "CreateJobObjectW")
    try:
        info = _ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(job, _JOB_EXTENDED_LIMIT_INFORMATION,
                                         ctypes.byref(info), ctypes.sizeof(info)):
            raise _fail(k, "SetInformationJobObject")
        proc = k.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)
        if not proc:
            raise _fail(k, "OpenProcess")
        try:
            if not k.AssignProcessToJobObject(job, proc):
                raise _fail(k, "AssignProcessToJobObject")
        finally:
            k.CloseHandle(proc)
    except OSError:
        k.CloseHandle(job)
        raise
    return job


def close_job(job):
    if job:
        _kernel32().CloseHandle(job)


def is_in_job(pid, job):
    """確かめ用: pid のプロセスが job に入っていれば True。"""
    from ctypes import wintypes as w
    k = _kernel32()
    proc = k.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not proc:
        raise _fail(k, "OpenProcess")
    try:
        result = w.BOOL()
        if not k.IsProcessInJob(proc, job, ctypes.byref(result)):
            raise _fail(k, "IsProcessInJob")
        return bool(result.value)
    finally:
        k.CloseHandle(proc)


class ComfyServer:
    def __init__(self, home, port=None, python=None, log_path=None):
        self.home = home
        self.port = port or find_free_port()
        self.python = python or home.python
        self.log_path = log_path
        self.proc = None
        self._log = None
        self.job = None              # ComfyUI を入れたジョブ（アプリが終わると一緒に終わる）

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def command(self):
        return [self.python, "-s", os.path.join("ComfyUI", "main.py"), *COMFY_ARGS,
                "--port", str(self.port)]

    def start(self):
        out = subprocess.DEVNULL
        if self.log_path:
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            self._log = open(self.log_path, "a", encoding="utf-8", errors="replace")
            out = self._log
        self.proc = subprocess.Popen(
            self.command(), cwd=self.home.comfy_portable, stdout=out, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
        try:
            self.job = kill_on_close_job(self.proc.pid)
        except OSError as e:        # 入れられなくても起動は続ける（普段の終了処理で止まる）
            self._note(_("ジョブオブジェクトに入れられませんでした: {e}", e=e))

    def _note(self, text):
        if self._log:
            try:
                self._log.write(f"[{_(APP_NAME)}] {text}\n")
                self._log.flush()
            except (OSError, ValueError):
                pass

    def is_alive(self, timeout=2.0):
        try:
            with local_open(self.url + "/system_stats", timeout) as r:
                r.read()
            return True
        except Exception:
            return False

    def exited(self):
        return self.proc is None or self.proc.poll() is not None

    def wait_ready(self, timeout=600, poll=1.0, stop=None):
        """使えるようになったら True。プロセスが落ちた・時間切れ・止められたら False。"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.is_alive():
                return True
            if self.exited() or (stop and stop()):
                return False
            time.sleep(poll)
        return False

    def stop(self):
        p = self.proc
        if p and p.poll() is None:
            kill_tree(p)
        close_job(self.job)
        self.job = None
        if self._log:
            self._log.close()
            self._log = None
