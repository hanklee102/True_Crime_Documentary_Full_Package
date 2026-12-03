#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core/gpm_client.py
==================
GPM Login anti-detect browser profile controller.
Interacts with local GPM HTTP API (default port 19995) and SQLite profile database.
"""
import json
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple

sys.stdout.reconfigure(encoding="utf-8")

DEFAULT_GPM_PORT = 19995
GPM_PORT_FILE = r"C:\Users\hanh\AppData\Local\Programs\GPMLogin\api_port.dat"
GPM_DB_FILE = r"C:\Users\hanh\Documents\GPM\profile_data.db"


class GPMClient:
    def __init__(self, port: Optional[int] = None, db_path: Optional[str] = None):
        self.port = port or self._detect_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.db_path = db_path or GPM_DB_FILE

    def _detect_port(self) -> int:
        if os.path.exists(GPM_PORT_FILE):
            try:
                with open(GPM_PORT_FILE, "r", encoding="utf-8") as f:
                    p = int(f.read().strip())
                    if p > 0:
                        return p
            except Exception:
                pass
        return DEFAULT_GPM_PORT

    def _request(self, endpoint: str) -> dict:
        url = f"{self.base_url}{endpoint}"
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            return {"success": False, "message": str(e), "data": None}

    def list_profiles_from_db(self) -> List[Dict[str, str]]:
        if not os.path.exists(self.db_path):
            return []
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        rows = cur.execute("SELECT id, name, raw FROM Profiles").fetchall()
        conn.close()
        out = []
        for pid, name, raw in rows:
            out.append({"id": pid, "name": name, "raw": raw or ""})
        return out

    def find_profile_by_name_or_email(self, query: str) -> Optional[Dict[str, str]]:
        q = query.lower()
        profiles = self.list_profiles_from_db()
        for p in profiles:
            if q in p["name"].lower() or q in p["raw"].lower() or q in p["id"].lower():
                return p
        return None

    def start_profile(self, profile_id: str) -> Tuple[bool, str, dict]:
        res = self._request(f"/api/v3/profiles/start/{profile_id}")
        if res.get("success") and res.get("data"):
            cdp = res["data"].get("remote_debugging_address", "")
            return True, cdp, res["data"]
        
        # If ALREADY_OPEN without reachable CDP, attempt clean restart
        if res.get("message") == "PROFILE_ALREADY_OPEN" or "ALREADY" in str(res.get("message", "")):
            print(f"[GPM] Profile {profile_id} already open. Attempting restart...", flush=True)
            self.close_profile(profile_id)
            time.sleep(3.0)
            res2 = self._request(f"/api/v3/profiles/start/{profile_id}")
            if res2.get("success") and res2.get("data"):
                cdp = res2["data"].get("remote_debugging_address", "")
                return True, cdp, res2["data"]
                
        return False, "", res

    def close_profile(self, profile_id: str) -> dict:
        return self._request(f"/api/v3/profiles/close/{profile_id}")

    def list_started_profiles(self) -> dict:
        return self._request("/api/v3/profiles/started")
