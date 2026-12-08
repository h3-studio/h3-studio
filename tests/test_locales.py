"""辞書の抜け・差し込み名の食い違い・使っていない訳・訳し忘れの日本語を見つける。"""
import ast
import glob
import os
import re

import pytest

from banned import EMAIL, USER_FOLDER, find_banned
from h3studio.scripts import h3s_i18n as I

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCALE_DIR = os.path.join(ROOT, "h3studio", "scripts", "h3s_locales")
TARGETS = ("en", "zh-CN", "ko")
JA = re.compile(r"[぀-ヿ㐀-䶿一-鿿]")
KANA = re.compile(r"[぀-ヿ]")

# 訳し忘れの日本語を探すファイル。文言を _() に通し終えたタスクがここに足す（最後は全部）
CHECKED_FILES = [
    "h3studio/scripts/h3s_i18n.py",
    "h3studio/scripts/batch_i2v.py",
    "h3studio/scripts/join_videos.py",
    "h3studio/scripts/h3s_names.py",
    "h3studio/scripts/h3s_modes.py",
    "h3studio/scripts/prompt_wrap.py",
    "h3studio/__init__.py",
    "main.py",
    "h3studio/ui/setup_window.py",
    "h3studio/installer.py",
    "h3studio/downloads.py",
    "h3studio/hardware.py",
    "h3studio/comfy_server.py",
    "h3studio/paths.py",
    "h3studio/util.py",
    "h3studio/translate.py",
    "h3studio/notify.py",
    "h3studio/runtime.py",
    "h3studio/ui/fonts.py",
    "h3studio/ui/app.py",
    "h3studio/ui/constants.py",
    "h3studio/ui/prompt_boxes.py",
    "h3studio/ui/mixin_folder.py",
    "h3studio/ui/mixin_output.py",
    "h3studio/ui/mixin_prompts.py",
    "h3studio/ui/mixin_ratings.py",
    "h3studio/ui/mixin_run.py",
    "h3studio/ui/__init__.py",
    "h3studio/scripts/__init__.py",
]


def sources():
    files = glob.glob(os.path.join(ROOT, "h3studio", "**", "*.py"), recursive=True)
    files.append(os.path.join(ROOT, "main.py"))
    return sorted(f for f in files if os.sep + "h3s_locales" + os.sep not in f)


def rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def calls(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in ("_", "N_") and node.args:
            yield node


def collect_keys():
    keys = {}
    for f in sources():
        tree = ast.parse(open(f, encoding="utf-8").read())
        for node in calls(tree):
            a = node.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                keys.setdefault(a.value, []).append(f"{rel(f)}:{node.lineno}")
    return keys


def messages(code):
    I._cache.pop(code, None)
    return I.load_messages(code)


@pytest.mark.parametrize("code", TARGETS)
def test_every_key_is_translated(code):
    msgs = messages(code)
    missing = [f"{k!r} ({v[0]})" for k, v in collect_keys().items() if not msgs.get(k)]
    assert missing == []


@pytest.mark.parametrize("code", TARGETS)
def test_placeholders_match(code):
    msgs = messages(code)
    bad = [k for k in collect_keys() if k in msgs and I.placeholders(k) != I.placeholders(msgs[k])]
    assert bad == []


@pytest.mark.parametrize("code", TARGETS)
def test_no_unused_entries(code):
    extra = sorted(set(messages(code)) - set(collect_keys()))
    assert extra == []


@pytest.mark.parametrize("code", TARGETS)
def test_translations_look_like_the_language(code):
    msgs = messages(code)
    pat = JA if code == "en" else KANA          # 中国語・韓国語に漢字は混ざりうるが、かなは無い
    bad = [k for k, v in msgs.items() if pat.search(v)]
    assert bad == []


def test_locale_files_have_no_personal_strings():
    for f in glob.glob(os.path.join(LOCALE_DIR, "*.py")):
        assert find_banned(open(f, encoding="utf-8").read(),
                           patterns=(USER_FOLDER, EMAIL)) == [], f


def test_first_argument_is_never_an_fstring():
    bad = []
    for f in sources():
        for node in calls(ast.parse(open(f, encoding="utf-8").read())):
            if not isinstance(node.args[0], ast.Constant):
                if isinstance(node.args[0], ast.JoinedStr):
                    bad.append(f"{rel(f)}:{node.lineno}")
    assert bad == []


def test_underscore_is_never_rebound():
    """_ を変数に使うと、その関数の中で _() が使えなくなる。"""
    bad = []
    for f in sources():
        tree = ast.parse(open(f, encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "_" and isinstance(node.ctx, ast.Store):
                bad.append(f"{rel(f)}:{node.lineno}")
            if isinstance(node, ast.arg) and node.arg == "_":
                bad.append(f"{rel(f)}:{node.lineno}")
    assert bad == []


def untranslated(path):
    src = open(path, encoding="utf-8").read()
    lines = src.splitlines()
    tree = ast.parse(src)
    ok = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                and node.body and isinstance(node.body[0], ast.Expr) \
                and isinstance(node.body[0].value, ast.Constant):
            ok.add(id(node.body[0].value))
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ("_", "N_") and node.args:
                ok.add(id(node.args[0]))
            for kw in node.keywords:
                if kw.arg == "help":
                    ok.update(id(n) for n in ast.walk(kw.value))
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and JA.search(node.value) and id(node) not in ok:
            span = lines[node.lineno - 1:node.end_lineno]
            if not any("i18n-ok" in ln for ln in span):
                hits.append(f"{rel(path)}:{node.lineno}: {node.value[:40]!r}")
    return hits


@pytest.mark.parametrize("name", CHECKED_FILES)
def test_no_untranslated_japanese(name):
    assert untranslated(os.path.join(ROOT, name)) == []


def test_every_source_file_is_checked():
    assert sorted(rel(f) for f in sources()) == sorted(CHECKED_FILES)


@pytest.mark.parametrize("name", ["en", "zh_CN", "ko"])
def test_no_duplicate_keys_in_locale_files(name):
    tree = ast.parse(open(os.path.join(LOCALE_DIR, name + ".py"), encoding="utf-8").read())
    seen, dup = set(), []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k in node.keys:
                if isinstance(k, ast.Constant):
                    if k.value in seen:
                        dup.append(k.value)
                    seen.add(k.value)
    assert dup == []
