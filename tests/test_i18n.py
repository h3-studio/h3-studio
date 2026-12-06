"""文言の仕組み（h3s_i18n）の確認。"""
import os

import pytest

from h3studio.scripts import h3s_i18n as I


@pytest.fixture
def fake_locales(tmp_path, monkeypatch):
    d = tmp_path / "loc"
    d.mkdir()
    (d / "en.py").write_text('MESSAGES = {"こんにちは": "Hello", "{n} 本": "{n} clips"}\n',
                             encoding="utf-8")
    (d / "ko.py").write_text('MESSAGES = {"こんにちは": "안녕하세요"}\n', encoding="utf-8")
    monkeypatch.setattr(I, "LOCALE_DIR", str(d))
    I._cache.clear()
    yield d
    I._cache.clear()


def test_japanese_is_the_key_itself(fake_locales):
    I.set_language("ja")
    assert I._("こんにちは") == "こんにちは"
    assert I._("{n} 本", n=3) == "3 本"


def test_lookup_and_fallback_order(fake_locales):
    I.set_language("ko")
    assert I._("こんにちは") == "안녕하세요"
    assert I._("{n} 本", n=2) == "2 clips"          # ko に無ければ英語
    assert I._("ない文言") == "ない文言"              # どこにも無ければ日本語
    I.set_language("zh-CN")                          # 辞書ファイルが無い言語でも落ちない
    assert I._("こんにちは") == "Hello"


def test_bad_translation_falls_back_to_japanese_format(fake_locales):
    (fake_locales / "en.py").write_text('MESSAGES = {"{n} 本": "{count} clips"}\n',
                                        encoding="utf-8")
    I._cache.clear()
    I.set_language("en")
    assert I._("{n} 本", n=4) == "4 本"


def test_no_format_without_kwargs(fake_locales):
    I.set_language("ja")
    assert I._("{そのまま}") == "{そのまま}"


def test_normalize_and_set_language():
    assert I.normalize("zh-TW") == "zh-CN"
    assert I.normalize("zh_HK") == "zh-CN"
    assert I.normalize("EN-us") == "en"
    assert I.normalize("ko-KR") == "ko"
    assert I.normalize("fr") is None
    assert I.normalize("") is None
    assert I.set_language("fr") == "ja"
    assert I.set_language("en") == "en" and I.current_language() == "en"


def test_n_is_identity():
    assert I.N_("標準") == "標準"


def test_init_from_env(monkeypatch):
    monkeypatch.setenv("H3S_LANG", "ko")
    assert I.init_from_env() == "ko"
    monkeypatch.delenv("H3S_LANG")
    assert I.init_from_env() == "ja"


def test_langid_mapping():
    assert I.language_from_langid(0x0411) == "ja"
    assert I.language_from_langid(0x0804) == "zh-CN"
    assert I.language_from_langid(0x0404) == "zh-CN"      # 台湾も簡体で出す
    assert I.language_from_langid(0x0412) == "ko"
    assert I.language_from_langid(0x0409) == "en"
    assert I.language_from_langid(0x040C) == "en"         # フランス語 → 英語


def test_language_file_roundtrip(tmp_path):
    p = str(tmp_path / "sub" / "lang.txt")
    assert I.read_language_file(p) is None
    I.write_language_file(p, "zh-CN")
    assert I.read_language_file(p) == "zh-CN"
    assert I.choose_language(p, detect=lambda: "ko") == "zh-CN"
    os.remove(p)
    assert I.choose_language(p, detect=lambda: "ko") == "ko"


def test_language_file_with_garbage(tmp_path):
    p = tmp_path / "lang.txt"
    p.write_text("klingon", encoding="utf-8")
    assert I.read_language_file(str(p)) is None


def test_placeholders():
    assert I.placeholders("{n} 本・{name:>3}・{{x}}") == {"n", "name"}


def test_languages_and_fonts_cover_all_codes():
    codes = [c for c, name in I.LANGUAGES]
    assert codes == ["ja", "en", "zh-CN", "ko"]
    assert set(I.FONT_FAMILIES) == set(codes)
