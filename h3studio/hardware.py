"""H3 を動かせる PC かどうかを調べる（グラフィックボード・メモリ・ディスクの空き）。"""
import ctypes
import os
import shutil
import subprocess
from dataclasses import dataclass, field

from h3studio.scripts.h3s_i18n import N_, _

MIN_VRAM_MB = 11776      # 12GB の板は 12282MiB 前後と出る
MIN_RAM_GB = 60          # 64GB 積んでも 63.8GB 前後と出る
NEED_DISK_GB = 60        # ComfyUI 約5GB ＋ モデル約40GB ＋ 作業の余裕
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class Check:
    name: str
    value: str
    ok: bool
    advice: str = ""
    value_kw: dict = field(default_factory=dict)     # name・value・advice は日本語のキー。表示するときに訳す
    advice_kw: dict = field(default_factory=dict)

    def show_name(self):
        return _(self.name)

    def show_value(self):
        return _(self.value, **self.value_kw)

    def show_advice(self):
        return _(self.advice, **self.advice_kw) if self.advice else ""


def parse_nvidia_smi(text):
    gpus = []
    for line in text.splitlines():
        if "," not in line:
            continue
        name, mem = line.rsplit(",", 1)
        try:
            gpus.append((name.strip(), int(float(mem.strip()))))
        except ValueError:
            continue
    return gpus


def query_gpus(run=subprocess.run):
    try:
        r = run(["nvidia-smi", "--query-gpu=name,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_nvidia_smi(r.stdout) if r.returncode == 0 else []


class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def total_ram_gb():
    st = _MemStatus()
    st.dwLength = ctypes.sizeof(st)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        return 0.0
    return st.ullTotalPhys / 1024 ** 3


def free_disk_gb(path):
    """まだ無いフォルダなら、ある所までさかのぼってそのドライブの空きを返す。"""
    p = os.path.abspath(path)
    while not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            return 0.0
        p = parent
    return shutil.disk_usage(p).free / 1024 ** 3


def evaluate(gpus, ram_gb, free_gb, need_gb=NEED_DISK_GB):
    checks = []
    if not gpus:
        checks.append(Check(N_("グラフィックボード"), N_("NVIDIA のボードが見つかりません"), False,
                            N_("NVIDIA の GeForce RTX など（メモリ12GB以上）が必要です。"
                               "ドライバが入っていないときも見つかりません。")))
    else:
        name, mb = max(gpus, key=lambda g: g[1])
        ok = mb >= MIN_VRAM_MB
        checks.append(Check(N_("グラフィックボード"), N_("{name}（{gb:.0f}GB）"), ok,
                            "" if ok else N_("メモリ12GB以上のボードが必要です。少ないと途中で止まります。"),
                            value_kw={"name": name, "gb": mb / 1024}))
    ok = ram_gb >= MIN_RAM_GB
    checks.append(Check(N_("パソコンのメモリ"), f"{ram_gb:.0f}GB", ok,
                        "" if ok else N_("64GB 以上が必要です。少ないとモデルを読み込めずに止まります。")))
    ok = free_gb >= need_gb
    checks.append(Check(N_("ディスクの空き"), f"{free_gb:.0f}GB", ok,
                        "" if ok else N_("{need_gb}GB 以上の空きが必要です。"
                                         "別のドライブを選ぶか、空きを作ってください。"),
                        advice_kw={"need_gb": need_gb}))
    return checks


def check_all(target_dir, need_gb=NEED_DISK_GB):
    return evaluate(query_gpus(), total_ram_gb(), free_disk_gb(target_dir), need_gb)
