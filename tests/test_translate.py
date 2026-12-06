"""翻訳。本物の窓口にはつながず、偽の fetch で試す。"""
import json

import pytest

from h3studio import translate as T
from h3studio.translate import cached_english, TranslateError, to_english, translate_line


def test_no_japanese_passes_through_without_fetch():
    def boom(url):
        raise AssertionError("通信してはいけない")
    assert to_english("A calm lake.", fetch=boom) == "A calm lake."
    assert not T.needs_translation("A calm lake.")


def test_falls_back_to_second_endpoint():
    urls = []

    def fetch(url):
        urls.append(url)
        if "clients5" in url:
            raise OSError("busy")
        return [[["calm lake", "静かな湖", None, None]]]
    assert translate_line("静かな湖", "ja", fetch=fetch) == "calm lake"
    assert len(urls) == 2


def test_all_endpoints_fail():
    def fetch(url):
        raise OSError("offline")
    with pytest.raises(TranslateError) as e:
        to_english("静かな湖", fetch=fetch)
    assert "google1" in str(e.value) and "mymemory" in str(e.value)


def test_multiline_keeps_alignment():
    def fetch(url):
        return ["EN"]
    assert to_english("一行目\n\n三行目", fetch=fetch) == "EN\n\nEN"


def test_cache_avoids_second_fetch(tmp_path):
    cp = str(tmp_path / "c.json")
    n = []

    def fetch(url):
        n.append(url)
        return ["lake"]
    assert to_english("湖", cache_path=cp, fetch=fetch) == "lake"

    def boom(url):
        raise AssertionError("2回目は通信しない")
    assert to_english("湖", cache_path=cp, fetch=boom) == "lake"
    assert json.load(open(cp, encoding="utf-8")) == {"湖": "lake"}


def test_cache_keeps_newest_500(tmp_path):
    cp = tmp_path / "c.json"
    json.dump({f"古{i}": "x" for i in range(500)}, open(cp, "w", encoding="utf-8"),
              ensure_ascii=False)
    assert to_english("新", cache_path=str(cp), fetch=lambda u: ["new"]) == "new"
    d = json.load(open(cp, encoding="utf-8"))
    assert len(d) == 500 and "古0" not in d and d["新"] == "new"


def test_broken_cache_file_still_translates(tmp_path):
    cp = tmp_path / "c.json"
    cp.write_text("{壊れている", encoding="utf-8")
    assert to_english("湖", cache_path=str(cp), fetch=lambda u: ["lake"]) == "lake"
    assert json.load(open(cp, encoding="utf-8")) == {"湖": "lake"}


def test_cached_english_never_touches_network(tmp_path):
    cp = str(tmp_path / "c.json")
    assert cached_english("A lake", cp) == "A lake"          # 日本語なし＝そのまま
    assert cached_english("湖", cp) is None                   # 覚えなし
    assert cached_english("湖", None) is None
    to_english("湖", cache_path=cp, fetch=lambda u: ["lake"])
    assert cached_english("湖", cp) == "lake"


def _google_down(url):
    if "mymemory" not in url:
        raise OSError("busy")


def test_mymemory_error_status_is_a_failure_and_not_cached(tmp_path):
    cp = tmp_path / "c.json"

    def fetch(url):
        _google_down(url)
        return {"responseStatus": 429, "responseDetails": "TOO MANY REQUESTS",
                "responseData": {"translatedText": "MYMEMORY WARNING: YOU USED ALL AVAILABLE "
                                                   "FREE TRANSLATIONS FOR TODAY."}}
    with pytest.raises(TranslateError, match="mymemory"):
        to_english("静かな湖", cache_path=str(cp), fetch=fetch)
    assert not cp.exists() or "静かな湖" not in json.load(open(cp, encoding="utf-8"))


def test_mymemory_warning_text_with_200_is_a_failure():
    def fetch(url):
        _google_down(url)
        return {"responseStatus": 200,
                "responseData": {"translatedText": "MYMEMORY WARNING: YOU USED ALL ..."}}
    with pytest.raises(TranslateError):
        translate_line("静かな湖", "ja", fetch=fetch)


def test_mymemory_good_answer_is_used():
    def fetch(url):
        _google_down(url)
        return {"responseStatus": 200, "responseData": {"translatedText": "A calm lake"}}
    assert translate_line("静かな湖", "ja", fetch=fetch) == "A calm lake"


def test_translation_is_flattened_to_one_line(tmp_path):
    cp = str(tmp_path / "c.json")
    assert to_english("静かな湖。風。", cache_path=cp,
                      fetch=lambda u: ["A calm lake.\nWind.\r\n  Birds."]) == "A calm lake. Wind. Birds."
    assert json.load(open(cp, encoding="utf-8")) == {"静かな湖。風。": "A calm lake. Wind. Birds."}


def test_detect_source_per_line():
    assert T.detect_source("赤い傘をさした人") == "ja"
    assert T.detect_source("红色的雨伞") == "zh-CN"
    assert T.detect_source("빨간 우산") == "ko"
    assert T.detect_source("un parapluie rouge") == "auto"


def test_needs_translation():
    assert T.needs_translation("빨간 우산") and T.needs_translation("赤い傘")
    assert T.needs_translation("café rouge")
    assert not T.needs_translation("A red umbrella — “quoted” … 3:2")


def test_each_line_uses_its_own_language_and_english_lines_are_not_sent():
    urls = []

    def fetch(url):
        urls.append(url)
        return ["X"]

    out = T.to_english("빨간 우산\nA cat.\n红色的雨伞", fetch=fetch)
    assert out == "X\nA cat.\nX"
    assert len(urls) == 2
    assert "sl=ko" in urls[0] and "sl=zh-CN" in urls[1]


def test_mymemory_uses_fallback_language_when_unknown():
    urls = []

    def fetch(url):
        urls.append(url)
        if "mymemory" in url:
            return {"responseStatus": 200, "responseData": {"translatedText": "red umbrella"}}
        raise OSError("混んでいます")

    assert T.translate_line("parapluie rouge", "auto", "en", fetch, fallback_source="ko") \
        == "red umbrella"
    assert "langpair=ko|en" in urls[-1]


def test_mymemory_is_skipped_without_a_source_language():
    def fetch(url):
        if "mymemory" in url:
            raise AssertionError("送ってはいけない")
        raise OSError("混んでいます")

    with pytest.raises(T.TranslateError):
        T.translate_line("parapluie rouge", "auto", "en", fetch, fallback_source=None)
