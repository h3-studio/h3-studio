import os
import socket
import subprocess
import sys
import textwrap

from h3studio.comfy_server import (COMFY_ARGS, LOCAL_OPENER, ComfyServer, child_env, close_job,
                                   find_free_port, is_in_job, kill_on_close_job, local_open)
from h3studio.paths import Home
from fake_http import FakeFiles

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FAKE_MAIN = textwrap.dedent('''
    import argparse, http.server, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    a, _ = ap.parse_known_args()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def do_GET(self):
            body = json.dumps({"system": {}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    http.server.HTTPServer(("127.0.0.1", a.port), H).serve_forever()
''')


def fake_home(tmp_path):
    h = Home(str(tmp_path))
    os.makedirs(h.comfy_dir)
    open(os.path.join(h.comfy_dir, "main.py"), "w", encoding="utf-8").write(FAKE_MAIN)
    h.ensure_dirs()
    return h


def test_find_free_port_skips_used():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    used = s.getsockname()[1]
    try:
        assert find_free_port(start=used, tries=5) != used
    finally:
        s.close()


def test_command(tmp_path):
    h = Home(str(tmp_path))
    srv = ComfyServer(h, port=9123)
    cmd = srv.command()
    assert cmd[0] == h.python
    assert cmd[1:3] == ["-s", os.path.join("ComfyUI", "main.py")]
    assert cmd[3:3 + len(COMFY_ARGS)] == COMFY_ARGS
    assert cmd[-2:] == ["--port", "9123"]
    assert "--disable-auto-launch" in cmd
    assert srv.url == "http://127.0.0.1:9123"


def test_child_env(tmp_path):
    h = Home(str(tmp_path))
    env = child_env(h, "http://127.0.0.1:9000")
    assert env["H3S_SERVER"] == "http://127.0.0.1:9000"
    assert env["H3S_COMFY_DIR"] == h.comfy_dir
    assert env["H3S_FFBIN"] == h.ffbin
    assert env["PYTHONUTF8"] == "1"


def test_start_wait_stop(tmp_path):
    h = fake_home(tmp_path)
    srv = ComfyServer(h, python=sys.executable, log_path=os.path.join(h.logs, "comfyui.log"))
    srv.start()
    try:
        assert srv.wait_ready(timeout=30, poll=0.2)
        assert srv.is_alive()
    finally:
        srv.stop()
    assert srv.exited()
    assert not srv.is_alive(timeout=0.5)


def test_wait_ready_false_when_process_dies(tmp_path):
    h = Home(str(tmp_path))
    os.makedirs(h.comfy_dir)
    open(os.path.join(h.comfy_dir, "main.py"), "w").write("raise SystemExit(3)")
    h.ensure_dirs()
    srv = ComfyServer(h, python=sys.executable)
    srv.start()
    assert srv.wait_ready(timeout=30, poll=0.2) is False


def test_local_open_ignores_system_proxy(monkeypatch):
    """PC にプロキシが設定されていても、この PC の ComfyUI へは直接つなぐ。"""
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")        # つながらない偽のプロキシ
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert not any(getattr(h, "proxies", None) for h in LOCAL_OPENER.handlers)
    with FakeFiles({"system_stats": b"{}"}) as srv:
        with local_open(srv.url("system_stats"), 5) as r:
            assert r.read() == b"{}"


def test_comfyui_calls_do_not_use_plain_urlopen():
    """ComfyUI へつなぐ所は、どれもプロキシを通さない開け方を使う。"""
    for rel in ("h3studio/comfy_server.py", "h3studio/ui/app.py", "h3studio/ui/mixin_run.py",
                "h3studio/scripts/batch_i2v.py"):
        src = open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8").read()
        assert "urllib.request.urlopen" not in src, rel


def test_started_comfyui_is_in_kill_on_close_job(tmp_path):
    """アプリが落ちても ComfyUI が残らないよう、起動した ComfyUI はジョブに入っている。"""
    h = fake_home(tmp_path)
    srv = ComfyServer(h, python=sys.executable)
    srv.start()
    try:
        assert srv.job
        assert is_in_job(srv.proc.pid, srv.job) is True
    finally:
        srv.stop()
    assert srv.job is None


def test_closing_job_ends_the_process():
    """ジョブのハンドルが閉じられる（アプリが終わる）と、中のプロセスも終わる。"""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                         creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        job = kill_on_close_job(p.pid)
        assert is_in_job(p.pid, job)
        close_job(job)
        assert p.wait(timeout=10) is not None
    finally:
        if p.poll() is None:
            p.kill()


def test_job_failure_does_not_stop_startup(tmp_path, monkeypatch):
    import h3studio.comfy_server as C

    def boom(pid):
        raise OSError(5, "だめ")
    monkeypatch.setattr(C, "kill_on_close_job", boom)
    h = fake_home(tmp_path)
    log = os.path.join(h.logs, "comfyui.log")
    srv = ComfyServer(h, python=sys.executable, log_path=log)
    srv.start()
    try:
        assert srv.job is None
        assert srv.wait_ready(timeout=30, poll=0.2)
    finally:
        srv.stop()
    assert "ジョブオブジェクトに入れられませんでした" in open(log, encoding="utf-8").read()


def test_child_env_passes_language(tmp_path):
    from h3studio.scripts import h3s_i18n as I
    I.set_language("ko")
    env = child_env(Home(str(tmp_path)), "http://127.0.0.1:1")
    assert env["H3S_LANG"] == "ko"
