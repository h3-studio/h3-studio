"""画面の選択肢・色・生成処理の出力を読むための正規表現。"""
import os
import re
import subprocess

from h3studio.scripts import h3s_modes as MODES
from h3studio.scripts.h3s_i18n import N_, _

MAX_LIBRARY = 300

MP_VALUES = ["0.2", "0.3", "0.4", "0.6", "0.8"]
MP_NOTES = {"0.2": N_("小さめ・速い"), "0.4": N_("標準"), "0.6": N_("きれい")}
SEC_CHOICES = ["5", "6", "8", "10", "12", "15"]
MODE_TIME = {"normal": 1.0, "fast": 0.35, "fastest": 0.15}   # ふつうに比べた時間（1本目の見込み）
MODE_NOTE = N_("写真向けです。絵（イラスト）の画像は写真のように変わることがあります。")
COUNT_CHOICES = ["1", "2", "3", "4", "5", "6", "8", "10"]
SORT_KEYS = ["new", "old", "used", "rate", "text"]
SORT_LABELS = {"new": N_("新しい順"), "old": N_("古い順"), "used": N_("よく使う順"),
               "rate": N_("○率順"), "text": N_("文字順")}


def choice_label(value, notes):
    """'0.4' → '0.4 (標準)'（説明は今の言語）。説明の無い値はそのまま。"""
    note = notes.get(value)
    return f"{value} ({_(note)})" if note else value


def mp_choices():
    return [choice_label(v, MP_NOTES) for v in MP_VALUES]


def mode_choices():
    return [_(MODES.MODE_LABELS[m]) for m in MODES.MODE_VALUES]


def mode_of_label(label):
    """表示名（今の言語）→ "normal" / "fast" / "fastest"。分からなければ normal。"""
    for m in MODES.MODE_VALUES:
        if label == _(MODES.MODE_LABELS[m]):
            return m
    return "normal"


def sort_labels():
    return [_(SORT_LABELS[k]) for k in SORT_KEYS]


def text_width(s):
    """表示の幅（文字数）。全角・ハングルなどの幅広い文字は2文字分に数える。"""
    return sum(2 if ord(c) > 0x2E80 else 1 for c in s)


def combo_width(values, minimum=12):
    """プルダウンの幅。今の言語で一番長い項目が入る広さ。"""
    return max(minimum, max((text_width(v) for v in values), default=0) + 2)


def sort_key_of(label):
    labels = sort_labels()
    return SORT_KEYS[labels.index(label)] if label in labels else "new"


NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}

# 実測: 0.4MP / 5秒 / 20ステップ で約4分。ここから比例で初回の目安を出す
BASE_SECONDS = 4 * 60
FIRST_LOAD_SECONDS = 10 * 60   # アプリを開いて最初の1本は、モデルの読み込み（置き場所しだいで数分〜20分）を足す

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
THUMB = 108          # サムネイルの一辺
THUMB_AREA = 172     # 見出し・評価の分も含めた表示領域の高さ
MAX_THUMBS = 80      # 多すぎるフォルダでは先頭だけ出す

BG_IDLE = "#fafafa"    # ふつう
BG_ACTIVE = "#ff9800"  # 今つくっている1枚（オレンジ）
BG_DONE = "#c8e6c9"    # 済み（うすい緑）
BG_FAILED = "#ffcdd2"  # 飛ばした・失敗（うすい赤）

RE_JOB_SIMPLE = re.compile(r"^\[(\d+)/(\d+)\]")
