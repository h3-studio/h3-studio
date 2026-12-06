"""フォルダ名・ファイル名・batch_log.csv の書き方。言語に関係なく英語で作り、昔の日本語の名前も読む。

生成スクリプトと画面の両方が使う（ComfyUI 付属の Python で単独でも動く）。
"""
import os
import re

VIDEOS_DIR = "videos"                      # 画像フォルダの中に作る保存用フォルダ
LEGACY_VIDEOS_DIR = "動画"  # i18n-ok
MERGED_DIR = "merged"                      # つないだ動画をまとめたものの置き場所
LEGACY_MERGED_DIR = "まとめ"  # i18n-ok
CHAIN_PREFIX = "_chain_"                   # まとめた動画の名前の頭
CHAIN_PREFIXES = (CHAIN_PREFIX, "_つなぎ_")  # i18n-ok
JOINED_PREFIX = "_joined_"                 # 「動画を繋げる」で出来た動画の名前の頭
JOINED_PREFIXES = (JOINED_PREFIX, "_連結_")  # i18n-ok
PASTE_PREFIX = "pasted_"                   # 貼り付けた画像の名前の頭
PASTE_PREFIXES = (PASTE_PREFIX, "貼り付け_")  # i18n-ok
PASTE_ROOT_DIR = "pasted_images"           # ホームの data の中の、貼り付け用フォルダ
LEGACY_PASTE_ROOT_DIR = "貼り付け画像"  # i18n-ok
OUT_ROOT_DIR = "output"                    # ホームの中の既定の保存先
LEGACY_OUT_ROOT_DIR = "出力"  # i18n-ok
HOME_DIR_SUGGEST = "H3VideoStudio"         # 準備画面で最初に出す置き場所の名前
TRIAL_DIR = "trial"                        # 準備の最後に試しの1本を作るフォルダ


def existing_or_new(parent, new, legacy):
    """parent の中の new を返す。new が無く昔の legacy があれば、そちらを使い続ける。"""
    n = os.path.join(parent, new)
    old = os.path.join(parent, legacy)
    if not os.path.isdir(n) and os.path.isdir(old):
        return old
    return n


LOG_NAME = "batch_log.csv"
# 列の順番は昔の日本語の見出しと同じ（読むときは列の番号で読む）
LOG_HEADER = ["time", "image", "prompt_no", "prompt", "seed", "prompt_source", "result",
              "seconds", "output_or_error", "set", "start_from", "image_folder", "suffix"]
RESULT_OK = "ok"
RESULT_FAILED = "failed"
RESULT_SUBMIT_FAILED = "submit_failed"
RESULT_INTERRUPTED = "interrupted"
RESULT_SKIPPED = "skipped"
_OK_VALUES = (RESULT_OK, "成功")  # i18n-ok
START_CHAIN = "chain"                      # 前の動画の最後の場面から作った
START_IMAGE = "image"                      # 画像から作った
_CHAIN_VALUES = (START_CHAIN, "前の動画から")  # i18n-ok
SRC_IMAGE_LIST = "image.prompts.txt"
SRC_IMAGE_TXT = "image.txt"
SRC_FOLDER_LIST = "prompts.txt"
SRC_FOLDER_TXT = "prompt.txt"
SRC_COMMON = "common"


def is_ok(result):
    return result in _OK_VALUES


def is_chain(mark):
    return mark in _CHAIN_VALUES


# ---------- 生成スクリプト → 画面 の目印（人向けの行とは別に出す。画面は目印だけで動く） ----------
_MARKER = re.compile(r"^\[(TOTAL|DONE|SKIPPED|FAILED|WORKING|ACTIVE|JOB|CHAIN_DIR)\](?: (.*))?$")
HIDDEN_MARKERS = frozenset({"TOTAL", "DONE", "SKIPPED", "FAILED", "ACTIVE", "JOB", "CHAIN_DIR"})


def split_marker(line):
    """'[TOTAL] 3' → ('TOTAL', '3')。目印でなければ (None, line)。行頭の復帰文字（\\r）は無視する。"""
    m = _MARKER.match(line.lstrip("\r"))
    if not m:
        return None, line
    return m.group(1), m.group(2) or ""
