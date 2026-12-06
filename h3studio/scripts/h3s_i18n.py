"""画面と生成処理の文言を、選んだ言語で出す（gettext 風）。

日本語の文言をそのまま見出しにして、h3s_locales の辞書から訳を引く。
tkinter にも h3studio の他の部品にも依存しない（ComfyUI 付属の Python で単独でも動く）。
"""
import ctypes
import os
from string import Formatter

# 言語のコードと、その言語での自分の名前（メニューにそのまま出す）
LANGUAGES = [("ja", "日本語"), ("en", "English"), ("zh-CN", "简体中文"), ("ko", "한국어")]  # i18n-ok
DEFAULT = "ja"
FONT_FAMILIES = {"ja": "Yu Gothic UI", "en": "Segoe UI",
                 "zh-CN": "Microsoft YaHei UI", "ko": "Malgun Gothic"}
LOCALE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "h3s_locales")
_PRIMARY = {0x11: "ja", 0x04: "zh-CN", 0x12: "ko"}   # Windows の言語番号の下10ビット

_lang = DEFAULT
_cache = {}


def normalize(code):
    """'zh-TW'・'EN-us' なども4つのどれかにする。分からなければ None。"""
    if not code:
        return None
    c = str(code).strip().replace("_", "-").lower()
    for head, lang in (("ja", "ja"), ("zh", "zh-CN"), ("ko", "ko"), ("en", "en")):
        if c.startswith(head):
            return lang
    return None


def set_language(code):
    global _lang
    _lang = normalize(code) or DEFAULT
    return _lang


def current_language():
    return _lang


def init_from_env():
    """生成スクリプト用。画面から渡された H3S_LANG に合わせる（無ければ日本語）。"""
    return set_language(os.environ.get("H3S_LANG") or DEFAULT)


def load_messages(code):
    """辞書ファイルを読む。無い・壊れているときは空の辞書（落ちない）。"""
    if code == DEFAULT:
        return {}
    if code not in _cache:
        path = os.path.join(LOCALE_DIR, code.replace("-", "_") + ".py")
        ns = {}
        try:
            with open(path, encoding="utf-8") as f:
                exec(compile(f.read(), path, "exec"), ns)
            msgs = ns.get("MESSAGES", {})
        except (OSError, SyntaxError):
            msgs = {}
        _cache[code] = msgs if isinstance(msgs, dict) else {}
    return _cache[code]


def _(text, **kw):
    """text（日本語）を今の言語にする。kw があれば {名前} に差し込む。"""
    msg = text
    if _lang != DEFAULT:
        msg = load_messages(_lang).get(text) or load_messages("en").get(text) or text
    if not kw:
        return msg
    try:
        return msg.format(**kw)
    except (KeyError, IndexError, ValueError):
        return text.format(**kw)


def N_(text):
    """訳す印だけ付ける（読み込み時に決まる定数用。表示するときに _() を通す）。"""
    return text


def placeholders(text):
    return {field.split(".")[0].split("[")[0]
            for lit, field, spec, conv in Formatter().parse(text) if field}


def language_from_langid(langid):
    return _PRIMARY.get(int(langid) & 0x3FF, "en")


def detect_windows_language():
    try:
        return language_from_langid(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    except Exception:
        return "en"


def read_language_file(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return normalize(f.read())
    except OSError:
        return None


def write_language_file(path, code):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(normalize(code) or DEFAULT)


def choose_language(path, detect=detect_windows_language):
    """保存した言語があればそれ、無ければ Windows の表示言語。"""
    return read_language_file(path) or detect()
