"""フォルダ名・記録の書き方（英語）と、昔の日本語の名前の読み取り。"""
from h3studio.scripts import h3s_names as NM


def test_existing_or_new_prefers_new(tmp_path):
    assert NM.existing_or_new(str(tmp_path), "videos", "動画") == str(tmp_path / "videos")
    (tmp_path / "動画").mkdir()
    assert NM.existing_or_new(str(tmp_path), "videos", "動画") == str(tmp_path / "動画")
    (tmp_path / "videos").mkdir()
    assert NM.existing_or_new(str(tmp_path), "videos", "動画") == str(tmp_path / "videos")


def test_results_and_marks_accept_old_japanese():
    assert NM.is_ok("ok") and NM.is_ok("成功")
    assert not NM.is_ok("failed") and not NM.is_ok("失敗")
    assert NM.is_chain("chain") and NM.is_chain("前の動画から")
    assert not NM.is_chain("image") and not NM.is_chain("画像")


def test_header_is_english_and_same_width():
    assert len(NM.LOG_HEADER) == 13
    assert all(h.isascii() for h in NM.LOG_HEADER)


def test_prefix_tuples_contain_both():
    assert NM.CHAIN_PREFIXES == ("_chain_", "_つなぎ_")
    assert NM.JOINED_PREFIXES == ("_joined_", "_連結_")
    assert NM.PASTE_PREFIXES == ("pasted_", "貼り付け_")


def test_split_marker():
    assert NM.split_marker("[TOTAL] 3") == ("TOTAL", "3")
    assert NM.split_marker("[DONE] 4.1") == ("DONE", "4.1")
    assert NM.split_marker("[SKIPPED]") == ("SKIPPED", "")
    assert NM.split_marker("[WORKING]   a.png 生成中… 0分03秒") == ("WORKING", "  a.png 生成中… 0分03秒")
    assert NM.split_marker("[1/2] a.png  seed=1") == (None, "[1/2] a.png  seed=1")
    assert NM.split_marker("[TOTALLY] x") == (None, "[TOTALLY] x")
    assert "WORKING" not in NM.HIDDEN_MARKERS and "JOB" in NM.HIDDEN_MARKERS


def test_split_marker_with_leading_carriage_return():
    # 経過の行は "\r" から始まる。改行の読み替えが無い読み方でも目印として扱う
    assert NM.split_marker("\r[WORKING]   a.png 生成中… 0分03秒") == ("WORKING", "  a.png 生成中… 0分03秒")
