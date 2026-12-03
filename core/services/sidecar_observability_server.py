#!/usr/bin/env python3
"""
core/services/sidecar_observability_server.py

Loopback HTTP Server Daemon (127.0.0.1:<port>) for True Crime Production Observability.
Provides:
  - REST API (/api/health, /api/episodes, /api/audit/<ep>, /api/assets/<ep>, /api/paula_zahn/ledger, /api/remediate)
  - HTTP 206 Partial Content (range-requests) for sub-10ms video scrubbing
  - Dynamic on-the-fly thumbnail generation with disk cache (.agents/artifacts/thumb_cache/)
  - Offline Single Page Application (SPA) static asset serving
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import socket
import sys
import threading
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

try:
    import cv2
    _HAS_CV2 = True
except ImportError:
    _HAS_CV2 = False

try:
    from PIL import Image
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False

from core.services.observability_service import ObservabilityService

_GLOBAL_THUMB_LOCK = threading.Lock()


class RangeByteSlice:
    """Helper representing a parsed byte range."""
    def __init__(self, start: int, end: int, total: int):
        self.start = start
        self.end = end
        self.total = total
        self.length = (end - start) + 1


def parse_range_header(range_header: str, file_size: int) -> Optional[RangeByteSlice]:
    """
    Parses RFC 7233 HTTP Range header (e.g. 'bytes=0-1023', 'bytes=1024-', 'bytes=-500').
    Returns RangeByteSlice or None if invalid.
    Enforces RFC 7233 Section 4.4: 0-byte representations have no satisfiable ranges.
    """
    if not range_header or not range_header.startswith("bytes="):
        return None

    # RFC 7233 Section 4.4: If representation length is zero, all range specs are unsatisfiable
    if file_size <= 0:
        return None

    spec = range_header[6:].strip()
    # If multiple ranges separated by comma, take first range for simplicity
    if "," in spec:
        spec = spec.split(",")[0].strip()

    parts = spec.split("-")
    if len(parts) != 2:
        return None

    s_str, e_str = parts[0].strip(), parts[1].strip()

    try:
        if s_str == "":
            # bytes=-N (last N bytes)
            suffix_len = int(e_str)
            if suffix_len <= 0:
                return None
            start = max(0, file_size - suffix_len)
            end = file_size - 1
        elif e_str == "":
            # bytes=N- (from N to EOF)
            start = int(s_str)
            if start < 0 or start >= file_size:
                return None
            end = file_size - 1
        else:
            # bytes=N-M
            start = int(s_str)
            end = int(e_str)
            if start < 0 or start > end or start >= file_size:
                return None
            end = min(end, file_size - 1)

        # Invariant check: ensure valid non-inverted slice within representation bounds
        if start < 0 or start > end or start >= file_size or end >= file_size:
            return None

        return RangeByteSlice(start, end, file_size)
    except ValueError:
        return None


class ObservabilityHTTPRequestHandler(BaseHTTPRequestHandler):
    """
    Multi-threaded request handler supporting REST API, Range streaming, and thumbnail caching.
    """

    server: 'ObservabilityThreadingServer'  # type hint for custom server

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress standard HTTP server access logs to prevent console clutter."""
        pass

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Range")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.end_headers()

    # -------------------------------------------------------------------------
    # Route Dispatcher
    # -------------------------------------------------------------------------
    def do_GET(self) -> None:
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        query = urllib.parse.parse_qs(parsed_url.query, keep_blank_values=True)

        # 1. API Endpoints
        if path == "/api/health":
            self._handle_api_health()
        elif path == "/api/episodes":
            self._handle_api_episodes()
        elif path.startswith("/api/audit/"):
            episode_id = path[len("/api/audit/") :].strip("/")
            self._handle_api_audit(episode_id)
        elif path.startswith("/api/assets/"):
            episode_id = path[len("/api/assets/") :].strip("/")
            self._handle_api_assets(episode_id)
        elif path == "/api/paula_zahn/ledger":
            self._handle_api_paula_zahn_ledger()

        # 2. Media Streaming & Thumbnails
        elif path == "/media/stream":
            self._handle_media_stream(query)
        elif path == "/media/thumb":
            self._handle_media_thumb(query)

        # 3. Static UI Files
        else:
            self._handle_static_ui(path)

    def do_POST(self) -> None:
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path

        if path == "/api/remediate":
            self._handle_api_remediate()
        else:
            self._send_json({"error": "Not Found"}, status=404)

    # -------------------------------------------------------------------------
    # REST API Handlers
    # -------------------------------------------------------------------------
    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def _handle_api_health(self) -> None:
        self._send_json({
            "status": "ok",
            "service": "true-crime-observability",
            "version": "2.0.0",
            "cv2_available": _HAS_CV2,
            "pil_available": _HAS_PIL,
        })

    def _handle_api_episodes(self) -> None:
        service = self.server.observability_service
        episodes = service.get_episode_list()
        self._send_json({"count": len(episodes), "episodes": episodes})

    def _handle_api_audit(self, episode_id: str) -> None:
        service = self.server.observability_service
        report = service.get_8gate_audit(episode_id)
        self._send_json(report)

    def _handle_api_assets(self, episode_id: str) -> None:
        service = self.server.observability_service
        assets = service.get_case_asset_inventory(episode_id)
        self._send_json(assets)

    def _handle_api_paula_zahn_ledger(self) -> None:
        service = self.server.observability_service
        ledger = service.get_paula_zahn_ledger()
        self._send_json(ledger)

    def _handle_api_remediate(self) -> None:
        try:
            content_len = int(self.headers.get("Content-Length", 0))
            post_body = self.rfile.read(content_len).decode("utf-8")
            payload = json.loads(post_body) if post_body else {}
        except Exception as e:
            self._send_json({"error": f"Invalid JSON body: {e}"}, status=400)
            return

        if not isinstance(payload, dict):
            self._send_json({"error": "Request body must be a valid JSON object."}, status=400)
            return

        episode_id = payload.get("episode_id", "")
        gate = payload.get("gate", "")
        subagent = payload.get("subagent")

        if not episode_id or not gate:
            self._send_json({"error": "Missing required fields: 'episode_id' and 'gate'."}, status=400)
            return

        service = self.server.observability_service
        result = service.execute_remediation(episode_id, gate, subagent)
        self._send_json(result)

    # -------------------------------------------------------------------------
    # Media Streaming with HTTP 206 Range Requests
    # -------------------------------------------------------------------------
    def _resolve_safe_path(self, raw_path: str) -> Optional[Path]:
        """Resolves path and guarantees it resides within workspace_root."""
        ws_root = self.server.workspace_root
        try:
            target = (ws_root / raw_path).resolve()
            # Security: Prevent path traversal outside workspace
            if ws_root in target.parents or target == ws_root:
                if target.is_file():
                    return target
            # Also support absolute path if inside workspace
            abs_target = Path(raw_path).resolve()
            if (ws_root in abs_target.parents or abs_target == ws_root) and abs_target.is_file():
                return abs_target
        except Exception:
            return None
        return None

    def _handle_media_stream(self, query: Dict[str, List[str]]) -> None:
        path_param = query.get("path", [""])[0]
        if not path_param:
            self._send_json({"error": "Missing 'path' query parameter."}, status=400)
            return

        file_path = self._resolve_safe_path(path_param)
        if not file_path:
            self._send_json({"error": f"File not found or access denied: {path_param}"}, status=404)
            return

        file_size = os.path.getsize(file_path)
        mime_type, _ = mimetypes.guess_type(str(file_path))
        if not mime_type:
            mime_type = "video/mp4" if file_path.suffix.lower() == ".mp4" else "application/octet-stream"

        range_header = self.headers.get("Range")

        if range_header:
            byte_slice = parse_range_header(range_header, file_size)
            if not byte_slice:
                self.send_response(416)  # Range Not Satisfiable
                self.send_header("Content-Range", f"bytes */{file_size}")
                self._send_cors_headers()
                self.end_headers()
                return

            self.send_response(206)  # Partial Content
            self.send_header("Content-Type", mime_type)
            self.send_header("Content-Range", f"bytes {byte_slice.start}-{byte_slice.end}/{file_size}")
            self.send_header("Content-Length", str(byte_slice.length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            self._send_cors_headers()
            self.end_headers()

            # Stream requested byte slice in 64KB blocks
            bytes_to_send = byte_slice.length
            chunk_size = 64 * 1024
            try:
                with open(file_path, "rb") as f:
                    f.seek(byte_slice.start)
                    while bytes_to_send > 0:
                        read_len = min(chunk_size, bytes_to_send)
                        data = f.read(read_len)
                        if not data:
                            break
                        self.wfile.write(data)
                        bytes_to_send -= len(data)
            except (ConnectionResetError, BrokenPipeError):
                pass
        else:
            # Full file delivery
            self.send_response(200)
            self.send_header("Content-Type", mime_type)
            self.send_header("Content-Length", str(file_size))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            self._send_cors_headers()
            self.end_headers()

            chunk_size = 64 * 1024
            try:
                with open(file_path, "rb") as f:
                    while True:
                        data = f.read(chunk_size)
                        if not data:
                            break
                        self.wfile.write(data)
            except (ConnectionResetError, BrokenPipeError):
                pass

    # -------------------------------------------------------------------------
    # On-the-Fly Thumbnail Generation & Disk Caching
    # -------------------------------------------------------------------------
    def _handle_media_thumb(self, query: Dict[str, List[str]]) -> None:
        path_param = query.get("path", [""])[0]
        if not path_param:
            self._send_json({"error": "Missing 'path' query parameter."}, status=400)
            return

        file_path = self._resolve_safe_path(path_param)
        if not file_path:
            self._send_json({"error": f"File not found or access denied: {path_param}"}, status=404)
            return

        try:
            w_param = query.get("w", ["320"])[0]
            h_param = query.get("h", ["180"])[0]
            w = int(w_param)
            h = int(h_param)
            if w <= 0 or h <= 0 or w > 3840 or h > 2160:
                self._send_json(
                    {"error": "Query parameters 'w' and 'h' must be positive integers <= 3840x2160."},
                    status=400,
                )
                return
        except (ValueError, TypeError, IndexError):
            self._send_json(
                {"error": "Query parameters 'w' and 'h' must be valid integers."},
                status=400,
            )
            return

        stat = file_path.stat()
        mtime = int(stat.st_mtime)

        # Unique cache key derived from path, dimensions, and file modified timestamp
        cache_id = hashlib.md5(f"{file_path}_{w}_{h}_{mtime}".encode("utf-8")).hexdigest()
        cache_dir = self.server.observability_service.thumb_cache_dir
        cache_file = cache_dir / f"{cache_id}_{w}x{h}.jpg"

        # Check disk cache with double-checked lock pattern
        if not cache_file.exists() or cache_file.stat().st_size == 0:
            lock = getattr(self.server, "thumb_lock", _GLOBAL_THUMB_LOCK)
            with lock:
                if not cache_file.exists() or cache_file.stat().st_size == 0:
                    success = self._generate_thumbnail_file(file_path, cache_file, w, h)
                    if not success:
                        self._send_json({"error": "Could not generate thumbnail from media."}, status=500)
                        return

        # Serve thumbnail image
        file_size = os.path.getsize(cache_file)
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(file_size))
        self.send_header("Cache-Control", "public, max-age=86400")
        self._send_cors_headers()
        self.end_headers()

        try:
            with open(cache_file, "rb") as f:
                while True:
                    data = f.read(32 * 1024)
                    if not data:
                        break
                    self.wfile.write(data)
        except (ConnectionResetError, BrokenPipeError):
            pass

    def _generate_thumbnail_file(self, src: Path, dest: Path, w: int, h: int) -> bool:
        """Decodes source image or video frame, resizes, and atomically writes JPEG to dest."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        ext = src.suffix.lower()
        temp_dest = dest.with_name(f".tmp_{os.getpid()}_{threading.get_ident()}_{uuid.uuid4().hex[:8]}_{dest.name}")
        success = False

        try:
            # Case A: Video frame extraction
            if ext in (".mp4", ".mov", ".mkv"):
                if not _HAS_CV2:
                    return False
                try:
                    cap = cv2.VideoCapture(str(src))
                    if not cap.isOpened():
                        return False
                    # Try reading at frame 15 or frame 0
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 15)
                    ret, frame = cap.read()
                    if not ret or frame is None:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ret, frame = cap.read()
                    cap.release()

                    if not ret or frame is None:
                        return False

                    resized = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)
                    cv2.imwrite(str(temp_dest), resized, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    success = True
                except Exception:
                    success = False

            # Case B: Image file resize
            if not success and _HAS_PIL:
                try:
                    with Image.open(src) as img:
                        img_rgb = img.convert("RGB")
                        img_rgb.thumbnail((w, h), Image.Resampling.LANCZOS)
                        img_rgb.save(temp_dest, "JPEG", quality=80)
                    success = True
                except Exception:
                    success = False

            if not success and _HAS_CV2:
                try:
                    img = cv2.imread(str(src))
                    if img is not None:
                        resized = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
                        cv2.imwrite(str(temp_dest), resized, [cv2.IMWRITE_JPEG_QUALITY, 80])
                        success = True
                except Exception:
                    success = False

            if success and temp_dest.exists() and temp_dest.stat().st_size > 0:
                try:
                    os.replace(temp_dest, dest)
                    return True
                except Exception:
                    if dest.exists() and dest.stat().st_size > 0:
                        return True
                    return False
            return False
        finally:
            if temp_dest.exists():
                try:
                    temp_dest.unlink()
                except Exception:
                    pass

    # -------------------------------------------------------------------------
    # Static UI File Serving
    # -------------------------------------------------------------------------
    def _handle_static_ui(self, path: str) -> None:
        ui_dir = (self.server.workspace_root / ".agents" / "sidecars" / "true-crime-observability" / "ui").resolve()

        clean_path = urllib.parse.unquote(path).strip()

        if clean_path in ("", "/", "/index.html", "/ui", "/ui/", "/ui/index.html"):
            target_file = (ui_dir / "index.html").resolve()
            content_type = "text/html; charset=utf-8"
        elif clean_path in ("/app.js", "/ui/app.js"):
            target_file = (ui_dir / "app.js").resolve()
            content_type = "application/javascript; charset=utf-8"
        elif clean_path in ("/style.css", "/ui/style.css"):
            target_file = (ui_dir / "style.css").resolve()
            content_type = "text/css; charset=utf-8"
        else:
            rel_name = clean_path.lstrip("/\\")
            if rel_name.startswith("ui/") or rel_name.startswith("ui\\"):
                rel_name = rel_name[3:].lstrip("/\\")
            try:
                target_file = (ui_dir / rel_name).resolve()
            except Exception:
                self._send_json({"error": "Invalid request path."}, status=400)
                return
            content_type, _ = mimetypes.guess_type(str(target_file))
            if not content_type:
                content_type = "application/octet-stream"

        # Security: Enforce strict containment within ui_dir (block path traversal & drive hopping)
        if ui_dir not in target_file.parents and target_file != (ui_dir / "index.html").resolve():
            self._send_json({"error": "Access denied."}, status=403)
            return

        if not target_file.exists() or not target_file.is_file():
            self._send_json({"error": f"Static UI file not found: {path}"}, status=404)
            return

        file_size = os.path.getsize(target_file)
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(file_size))
        self.send_header("Cache-Control", "no-cache")
        self._send_cors_headers()
        self.end_headers()

        try:
            with open(target_file, "rb") as f:
                while True:
                    data = f.read(32 * 1024)
                    if not data:
                        break
                    self.wfile.write(data)
        except (ConnectionResetError, BrokenPipeError):
            pass


class ObservabilityThreadingServer(ThreadingHTTPServer):
    """Threading HTTP Server holding application references."""
    def __init__(
        self,
        server_address: Tuple[str, int],
        RequestHandlerClass: type,
        workspace_root: Path,
        observability_service: ObservabilityService,
        thumb_lock: Optional[threading.Lock] = None,
    ):
        super().__init__(server_address, RequestHandlerClass)
        self.workspace_root = workspace_root
        self.observability_service = observability_service
        self.thumb_lock = thumb_lock if thumb_lock is not None else threading.Lock()
        self.daemon_threads = True


class SidecarObservabilityServer:
    """
    Lifecycle manager for the True Crime Observability Sidecar HTTP daemon.
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        workspace_root: Optional[Union[str, Path]] = None,
        auto_port: bool = True,
    ):
        if workspace_root is None:
            self.workspace_root = Path(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
        else:
            self.workspace_root = Path(workspace_root).resolve()

        self.host = host
        self.port = self._select_port(host, port, auto_port)
        self.observability_service = ObservabilityService(self.workspace_root)
        self.thumb_lock = threading.Lock()
        self._server: Optional[ObservabilityThreadingServer] = None
        self._thread: Optional[threading.Thread] = None

    def _select_port(self, host: str, preferred_port: int, auto_port: bool) -> int:
        """Verifies if preferred_port is open; if not and auto_port is True, binds an ephemeral port."""
        if preferred_port == 0:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind((host, 0))
                return s.getsockname()[1]

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, preferred_port))
                return preferred_port
            except OSError:
                if not auto_port:
                    raise
                # Pick a dynamic open port
                s.bind((host, 0))
                return s.getsockname()[1]

    def start_background(self) -> str:
        """Starts the server in a background daemon thread."""
        if self._server is not None:
            return self.get_url()

        self._server = ObservabilityThreadingServer(
            (self.host, self.port),
            ObservabilityHTTPRequestHandler,
            self.workspace_root,
            self.observability_service,
            thumb_lock=self.thumb_lock,
        )
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.get_url()


    def stop(self) -> None:
        """Shuts down and cleans up the HTTP server."""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

    def get_url(self) -> str:
        return f"http://{self.host}:{self.port}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Antigravity 2.0 True Crime Observability Sidecar Server")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Port to listen on (default: 8765)")
    args = parser.parse_args()

    server = SidecarObservabilityServer(host=args.host, port=args.port, auto_port=True)
    url = server.start_background()
    print(f"True Crime Observability Sidecar running at: {url}")
    print("Press Ctrl+C to terminate.")

    try:
        while True:
            threading.Event().wait(1.0)
    except KeyboardInterrupt:
        print("\nShutting down sidecar server...")
        server.stop()
        sys.exit(0)


if __name__ == "__main__":
    main()
