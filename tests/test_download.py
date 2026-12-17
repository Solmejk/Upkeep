"""core.download.download_file against a tiny server on this machine
(loopback only — no internet): a gzipped answer is saved unpacked and
counted by the bytes sent, and a cut-off download leaves nothing behind."""

import gzip
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from core.download import download_file

BODY = b"card text\n" * 50_000  # ~500 KB, compresses to a few KB


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/gzipped":
            data = gzip.compress(BODY)
            self.send_response(200)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif self.path == "/cut-off":
            self.send_response(200)
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()
            self.wfile.write(BODY[:1000])  # then the connection closes
        else:
            self.send_response(200)
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()
            self.wfile.write(BODY)

    def log_message(self, *_args):
        pass


@pytest.fixture(scope="module")
def server():
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_plain_download(server, tmp_path):
    seen = []
    dest = download_file(server + "/plain", tmp_path / "a.bin", progress=lambda d, t: seen.append((d, t)))
    assert dest.read_bytes() == BODY
    assert seen[-1] == (len(BODY), len(BODY))


def test_gzipped_download_is_saved_unpacked(server, tmp_path):
    seen = []
    dest = download_file(server + "/gzipped", tmp_path / "b.bin", progress=lambda d, t: seen.append((d, t)))
    assert dest.read_bytes() == BODY
    done, total = seen[-1]
    assert done == total < len(BODY)  # progress counts the compressed bytes sent


def test_cut_off_download_leaves_nothing(server, tmp_path):
    with pytest.raises(Exception):
        download_file(server + "/cut-off", tmp_path / "c.bin")
    assert list(tmp_path.iterdir()) == []
