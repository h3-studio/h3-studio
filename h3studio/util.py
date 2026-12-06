"""画面と処理で共通に使う小さな関数。"""
import re

from h3studio.scripts.h3s_i18n import _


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
        return _("{h}時間{m}分", h=sec // 3600, m=(sec % 3600) // 60)
    if sec >= 60:
        return _("{m}分{s:02d}秒", m=sec // 60, s=sec % 60)
    return _("{s}秒", s=sec)


PROMPT_NUMBERING = re.compile(r"^\s*(?:[0-9０-９]+\s*[.,、．，)）:：]|[-・*])\s*")  # i18n-ok
