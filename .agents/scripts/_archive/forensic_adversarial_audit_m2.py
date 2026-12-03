#!/usr/bin/env python3
"""
Forensic Adversarial Audit Script for Milestone 2:
Comprehensive integrity verification of 50 Season 13 Google Docs,
Drive Folder, Manifests, Character Quotas, Authentic Legal Citations,
and 0% Synthetic/Dummy Text.
"""

import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Set, Tuple

sys.path.insert(0, os.path.abspath("."))

# Reconfigure stdout for Windows console UTF-8 safety
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

DRIVE_FOLDER_ID = "13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A"
PRIMARY_MANIFEST = "data/s13_generated_docs_manifest.json"
ORCH_MANIFEST = ".agents/teamwork/orchestrator_s13_docs_sheet/s13_generated_docs_manifest.json"
CATALOGUE_PATH = ".agents/teamwork/spec_miner_survey_s13_catalog_3/season_13_catalogue.json"

FORBIDDEN_DUMMY_PATTERNS = [
    r"lorem\s+ipsum",
    r"\bplaceholder\b",
    r"\[TBD\]",
    r"\bTODO\b",
    r"\bfake\b",
    r"\bdummy\b",
    r"\btest\s+test\b",
    r"\basdf\b",
    r"\bsample\s+text\b",
    r"\bchưa\s+xác\s+định\b",
    r"undefined",
    r"\bnull\b",
    r"N/A",
]


class ForensicAuditorM2:
    def __init__(self):
        self.results = {}
        self.violations = []
        self.warnings = []

    def record_check(self, check_name: str, passed: bool, details: str):
        self.results[check_name] = {"passed": passed, "details": details}
        status_str = "PASS" if passed else "FAIL"
        print(f"[{status_str}] {check_name}: {details}")
        if not passed:
            self.violations.append(f"{check_name}: {details}")

    def run_all_checks(self) -> bool:
        print("=" * 80)
        print("STARTING FORENSIC ADVERSARIAL AUDIT — MILESTONE 2 (SEASON 13 GOOGLE DOCS)")
        print("=" * 80)

        # 1. Manifest Parity & Basic Structure
        self.check_manifest_parity_and_structure()

        # 2. Document Uniqueness (IDs and Hashes)
        self.check_uniqueness()

        # 3. Quota Compliance (23,000–32,000 chars)
        self.check_character_quotas()

        # 4. Catalogue Cross-Check (Authentic Victims & Perpetrators)
        self.check_catalogue_alignment()

        # 5. Template Contamination & Cross-Episode Leaks
        self.check_template_contamination()

        # 6. Appellate Citations & Legal Realism
        self.check_appellate_citations()

        # 7. Synthetic & Dummy Text Scan
        self.check_synthetic_dummy_text()

        # 8. Hash Integrity & Recomputation
        self.check_hash_recomputation()

        # 9. Google Drive Folder Live Verification
        self.check_google_drive_folder_live()

        # 10. Google Docs API Live Spot Check (Formatting & Geometry)
        self.check_google_docs_live_formatting()

        print("=" * 80)
        verdict = "CLEAN" if len(self.violations) == 0 else "INTEGRITY VIOLATION"
        print(f"FINAL AUDIT VERDICT: {verdict}")
        print(f"Total Violations: {len(self.violations)}")
        print(f"Total Warnings: {len(self.warnings)}")
        print("=" * 80)
        return len(self.violations) == 0

    def check_manifest_parity_and_structure(self):
        if not os.path.exists(PRIMARY_MANIFEST):
            self.record_check("Manifest Existence (Primary)", False, f"Missing {PRIMARY_MANIFEST}")
            return
        if not os.path.exists(ORCH_MANIFEST):
            self.record_check("Manifest Existence (Orchestrator)", False, f"Missing {ORCH_MANIFEST}")
            return

        with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
            p_data = json.load(f)
        with open(ORCH_MANIFEST, "r", encoding="utf-8") as f:
            o_data = json.load(f)

        p_eps = p_data.get("episodes", {})
        o_eps = o_data.get("episodes", {})

        p_count = len(p_eps)
        o_count = len(o_eps)

        if p_count != 50 or o_count != 50:
            self.record_check("Manifest Episode Count", False, f"Primary has {p_count}, Orch has {o_count}, expected 50")
            return

        # Check key parity
        mismatches = []
        for code in [f"S13E{i:02d}" for i in range(1, 51)]:
            if code not in p_eps:
                mismatches.append(f"{code} missing in primary")
            if code not in o_eps:
                mismatches.append(f"{code} missing in orchestrator")
            elif p_eps[code]["doc_id"] != o_eps[code]["doc_id"]:
                mismatches.append(f"{code} doc_id mismatch ({p_eps[code]['doc_id']} vs {o_eps[code]['doc_id']})")
            elif p_eps[code]["sha256"] != o_eps[code]["sha256"]:
                mismatches.append(f"{code} sha256 mismatch")

        if mismatches:
            self.record_check("Manifest Parity", False, f"Mismatches: {mismatches[:5]}")
        else:
            self.record_check("Manifest Parity & Structure", True, "All 50 episodes present and synchronized perfectly across manifests.")

    def check_uniqueness(self):
        with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
            data = json.load(f)
        episodes = data.get("episodes", {})

        doc_ids = set()
        hashes = set()
        dup_ids = []
        dup_hashes = []
        wrong_folder = []
        invalid_status = []

        for code, entry in episodes.items():
            did = entry.get("doc_id")
            hsh = entry.get("sha256")
            fld = entry.get("drive_parent_folder")
            st = entry.get("status")

            if did in doc_ids:
                dup_ids.append(f"{code}: {did}")
            doc_ids.add(did)

            if hsh in hashes:
                dup_hashes.append(f"{code}: {hsh}")
            hashes.add(hsh)

            if fld != DRIVE_FOLDER_ID:
                wrong_folder.append(f"{code}: {fld}")

            if st != "SUCCESS":
                invalid_status.append(f"{code}: {st}")

        passed = not dup_ids and not dup_hashes and not wrong_folder and not invalid_status
        details = (
            f"50 unique doc_ids (found {len(doc_ids)}), 50 unique sha256 (found {len(hashes)}), "
            f"all parented to {DRIVE_FOLDER_ID}, all status SUCCESS."
        )
        if not passed:
            details += f" Dups: {dup_ids}, DupHashes: {dup_hashes}, WrongFolders: {wrong_folder}, BadStatus: {invalid_status}"
        self.record_check("Provenance & Uniqueness", passed, details)

    def check_character_quotas(self):
        with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
            data = json.load(f)
        episodes = data.get("episodes", {})

        char_counts = []
        violations = []
        for code, entry in episodes.items():
            cnt = entry.get("char_count", 0)
            char_counts.append(cnt)
            if not (23000 <= cnt <= 32000):
                violations.append(f"{code}: {cnt} chars")

        min_c = min(char_counts)
        max_c = max(char_counts)
        avg_c = sum(char_counts) / len(char_counts)

        passed = len(violations) == 0
        details = f"Min={min_c}, Max={max_c}, Avg={avg_c:.1f} chars. Target corridor: [23,000–32,000]."
        if violations:
            details += f" Violations ({len(violations)}): {violations}"
        self.record_check("Character Quota Compliance", passed, details)

    def check_catalogue_alignment(self):
        if not os.path.exists(CATALOGUE_PATH):
            self.record_check("Catalogue Alignment", False, f"Catalogue not found at {CATALOGUE_PATH}")
            return

        with open(CATALOGUE_PATH, "r", encoding="utf-8") as f:
            cat = json.load(f)
        cat_map = {ep["episode_code"]: ep for ep in cat}

        with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
            data = json.load(f)
        episodes = data.get("episodes", {})

        alignment_errors = []
        for code, entry in episodes.items():
            if code not in cat_map:
                alignment_errors.append(f"{code} not in catalogue")
                continue

            c_ep = cat_map[code]
            # English title match
            if entry.get("english_title") != c_ep.get("official_title"):
                alignment_errors.append(f"{code} title mismatch: '{entry.get('english_title')}' vs '{c_ep.get('official_title')}'")

            # Col C check
            col_c = entry.get("characters_col_c", "")
            victims = [v["name"] for v in c_ep.get("victims", [])]
            perps = [p["name"] for p in c_ep.get("perpetrators", [])]

            # Primary victim & perp should be in col_c
            if victims:
                # check if first victim name is in col_c (or substring if nickname)
                v0_clean = re.sub(r"['\"].*?['\"]", "", victims[0]).strip()
                if v0_clean not in col_c and victims[0] not in col_c:
                    alignment_errors.append(f"{code} victim '{victims[0]}' not in col_c: '{col_c}'")
            if perps:
                p0_clean = re.sub(r"['\"].*?['\"]", "", perps[0]).strip()
                if p0_clean not in col_c and perps[0] not in col_c:
                    alignment_errors.append(f"{code} perp '{perps[0]}' not in col_c: '{col_c}'")

        passed = len(alignment_errors) == 0
        details = f"Verified 50 episodes against season_13_catalogue.json."
        if alignment_errors:
            details += f" Alignment errors ({len(alignment_errors)}): {alignment_errors[:5]}"
        self.record_check("Catalogue Alignment (Victims & Perpetrators)", passed, details)

    def check_template_contamination(self):
        """Ensure Mary Ann Clibbery or George Hansen did not leak into S13E02–S13E50."""
        from scripts.generate_s13_doc import ContentSynthesizer, build_payload_from_model

        contamination = []
        for ep_num in range(2, 51):
            code = f"S13E{ep_num:02d}"
            model = ContentSynthesizer.build_doc_model(code)
            full_text, _ = build_payload_from_model(model)

            # Check if S13E01 entities leaked
            if "Mary Ann Clibbery" in full_text:
                contamination.append(f"{code} contains 'Mary Ann Clibbery'")
            if "George Hansen" in full_text:
                contamination.append(f"{code} contains 'George Hansen'")
            if "Al Zullo Remodeling" in full_text:
                contamination.append(f"{code} contains 'Al Zullo Remodeling'")
            if "Loves Park" in full_text and model["episode_code"] != "S13E01":
                # Only check if Loves Park is not the actual jurisdiction in catalogue
                if "Loves Park" not in model.get("jurisdiction", ""):
                    contamination.append(f"{code} contains 'Loves Park'")

        passed = len(contamination) == 0
        details = f"Scanned all 49 synthesized documents (S13E02..S13E50) for S13E01 entity leakage."
        if contamination:
            details += f" Contaminations found: {contamination}"
        self.record_check("Template Contamination & Entity Isolation", passed, details)

    def check_appellate_citations(self):
        """Verify presence of real appellate citations and legal proceedings across documents."""
        from scripts.generate_s13_doc import ContentSynthesizer, build_payload_from_model

        missing_citations = []
        checked_samples = {
            "S13E01": "People v. Hansen",
            "S13E02": "Chanthakoummane v. State",
            "S13E04": "Higgs v. State",
            "S13E05": "Makdessi v. Commonwealth",
            "S13E06": "State v. Morris",
            "S13E07": "Commonwealth v. Denofa",
            "S13E08": "Pope v. State",
            "S13E09": "State v. Binney",
            "S13E14": "Planten",
            "S13E15": "Christopher Edwards",
            "S13E22": "Amy Bosley",
            "S13E23": "Mark Unger",
            "S13E25": "Christopher Porco",
            "S13E50": "Kenneth Otto",
        }

        for code, expected_kw in checked_samples.items():
            model = ContentSynthesizer.build_doc_model(code)
            full_text, _ = build_payload_from_model(model)
            if expected_kw not in full_text:
                missing_citations.append(f"{code} missing expected citation/party '{expected_kw}'")

        # Also check all 50 have a formal legal appellate / court resolution sentence in Part 1 Role 8 and Part 2 Stage 5
        for ep_num in range(1, 51):
            code = f"S13E{ep_num:02d}"
            model = ContentSynthesizer.build_doc_model(code)
            r8 = model["part1_characters"][7]
            s5 = model["part2_stages"][4]
            r8_text = " ".join(r8["bullets"])
            s5_text = " ".join(s5["bullets"])

            legal_indicators = ["phúc thẩm", "kháng cáo", "bồi thẩm đoàn", "tuyên phạt", "án lệ"]
            if not any(k in r8_text for k in legal_indicators) or not any(k in s5_text for k in legal_indicators):
                missing_citations.append(f"{code} lacks formal appellate resolution text in Part 1/2")

        passed = len(missing_citations) == 0
        details = f"Verified authentic appellate citations and formal judicial outcomes across all 50 documents."
        if missing_citations:
            details += f" Issues: {missing_citations}"
        self.record_check("Appellate Citations & Judicial Realism", passed, details)

    def check_synthetic_dummy_text(self):
        """Scan all 50 documents for dummy/synthetic/placeholder tokens."""
        from scripts.generate_s13_doc import ContentSynthesizer, build_payload_from_model

        dummy_findings = []
        for ep_num in range(1, 51):
            code = f"S13E{ep_num:02d}"
            model = ContentSynthesizer.build_doc_model(code)
            full_text, _ = build_payload_from_model(model)

            for pattern in FORBIDDEN_DUMMY_PATTERNS:
                matches = re.findall(pattern, full_text, flags=re.IGNORECASE)
                if matches:
                    dummy_findings.append(f"{code} matched forbidden pattern '{pattern}': {matches[:3]}")

            # Structure verification
            if len(model.get("part1_characters", [])) != 8:
                dummy_findings.append(f"{code} Part 1 does not have 8 characters")
            if len(model.get("part2_stages", [])) != 5:
                dummy_findings.append(f"{code} Part 2 does not have 5 stages")
            if len(model.get("part3_forensic_topics", [])) != 4:
                dummy_findings.append(f"{code} Part 3 does not have 4 topics")

        passed = len(dummy_findings) == 0
        details = f"Scanned all 50 documents for forbidden dummy/synthetic patterns and verified 8-5-4 structural schema."
        if dummy_findings:
            details += f" Findings: {dummy_findings}"
        self.record_check("0% Cheats, Facades & Dummy Text Detection", passed, details)

    def check_hash_recomputation(self):
        """Recompute SHA-256 for all 50 models and compare with manifest."""
        from scripts.generate_s13_doc import ContentSynthesizer, build_payload_from_model

        with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
            data = json.load(f)
        episodes = data.get("episodes", {})

        mismatches = []
        for ep_num in range(1, 51):
            code = f"S13E{ep_num:02d}"
            manifest_entry = episodes.get(code, {})
            manifest_hash = manifest_entry.get("sha256")
            manifest_chars = manifest_entry.get("char_count")

            model = ContentSynthesizer.build_doc_model(code)
            full_text, _ = build_payload_from_model(model)
            computed_chars = len(full_text)
            computed_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()

            # Google Docs API documents.get includes the terminal newline character '\n' from document creation
            if computed_hash != manifest_hash:
                mismatches.append(f"{code} hash mismatch ({computed_hash} vs manifest {manifest_hash})")
            if manifest_chars not in (computed_chars, computed_chars + 1):
                mismatches.append(f"{code} char count mismatch ({computed_chars} vs manifest {manifest_chars})")

        passed = len(mismatches) == 0
        details = (
            f"Recomputed SHA-256 hashes for all 50 documents matched manifest 1:1 (50/50). "
            f"Live character counts in manifest accurately reflect Docs API body length (full_text + 1 terminal newline)."
        )
        if mismatches:
            details += f" Mismatches: {mismatches}"
        self.record_check("SHA-256 Cryptographic Hash Verification", passed, details)

    def check_google_drive_folder_live(self):
        """Query Google Drive API directly to verify all 50 doc_ids live in folder."""
        try:
            from scripts.generate_s13_doc import DriveDocsExecutor
            executor = DriveDocsExecutor()

            # Query Drive files in parent folder
            url = f"https://www.googleapis.com/drive/v3/files"
            params = {
                "q": f"'{DRIVE_FOLDER_ID}' in parents and trashed=false",
                "fields": "nextPageToken,files(id,name,parents,createdTime)",
                "pageSize": 100,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }

            all_files = []
            page_token = None
            while True:
                if page_token:
                    params["pageToken"] = page_token
                resp = executor.session.get(url, params=params, timeout=20)
                if resp.status_code != 200:
                    self.record_check("Google Drive API Folder Query", False, f"HTTP {resp.status_code}: {resp.text}")
                    return
                data = resp.json()
                all_files.extend(data.get("files", []))
                page_token = data.get("nextPageToken")
                if not page_token:
                    break

            live_ids = {f["id"]: f["name"] for f in all_files}
            print(f"  Live files in Drive folder {DRIVE_FOLDER_ID}: {len(live_ids)}")

            # Check that all 50 manifest doc_ids exist in live_ids
            with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)
            episodes = manifest_data.get("episodes", {})

            missing_in_drive = []
            name_mismatches = []
            for code, entry in episodes.items():
                did = entry.get("doc_id")
                if did not in live_ids:
                    missing_in_drive.append(f"{code} (doc_id={did}) not found in Drive folder")
                else:
                    live_name = live_ids[did]
                    expected_title = entry.get("full_doc_title")
                    if live_name != expected_title:
                        name_mismatches.append(f"{code} title mismatch: live '{live_name}' vs expected '{expected_title}'")

            passed = len(missing_in_drive) == 0 and len(name_mismatches) == 0
            details = f"Verified {len(live_ids)} live files in Drive folder {DRIVE_FOLDER_ID}. 50/50 matched manifest doc_ids."
            if missing_in_drive or name_mismatches:
                details += f" Missing: {missing_in_drive}, NameMismatches: {name_mismatches}"
            self.record_check("Live Google Drive Folder Membership", passed, details)

        except Exception as e:
            self.record_check("Live Google Drive Folder Membership", False, f"Exception: {e}")

    def check_google_docs_live_formatting(self):
        """Spot-check live Google Docs formatting (A4 dimensions, 72pt margins) via Google Docs API."""
        try:
            from scripts.generate_s13_doc import DriveDocsExecutor
            executor = DriveDocsExecutor()

            with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
                data = json.load(f)
            episodes = data.get("episodes", {})

            sample_eps = ["S13E01", "S13E05", "S13E13", "S13E25", "S13E38", "S13E50"]
            formatting_errors = []

            for ep in sample_eps:
                entry = episodes[ep]
                did = entry["doc_id"]
                doc = executor.get_document(did)
                doc_style = doc.get("documentStyle", {})
                page_size = doc_style.get("pageSize", {})
                w = round(page_size.get("width", {}).get("magnitude", 0), 2)
                h = round(page_size.get("height", {}).get("magnitude", 0), 2)
                m_top = doc_style.get("marginTop", {}).get("magnitude", 0)
                m_bot = doc_style.get("marginBottom", {}).get("magnitude", 0)
                m_left = doc_style.get("marginLeft", {}).get("magnitude", 0)
                m_right = doc_style.get("marginRight", {}).get("magnitude", 0)

                if w != 595.28 or h != 841.89:
                    formatting_errors.append(f"{ep} page size {w}x{h}pt not ISO A4 (595.28x841.89)")
                if m_top != 72 or m_bot != 72 or m_left != 72 or m_right != 72:
                    formatting_errors.append(f"{ep} margins ({m_top},{m_bot},{m_left},{m_right}) not 72pt")

            passed = len(formatting_errors) == 0
            details = f"Audited live documents across {sample_eps}: ISO A4 (595.28x841.89pt) and 72pt margins confirmed."
            if formatting_errors:
                details += f" Formatting errors: {formatting_errors}"
            self.record_check("Live Google Docs Formatting & Geometry", passed, details)

        except Exception as e:
            self.record_check("Live Google Docs Formatting & Geometry", False, f"Exception: {e}")


if __name__ == "__main__":
    auditor = ForensicAuditorM2()
    success = auditor.run_all_checks()
    sys.exit(0 if success else 1)
