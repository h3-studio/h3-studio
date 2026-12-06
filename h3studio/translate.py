"""英語以外のプロンプトを英語にする（インターネットの無料翻訳を使う）。

tkinter にも h3studio の他の部品にも依存しない。通信は fetch で差し替えられる。
"""
import json
import os
import re
import urllib.parse
import urllib.request

from h3studio.scripts.h3s_i18n import _

HANGUL = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]")
KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
CACHE_MAX = 500                                            # 覚えておく訳の最大件数


class TranslateError(Exception):
    """どの窓口でも訳せなかった。"""


def needs_translation(text):
    """英語以外の文字（かな・漢字・ハングル・アクセント付きの文字など）を含むか。記号は数えない。"""
    return any(ch.isalpha() and ord(ch) > 127 for ch in text)


def detect_source(line):
    """行の元の言語。ハングル→ko、かな→ja、漢字だけ→zh-CN、それ以外→auto。"""
    if HANGUL.search(line):
        return "ko"
    if KANA.search(line):
        return "ja"
    if HAN.search(line):
        return "zh-CN"
    return "auto"


def fetch_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def one_line(text):
    """訳の中の改行や続いた空白を1つの空白にする（prompts.txt は1行に1つのプロンプト）。"""
    return " ".join(text.split())


def translate_line(line, source="auto", target="en", fetch=fetch_json, fallback_source=None):
    """1行を訳して1行で返す。窓口が混んでいるときのために3通り用意して順に試す。"""
    return one_line(_translate_line(line, source, target, fetch, fallback_source))


def _translate_line(line, source, target, fetch, fallback_source=None):
    q = urllib.parse.quote(line)
    errors = []

    # (1) Chrome拡張が使う窓口。いちばん安定している
    try:
        d = fetch("https://clients5.google.com/translate_a/t"
                  f"?client=dict-chrome-ex&sl={source}&tl={target}&q={q}")
        if isinstance(d, list) and d:
            first = d[0]
            if isinstance(first, str):
                return first
            if isinstance(first, list) and first and isinstance(first[0], str):
                return first[0]          # 自動判定のときは ["訳文","言語"] で返る
    except Exception as e:
        errors.append(f"google1: {e}")

    # (2) ウェブ版の窓口
    try:
        d = fetch("https://translate.googleapis.com/translate_a/single"
                  f"?client=gtx&dt=t&sl={source}&tl={target}&q={q}")
        return "".join(p[0] for p in d[0] if p and p[0])
    except Exception as e:
        errors.append(f"google2: {e}")

    # (3) それでも駄目なときの予備（別サービス）
    try:
        sl = source if source != "auto" else fallback_source
        if not sl or sl == "en":
            raise ValueError(_("元の言語が分かりません"))
        d = fetch("https://api.mymemory.translated.net/get"
                  f"?q={q}&langpair={sl}|{target}")
        got = (d.get("responseData") or {}).get("translatedText")
        status = str(d.get("responseStatus", ""))
        # 回数制限などのときは、200 以外か「MYMEMORY WARNING」で始まる文が訳の代わりに返る
        if status != "200":
            errors.append(("mymemory: " + _("状態 {status} {detail}", status=status or _("不明"),
                                          detail=d.get("responseDetails", ""))).strip())
        elif not got or got.lstrip().upper().startswith("MYMEMORY WARNING"):
            errors.append("mymemory: " + (got or _("訳がありません"))[:80])
        else:
            return got
    except Exception as e:
        errors.append(f"mymemory: {e}")

    raise TranslateError(" / ".join(errors) or _("翻訳できませんでした"))


def _load_cache(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            return {k: v for k, v in d.items() if isinstance(k, str) and isinstance(v, str)}
    except Exception:
        pass
    return {}


def _save_cache(path, cache):
    try:
        while len(cache) > CACHE_MAX:           # 古いものから捨てる（dict は入れた順）
            cache.pop(next(iter(cache)))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception:
        pass                                    # 覚えられなくても訳すことは止めない


def cached_english(text, cache_path=None):
    """通信せず、覚えてある英語だけを返す。英語以外を含まなければ text 自身、覚えが無ければ None。"""
    if not needs_translation(text):
        return text
    if not cache_path:
        return None
    return _load_cache(cache_path).get(text)


def to_english(text, cache_path=None, fetch=fetch_json, fallback_source=None):
    """英語以外を含む文を英語にする。含まなければそのまま返し、通信もしない。

    1行ずつ元の言語を見て訳し、行の対応を崩さない（空行・英語の行はそのまま）。
    """
    if not needs_translation(text):
        return text
    cache = _load_cache(cache_path) if cache_path else {}
    if text in cache:
        return cache[text]
    out = [translate_line(line, detect_source(line), "en", fetch, fallback_source)
           if line.strip() and needs_translation(line) else line
           for line in text.splitlines()]
    result = "\n".join(out)
    if cache_path:
        cache.pop(text, None)
        cache[text] = result                    # 末尾＝いちばん新しい
        _save_cache(cache_path, cache)
    return result
