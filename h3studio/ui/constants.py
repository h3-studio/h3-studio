"""画面の選択肢・色・生成処理の出力を読むための正規表現。"""
import os
import re
import subprocess

MAX_LIBRARY = 300
INSIDE_NAME = "動画"   # 画像フォルダの中に作る保存用フォルダの名前

MP_CHOICES = ["0.2 (小さめ・速い)", "0.3", "0.4 (標準)", "0.6 (きれい)", "0.8"]
SEC_CHOICES = ["5", "6", "8", "10", "12", "15"]
STEP_CHOICES = ["12 (試作)", "15", "20 (標準)", "25"]
COUNT_CHOICES = ["1", "2", "3", "4", "5", "6", "8", "10"]
SORT_CHOICES = ["新しい順", "古い順", "よく使う順", "○率順", "文字順"]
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

RE_TOTAL = re.compile(r"作る動画 (\d+) 本")
RE_JOB = re.compile(r"^\[(\d+)/(\d+)\]\s+(.+?)(?:\s+\(\d+/\d+\))?"
                    r"(?:\s+\(案\d+/\d+\))?\s+seed=")
RE_JOB_SIMPLE = re.compile(r"^\[(\d+)/(\d+)\]")
RE_DONE = re.compile(r"完了 ([\d.]+)分")
RE_SKIP_DONE = re.compile(r"この1本は飛ばしました")
