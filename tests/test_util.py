from h3studio import APP_NAME, VERSION
from h3studio.util import first_number, fmt_mmss, frame_count, natural_key, PROMPT_NUMBERING


def test_app_name():
    assert APP_NAME == "H3 動画スタジオ"
    assert VERSION == "1.1.0"


def test_frame_count_snaps_to_17k_plus_5():
    assert frame_count(5) == 124
    assert frame_count(15) == 362
    assert frame_count("5") == 124


def test_first_number():
    assert first_number("0.4 (標準)") == "0.4"


def test_natural_key_orders_numbers():
    assert sorted(["img10", "img2", "img1"], key=natural_key) == ["img1", "img2", "img10"]


def test_fmt_mmss():
    assert fmt_mmss(59) == "59秒"
    assert fmt_mmss(61) == "1分01秒"
    assert fmt_mmss(3725) == "1時間2分"


def test_prompt_numbering_strips_list_marks():
    assert PROMPT_NUMBERING.sub("", "1、海辺") == "海辺"
    assert PROMPT_NUMBERING.sub("", "- 山") == "山"


def test_fmt_mmss_in_english():
    from h3studio.scripts import h3s_i18n as I
    I.set_language("en")
    assert fmt_mmss(3725) == "1h 2m"
    assert fmt_mmss(125) == "2m 05s"
    assert fmt_mmss(9) == "9s"
