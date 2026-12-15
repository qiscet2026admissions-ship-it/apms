"""Local proxy so ngrok can reach the live APMS portal.

Listens on port 8099 and forwards to nginx on 127.0.0.1:80.
The live app only allows the host 10.10.10.38 and treats each
request as http. This proxy presents that host upstream and rewrites
Origin, Referer, and Location so a public https name still passes
Django's host and CSRF checks. It does not change the live service.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import socket
import threading

UPSTREAM = ("127.0.0.1", 80)
ALLOWED_HOST = "10.10.10.38"
REQUEST_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "host",
}
RESPONSE_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}
STRIP = {"x-forwarded-for", "x-forwarded-proto", "x-forwarded-host", "forwarded"}
PUBLIC_PREFIXES = (
    "https://" + ALLOWED_HOST,
    "http://" + ALLOWED_HOST,
    "http://127.0.0.1:8000",
    "http://127.0.0.1",
    "http://localhost:8000",
    "http://localhost",
)


class LimitedReader:
    def __init__(self, raw, remaining):
        self.raw = raw
        self.remaining = remaining

    def read(self, size=-1):
        if self.remaining <= 0:
            return b""
        if size is None or size < 0 or size > self.remaining:
            size = self.remaining
        chunk = self.raw.read(size)
        if not chunk:
            self.remaining = 0
            return b""
        self.remaining -= len(chunk)
        return chunk


def host_names(host_header):
    host = (host_header or "").split(",")[0].strip()
    names = []
    if host:
        names.append(host)
        if ":" in host:
            names.append(host.rsplit(":", 1)[0])
    return host, names


def rewrite_inbound(value, names):
    for name in names:
        value = value.replace("https://" + name, "http://" + ALLOWED_HOST)
        value = value.replace("http://" + name, "http://" + ALLOWED_HOST)
    return value


def rewrite_outbound(value, public_host):
    for src in PUBLIC_PREFIXES:
        value = value.replace(src, "https://" + public_host)
    return value


def rewrite_cookie(value):
    parts = []
    for part in value.split(";"):
        if part.strip().lower().startswith("domain="):
            continue
        parts.append(part)
    return ";".join(parts)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self._proxy()

    def do_POST(self):
        self._proxy()

    def do_HEAD(self):
        self._proxy()

    def do_PUT(self):
        self._proxy()

    def do_PATCH(self):
        self._proxy()

    def do_DELETE(self):
        self._proxy()

    def do_OPTIONS(self):
        self._proxy()

    def log_message(self, fmt, *args):
        return

    def _proxy(self):
        public_host, names = host_names(self.headers.get("Host"))
        if not public_host:
            self._text(400, "missing host")
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = LimitedReader(self.rfile, length) if length else None
        headers = {"Host": ALLOWED_HOST}
        for key, value in self.headers.items():
            lower = key.lower()
            if lower in REQUEST_HOP or lower in STRIP:
                continue
            if lower in ("origin", "referer"):
                value = rewrite_inbound(value, names)
            headers[key] = value
        if length:
            headers["Content-Length"] = str(length)
        conn = http.client.HTTPConnection(UPSTREAM[0], UPSTREAM[1], timeout=150)
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
        except Exception as exc:
            print("UPSTREAM_FAIL %s %s %s" % (self.command, self.path.split("?", 1)[0], exc), flush=True)
            self._text(502, "portal unreachable")
            conn.close()
            return
        try:
            self.send_response(resp.status, resp.reason)
            sent_length = False
            for key, value in resp.getheaders():
                lower = key.lower()
                if lower in RESPONSE_HOP:
                    continue
                if lower == "location":
                    value = rewrite_outbound(value, public_host)
                elif lower == "set-cookie":
                    value = rewrite_cookie(value)
                self.send_header(key, value)
                if lower == "content-length":
                    sent_length = True
            if not sent_length:
                payload = resp.read()
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(payload)
            else:
                self.end_headers()
                if self.command != "HEAD":
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            print("%s %s %s" % (self.command, self.path.split("?", 1)[0], resp.status), flush=True)
        finally:
            conn.close()

    def _text(self, status, message):
        data = message.encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class V6Server(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def serve(server_class, address):
    try:
        server = server_class(address, Handler)
    except OSError as exc:
        print("PROXY_BIND_FAIL %s %s" % (address, exc), flush=True)
        return
    print("PROXY_READY %s:%s" % address, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    # ngrok http 8099 dials localhost, which Windows resolves to ::1.
    workers = [
        threading.Thread(target=serve, args=(ThreadingHTTPServer, ("127.0.0.1", 8099)), daemon=True),
        threading.Thread(target=serve, args=(V6Server, ("::1", 8099)), daemon=True),
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
