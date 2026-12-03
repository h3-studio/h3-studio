"""配布物に書いてはいけない文字列を探す。

公開するリポジトリなので、個人の名前や場所そのものはここに書かない（形だけで探す）。
自分の名前などを足して確かめたいときは、git に入れない tests/_private_banned.txt に
1行1語で書く（# で始まる行は飛ばす）。
"""
import os
import re

PRIVATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_private_banned.txt")

USER_FOLDER = re.compile(r"[A-Za-z]:\\+Users\\+", re.IGNORECASE)     # 誰かのユーザーフォルダ
ANY_DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:\\")                   # どこかのドライブの絶対パス
OTHER_DRIVE = re.compile(r"(?<![A-Za-z])[D-Zd-z]:\\+\w")             # C: 以外のドライブの中の場所
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")      # メールアドレスの形


def private_words():
    try:
        with open(PRIVATE_FILE, encoding="utf-8-sig") as f:
            return [w.strip() for w in f if w.strip() and not w.lstrip().startswith("#")]
    except FileNotFoundError:
        return []


def find_banned(src, words=(), patterns=(USER_FOLDER, EMAIL)):
    """src に含まれてはいけないものの一覧（空なら問題なし）。

    words は大文字小文字をそのまま比べる。tests/_private_banned.txt の言葉は大文字小文字を無視する。
    """
    hits = [w for w in words if w in src]
    low = src.lower()
    hits += [w for w in private_words() if w.lower() in low]
    hits += [m.group(0) for p in patterns for m in p.finditer(src)]
    return hits
