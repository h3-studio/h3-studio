"""画面と処理で共通に使う小さな関数。"""
import re


def first_number(text):
    return text.split(" ")[0]


def natural_key(s):
    """batch_i2v.py と同じ並び（img2 → img10）にする。"""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def frame_count(seconds):
    """batch_i2v.py と同じ計算。24fps・17k+5 フレームに切り上げる。"""
    n = max(5, round(float(seconds) * 24))
    while n % 17 != 5:
        n += 1
    return n


def fmt_mmss(sec):
    sec = max(0, int(sec))
    if sec >= 3600:
        return f"{sec // 3600}時間{(sec % 3600) // 60}分"
    if sec >= 60:
        return f"{sec // 60}分{sec % 60:02d}秒"
    return f"{sec}秒"


PROMPT_NUMBERING = re.compile(r"^\s*(?:[0-9０-９]+\s*[.,、．，)）:：]|[-・*])\s*")
