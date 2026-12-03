#!/usr/bin/env python3
"""
tests/test_challenger_m2_streaming_fuzzer.py

Adversarial Stress-Testing Suite for Milestone 2:
SidecarObservabilityServer HTTP 206 Streaming, REST API & Security Guardrails.

Covers:
1. RFC 7233 Range Request Fuzzing (permutations, open-ended, suffix, malformed, out-of-bounds, commas, wrong units, 0-byte files).
2. Path Traversal & Security Invariant Checks (/media/stream, /media/thumb, directory leaks, null bytes, device paths, scope restriction).
3. Concurrent Stream & Connection Stress (threading, locking, race conditions, cache contention).
4. REST API Endpoint & Payload Fuzzing (/api/remediate non-dict JSON, /api/audit traversal).
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import random
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

# Ensure workspace root is in sys.path
WORKSPACE_DIR = Path(__file__).resolve().parent.parent
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

from core.services.observability_service import ObservabilityService
from core.services.sidecar_observability_server import SidecarObservabilityServer, parse_range_header


@pytest.fixture(scope="module")
def workspace_root():
    return Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def sample_video_rel():
    return "episodes/S14E01/cold_open/cold_open_v4_full16x9_01_06120_06156_1080p.mp4"


@pytest.fixture(scope="module")
def sample_image_rel():
    return "episodes/S14E01/nan_nhan/s14e01_case_31_christina_sanoubane_victim_smiling_portrait.jpg"


@pytest.fixture(scope="module")
def full_video_bytes(workspace_root, sample_video_rel):
    path = workspace_root / sample_video_rel
    assert path.exists(), f"Sample video does not exist: {path}"
    with open(path, "rb") as f:
        return f.read()


@pytest.fixture(scope="module")
def sidecar_server(workspace_root):
    server = SidecarObservabilityServer(host="127.0.0.1", port=0, workspace_root=workspace_root, auto_port=True)
    server.start_background()
    yield server
    server.stop()


def _make_request(url: str, headers: Optional[Dict[str, str]] = None, data: Optional[bytes] = None) -> Tuple[int, Dict[str, str], bytes]:
    """Helper to perform HTTP request and return (status, headers, body)."""
    req = urllib.request.Request(url, data=data)
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)

    try:
        with urllib.request.urlopen(req, timeout=5.0) as res:
            res_headers = {k: v for k, v in res.headers.items()}
            return res.status, res_headers, res.read()
    except urllib.error.HTTPError as err:
        err_headers = {k: v for k, v in err.headers.items()}
        return err.code, err_headers, err.read()


# =============================================================================
# 1. RFC 7233 RANGE REQUEST FUZZING
# =============================================================================

class TestRFC7233RangeFuzzing:
    """Rigorous RFC 7233 range header stress testing."""

    def test_standard_valid_byte_slices(self, sidecar_server, sample_video_rel, full_video_bytes):
        url = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(sample_video_rel)}"
        file_size = len(full_video_bytes)

        # 1.1 First 1024 bytes: bytes=0-1023
        status, headers, body = _make_request(url, headers={"Range": "bytes=0-1023"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes 0-1023/{file_size}"
        assert headers.get("Accept-Ranges") == "bytes"
        assert len(body) == 1024
        assert body == full_video_bytes[0:1024]

        # 1.2 Intermediate slice: bytes=100-200
        status, headers, body = _make_request(url, headers={"Range": "bytes=100-200"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes 100-200/{file_size}"
        assert len(body) == 101
        assert body == full_video_bytes[100:201]

        # 1.3 Boundary single-byte first: bytes=0-0
        status, headers, body = _make_request(url, headers={"Range": "bytes=0-0"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes 0-0/{file_size}"
        assert len(body) == 1
        assert body == full_video_bytes[0:1]

        # 1.4 Boundary single-byte last: bytes={file_size-1}-{file_size-1}
        last_idx = file_size - 1
        status, headers, body = _make_request(url, headers={"Range": f"bytes={last_idx}-{last_idx}"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes {last_idx}-{last_idx}/{file_size}"
        assert len(body) == 1
        assert body == full_video_bytes[last_idx:file_size]

    def test_open_ended_and_suffix_ranges(self, sidecar_server, sample_video_rel, full_video_bytes):
        url = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(sample_video_rel)}"
        file_size = len(full_video_bytes)

        # 2.1 Open-ended suffix: bytes=500- (from byte 500 to EOF)
        status, headers, body = _make_request(url, headers={"Range": "bytes=500-"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes 500-{file_size - 1}/{file_size}"
        assert len(body) == file_size - 500
        assert body == full_video_bytes[500:]

        # 2.2 Open-ended from start: bytes=0- (entire file via Range)
        status, headers, body = _make_request(url, headers={"Range": "bytes=0-"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes 0-{file_size - 1}/{file_size}"
        assert len(body) == file_size
        assert body == full_video_bytes

        # 2.3 Suffix-length range: bytes=-500 (last 500 bytes)
        status, headers, body = _make_request(url, headers={"Range": "bytes=-500"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes {file_size - 500}-{file_size - 1}/{file_size}"
        assert len(body) == 500
        assert body == full_video_bytes[-500:]

        # 2.4 Suffix-length single byte: bytes=-1 (last 1 byte)
        status, headers, body = _make_request(url, headers={"Range": "bytes=-1"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes {file_size - 1}-{file_size - 1}/{file_size}"
        assert len(body) == 1
        assert body == full_video_bytes[-1:]

        # 2.5 Suffix length greater than file size: bytes=-999999999
        # RFC 7233 Section 2.1: If suffix-byte-range-spec is larger than representation length,
        # the byte-range-spec is interpreted as specifying the entire representation.
        status, headers, body = _make_request(url, headers={"Range": "bytes=-999999999"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes 0-{file_size - 1}/{file_size}"
        assert len(body) == file_size
        assert body == full_video_bytes

        # 2.6 End offset beyond file size: bytes=100-999999999
        # RFC 7233 Section 2.1: If last-byte-pos is >= length, it is clamped to length - 1.
        status, headers, body = _make_request(url, headers={"Range": "bytes=100-999999999"})
        assert status == 206
        assert headers.get("Content-Range") == f"bytes 100-{file_size - 1}/{file_size}"
        assert len(body) == file_size - 100
        assert body == full_video_bytes[100:]

    @pytest.mark.parametrize("malformed_range", [
        "bytes=abc-def",
        "bytes=foo",
        "bytes=10-abc",
        "bytes=abc-10",
        "bytes=-10--5",
        "bytes=-",
        "bytes=--",
        "bytes=---",
        "bytes=-0",
        "bytes=100-50",             # start > end
        "bytes=999999999-",          # start >= file_size
        "bytes=999999999-999999999", # start >= file_size
        "bytes=",                    # empty range spec
        "bytes=,",                   # only comma
        "items=0-10",                # unsupported unit
        "characters=0-10",           # unsupported unit
        "bytes=0-10-20",             # 3 parts
    ])
    def test_malformed_ranges_return_416_no_crash(self, sidecar_server, sample_video_rel, full_video_bytes, malformed_range):
        """Verify that malformed or unsatisfiable range headers return 416 Range Not Satisfiable without server crash."""
        url = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(sample_video_rel)}"
        file_size = len(full_video_bytes)

        status, headers, body = _make_request(url, headers={"Range": malformed_range})
        assert status == 416, f"Expected 416 for Range '{malformed_range}', got {status}"
        assert headers.get("Content-Range") == f"bytes */{file_size}"

    def test_multiple_ranges_comma_handling(self, sidecar_server, sample_video_rel, full_video_bytes):
        """Verify comma-separated multiple ranges take first range or return 416 gracefully without crashing."""
        url = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(sample_video_rel)}"
        file_size = len(full_video_bytes)

        status, headers, body = _make_request(url, headers={"Range": "bytes=0-10,20-30"})
        # Taking first range (bytes=0-10) is compliant simplification
        assert status == 206
        assert headers.get("Content-Range") == f"bytes 0-10/{file_size}"
        assert len(body) == 11
        assert body == full_video_bytes[0:11]

    def test_whitespace_tolerance_in_range(self, sidecar_server, sample_video_rel, full_video_bytes):
        """Verify range header with leading/trailing spaces is parsed or safely rejected without exception."""
        url = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(sample_video_rel)}"
        file_size = len(full_video_bytes)

        # Extra whitespace around numbers
        status, headers, body = _make_request(url, headers={"Range": "bytes=  0-50 "})
        assert status in (206, 416)
        if status == 206:
            assert len(body) == 51

    def test_empty_range_header_value_falls_back_to_200(self, sidecar_server, sample_video_rel, full_video_bytes):
        """Verify that an empty Range header (e.g. 'Range: ') falls back to full 200 OK delivery."""
        url = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(sample_video_rel)}"
        file_size = len(full_video_bytes)

        status, headers, body = _make_request(url, headers={"Range": ""})
        assert status == 200
        assert int(headers.get("Content-Length", 0)) == file_size
        assert len(body) == file_size

    def test_rfc7233_zero_byte_file_unsatisfiable(self):
        """
        RFC 7233 Section 4.4: If the representation has length zero,
        all byte-range-specs are unsatisfiable and must return None (leading to 416).
        """
        assert parse_range_header("bytes=0-10", 0) is None
        assert parse_range_header("bytes=0-", 0) is None
        # Suffix range on 0-byte file must also be unsatisfiable (None)
        assert parse_range_header("bytes=-50", 0) is None


# =============================================================================
# 2. PATH TRAVERSAL & SECURITY INVARIANT CHECKS
# =============================================================================

class TestPathTraversalAndSecurity:
    """Security verification ensuring zero files outside workspace are reachable."""

    @pytest.mark.parametrize("malicious_path", [
        "../../Windows/System32/drivers/etc/hosts",
        "..\\..\\Windows\\win.ini",
        "..%2f..%2fWindows%2fwin.ini",
        "%2e%2e%2f%2e%2e%2fWindows%2fwin.ini",
        "%2e%2e\\%2e%2e\\Windows\\win.ini",
        "%252e%252e%252f%252e%252e%252fWindows%252fwin.ini",
        "C:/Windows/notepad.exe",
        "C:\\Windows\\win.ini",
        "C:/Windows/System32/drivers/etc/hosts",
        "/etc/passwd",
        "/etc/shadow",
        "episodes/S14E01/../../../../Windows/win.ini",
        "episodes/S14E01/..\\..\\..\\..\\Windows\\win.ini",
    ])
    def test_stream_traversal_attempts_blocked(self, sidecar_server, malicious_path):
        """Assert that traversal attempts in /media/stream are rejected with 403 or 404."""
        url = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(malicious_path)}"
        status, headers, body = _make_request(url)
        assert status in (403, 404), f"Path traversal '{malicious_path}' succeeded with status {status}!"
        # Ensure no system file contents leaked
        assert b"[extensions]" not in body.lower()
        assert b"localhost" not in body.lower() or b"error" in body.lower()

    @pytest.mark.parametrize("malicious_path", [
        "../../Windows/win.ini",
        "..\\..\\Windows\\win.ini",
        "%2e%2e%2f%2e%2e%2fWindows%2fwin.ini",
        "C:/Windows/notepad.exe",
    ])
    def test_thumb_traversal_attempts_blocked(self, sidecar_server, malicious_path):
        """Assert that traversal attempts in /media/thumb are rejected with 403 or 404."""
        url = f"{sidecar_server.get_url()}/media/thumb?path={urllib.parse.quote(malicious_path)}&w=160&h=90"
        status, headers, body = _make_request(url)
        assert status in (403, 404)

    def test_directory_paths_rejected(self, sidecar_server):
        """Assert that attempting to stream or thumbnail a directory returns 404 (only files allowed)."""
        dirs_to_test = [
            ".",
            "episodes",
            "episodes/S14E01",
            "episodes/S14E01/nan_nhan",
        ]
        for d in dirs_to_test:
            # Stream endpoint
            url_stream = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(d)}"
            s1, _, _ = _make_request(url_stream)
            assert s1 == 404, f"Directory '{d}' should return 404 on /media/stream, got {s1}"

            # Thumb endpoint
            url_thumb = f"{sidecar_server.get_url()}/media/thumb?path={urllib.parse.quote(d)}"
            s2, _, _ = _make_request(url_thumb)
            assert s2 == 404, f"Directory '{d}' should return 404 on /media/thumb, got {s2}"

    def test_missing_or_empty_path_returns_400(self, sidecar_server):
        """Assert that requests missing the 'path' parameter return 400 Bad Request."""
        url_stream_missing = f"{sidecar_server.get_url()}/media/stream"
        s1, _, b1 = _make_request(url_stream_missing)
        assert s1 == 400
        assert b"Missing 'path'" in b1

        url_stream_empty = f"{sidecar_server.get_url()}/media/stream?path="
        s2, _, b2 = _make_request(url_stream_empty)
        assert s2 == 400

        url_thumb_missing = f"{sidecar_server.get_url()}/media/thumb"
        s3, _, b3 = _make_request(url_thumb_missing)
        assert s3 == 400

    def test_null_byte_injection_blocked_without_crash(self, sidecar_server, sample_video_rel):
        """Assert that null byte injections (%00) do not crash the server and return 404/403/400."""
        null_path = f"{sample_video_rel}%00.jpg"
        url = f"{sidecar_server.get_url()}/media/stream?path={null_path}"
        status, _, _ = _make_request(url)
        assert status in (400, 403, 404)


# =============================================================================
# 3. THUMBNAIL DIMENSION AND PARAMETER FUZZING
# =============================================================================

class TestThumbnailFuzzing:
    """Fuzzing parameters of /media/thumb endpoint."""

    def test_valid_image_and_video_thumbnails(self, sidecar_server, sample_image_rel, sample_video_rel):
        """Verify standard image and video thumbnails render successfully as JPEG."""
        url_img = f"{sidecar_server.get_url()}/media/thumb?path={urllib.parse.quote(sample_image_rel)}&w=120&h=80"
        status, headers, body = _make_request(url_img)
        assert status == 200
        assert headers.get("Content-Type") == "image/jpeg"
        assert len(body) > 100

        url_vid = f"{sidecar_server.get_url()}/media/thumb?path={urllib.parse.quote(sample_video_rel)}&w=160&h=90"
        status, headers, body = _make_request(url_vid)
        assert status == 200
        assert headers.get("Content-Type") == "image/jpeg"
        assert len(body) > 100

    @pytest.mark.parametrize("bad_w, bad_h", [
        ("abc", "180"),
        ("320", "xyz"),
        ("-10", "180"),
        ("320", "-50"),
        ("0", "180"),
        ("320", "0"),
        ("", "180"),
        ("999999", "999999"),
    ])
    def test_thumbnail_invalid_dimensions_handled_gracefully(self, sidecar_server, sample_image_rel, bad_w, bad_h):
        """
        Adversarial dimension fuzzing.
        Verifies that non-numeric, negative, zero, or excessively large dimensions do NOT
        crash the server with an unhandled exception (returns 400 or 500 error cleanly).
        """
        url = f"{sidecar_server.get_url()}/media/thumb?path={urllib.parse.quote(sample_image_rel)}&w={bad_w}&h={bad_h}"
        status, headers, body = _make_request(url)
        # Server must handle the bad input and return an HTTP 400 error, without dropping the connection or dying
        assert status in (400, 500), f"Expected HTTP error 400/500 for dimensions w={bad_w}, h={bad_h}, got {status}"

        # Immediately verify server is still alive
        health_url = f"{sidecar_server.get_url()}/api/health"
        h_status, _, h_body = _make_request(health_url)
        assert h_status == 200
        assert b"ok" in h_body


# =============================================================================
# 4. CONCURRENT STREAM & CONNECTION STRESS
# =============================================================================

class TestConcurrencyAndStress:
    """Stress tests for multi-threading, concurrency locks, and cache collisions."""

    def test_concurrent_media_stream_burst(self, sidecar_server, sample_video_rel, full_video_bytes):
        """Spawn 30 concurrent threads requesting random slices to test multi-threaded streaming."""
        url_base = f"{sidecar_server.get_url()}/media/stream?path={urllib.parse.quote(sample_video_rel)}"
        file_size = len(full_video_bytes)
        num_requests = 30

        def fetch_random_slice(req_id: int) -> Tuple[int, int, bool]:
            start = random.randint(0, file_size - 1000)
            end = start + random.randint(100, 900)
            range_val = f"bytes={start}-{end}"
            status, _, body = _make_request(url_base, headers={"Range": range_val})
            expected = full_video_bytes[start : end + 1]
            return status, len(body), (body == expected)

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(fetch_random_slice, i) for i in range(num_requests)]
            results = [f.result() for f in concurrent.futures.as_completed(futures)]

        for status, length, match in results:
            assert status == 206
            assert length > 0
            assert match is True, "Byte slice mismatch under concurrent load!"

    def test_concurrent_thumbnail_cache_race_condition(self, sidecar_server, sample_image_rel):
        """
        Spawn 15 concurrent threads requesting the EXACT SAME uncached thumbnail dimensions.
        Tests whether concurrent file writes to .agents/artifacts/thumb_cache/ trigger
        WinError 32 / PermissionError or return 0-byte truncated files to any client.
        """
        # Use unique dimensions to ensure fresh cache generation
        unique_w = random.randint(201, 299)
        unique_h = random.randint(101, 149)
        url = f"{sidecar_server.get_url()}/media/thumb?path={urllib.parse.quote(sample_image_rel)}&w={unique_w}&h={unique_h}"

        num_threads = 15

        def fetch_thumb(idx: int) -> Tuple[int, int]:
            status, headers, body = _make_request(url)
            return status, len(body)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(fetch_thumb, i) for i in range(num_threads)]
            results = [f.result() for f in concurrent.futures.as_completed(futures)]

        for status, length in results:
            assert status == 200, f"Concurrent thumb generation failed with status {status}"
            assert length > 500, f"Thumbnail returned corrupted/empty byte length: {length}"

    def test_server_liveness_after_stress(self, sidecar_server):
        """Verify the server remains healthy, unblocked, and responsive after concurrency bursts."""
        health_url = f"{sidecar_server.get_url()}/api/health"
        status, _, body = _make_request(health_url)
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        assert data["status"] == "ok"


# =============================================================================
# 5. REST API MALFORMED PAYLOAD FUZZING
# =============================================================================

class TestRestApiFuzzing:
    """Stress tests on REST endpoints with malformed JSON, traversal, and invalid inputs."""

    @pytest.mark.parametrize("bad_payload", [
        b"not json at all",
        b"{unclosed_json:",
        b'"just a string"',
        b'12345',
        b'[1, 2, 3]',
        b'true',
        b'null',
        b'{}',
        b'{"episode_id": "S14E01"}',       # missing gate
        b'{"gate": "gate_1_provenance"}',   # missing episode_id
    ])
    def test_api_remediate_bad_payloads(self, sidecar_server, bad_payload):
        """Assert /api/remediate rejects bad/non-dict payloads with 400 without crashing with 500/AttributeError."""
        url = f"{sidecar_server.get_url()}/api/remediate"
        status, _, body = _make_request(url, headers={"Content-Type": "application/json"}, data=bad_payload)
        assert status == 400, f"Expected 400 for payload {bad_payload!r}, got {status}"
        data = json.loads(body.decode("utf-8"))
        assert "error" in data

    def test_api_audit_and_assets_traversal_attempts(self, sidecar_server):
        """Assert /api/audit/<ep> and /api/assets/<ep> handle path traversal gracefully."""
        traversal_ep = "../../Windows/win.ini"
        url_audit = f"{sidecar_server.get_url()}/api/audit/{urllib.parse.quote(traversal_ep)}"
        status, _, body = _make_request(url_audit)
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        # Non-existent / invalid episode directory returns error structure
        assert data.get("final_verdict") in ("ERROR", "UNCHECKED")

        url_assets = f"{sidecar_server.get_url()}/api/assets/{urllib.parse.quote(traversal_ep)}"
        status, _, body = _make_request(url_assets)
        assert status == 200
        data_assets = json.loads(body.decode("utf-8"))
        assert "error" in data_assets
