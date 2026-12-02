"""Serve the private library on loopback and persist explicit favorite actions."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from digest import Store, library_data, library_html, load_json, now, profile_for, write_json
from favorites import active_favorites, ignore_term, learned_model, set_favorite
from library_tools import SearchError, NoteConflict, add_paper, existing_key, is_member, save_note, workspace_search


VERSION = "literature-library-v4"


def workspace_id(workspace):
    return hashlib.sha256(str(Path(workspace).resolve()).encode()).hexdigest()


def stored_url(workspace):
    try:
        info = load_json(Path(workspace) / "library-server.json")
        if info["workspace_id"] == workspace_id(workspace) and isinstance(info["port"], int) and 1 <= info["port"] <= 65535:
            return f"http://127.0.0.1:{info['port']}/"
    except (OSError, ValueError, KeyError):
        pass
    return ""


def live_info(workspace):
    url = stored_url(workspace)
    if not url:
        return None
    connection = http.client.HTTPConnection("127.0.0.1", urllib.parse.urlsplit(url).port, timeout=1)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        info = json.loads(response.read(8192))
        if response.status == 200 and info.get("workspace_id") == workspace_id(workspace) and info.get("version") == VERSION:
            return {**info, "url": url}
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return None


def ensure_running(workspace, profile):
    if not profile.get("library", {}).get("interactive", False):
        return None
    existing = live_info(workspace)
    if existing:
        return existing
    root = Path(workspace).resolve()
    root.mkdir(parents=True, exist_ok=True)
    port = int(profile.get("library", {}).get("port", 8765))
    if not 0 <= port <= 65535:
        raise ValueError("Library port must be between 0 and 65535")
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--workspace", str(root), "--port", str(port)]
    with (root / "library-server.log").open("ab") as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                                   start_new_session=sys.platform != "win32", close_fds=True)
    for _ in range(30):
        info = live_info(root)
        if info:
            return info
        if process.poll() is not None:
            break
        time.sleep(0.1)
    raise RuntimeError("Local library did not start; inspect library-server.log")


class LibraryServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, workspace, port=0):
        self.workspace = Path(workspace).resolve()
        self.token = secrets.token_urlsafe(32)
        self.mutex = threading.RLock()
        self.searcher = lambda query: workspace_search(self.workspace, query)
        self.search_cache = {}
        self.search_slots = threading.BoundedSemaphore(2)
        super().__init__(("127.0.0.1", port), LibraryHandler)

    def info(self):
        return {"version": VERSION, "workspace_id": workspace_id(self.workspace), "pid": os.getpid(), "port": self.server_port}


class LibraryHandler(BaseHTTPRequestHandler):
    server_version = "LiteratureLibrary/1"

    def log_message(self, *_):
        pass

    def host_allowed(self):
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def respond(self, status, value, html=False):
        body = value.encode("utf-8") if html else json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.host_allowed():
            self.respond(403, {"error": "Invalid host"})
            return
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/api/health":
            self.respond(200, self.server.info())
            return
        if parsed.path not in {"/", "/index.html", "/api/library", "/api/state"}:
            self.respond(404, {"error": "Not found"})
            return
        with self.server.mutex:
            store = Store(self.server.workspace)
            try:
                profile = profile_for(self.server.workspace)
                if parsed.path == "/api/state":
                    data = {"favorites": [{"key": paper["key"], "starred_at": paper["starred_at"]} for paper in active_favorites(store)],
                            "learning": learned_model(store, profile)}
                else:
                    data = library_data(store, profile)
                    params = urllib.parse.parse_qs(parsed.query, max_num_fields=10)
                    selected = None
                    if params.get("digest"):
                        row = store.db.execute("SELECT payload FROM digests WHERE id=?", (params["digest"][0],)).fetchone()
                        if not row:
                            raise ValueError("Digest not found")
                        report = json.loads(row[0])
                        selected = {paper["key"] for paper in report["papers"]}
                        data["focused_digest"] = {"id": report["id"], "date": report["date"]}
                    elif params.get("paper"):
                        selected = {store.resolve_key(params["paper"][0])}
                    if selected is not None:
                        data["papers"] = [paper for paper in data["papers"] if paper["key"] in selected]
                if parsed.path in {"/", "/index.html"}:
                    self.respond(200, library_html(data, self.server.token), html=True)
                else:
                    self.respond(200, data)
            except (ValueError, OSError, sqlite3.Error) as error:
                self.respond(400, {"error": str(error)})
            finally:
                store.close()

    def do_POST(self):
        origin = self.headers.get("Origin")
        if (not self.host_allowed() or (origin and origin != "http://" + self.headers.get("Host", ""))
                or not hmac.compare_digest(self.headers.get("X-Library-Token", ""), self.server.token)):
            self.respond(403, {"error": "Request is not from this library session"})
            return
        route = urllib.parse.urlsplit(self.path).path
        if route not in {"/api/favorite", "/api/learning/ignore", "/api/learning/restore", "/api/search", "/api/import", "/api/note"}:
            self.respond(404, {"error": "Not found"})
            return
        if self.headers.get_content_type() != "application/json":
            self.respond(415, {"error": "Use JSON"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= (128000 if route == "/api/note" else 8192):
                raise ValueError("Invalid request size")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object")
            if route == "/api/search":
                query = body.get("query")
                if not isinstance(query, str) or not 3 <= len(query.strip()) <= 500:
                    raise ValueError("请输入 3—500 字符的 DOI 或论文题名")
                if not self.server.search_slots.acquire(blocking=False):
                    self.respond(429, {"error": "已有检索正在进行，请稍后重试"})
                    return
                try:
                    found = self.server.searcher(query)
                finally:
                    self.server.search_slots.release()
                with self.server.mutex:
                    clock = time.monotonic()
                    cache = self.server.search_cache
                    for key in list(cache):
                        if cache[key]["expires"] < clock:
                            del cache[key]
                    while len(cache) > 80:
                        del cache[next(iter(cache))]
                    store = Store(self.server.workspace)
                    try:
                        results = []
                        for paper in found["papers"][:16]:
                            identifier = secrets.token_urlsafe(18)
                            cache[identifier] = {"paper": paper, "expires": clock + 900}
                            known = existing_key(store, paper)
                            results.append({**paper, "result_id": identifier, "existing_key": known,
                                            "in_library": bool(known and is_member(store, known))})
                        self.respond(200, {"query": found["query"], "mode": found["mode"], "sources": found["sources"], "warnings": found.get("warnings", []), "results": results})
                    finally:
                        store.close()
                return
            with self.server.mutex:
                store = Store(self.server.workspace)
                try:
                    profile = profile_for(self.server.workspace)
                    if route == "/api/import":
                        identifier = body.get("result_id")
                        if not isinstance(identifier, str) or len(identifier) > 100:
                            raise ValueError("检索结果标识无效")
                        found = self.server.search_cache.get(identifier)
                        if not found or found["expires"] < time.monotonic():
                            raise ValueError("检索结果已失效，请重新搜索后选择")
                        result = add_paper(store, found["paper"])
                    elif route == "/api/note":
                        if not isinstance(body.get("key"), str) or len(body["key"]) > 256:
                            raise ValueError("文献标识无效")
                        result = save_note(store, body["key"], body.get("text"), body.get("revision"))
                    elif route == "/api/favorite":
                        key = body.get("key")
                        if not isinstance(key, str) or len(key) > 256:
                            raise ValueError("Invalid paper identifier")
                        result = set_favorite(store, profile, key, body.get("starred"))
                    else:
                        if not isinstance(body.get("term"), str):
                            raise ValueError("Invalid keyword")
                        result = {"learning": ignore_term(store, profile, body["term"], route.endswith("ignore"))}
                    self.respond(200, result)
                finally:
                    store.close()
        except NoteConflict as error:
            self.respond(409, {"error": str(error), "current": error.current})
        except SearchError as error:
            self.respond(502, {"error": str(error)})
        except (ValueError, OSError, KeyError, sqlite3.Error) as error:
            self.respond(400, {"error": str(error)})


def serve(workspace, port=0):
    root = Path(workspace).resolve()
    if live_info(root):
        return
    try:
        server = LibraryServer(root, port)
    except OSError:
        if not port:
            raise
        server = LibraryServer(root, 0)
    info = {**server.info(), "started": now(), "url": f"http://127.0.0.1:{server.server_port}/"}
    write_json(root / "library-server.json", info)
    print(json.dumps({"library_url": info["url"]}), flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        try:
            saved = load_json(root / "library-server.json")
            if saved.get("pid") == os.getpid():
                (root / "library-server.json").unlink()
        except (OSError, ValueError):
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    serve(args.workspace, args.port)
