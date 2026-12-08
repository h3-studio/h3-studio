"""テスト用の偽 ComfyUI。生成の代わりに小さなファイルを書くだけ。"""
import http.server
import json
import os
import threading
import uuid


class FakeComfy:
    def __init__(self, comfy_dir, pi_nodes=True):
        self.comfy_dir = comfy_dir
        self.pi_nodes = pi_nodes
        self.output = os.path.join(comfy_dir, "output")
        os.makedirs(self.output, exist_ok=True)
        os.makedirs(os.path.join(comfy_dir, "input"), exist_ok=True)
        self.prompts = []
        self.history = {}
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()

    def _make(self, wf):
        prefix = wf["92"]["inputs"]["filename_prefix"]
        sub, base = os.path.split(prefix.replace("/", os.sep))
        folder = os.path.join(self.output, sub)
        os.makedirs(folder, exist_ok=True)
        n = 1
        while os.path.exists(os.path.join(folder, f"{base}_{n:05d}_.mp4")):
            n += 1
        name = f"{base}_{n:05d}_.mp4"
        open(os.path.join(folder, name), "wb").write(b"fake mp4")
        return {"92": {"images": [{"filename": name, "subfolder": sub.replace(os.sep, "/")}]}}

    def _handler(self):
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/history/"):
                    pid = self.path.split("/")[-1]
                    self._json({pid: owner.history[pid]} if pid in owner.history else {})
                elif self.path == "/queue":
                    self._json({"queue_running": [], "queue_pending": []})
                elif self.path.startswith("/object_info/"):
                    from urllib.parse import unquote
                    name = unquote(self.path[len("/object_info/"):])
                    pi = name in ("pi-Flow Scheduler", "Load LakonLab Adapter", "DWD Decode")
                    self._json({name: {}} if (owner.pi_nodes or not pi) else {})
                else:
                    self._json({"system": {}})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/prompt":
                    pid = uuid.uuid4().hex
                    owner.prompts.append(data["prompt"])
                    owner.history[pid] = {"status": {"status_str": "success", "messages": []},
                                          "outputs": owner._make(data["prompt"])}
                    self._json({"prompt_id": pid})
                else:
                    self._json({})

        return Handler
