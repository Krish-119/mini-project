#!/usr/bin/env python3
"""
Custom Origin Server for HTTP Proxy Server with Caching (Laptop 3)
Listens on 0.0.0.0:9000 by default and serves custom HTML webpages plus
cache-testing routes for repeatable 3-laptop demonstrations.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from email.utils import formatdate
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
_START_TIME = time.time()
_LAST_MODIFIED = formatdate(_START_TIME, usegmt=True)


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
        # Standardized, clear demonstration logging
        return

    def _log_request(self, status_code: int, req_num: int):
        ts = time.strftime("%H:%M:%S")
        client_ip = self.client_address[0]
        print(
            f"[{ts}] [OriginServer] #{req_num} | From {client_ip} | "
            f"{self.command} {self.path} -> HTTP {status_code}",
            flush=True,
        )

    def _send_bytes(self, status_code: int, content_type: str, body: bytes,
                    cache_control: str = "public, max-age=60", extra_headers=None,
                    send_body: bool = True):
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Origin-Server", "Python-Origin-Laptop3")
        self.send_header("Connection", "close")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if send_body and body:
            self.wfile.write(body)

    def _handle_request(self, is_head: bool = False):
        req_num = next_request_id()
        port = self.server.server_address[1]
        clean_path = self.path.split("?", 1)[0]

        if clean_path == "/":
            heading = "Home – Origin Server Overview"
            body_html = (
                "<p>Welcome to the <strong>HTTP Proxy Server with Caching</strong> demonstration origin server. "
                "This page is hosted on Laptop 3 and fetched by Laptop 1 on cache MISS.</p>"
                "<ul>"
                "<li><strong>/hello</strong> – Greeting page (Cache TTL: 60s)</li>"
                "<li><strong>/about</strong> – System architecture summary (Cache TTL: 60s)</li>"
                "<li><strong>/products</strong> – Sample catalog for cache testing (Cache TTL: 60s)</li>"
                "</ul>"
            )
            cc = "public, max-age=60"
            body = render_html_page(self.path, heading, body_html, cc, req_num, port)
            self._send_bytes(200, "text/html; charset=utf-8", body, cc, {"ETag": '"etag-home-v1"', "Last-Modified": _LAST_MODIFIED}, not is_head)
            self._log_request(200, req_num)

        elif clean_path == "/hello":
            heading = "Hello Route (/hello)"
            body_html = (
                "<p>Hello from <strong>Laptop 3 Origin Server</strong>! "
                "If this is your first request, the proxy returned <code>X-Proxy-Cache: MISS</code>. "
                "Refresh or run the request again to see <code>X-Proxy-Cache: HIT</code> with zero new origin logs here.</p>"
            )
            cc = "public, max-age=60"
            body = render_html_page(self.path, heading, body_html, cc, req_num, port)
            self._send_bytes(200, "text/html; charset=utf-8", body, cc, {"ETag": '"etag-hello-v1"', "Last-Modified": _LAST_MODIFIED}, not is_head)
            self._log_request(200, req_num)

        elif clean_path == "/about":
            heading = "About the Project (/about)"
            body_html = (
                "<p><strong>HTTP Proxy Server with Caching</strong> demonstrates a multithreaded C++17 proxy "
                "using an O(1) LRU cache (hash map + doubly linked list), FIFO bounded request queue, "
                "and HTTP TTL/ETag freshness control across three laptops.</p>"
            )
            cc = "public, max-age=60"
            body = render_html_page(self.path, heading, body_html, cc, req_num, port)
            self._send_bytes(200, "text/html; charset=utf-8", body, cc, {"ETag": '"etag-about-v1"', "Last-Modified": _LAST_MODIFIED}, not is_head)
            self._log_request(200, req_num)

        elif clean_path == "/products":
            heading = "Products Catalog (/products)"
            body_html = (
                "<p>Sample resource list served by the origin server:</p>"
                "<ul>"
                "<li><strong>Item 101</strong> – C++17 High-Speed Proxy Engine</li>"
                "<li><strong>Item 102</strong> – O(1) LRU &amp; LFU In-Memory Cache</li>"
                "<li><strong>Item 103</strong> – Real-Time Monitoring Dashboard</li>"
                "</ul>"
            )
            cc = "public, max-age=60"
            body = render_html_page(self.path, heading, body_html, cc, req_num, port)
            self._send_bytes(200, "text/html; charset=utf-8", body, cc, {"ETag": '"etag-products-v1"', "Last-Modified": _LAST_MODIFIED}, not is_head)
            self._log_request(200, req_num)

        elif clean_path == "/fast":
            body = f'{{"message": "Hello from Origin Server!", "request_id": {req_num}, "timestamp": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "public, max-age=30", {"ETag": '"etag-fast-v1"'}, not is_head)
            self._log_request(200, req_num)

        elif clean_path == "/slow":
            time.sleep(0.2)
            body = f'{{"message": "Slow origin response (200ms simulated DB delay)", "request_id": {req_num}, "timestamp": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "public, max-age=30", None, not is_head)
            self._log_request(200, req_num)

        elif clean_path == "/revalidate":
            inm = self.headers.get("If-None-Match")
            if inm == '"etag-reval-v1"':
                self.send_response(304)
                self.send_header("ETag", '"etag-reval-v1"')
                self.send_header("Cache-Control", "public, max-age=15")
                self.send_header("Connection", "close")
                self.end_headers()
                self._log_request(304, req_num)
            else:
                body = f'{{"message": "Revalidation origin content", "version": 1, "request_id": {req_num}}}'.encode("utf-8")
                self._send_bytes(200, "application/json", body, "public, max-age=15", {"ETag": '"etag-reval-v1"'}, not is_head)
                self._log_request(200, req_num)

        elif clean_path == "/short-ttl":
            body = f'{{"message": "Short TTL response (expires in 2s)", "request_id": {req_num}, "created_at": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "public, max-age=2", None, not is_head)
            self._log_request(200, req_num)

        elif clean_path == "/uncacheable":
            body = f'{{"message": "Private uncacheable data", "request_id": {req_num}, "timestamp": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "no-store, private", None, not is_head)
            self._log_request(200, req_num)

        elif clean_path == "/large":
            body = ("A" * (200 * 1024)).encode("utf-8")
            self._send_bytes(200, "text/plain", body, "public, max-age=60", None, not is_head)
            self._log_request(200, req_num)

        elif clean_path.startswith("/item/"):
            # Useful for cache-capacity / eviction testing with arbitrary unique keys (/item/1, /item/2, ...)
            item_name = html.escape(clean_path)
            body = f'{{"item": "{item_name}", "request_id": {req_num}, "timestamp": {time.time():.3f}}}'.encode("utf-8")
            self._send_bytes(200, "application/json", body, "public, max-age=60", None, not is_head)
            self._log_request(200, req_num)

        else:
            body = f"404 Not Found on Origin Server: {clean_path}\n".encode("utf-8")
            self._send_bytes(404, "text/plain", body, "no-store", None, not is_head)
            self._log_request(404, req_num)

    def do_GET(self):
        self._handle_request(is_head=False)

    def do_HEAD(self):
        self._handle_request(is_head=True)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    server = ReusableThreadingHTTPServer(("0.0.0.0", port), OriginServerHandler)
    print("==================================================", flush=True)
    print("  HTTP Proxy Server with Caching - Origin Server", flush=True)
    print(f"  Listening on: http://0.0.0.0:{port}", flush=True)
    print("  Routes: /, /hello, /about, /products, /fast, /slow, /short-ttl, /revalidate", flush=True)
    print("==================================================", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[OriginServer] Shutting down gracefully.", flush=True)
        server.server_close()
