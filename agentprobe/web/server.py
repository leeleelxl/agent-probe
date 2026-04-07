"""
AgentProbe Web Server — 提供 Trace 可视化 API 和前端页面

零外部依赖，使用 Python 内置 http.server。
"""

from __future__ import annotations

import json
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, parse_qs

from ..trace.store import TraceStore

_store: TraceStore | None = None
_static_dir = Path(__file__).parent / "static"


class APIHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path == "/":
            self._serve_file("index.html", "text/html")
        elif path.startswith("/api/traces") and path.count("/") == 2:
            self._api_list_traces(params)
        elif path.startswith("/api/traces/"):
            trace_id = path.split("/")[-1]
            self._api_get_trace(trace_id)
        elif path == "/api/stats":
            self._api_stats()
        else:
            self._serve_file(path.lstrip("/"), self._guess_type(path))

    def _api_list_traces(self, params):
        status = params.get("status", [None])[0]
        limit = int(params.get("limit", [50])[0])
        traces = _store.list_traces(status=status, limit=limit)
        self._json_response(traces)

    def _api_get_trace(self, trace_id: str):
        trace = _store.get(trace_id)
        if trace is None:
            self._json_response({"error": "not found"}, 404)
            return
        self._json_response(trace.to_dict())

    def _api_stats(self):
        stats = {
            "total": _store.count(),
            "completed": _store.count("completed"),
            "failed": _store.count("failed"),
            "running": _store.count("running"),
        }
        self._json_response(stats)

    def _json_response(self, data: Any, code: int = 200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, filename: str, content_type: str):
        filepath = _static_dir / filename
        if not filepath.exists():
            self.send_error(404)
            return
        body = filepath.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _guess_type(self, path: str) -> str:
        if path.endswith(".js"):
            return "application/javascript"
        if path.endswith(".css"):
            return "text/css"
        if path.endswith(".svg"):
            return "image/svg+xml"
        return "text/html"

    def log_message(self, format, *args):
        # 安静模式，不输出每个请求日志
        pass


def start_server(db_path: str = "traces.db", port: int = 8420, open_browser: bool = True):
    """启动 AgentProbe Web 面板"""
    global _store
    _store = TraceStore(db_path)

    server = HTTPServer(("127.0.0.1", port), APIHandler)
    url = f"http://127.0.0.1:{port}"
    print(f"🔍 AgentProbe Dashboard: {url}")
    print(f"📊 数据库: {db_path} ({_store.count()} traces)")
    print("按 Ctrl+C 停止\n")

    if open_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n👋 已停止")
    finally:
        _store.close()
        server.server_close()
