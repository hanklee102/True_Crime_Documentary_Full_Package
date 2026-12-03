#!/usr/bin/env python3
"""
Forensic Files Season 14 — Suno.com 4-Act Music Generator & Collector (GPM CDP)
===============================================================================
Automates single-episode 4-Act music generation on https://suno.com/create?mode=CUSTOM
via an active GPM Login Chrome session (Playwright CDP) and collects user-downloaded
tracks from C:\\Users\\hanh\\Downloads into:
  1. episodes/<EPISODE_ID>/suno_music/
  2. assets/suno_audio_library/<EPISODE_ID>/

Usage:
  python scripts/suno_browser_generator.py --status
  python scripts/suno_browser_generator.py --submit --episode S14E03
  python scripts/suno_browser_generator.py --submit --next
  python scripts/suno_browser_generator.py --collect --episode S14E03
  python scripts/suno_browser_generator.py --collect --episode S14E03 --and-submit-next
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
MASTER_CATALOG_PATH = WORKSPACE_ROOT / "output_marathon_2h" / "s14_suno_4act_prompts_master_catalog.json"
SUNO_LIBRARY_ROOT = WORKSPACE_ROOT / "assets" / "suno_audio_library"
STATE_FILE_PATH = SUNO_LIBRARY_ROOT / "current_suno_submission.json"
DOWNLOADS_DIR = Path(os.path.expanduser("~")) / "Downloads"

EPISODE_QUEUE = [f"S14E{i:02d}" for i in range(3, 22)]

CANONICAL_ACT_ALIASES = {
    1: "suno_cue_01_act1_cold_open",
    2: "suno_cue_02_act2_investigation",
    3: "suno_cue_03_act3_breakthrough_climax",
    4: "suno_cue_04_act4_verdict",
}

SHORT_ACT_TAGS = {
    1: "Act1_Cold_Open",
    2: "Act2_Investigation",
    3: "Act3_Breakthrough_Climax",
    4: "Act4_Verdict_Resolution",
}


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def ensure_suno_authenticated(page) -> None:
    """
    Automatically sign in AND register a brand-new GPM Google account on Suno.com:
      1. If on `/sign-in`, click `button:has-text("Continue with Google")` and wait for redirect to `accounts.google.com`.
      2. If on `accounts.google.com`, select the first Google account (`[data-identifier]`)
         and click `Continue` / `Tiếp tục` on the OAuth consent screen if shown.
      3. If on `/auth/birthday` (new Suno registration), fill `05` / `15` / `1992` and click `Continue`.
      4. Dismiss any onboarding survey (`Skip`) and ensure `https://suno.com/create?mode=CUSTOM` is loaded.
    """
    for round_idx in range(6):
        url = page.url
        print(f"  [AUTH CHECK {round_idx + 1}/6] Current URL: {url}")

        # Case 1: Already on /create with Styles input visible
        if "suno.com/create" in url and page.locator('textarea[aria-label="Styles"]').count() > 0:
            print("  [AUTH OK] Logged in and on Suno Custom Create page.")
            return

        # Case 2: Google OAuth account chooser / consent screen (accounts.google.com)
        if "accounts.google.com" in url:
            print("  [AUTH GOOGLE] On accounts.google.com — selecting Google account...")
            page.keyboard.press("Escape")
            time.sleep(0.3)
            acct = page.locator("[data-identifier], [data-email]").first
            if acct.count() > 0:
                acct.click(force=True)
                time.sleep(4)
            # Check for OAuth second step Continue / Tiếp tục button
            if "accounts.google.com" in page.url:
                consent_btn = page.locator(
                    'button:has-text("Continue"), button:has-text("Tiếp tục"), '
                    'button:has-text("Allow"), button:has-text("Cho phép"), #submit_approve_access'
                )
                if consent_btn.count() > 0:
                    consent_btn.last.click(force=True)
                    time.sleep(5)
            continue

        # Case 3: Birthday registration screen (/auth/birthday)
        if "/auth/birthday" in url:
            print("  [AUTH REGISTER] New Suno account detected on /auth/birthday — filling 05/15/1992...")
            inps = page.locator("input")
            if inps.count() >= 3:
                inps.nth(0).fill("05")
                inps.nth(1).fill("15")
                inps.nth(2).fill("1992")
            elif inps.count() == 1:
                inps.first.fill("1992-05-15")
            time.sleep(0.5)
            cont_btn = page.locator('button:has-text("Continue")')
            if cont_btn.count() > 0:
                cont_btn.first.click()
                time.sleep(6)
            continue

        # Case 4: Onboarding page (/onboarding -> "Continue with Free" / "Skip" / "Let's make your first song")
        if "/onboarding" in url:
            print("  [AUTH ONBOARDING] On /onboarding — clicking 'Continue with Free' / 'Skip'...")
            free_btn = page.locator('button:has-text("Continue with Free")')
            if free_btn.count() > 0:
                free_btn.first.click(force=True)
                time.sleep(3)
            skip_el = page.get_by_text("Skip", exact=True)
            if skip_el.count() > 0:
                skip_el.first.click(force=True)
                time.sleep(3)
            if "/onboarding" not in page.url and "suno.com/create" not in page.url:
                page.goto("https://suno.com/create?mode=CUSTOM", wait_until="domcontentloaded", timeout=60000)
                time.sleep(4)
            continue

        # Case 5: Suno /sign-in page -> click "Continue with Google" button and DO NOT navigate away immediately
        if "/sign-in" in url or "/sign-up" in url:
            print("  [AUTH SIGN-IN] On Suno sign-in page — clicking 'Continue with Google' button...")
            g_btn = page.locator('button:has-text("Continue with Google"), button:has-text("Google")')
            if g_btn.count() > 0:
                g_btn.first.click()
                time.sleep(5)
            continue

        # Case 6: Other non-create page -> click Skip if visible and navigate to /create?mode=CUSTOM
        skip_btn = page.get_by_text("Skip", exact=True)
        if skip_btn.count() > 0:
            try:
                skip_btn.first.click(force=True, timeout=2000)
                time.sleep(2)
            except Exception:
                pass

        if "suno.com/create" not in page.url or "mode=CUSTOM" not in page.url:
            page.goto("https://suno.com/create?mode=CUSTOM", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
        else:
            # On /create?mode=CUSTOM after first-time onboarding, click 'Custom' tab if Styles box isn't shown yet
            custom_btn = page.locator('button:has-text("Custom")')
            if custom_btn.count() > 0:
                try:
                    custom_btn.first.click(force=True, timeout=2000)
                    time.sleep(2)
                except Exception:
                    pass


def switch_gpm_profile_and_login(profile_query: str) -> int:
    """
    Find a GPM profile by name or ID via http://127.0.0.1:19995/api/v3/profiles,
    close any stale lock via /api/v3/profiles/close/<id>, start the profile via
    /api/v3/profiles/start/<id>, complete Suno Google OAuth + /auth/birthday registration
    if the account has never registered on Suno, and return the new CDP port.
    """
    import urllib.request

    with urllib.request.urlopen("http://127.0.0.1:19995/api/v3/profiles", timeout=10) as resp:
        profiles_data = json.loads(resp.read().decode("utf-8")).get("data", [])

    q = profile_query.strip().lower()
    matched = None
    for p in profiles_data:
        if p.get("id", "").lower() == q or p.get("name", "").lower() == q or q in p.get("name", "").lower():
            matched = p
            break

    if not matched:
        raise ValueError(f"GPM profile '{profile_query}' not found in /api/v3/profiles")

    prof_id = matched["id"]
    prof_name = matched["name"]
    print(f"[GPM SWITCH] Switching to profile '{prof_name}' (id={prof_id})...")

    # Close any currently running Chrome CDP profiles and clear stale lock on target profile
    try:
        urllib.request.urlopen(f"http://127.0.0.1:19995/api/v3/profiles/close/{prof_id}", timeout=8).read()
    except Exception:
        pass
    time.sleep(1.5)

    with urllib.request.urlopen(f"http://127.0.0.1:19995/api/v3/profiles/start/{prof_id}", timeout=20) as s_resp:
        start_json = json.loads(s_resp.read().decode("utf-8"))

    if not start_json.get("success"):
        raise RuntimeError(f"Failed to start GPM profile {prof_name}: {start_json}")

    debug_addr = start_json["data"]["remote_debugging_address"]
    port = int(debug_addr.split(":")[-1])
    print(f"[GPM SWITCH] Profile '{prof_name}' started on CDP port {port} ({debug_addr})")

    # Connect and ensure Suno is logged in & registered
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://suno.com/create?mode=CUSTOM", wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)
        ensure_suno_authenticated(page)
        print(f"[GPM SWITCH] Ready on URL: {page.url}")

    return port


def discover_cdp_port(explicit_port: Optional[int] = None) -> int:
    """Auto-discover active GPM Chrome remote debugging port."""
    if explicit_port:
        return explicit_port

    try:
        ps_cmd = (
            "Get-CimInstance Win32_Process -Filter \"name = 'chrome.exe'\" | "
            "ForEach-Object { if ($_.CommandLine -match '--remote-debugging-port=(\\d+)') { $matches[1] } } | "
            "Select-Object -Unique"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=8,
        )
        ports = [int(line.strip()) for line in res.stdout.splitlines() if line.strip().isdigit()]
        if ports:
            return ports[-1]
    except Exception as exc:
        print(f"[WARN] PowerShell port discovery failed: {exc}")

    return 54238


def load_episode_spec(episode_id: str) -> Dict[str, Any]:
    """Load the 4-Act prompt specification for an episode."""
    ep_id = episode_id.upper()
    ep_spec_path = WORKSPACE_ROOT / "episodes" / ep_id / "ho_so_tai_lieu" / "suno_4act_prompt_specification.json"
    if ep_spec_path.is_file():
        return json.loads(ep_spec_path.read_text(encoding="utf-8"))

    if MASTER_CATALOG_PATH.is_file():
        catalog_data = json.loads(MASTER_CATALOG_PATH.read_text(encoding="utf-8"))
        ep_data = catalog_data.get("catalog", {}).get(ep_id)
        if ep_data:
            return ep_data

    raise FileNotFoundError(f"Could not find Suno 4-Act prompt specification for {ep_id}")


def sanitize_metatags_for_instrumental(raw_metatags: str) -> str:
    """
    Convert parenthesized stage directions `( ... )` into square-bracket metatags `[ ... ]`
    so Suno v3.5/v4 Custom Mode treats all lines strictly as instrumental cues rather than
    sung backing ad-libs.
    """
    lines = []
    for line in raw_metatags.splitlines():
        stripped = line.strip()
        if stripped.startswith("(") and stripped.endswith(")"):
            inner = stripped[1:-1].strip()
            lines.append(f"[{inner}]")
        else:
            lines.append(line)
    text = "\n".join(lines)
    if not text.lstrip().startswith("[Instrumental]"):
        text = "[Instrumental]\n" + text
    return text


def format_suno_song_title(episode_id: str, act: Dict[str, Any]) -> str:
    """Format a concise, deterministic Song Title for Suno & Downloads matching."""
    ep_id = episode_id.upper()
    act_num = int(act["act_number"])
    tempo = int(act["tempo_bpm"])
    tag = SHORT_ACT_TAGS.get(act_num, f"Act{act_num}")
    return f"Forensic_{ep_id}_{tag}_{tempo}BPM"


def get_episode_collection_status(episode_id: str) -> Dict[str, Any]:
    """Check whether an episode already has collected Suno audio files."""
    ep_id = episode_id.upper()
    ep_dir = WORKSPACE_ROOT / "episodes" / ep_id / "suno_music"
    lib_dir = SUNO_LIBRARY_ROOT / ep_id
    manifest_path = ep_dir / "suno_collection_manifest.json"

    ep_files = sorted(list(ep_dir.glob("*.mp3")) + list(ep_dir.glob("*.wav"))) if ep_dir.is_dir() else []
    lib_files = sorted(list(lib_dir.glob("*.mp3")) + list(lib_dir.glob("*.wav"))) if lib_dir.is_dir() else []

    acts_covered = set()
    for f in ep_files:
        for act_num in (1, 2, 3, 4):
            if re.search(rf"(act[_\-\s]*{act_num}|cue[_\-\s]*0?{act_num})", f.name, re.IGNORECASE):
                acts_covered.add(act_num)

    return {
        "episode_id": ep_id,
        "complete": len(acts_covered) >= 4,
        "acts_covered": sorted(acts_covered),
        "ep_dir": str(ep_dir),
        "lib_dir": str(lib_dir),
        "ep_file_count": len(ep_files),
        "lib_file_count": len(lib_files),
        "has_manifest": manifest_path.is_file(),
    }


def print_queue_status() -> Optional[str]:
    """Print status table for all episodes in EPISODE_QUEUE and return next pending episode."""
    print("=" * 95)
    print("FORENSIC FILES S14 — SUNO 4-ACT MUSIC GENERATION & COLLECTION STATUS")
    print("=" * 95)
    next_pending: Optional[str] = None
    completed_count = 0

    for ep_id in EPISODE_QUEUE:
        st = get_episode_collection_status(ep_id)
        try:
            spec = load_episode_spec(ep_id)
            case_name = spec.get("case_name", "")[:52]
        except Exception:
            case_name = "(Missing Spec)"

        if st["complete"]:
            completed_count += 1
            badge = "DONE (4/4 Acts)"
        else:
            if next_pending is None:
                next_pending = ep_id
            badge = f"PENDING ({len(st['acts_covered'])}/4 Acts)"

        print(
            f"  {ep_id} | {badge:<18} | files={st['ep_file_count']:<2} | {case_name}"
        )

    print("-" * 95)
    print(f"Total Completed: {completed_count}/{len(EPISODE_QUEUE)} | Next Pending Episode: {next_pending or 'NONE'}")
    if STATE_FILE_PATH.is_file():
        try:
            state = json.loads(STATE_FILE_PATH.read_text(encoding="utf-8"))
            print(
                f"Active Submission State: {state.get('episode_id')} "
                f"(submitted at {state.get('submitted_at_local')}, status={state.get('status')})"
            )
        except Exception:
            pass
    print("=" * 95)
    return next_pending


def extract_share_links_for_episode(
    episode_id: Optional[str] = None,
    cdp_port: Optional[int] = None,
    limit: int = 8,
) -> List[Dict[str, str]]:
    """
    Automatically extract short `https://suno.com/s/...` Share links for the top songs
    of `episode_id` (or top `limit` songs in the workspace) by invoking Share -> Copy Link
    or capturing the share endpoint, and also inject a 1-click `[Copy Share Link]` button
    into the Suno workspace rows.
    """
    from playwright.sync_api import sync_playwright

    port = discover_cdp_port(cdp_port)
    cdp_url = f"http://127.0.0.1:{port}"
    ep_filter = (episode_id or "").strip().lower()

    results: List[Dict[str, str]] = []
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0]
        page = next((pg for pg in context.pages if "suno.com" in pg.url), None)
        if page is None:
            print("[WARN] No active suno.com tab found.")
            return []

        page.bring_to_front()
        page.keyboard.press("Escape")
        page.evaluate("() => document.querySelectorAll('.modal-overlay').forEach(el => el.remove())")
        time.sleep(0.3)

        # Hook navigator.clipboard.writeText to capture copied share links
        page.evaluate(
            """() => {
                window.__lastCopiedUrl = null;
                if (navigator.clipboard) {
                    const orig = navigator.clipboard.writeText.bind(navigator.clipboard);
                    navigator.clipboard.writeText = async (text) => {
                        window.__lastCopiedUrl = text;
                        try { await orig(text); } catch (e) {}
                    };
                }
            }"""
        )

        last_share_api_url: List[str] = []

        def on_res(r):
            if "/a/api/share/link" in r.url and r.request.method == "POST":
                try:
                    data = r.json()
                    if data.get("link"):
                        last_share_api_url.append(data["link"])
                except Exception:
                    pass

        page.on("response", on_res)

        # Find unique song UUIDs matching episode_id (deduplicate by title + keep top 2 per Act title)
        song_items = page.evaluate(
            """({epFilter, maxItems}) => {
                const anchors = Array.from(document.querySelectorAll('a[href^="/song/"]'));
                const seen = new Set();
                const titleCounts = {};
                const out = [];
                for (const a of anchors) {
                    const href = a.getAttribute('href') || '';
                    const text = (a.innerText || '').trim();
                    const m = href.match(/^\\/song\\/([0-9a-f\\-]{36})/i);
                    if (m && text.length > 0 && !seen.has(m[1])) {
                        if (!epFilter || text.toLowerCase().includes(epFilter)) {
                            seen.add(m[1]);
                            titleCounts[text] = (titleCounts[text] || 0) + 1;
                            if (titleCounts[text] <= 2) {
                                out.push({ id: m[1], title: text, href: href });
                            }
                        }
                    }
                }
                return out.slice(0, maxItems);
            }""",
            {"epFilter": ep_filter, "maxItems": limit},
        )

        for idx, item in enumerate(song_items, start=1):
            song_id = item["id"]
            title = item["title"]
            page.evaluate(
                """() => {
                    window.__lastCopiedUrl = null;
                    document.querySelectorAll('.modal-overlay').forEach(el => el.remove());
                }"""
            )
            prev_api_len = len(last_share_api_url)

            # Right-click the song anchor to open context menu
            anchor = page.locator(f'a[href="/song/{song_id}"]').first
            try:
                anchor.scroll_into_view_if_needed(timeout=2000)
                anchor.click(button="right", force=True, timeout=2000)
                time.sleep(0.35)

                # Click Share inside the active context menu portal (use .last with force=True)
                share_item = page.locator('[data-base-ui-portal] :text-is("Share"), [role="menuitem"]:has-text("Share")')
                if share_item.count() == 0:
                    share_item = page.get_by_text("Share", exact=True)
                if share_item.count() > 0:
                    share_item.last.click(force=True, timeout=2000)
                    # Wait up to 2.0s for /a/api/share/link POST response
                    t_s = time.time()
                    while time.time() - t_s < 2.0:
                        if len(last_share_api_url) > prev_api_len:
                            break
                        time.sleep(0.15)

                    # Click Copy Link inside Share to... modal
                    copy_btn = page.get_by_text("Copy Link", exact=True)
                    if copy_btn.count() > 0:
                        copy_btn.last.click(force=True, timeout=2000)
                        time.sleep(0.35)

                page.keyboard.press("Escape")
                time.sleep(0.2)
            except Exception as exc:
                print(f"  [WARN] Could not click Share for {song_id}: {exc}")
                page.keyboard.press("Escape")

            api_share_url = last_share_api_url[-1] if len(last_share_api_url) > prev_api_len else None
            copied_url = (
                api_share_url
                or page.evaluate("() => window.__lastCopiedUrl")
                or f"https://suno.com/song/{song_id}"
            )
            results.append(
                {
                    "index": idx,
                    "id": song_id,
                    "title": title,
                    "share_url": copied_url,
                    "song_url": f"https://suno.com/song/{song_id}",
                }
            )
            print(f"  {idx:02d}. {title:<50} -> {copied_url}")

    return results


def check_suno_cooldown_or_daily_limit(page) -> Tuple[str, int, str]:
    """
    Inspect the Suno page for 'Create again in ...' messages.
    Returns (status_type, seconds, raw_label):
      - ('OK', 0, '') if no limit is active
      - ('SHORT_COOLDOWN', wait_seconds, 'MM:SS') if a short (< 10 min) rate-limit cooldown is active
      - ('DAILY_LIMIT', wait_seconds, 'HH:MM:SS') if the 24h daily credit/song limit is reached
    """
    body_text = page.evaluate("() => document.body.innerText || ''")
    # Check 3-part HH:MM:SS first (e.g. 'Create again in 19:40:08')
    m_hms = re.search(r"Create again in\s+(\d+):(\d+):(\d+)", body_text, re.IGNORECASE)
    if m_hms:
        hrs, mins, secs = int(m_hms.group(1)), int(m_hms.group(2)), int(m_hms.group(3))
        total_sec = hrs * 3600 + mins * 60 + secs
        return ("DAILY_LIMIT", total_sec, f"{hrs}:{mins:02d}:{secs:02d}")

    # Check 2-part MM:SS (e.g. 'Create again in 3:13')
    m_ms = re.search(r"Create again in\s+(\d+):(\d+)", body_text, re.IGNORECASE)
    if m_ms:
        mins, secs = int(m_ms.group(1)), int(m_ms.group(2))
        total_sec = mins * 60 + secs
        if total_sec >= 900:
            return ("DAILY_LIMIT", total_sec, f"{mins}:{secs:02d}")
        return ("SHORT_COOLDOWN", total_sec + 4, f"{mins}:{secs:02d}")

    return ("OK", 0, "")


def inspect_suno_workspace_feed(cdp_port: Optional[int] = None, limit: int = 16) -> List[Dict[str, str]]:
    """Inspect top songs currently shown in the Suno workspace feed and check daily limit status."""
    from playwright.sync_api import sync_playwright

    port = discover_cdp_port(cdp_port)
    cdp_url = f"http://127.0.0.1:{port}"
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0]
        page = next((pg for pg in context.pages if "suno.com" in pg.url), None)
        if page is None:
            print("[WARN] No active suno.com tab found.")
            return []
        limit_type, limit_sec, limit_label = check_suno_cooldown_or_daily_limit(page)
        dom_links = page.evaluate(
            """(maxItems) => {
                const anchors = Array.from(document.querySelectorAll('a[href^="/song/"]'));
                const seen = new Set();
                const out = [];
                for (const a of anchors) {
                    const href = a.getAttribute('href') || '';
                    const text = (a.innerText || '').trim();
                    const m = href.match(/^\\/song\\/([0-9a-f\\-]{36})/i);
                    if (m && text.length > 0 && !seen.has(m[1])) {
                        seen.add(m[1]);
                        out.push({
                            id: m[1],
                            title: text,
                            url: 'https://suno.com/song/' + m[1]
                        });
                    }
                }
                return out.slice(0, maxItems);
            }""",
            limit,
        )
        print("=" * 95)
        print(f"[SUNO ACCOUNT STATUS] Limit={limit_type} ({limit_label or 'Ready to create'})")
        print(f"[SUNO WORKSPACE FEED] Top {len(dom_links)} songs:")
        for idx, item in enumerate(dom_links, start=1):
            print(f"  {idx:02d}. {item['title']:<52} | {item['url']}")
        print("=" * 95)
        return dom_links


def submit_episode_to_suno(
    episode_id: str,
    cdp_port: Optional[int] = None,
    wait_for_complete_sec: int = 75,
    only_act: Optional[int] = None,
    only_acts: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """
    Connect to GPM Chrome via CDP, open https://suno.com/create?mode=CUSTOM,
    and submit the 4 Acts for `episode_id` (or specific `only_act` / `only_acts`).
    """
    from playwright.sync_api import sync_playwright

    ep_id = episode_id.upper()
    spec = load_episode_spec(ep_id)
    acts = sorted(spec["acts"], key=lambda a: int(a["act_number"]))
    if only_acts:
        acts = [a for a in acts if int(a["act_number"]) in set(only_acts)]
    elif only_act is not None:
        acts = [a for a in acts if int(a["act_number"]) == int(only_act)]
    elif len(acts) != 4:
        raise ValueError(f"Expected 4 acts for {ep_id}, found {len(acts)}")

    port = discover_cdp_port(cdp_port)
    cdp_url = f"http://127.0.0.1:{port}"
    print("=" * 95)
    print(f"[SUNO SUBMIT] Episode: {ep_id} — {spec.get('case_name')}")
    print(f"[SUNO SUBMIT] Connecting to GPM Chrome CDP at {cdp_url} ...")
    print("=" * 95)

    submitted_acts: List[Dict[str, Any]] = []
    captured_batches: List[List[Dict[str, Any]]] = []

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0]

        page = None
        for pg in context.pages:
            if "suno.com" in pg.url or "accounts.google.com" in pg.url:
                page = pg
                break
        if page is None:
            page = context.pages[0] if context.pages else context.new_page()

        def on_response(response):
            if "/api/generate/" in response.url and response.request.method == "POST":
                try:
                    data = response.json()
                    clips = data.get("clips", [])
                    if clips:
                        batch = [
                            {
                                "id": c.get("id"),
                                "title": c.get("title"),
                                "status": c.get("status"),
                                "url": f"https://suno.com/song/{c.get('id')}",
                            }
                            for c in clips
                            if c.get("id")
                        ]
                        captured_batches.append(batch)
                except Exception:
                    pass

        page.on("response", on_response)

        page.bring_to_front()
        if "suno.com" not in page.url and "accounts.google.com" not in page.url:
            print("Navigating to https://suno.com/create?mode=CUSTOM ...")
            page.goto("https://suno.com/create?mode=CUSTOM", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
        else:
            time.sleep(2)

        ensure_suno_authenticated(page)

        # Ensure Custom button is active if visible
        custom_btn = page.locator('button:has-text("Custom")')
        if custom_btn.count() > 0:
            try:
                custom_btn.first.click(timeout=3000)
                time.sleep(1)
            except Exception:
                pass

        submit_start_epoch = time.time()

        for act in acts:
            act_num = int(act["act_number"])
            song_title = format_suno_song_title(ep_id, act)
            base_style = act["style_prompt_suno"].strip()
            if "no vocals" not in base_style.lower():
                style_prompt = f"instrumental only, no vocals, {base_style}"
            else:
                style_prompt = base_style

            lyrics_metatags = sanitize_metatags_for_instrumental(act["metatags_lyrics_suno"])

            print(f"\n--- Submitting Act {act_num}/4: {song_title} ---")
            print(f"  Style ({len(style_prompt)} chars): {style_prompt}")

            # 1. Dismiss any open dialog/modal (NEVER click Clear all form inputs)
            for _ in range(3):
                if page.locator('[role="alertdialog"], [role="dialog"]').count() > 0:
                    page.keyboard.press("Escape")
                    time.sleep(0.4)

            # 2. Fill Lyrics Editor first with square-bracket instrumental metatags
            lyrics_box = page.locator('[aria-label="Lyrics editor"], textarea[placeholder*="lyrics" i]').first
            if lyrics_box.count() > 0 and lyrics_box.is_visible():
                lyrics_box.click(force=True)
                time.sleep(0.25)
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
                time.sleep(0.25)
                page.keyboard.insert_text(lyrics_metatags)
                time.sleep(0.5)

            # 3. Fill Styles textarea and verify value
            styles_box = page.locator('textarea[aria-label="Styles"], textarea[placeholder*="style" i]').first
            styles_box.wait_for(state="visible", timeout=15000)
            for _ in range(3):
                styles_box.click(force=True)
                styles_box.fill("")
                styles_box.fill(style_prompt)
                time.sleep(0.35)
                if styles_box.input_value().strip() == style_prompt.strip():
                    break

            # 4. Fill Song Title and strictly verify value before clicking Create
            title_box = page.locator('input[placeholder="Song Title (Optional)"], input[placeholder*="Title" i]').first
            if title_box.count() > 0:
                for _ in range(4):
                    title_box.click(force=True)
                    title_box.fill("")
                    title_box.fill(song_title)
                    time.sleep(0.4)
                    if title_box.input_value().strip() == song_title.strip():
                        break
                print(f"  Verified Title Input: '{title_box.input_value()}'")

            # 5. Check for Suno cooldown or 24h daily limit before clicking
            daily_limit_hit = False
            daily_limit_label = ""
            for _attempt in range(3):
                l_type, l_sec, l_label = check_suno_cooldown_or_daily_limit(page)
                if l_type == "DAILY_LIMIT":
                    daily_limit_hit = True
                    daily_limit_label = l_label
                    print(
                        f"  [DAILY LIMIT EXHAUSTED] Account reached 24h limit ('Create again in {l_label}') "
                        f"before Act {act_num} ({song_title})! Stopping submission on this account."
                    )
                    break
                elif l_type == "SHORT_COOLDOWN":
                    print(
                        f"  [SUNO COOLDOWN] Short rate limit active ('Create again in {l_label}'). "
                        f"Waiting {l_sec}s for cooldown to expire..."
                    )
                    time.sleep(l_sec)
                else:
                    break

            if daily_limit_hit:
                break

            # 6. Click Create song (and retry once if short cooldown appeared right on click)
            prev_batches = len(captured_batches)
            act_clips: List[Dict[str, Any]] = []
            for click_try in range(2):
                create_btn = page.locator('button[aria-label="Create song"], button:has-text("Create")').first
                create_btn.click(force=True)
                print(f"  [CLICKED] Create song for {song_title} (try {click_try + 1}). Waiting for Suno response...")

                t_wait = time.time()
                while time.time() - t_wait < 15.0:
                    if len(captured_batches) > prev_batches:
                        act_clips = captured_batches[-1]
                        break
                    time.sleep(0.5)

                if act_clips:
                    break

                # Check if song title appeared in DOM or if a cooldown/daily limit timer just triggered
                dom_has_title = page.evaluate(
                    """(stitle) => {
                        const anchors = Array.from(document.querySelectorAll('a[href^="/song/"]'));
                        return anchors.some(a => (a.innerText || '').toLowerCase().includes(stitle.toLowerCase()));
                    }""",
                    song_title,
                )
                if dom_has_title:
                    break

                l_type_after, l_sec_after, l_label_after = check_suno_cooldown_or_daily_limit(page)
                if l_type_after == "DAILY_LIMIT":
                    daily_limit_hit = True
                    daily_limit_label = l_label_after
                    print(
                        f"  [DAILY LIMIT EXHAUSTED] Account reached 24h limit ('Create again in {l_label_after}') "
                        f"when clicking Act {act_num} ({song_title})!"
                    )
                    break
                elif l_type_after == "SHORT_COOLDOWN" and click_try == 0:
                    print(
                        f"  [SUNO COOLDOWN] Triggered short cooldown ('Create again in {l_label_after}'). "
                        f"Waiting {l_sec_after}s and retrying {song_title}..."
                    )
                    time.sleep(l_sec_after)
                    if title_box.count() > 0 and title_box.input_value().strip() != song_title.strip():
                        title_box.fill(song_title)
                        time.sleep(0.3)
                else:
                    break

            if daily_limit_hit:
                break

            if act_clips:
                for c in act_clips:
                    print(f"    -> Generated Clip ID: {c['id']} | {c['url']}")
            else:
                print("    -> [INFO] Generation triggered (awaiting workspace feed sync)...")

            submitted_acts.append(
                {
                    "act_number": act_num,
                    "act_title": act["act_title"],
                    "song_title_suno": song_title,
                    "cue_filename": act["cue_filename"],
                    "tempo_bpm": act["tempo_bpm"],
                    "musical_key": act["musical_key"],
                    "style_prompt": style_prompt,
                    "clips": act_clips,
                }
            )

            # Pause between submissions so Suno rate-limiter stays clean
            time.sleep(5.5)

        # Wait briefly and scrape workspace links if any act_clips were missed
        print(f"\n[WAITING] Waiting {wait_for_complete_sec}s for Suno audio generation to finish rendering...")
        time.sleep(min(wait_for_complete_sec, 30))

        # Refresh clip list from DOM links on page
        try:
            dom_links = page.evaluate(
                """() => {
                    const anchors = Array.from(document.querySelectorAll('a[href^="/song/"]'));
                    const seen = new Set();
                    const out = [];
                    for (const a of anchors) {
                        const href = a.getAttribute('href') || '';
                        const m = href.match(/^\\/song\\/([0-9a-f\\-]{36})/i);
                        if (m && !seen.has(m[1])) {
                            seen.add(m[1]);
                            out.push({
                                id: m[1],
                                text: (a.innerText || '').trim(),
                                url: 'https://suno.com/song/' + m[1]
                            });
                        }
                    }
                    return out.slice(0, 20);
                }"""
            )
            # Match any missing clip IDs by title
            for act_entry in submitted_acts:
                if not act_entry["clips"]:
                    stitle = act_entry["song_title_suno"].lower()
                    matched = [
                        {"id": d["id"], "title": act_entry["song_title_suno"], "url": d["url"]}
                        for d in dom_links
                        if stitle in d.get("text", "").lower()
                    ]
                    if matched:
                        act_entry["clips"] = matched
            final_limit_type, final_limit_sec, final_limit_label = check_suno_cooldown_or_daily_limit(page)
        except Exception as exc:
            print(f"[WARN] DOM link scan error: {exc}")
            final_limit_type, final_limit_sec, final_limit_label = ("OK", 0, "")

    print("\n[SHARE LINKS] Automatically extracting short https://suno.com/s/... links...")
    share_items = extract_share_links_for_episode(episode_id=ep_id, cdp_port=port, limit=8)

    created_act_nums = sorted(
        list(
            {
                m_a
                for s_item in share_items
                for m_a in [match_act_number_from_filename(s_item["title"], ep_id, acts)]
                if m_a is not None
            }
        )
    )
    missing_act_nums = [a_num for a_num in (1, 2, 3, 4) if a_num not in created_act_nums]

    SUNO_LIBRARY_ROOT.mkdir(parents=True, exist_ok=True)
    submission_state = {
        "episode_id": ep_id,
        "case_name": spec.get("case_name"),
        "status": "PARTIAL_LIMIT_HIT" if missing_act_nums else "AWAITING_USER_DOWNLOAD",
        "account_limit_status": final_limit_type,
        "account_limit_label": final_limit_label,
        "created_acts": created_act_nums,
        "missing_acts": missing_act_nums,
        "submitted_at_epoch": submit_start_epoch,
        "submitted_at_local": datetime.now().astimezone().isoformat(),
        "acts": submitted_acts,
        "share_links": share_items,
    }
    STATE_FILE_PATH.write_text(json.dumps(submission_state, indent=2, ensure_ascii=False), encoding="utf-8")

    ep_music_dir = WORKSPACE_ROOT / "episodes" / ep_id / "suno_music"
    ep_music_dir.mkdir(parents=True, exist_ok=True)
    (ep_music_dir / "suno_submission_log.json").write_text(
        json.dumps(submission_state, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print("\n" + "=" * 95)
    print(
        f"[SUBMISSION SUMMARY] {ep_id}: Created Acts={created_act_nums} | "
        f"Missing Acts={missing_act_nums} | Account Status={final_limit_type} ({final_limit_label or 'OK'})"
    )
    for s_item in share_items:
        print(f"  * {s_item['title']:<50} -> {s_item['share_url']}")

    if final_limit_type == "DAILY_LIMIT" or missing_act_nums:
        print("-" * 95)
        print(
            f"[ALERT: SUNO ACCOUNT DAILY LIMIT REACHED] ('Create again in {final_limit_label}')!\n"
            f"  -> Please provide/switch to the next Suno GPM account!"
        )
        if missing_act_nums:
            acts_csv = ",".join(str(x) for x in missing_act_nums)
            print(
                f"  -> Remaining Acts for {ep_id} ({missing_act_nums}) will be generated immediately on the new account via:\n"
                f"     python scripts/suno_browser_generator.py --submit --episode {ep_id} --only-acts {acts_csv}"
            )
    print("=" * 95)
    return submission_state


def match_act_number_from_filename(filename: str, ep_id: str, acts_spec: List[Dict[str, Any]]) -> Optional[int]:
    """Identify which Act (1..4) a downloaded file belongs to."""
    name_lower = filename.lower()
    for act_num in (1, 2, 3, 4):
        if re.search(rf"act[_\-\s]*0?{act_num}\b", name_lower):
            return act_num
        if re.search(rf"cue[_\-\s]*0?{act_num}\b", name_lower):
            return act_num

    # Check keyword tags
    keyword_map = {
        1: ["cold_open", "cold open", "ominous"],
        2: ["investigation", "analytical", "procedural"],
        3: ["breakthrough", "climax"],
        4: ["verdict", "resolution", "justice"],
    }
    for act_num, kw_list in keyword_map.items():
        if any(kw in name_lower for kw in kw_list):
            return act_num

    # Check trailing " - 1.mp3", " - 2.mp3", " - 3.mp3", " - 4.mp3"
    m_num = re.search(r"-\s*([1-4])\s*(?:\(\d+\))?\.(?:mp3|wav)$", name_lower)
    if m_num:
        return int(m_num.group(1))

    return None


def collect_downloaded_episode_tracks(episode_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Scan C:\\Users\\hanh\\Downloads for newly downloaded Suno audio tracks (.mp3/.wav),
    organize them into `episodes/<EPISODE_ID>/suno_music/` and synchronize to
    `assets/suno_audio_library/<EPISODE_ID>/`.
    """
    state: Dict[str, Any] = {}
    if STATE_FILE_PATH.is_file():
        try:
            state = json.loads(STATE_FILE_PATH.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    ep_id = (episode_id or state.get("episode_id") or "").upper()
    if not ep_id:
        raise ValueError("No episode_id provided and no active submission state found.")

    spec = load_episode_spec(ep_id)
    acts_spec = sorted(spec["acts"], key=lambda a: int(a["act_number"]))
    act_by_num = {int(a["act_number"]): a for a in acts_spec}

    # Gather candidate audio files in C:\Users\hanh\Downloads
    all_dl_audio = sorted(
        [
            p
            for p in DOWNLOADS_DIR.iterdir()
            if p.is_file() and p.suffix.lower() in (".mp3", ".wav") and not p.name.endswith(".crdownload")
        ],
        key=lambda p: p.stat().st_mtime,
    )

    # Filter candidates:
    # Priority 1: Filename explicitly contains episode_id (e.g. S14E03)
    ep_matched = [p for p in all_dl_audio if ep_id.lower() in p.name.lower()]

    # Priority 2: Filename starts with Forensic_ or contains Act1..Act4 and was modified recently
    if not ep_matched:
        cutoff_time = float(state.get("submitted_at_epoch", time.time() - 7200)) - 120.0
        ep_matched = [
            p
            for p in all_dl_audio
            if (
                "forensic" in p.name.lower()
                or re.search(r"act[_\-\s]*[1-4]", p.name.lower())
                or p.stat().st_mtime >= cutoff_time
            )
            and p.stat().st_mtime >= (time.time() - 14400)
        ]

    if not ep_matched:
        raise FileNotFoundError(
            f"No newly downloaded Suno audio files (.mp3/.wav) found for {ep_id} in {DOWNLOADS_DIR}."
        )

    # Group files by Act (1..4)
    grouped: Dict[int, List[Path]] = {1: [], 2: [], 3: [], 4: []}
    unassigned: List[Path] = []

    for p in ep_matched:
        act_num = match_act_number_from_filename(p.name, ep_id, acts_spec)
        if act_num in grouped:
            grouped[act_num].append(p)
        else:
            unassigned.append(p)

    # If some acts are empty and unassigned files exist, assign chronologically
    for act_num in (1, 2, 3, 4):
        if not grouped[act_num] and unassigned:
            grouped[act_num].append(unassigned.pop(0))

    # Any remaining unassigned files append to Act 4 or round-robin
    for idx, p in enumerate(unassigned):
        target_act = (idx % 4) + 1
        grouped[target_act].append(p)

    ep_music_dir = WORKSPACE_ROOT / "episodes" / ep_id / "suno_music"
    lib_ep_dir = SUNO_LIBRARY_ROOT / ep_id
    ep_music_dir.mkdir(parents=True, exist_ok=True)
    lib_ep_dir.mkdir(parents=True, exist_ok=True)

    collected_records: List[Dict[str, Any]] = []

    for act_num in (1, 2, 3, 4):
        act_files = sorted(grouped[act_num], key=lambda p: p.stat().st_mtime)
        if not act_files:
            print(f"[WARN] No downloaded file found for {ep_id} Act {act_num}!")
            continue

        act_cfg = act_by_num[act_num]
        cue_stem = Path(act_cfg["cue_filename"]).stem  # e.g. Forensic_Files_S14E03_Act1_Cold_Open_Ominous_Dread_78BPM
        alias_stem = CANONICAL_ACT_ALIASES[act_num]    # e.g. suno_cue_01_act1_cold_open

        for v_idx, src_path in enumerate(act_files, start=1):
            ext = src_path.suffix.lower()
            if len(act_files) == 1:
                primary_name = f"{cue_stem}{ext}"
            else:
                primary_name = f"{cue_stem}_v{v_idx}{ext}"

            dest_ep_path = ep_music_dir / primary_name
            dest_lib_path = lib_ep_dir / primary_name

            # Move from Downloads into episodes/<EP>/suno_music/
            shutil.move(str(src_path), str(dest_ep_path))

            # Sync to assets/suno_audio_library/<EP>/
            shutil.copy2(str(dest_ep_path), str(dest_lib_path))

            # Also create/update canonical single-file alias for v1 (`<cue_stem>.ext` and `suno_cue_0X_...ext`)
            alias_paths = [
                ep_music_dir / f"{alias_stem}{ext}",
                lib_ep_dir / f"{alias_stem}{ext}",
            ]
            if len(act_files) > 1 and v_idx == 1:
                alias_paths.extend(
                    [
                        ep_music_dir / f"{cue_stem}{ext}",
                        lib_ep_dir / f"{cue_stem}{ext}",
                    ]
                )

            if v_idx == 1:
                for ap in alias_paths:
                    shutil.copy2(str(dest_ep_path), str(ap))

            sha256_hex = compute_sha256(dest_ep_path)
            size_bytes = dest_ep_path.stat().st_size

            rec = {
                "act_number": act_num,
                "variant_index": v_idx,
                "original_download_name": src_path.name,
                "episode_music_path": str(dest_ep_path),
                "library_mirror_path": str(dest_lib_path),
                "canonical_alias": f"{alias_stem}{ext}",
                "size_bytes": size_bytes,
                "sha256": sha256_hex,
            }
            collected_records.append(rec)
            print(
                f"  [COLLECTED Act {act_num} v{v_idx}] {src_path.name} -> {dest_ep_path.name} "
                f"({size_bytes / 1024:.1f} KB, sha256={sha256_hex[:12]}...)"
            )

    manifest = {
        "episode_id": ep_id,
        "case_name": spec.get("case_name"),
        "collected_at_local": datetime.now().astimezone().isoformat(),
        "total_files_collected": len(collected_records),
        "acts_collected": sorted(list({r["act_number"] for r in collected_records})),
        "episode_music_dir": str(ep_music_dir),
        "library_mirror_dir": str(lib_ep_dir),
        "files": collected_records,
    }

    for folder in (ep_music_dir, lib_ep_dir):
        manifest_file = folder / "suno_collection_manifest.json"
        manifest_file.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    if STATE_FILE_PATH.is_file() and state.get("episode_id") == ep_id:
        state["status"] = "COLLECTED"
        state["collected_at_local"] = manifest["collected_at_local"]
        STATE_FILE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=" * 95)
    print(
        f"[COLLECTION COMPLETE] {ep_id}: {len(collected_records)} files moved from Downloads -> "
        f"{ep_music_dir} & synced to {lib_ep_dir}"
    )
    print("=" * 95)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Forensic Files Suno 4-Act Music Generator & Collector")
    parser.add_argument("--status", action="store_true", help="Show queue status for S14E03..S14E21")
    parser.add_argument("--inspect-feed", action="store_true", help="Inspect top songs in Suno workspace feed")
    parser.add_argument("--share-links", action="store_true", help="Extract https://suno.com/s/... share links")
    parser.add_argument("--submit", action="store_true", help="Submit 4 Acts for an episode on Suno.com")
    parser.add_argument("--only-act", type=int, default=None, help="Submit only a specific Act (1..4)")
    parser.add_argument("--only-acts", type=str, default=None, help="Comma-separated Acts to submit (e.g. 3,4)")
    parser.add_argument("--collect", action="store_true", help="Collect downloaded files from C:\\Users\\hanh\\Downloads")
    parser.add_argument("--episode", type=str, default=None, help="Episode ID (e.g. S14E03)")
    parser.add_argument("--next", action="store_true", help="Automatically target the next pending episode")
    parser.add_argument(
        "--and-submit-next",
        action="store_true",
        help="After collecting --episode, immediately submit the next pending episode",
    )
    parser.add_argument("--cdp-port", type=int, default=None, help="Explicit Chrome CDP port (default auto-discover)")
    parser.add_argument("--switch-profile", type=str, default=None, help="Switch GPM profile by email/name/id before running")
    parser.add_argument(
        "--wait-sec",
        type=int,
        default=30,
        help="Seconds to wait after 4th Act submission to capture generated song links",
    )

    args = parser.parse_args()

    if args.switch_profile:
        args.cdp_port = switch_gpm_profile_and_login(args.switch_profile)
        if not args.submit and not args.collect and not args.inspect_feed and not args.share_links:
            return

    if args.inspect_feed:
        inspect_suno_workspace_feed(cdp_port=args.cdp_port)
        return

    if args.share_links:
        extract_share_links_for_episode(episode_id=args.episode, cdp_port=args.cdp_port)
        return

    if args.status or (not args.submit and not args.collect):
        print_queue_status()
        return

    if args.collect:
        manifest = collect_downloaded_episode_tracks(args.episode)
        if args.and_submit_next:
            next_ep = print_queue_status()
            if next_ep:
                submit_episode_to_suno(next_ep, cdp_port=args.cdp_port, wait_for_complete_sec=args.wait_sec)
            else:
                print("[ALL DONE] All episodes in the queue have been collected!")
        return

    if args.submit:
        target_ep = args.episode
        if not target_ep or args.next:
            target_ep = print_queue_status()
        if not target_ep:
            print("[ALL DONE] No pending episodes remaining in queue!")
            return
        parsed_acts = (
            [int(x.strip()) for x in args.only_acts.split(",") if x.strip().isdigit()]
            if args.only_acts
            else None
        )
        submit_episode_to_suno(
            target_ep,
            cdp_port=args.cdp_port,
            wait_for_complete_sec=args.wait_sec,
            only_act=args.only_act,
            only_acts=parsed_acts,
        )


if __name__ == "__main__":
    main()
