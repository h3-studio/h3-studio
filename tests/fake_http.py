"""テスト用の小さな HTTP サーバー。Range（続きから）と途中で切れる回線をまねる。"""
import http.server
import socket
import threading


class FakeFiles:
    def __init__(self, files, support_range=True, cut_after=None, range_mode="ok"):
        self.files = files
        self.support_range = support_range
        # 続きを頼まれたときの返し方: "ok"=正しく / "416"=受け付けない / "wrong_start"=頭から 206 で返す
        self.range_mode = range_mode
        self.cut_after = cut_after        # 最初の1回だけ、このバイト数で切る
        self.ranges = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def url(self, name):
        return f"http://127.0.0.1:{self.server.server_address[1]}/{name}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()

    def _handler(self):
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                data = owner.files.get(self.path.lstrip("/"))
                if data is None:
                    self.send_error(404)
                    return
                rng = self.headers.get("Range")
                owner.ranges.append(rng)
                start = 0
                if rng and owner.range_mode == "416":
                    self.send_error(416)
                    return
                if rng and owner.support_range:
                    start = int(rng.split("=")[1].split("-")[0])
                    if owner.range_mode == "wrong_start":
                        start = 0
                    self.send_response(206)
                    self.send_header("Content-Range",
                                     f"bytes {start}-{len(data) - 1}/{len(data)}")
                else:
                    self.send_response(200)
                body = data[start:]
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if owner.cut_after is not None:
                    n, owner.cut_after = owner.cut_after, None
                    self.wfile.write(body[:n])
                    self.wfile.flush()
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                self.wfile.write(body)

        return Handler
