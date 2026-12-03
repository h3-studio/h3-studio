"""配布物の検査に使う形（banned.py）が、ちゃんと見つけるか。"""
import banned as B


def test_generic_patterns_find_personal_shapes():
    assert B.find_banned(r'p = r"C:\Users\someone\x"') != []
    assert B.find_banned('p = "D:\\Users\\a"') != []
    assert B.find_banned("mail = 'someone@example.co.jp'") != []
    assert B.find_banned(r'x = r"E:\work"', patterns=(B.OTHER_DRIVE,)) != []
    assert B.find_banned(r'x = r"C:\Windows"', patterns=(B.OTHER_DRIVE,)) == []
    assert B.find_banned(r'x = r"C:\Windows"', patterns=(B.ANY_DRIVE,)) != []
    assert B.find_banned("print('ok')") == []


def test_private_words_are_read_only_from_the_ignored_file(tmp_path, monkeypatch):
    f = tmp_path / "_private_banned.txt"
    monkeypatch.setattr(B, "PRIVATE_FILE", str(f))
    assert B.private_words() == []
    f.write_text("# メモ\nSecretWord\n\n", encoding="utf-8")
    assert B.private_words() == ["SecretWord"]
    assert B.find_banned("a secretword here") == ["SecretWord"]
