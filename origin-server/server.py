#!/usr/bin/env python3
"""
Origin Server for HTTP Proxy Server with Caching (Laptop 3)
Listens on 0.0.0.0:9000 by default and serves sample HTML, text, and JSON
resources while logging every incoming request and timestamp.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import os
import socket
import sys
import threading
import time

DEFAULT_PORT = 9000
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_PATH = os.path.join(BASE_DIR, "public", "template.html")

_counter_lock = threading.Lock()
_request_counter = 0


def load_template() -> str:
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        return f.read()


def next_request_id() -> int:
    global _request_counter
    with _counter_lock:
        _request_counter += 1
        return _request_counter


def render_html_page(path: str, heading: str, body_html: str, cache_control: str, req_num: int, port: int) -> bytes:
    hostname = socket.gethostname()
    origin_id = f"Python-Origin ({hostname}:{port})"
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())

    tpl = load_template()
    page = (
        tpl.replace("{{ROUTE_HEADING}}", html.escape(heading))
           .replace("{{ROUTE_BODY}}", body_html)
           .replace("{{ORIGIN_ID}}", html.escape(origin_id))
           .replace("{{REQUESTED_PATH}}", html.escape(path))
           .replace("{{GENERATED_AT}}", html.escape(now_str))
           .replace("{{CACHE_CONTROL}}", html.escape(cache_control))
           .replace("{{REQUEST_COUNT}}", str(req_num))
           .replace("{{ORIGIN_PORT}}", str(port))
    )
    return page.encode("utf-8")


class OriginServerHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return

    def _log_request(self, status_code: int, req_num: int):
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        client_ip = self.client_address[0]
        print(
            f"[{ts}] [OriginServer] #{req_num} | Client {client_ip} | "
            f"{self.command} {self.path} -> HTTP {status_code}",
            flush=True,
        )

    def _send_bytes(self, status_code: int, content_type: str, body: bytes,
                    cache_control: str = "public, max-age=60"):
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Origin-Server", "Python-Origin-Laptop3")
        self.send_header("Connection", "close")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        req_num = next_request_id()
        port = self.server.server_address[1]
        clean_path = self.path.split("?", 1)[0]

        if clean_path == "/":
            heading = "Home – Origin Server Overview"
            body_html = (
                "<p>Welcome to the <strong>HTTP Proxy Server with Caching</strong> origin server. "
                "This page is hosted on Laptop 3 and fetched by Laptop 2 on cache MISS.</p>"
                "<ul>"
                "<li><strong>/hello</strong> – Greeting page (TTL: 60s)</li>"
                "<li><strong>/about</strong> – Architecture overview (TTL: 60s)</li>"
                "<li><strong>/products</strong> – Sample catalog (TTL: 60s)</li>"
                "</ul>"
            )
            cc = "public, max-age=60"
            body = render_html_page(self.path, heading, body_html, cc, req_num, port)
            self._send_bytes(200, "text/html; charset=utf-8", body, cc)
            self._log_request(200, req_num)

        elif clean_path == "/hello":
            heading = "Hello Route (/hello)"
            body_html = (
                "<p>Hello from <strong>Laptop 3 Origin Server</strong>! "
                "The first request returns <code>X-Proxy-Cache: MISS</code>. "
                "Repeated requests return <code>X-Proxy-Cache: HIT</code> without contacting this origin server.</p>"
            )
            cc = "public, max-age=60"
            body = render_html_page(self.path, heading, body_html, cc, req_num, port)
            self._send_bytes(200, "text/html; charset=utf-8", body, cc)
            self._log_request(200, req_num)

        elif clean_path == "/about":
            heading = "About the Project (/about)"
            body_html = (
                "<p><strong>HTTP Proxy Server with Caching</strong> demonstrates a C++17 TCP proxy "
                "with an O(1) LRU cache, a bounded FIFO queue, and an 8-worker thread pool.</p>"
            )
            cc = "public, max-age=60"
            body = render_html_page(self.path, heading, body_html, cc, req_num, port)
            self._send_bytes(200, "text/html; charset=utf-8", body, cc)
            self._log_request(200, req_num)

        elif clean_path == "/products":
            heading = "Products Catalog (/products)"
            body_html = (
                "<p>Sample catalog served by the Python Origin Server:</p>"
                "<ul>"
                "<li><strong>Item 101</strong> – C++17 TCP HTTP Proxy</li>"
                "<li><strong>Item 102</strong> – O(1) LRU In-Memory Cache</li>"
                "<li><strong>Item 103</strong> – 8-Worker Producer-Consumer Pool</li>"
                "</ul>"
            )
            cc = "public, max-age=60"
            body = render_html_page(self.path, heading, body_html, cc, req_num, port)
            self._send_bytes(200, "text/html; charset=utf-8", body, cc)
            self._log_request(200, req_num)

        elif clean_path == "/fast":
            body = f'{{"message": "Hello from Origin Server!", "request_id": {req_num}, "timestamp": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "public, max-age=30")
            self._log_request(200, req_num)

        elif clean_path == "/slow":
            time.sleep(0.2)
            body = f'{{"message": "Slow origin response (200ms delay)", "request_id": {req_num}, "timestamp": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "public, max-age=30")
            self._log_request(200, req_num)

        elif clean_path == "/short-ttl":
            body = f'{{"message": "Short TTL response (expires in 2s)", "request_id": {req_num}, "created_at": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "public, max-age=2")
            self._log_request(200, req_num)

        elif clean_path == "/uncacheable":
            body = f'{{"message": "Private uncacheable data", "request_id": {req_num}, "timestamp": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "no-store, private")
            self._log_request(200, req_num)

        elif clean_path == "/large":
            body = ("A" * (200 * 1024)).encode("utf-8")
            self._send_bytes(200, "text/plain", body, "public, max-age=60")
            self._log_request(200, req_num)

        elif clean_path.startswith("/item/"):
            item_name = html.escape(clean_path)
            body = f'{{"item": "{item_name}", "request_id": {req_num}, "timestamp": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "public, max-age=60")
            self._log_request(200, req_num)

        else:
            body = f"404 Not Found on Origin Server: {clean_path}\n".encode("utf-8")
            self._send_bytes(404, "text/plain", body, "no-store")
            self._log_request(404, req_num)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    server = ReusableThreadingHTTPServer(("0.0.0.0", port), OriginServerHandler)
    print("==================================================", flush=True)
    print("  HTTP Proxy Server with Caching - Origin Server", flush=True)
    print(f"  Listening on: http://0.0.0.0:{port}", flush=True)
    print("  Routes: /, /hello, /about, /products, /fast, /slow, /short-ttl, /uncacheable, /large", flush=True)
    print("==================================================", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[OriginServer] Shutting down gracefully.", flush=True)
        server.server_close()
