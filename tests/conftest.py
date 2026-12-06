import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


# --- Tk の初期化が時々失敗するのを吸収する -------------------------------------
# Windows の Python 3.10 では tk.Tk() を何度も作ると、Tcl が init.tcl / tk.tcl / auto.tcl を
# 読む瞬間に「couldn't read file ...: No error」で失敗することが時々ある（ファイルは在り、
# 直後には読める＝一時的な読み取り失敗）。この失敗は Tk の生成の途中で起きるので、
# テストの中身（表示や設定の確認）には影響しない。生成だけをやり直す。
import re  # noqa: E402
import time  # noqa: E402
import tkinter  # noqa: E402

import pytest  # noqa: E402

# 一時的な失敗として実際に見た形（再試行で成功した）だけを対象にする:
#   couldn't read file ".../tcl/tcl8.6/init.tcl": No error
#   couldn't read file ".../tcl/tcl8.6/auto.tcl": no such file or directory
#   invalid command name "tcl_findLibrary"   （init.tcl の読み込み失敗の後で出る形）
# （tk.tcl の読み取りも同じ形。"Can't find a usable init.tcl ..." はこの行を包んだ形）
# どちらもファイルは在って直後に読めたので一時的と判断。Tcl が本当に無い等は別のメッセージ
# なので、すぐそのまま送出する。
_TK_TRANSIENT = re.compile(
    r"couldn't read file \"[^\"]*/(?:tcl|tk)8\.6/[^\"]*\.tcl\": "
    r"(?:No error|no such file or directory)"
    r"|invalid command name \"tcl_findLibrary\"")


@pytest.fixture(autouse=True, scope="session")
def _tk_init_retry():
    original = tkinter.Tk.__init__

    def init_with_retry(self, *args, **kwargs):
        for attempt in range(8):
            try:
                return original(self, *args, **kwargs)
            except tkinter.TclError as e:
                if attempt == 7 or not _TK_TRANSIENT.search(str(e)):
                    raise
                # 途中まで作られた解釈器が残らないようにする
                half = getattr(self, "tk", None)
                if half is not None:
                    try:
                        half.call("destroy", ".")
                    except Exception:
                        pass
                    self.tk = None
                time.sleep(0.2 * (attempt + 1))

    tkinter.Tk.__init__ = init_with_retry
    yield
    tkinter.Tk.__init__ = original


@pytest.fixture(autouse=True)
def _language_ja(tmp_path_factory, monkeypatch):
    from h3studio.scripts import h3s_i18n
    monkeypatch.setenv("APPDATA", str(tmp_path_factory.mktemp("appdata")))
    monkeypatch.delenv("H3S_LANG", raising=False)
    h3s_i18n.set_language("ja")
    yield
    h3s_i18n.set_language("ja")
