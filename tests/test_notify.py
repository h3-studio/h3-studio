import base64
import re

from h3studio import notify


def _decoded_xml(script):
    m = re.search(r"FromBase64String\('([A-Za-z0-9+/=]+)'\)", script)
    assert m, "base64 literal not found"
    return base64.b64decode(m.group(1)).decode("utf-8")


def test_toast_script_escapes():
    s = notify.toast_script("H3 動画スタジオ", "完成 <3> 本 & 'テスト'")
    xml = _decoded_xml(s)
    assert "&lt;3&gt;" in xml and "&amp;" in xml
    assert "'テスト'" in xml
    assert "H3 動画スタジオ" in xml
    assert "ToastNotificationManager" in s


def test_toast_script_neutralizes_typographic_quotes():
    evil = "’; Remove-Item C:\\x; ‘ ‚ ‛ ' ` $(calc) $env:X"
    plain = notify.toast_script("plain title", "plain body")
    s = notify.toast_script(evil, "本文 ’ ‘ ` $")
    # タイトル・本文由来の文字が生のまま埋まらない（typographic 引用符・バッククォートは一切出ない）
    for ch in "’‘‚‛`":
        assert ch not in s, repr(ch)
    # ' と $ は固定の雛形にしか現れない（入力分は増えない）
    assert s.count("'") == plain.count("'")
    assert s.count("$") == plain.count("$")
    # 中身は base64 経由で正しく届く
    xml = _decoded_xml(s)
    assert "’; Remove-Item C:\\x; ‘ ‚ ‛ ' ` $(calc) $env:X" in xml


def test_notify_calls_powershell_and_beep():
    calls, beeps = [], []
    notify.notify("題", "本文", popen=lambda cmd, **k: calls.append(cmd), beep=lambda: beeps.append(1))
    assert calls and calls[0][0].lower().endswith("powershell.exe")
    assert "-Command" in calls[0]
    assert beeps == [1]


def test_notify_never_raises():
    def boom(*a, **k):
        raise OSError("no powershell")
    notify.notify("題", "本文", popen=boom, beep=lambda: None)
