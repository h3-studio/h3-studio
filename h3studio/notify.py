"""終わったことを Windows の通知と音で知らせる（設定不要・失敗しても動きは止めない）。"""
import base64
import os
import subprocess
from xml.sax.saxutils import escape

APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def toast_script(title, body):
    xml = (f"<toast><visual><binding template='ToastGeneric'><text>{escape(title)}</text>"
           f"<text>{escape(body)}</text></binding></visual></toast>")
    # ユーザー文字列を PowerShell の文字列リテラルに埋め込まない（’ ‘ などで抜けられるため）。
    # XML は base64(UTF-8) にして渡す。base64 は A-Za-z0-9+/= だけなので引用符を壊せない。
    b64 = base64.b64encode(xml.encode("utf-8")).decode("ascii")
    return (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
        "ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, "
        "ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')));"
        "$t = New-Object Windows.UI.Notifications.ToastNotification $x;"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_ID}').Show($t)"
    )


def _beep():
    import winsound
    winsound.MessageBeep(winsound.MB_ICONASTERISK)


def notify(title, body, popen=subprocess.Popen, beep=None):
    try:
        (beep or _beep)()
    except Exception:
        pass
    ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                      "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    try:
        popen([ps, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
               "-Command", toast_script(title, body)],
              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except Exception:
        pass
