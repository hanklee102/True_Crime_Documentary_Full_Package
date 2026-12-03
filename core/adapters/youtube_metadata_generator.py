"""
core/adapters/youtube_metadata_generator.py
===========================================
Deterministic local offline YouTube metadata generation engine.

Produces high-CTR packaging matching the @AmericanMonster-h7y / @InsideTrueCrimeTV formula:
- Title: < 100 characters containing "Forensic Files", "FULL EPISODE", emojis, and case hook.
- Description: Title + 1-paragraph factual summary from case_dossier.json + 6 canonical hashtags.
- Tags: EXACTLY 22 competitor tags (within YouTube's 500-character limit).

Operates 100% offline with zero external network calls.
"""

from __future__ import annotations

import datetime
import json
import os
import re
from typing import Any, Dict, List, Optional, Union


CANONICAL_22_COMPETITOR_TAGS: List[str] = [
    "forensic files",
    "forensic files full episodes",
    "true crime",
    "true crime documentary",
    "american monster",
    "cold case files",
    "full episode",
    "investigation discovery",
    "documentary",
    "crime documentary",
    "real crime",
    "forensics",
    "peter thomas",
    "forensic files 2026",
    "homicide",
    "detective",
    "dna evidence",
    "unsolved mysteries",
    "crime scene",
    "murder mystery",
    "forensic science",
    "forensic files hd",
]

MANDATORY_HASHTAGS: str = (
    "#ForensicFiles #ForensicFiles2026 #TrueCrime "
    "#TrueCrimeDocumentary #ColdCaseFiles #CrimeDocumentary"
)


class DeterministicDossierMetadataGenerator:
    """
    Offline Metadata Generator synthesizing YouTube packaging directly from case_dossier.json.
    """

    def generate(
        self,
        case_dossier: Union[str, Dict[str, Any]],
        episode_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generates schema-compliant YouTube packaging dictionary.
        """
        dossier = self._load_dossier(case_dossier)

        # Extract case facts
        case_name = dossier.get("case_name") or dossier.get("title") or episode_id or "Unsolved"
        victim_name = dossier.get("victim_name") or "The victim"
        suspect_name = dossier.get("suspect_name") or dossier.get("perpetrator_name") or "the suspect"
        jurisdiction = dossier.get("jurisdiction") or dossier.get("location") or "the area"

        evidence_items = dossier.get("forensic_evidence_items") or dossier.get("key_evidence") or []
        if isinstance(evidence_items, list) and len(evidence_items) > 0:
            first_ev = evidence_items[0]
            if isinstance(first_ev, dict):
                key_evidence = first_ev.get("name") or first_ev.get("type") or "crucial forensic evidence"
            else:
                key_evidence = str(first_ev)
        else:
            key_evidence = "crucial forensic evidence"

        # 1. Generate High-CTR Title (< 100 characters)
        title = self._build_title(case_name)

        # 2. Generate 1-Paragraph Factual Description
        description = self._build_description(
            title=title,
            victim_name=victim_name,
            suspect_name=suspect_name,
            jurisdiction=jurisdiction,
            key_evidence=key_evidence,
        )

        # 3. Exactly 22 Competitor Tags
        tags = list(CANONICAL_22_COMPETITOR_TAGS)
        assert len(tags) == 22, f"Expected exactly 22 tags, got {len(tags)}"

        # Validate tag character count (< 500)
        total_tag_chars = sum(len(t) for t in tags) + (len(tags) - 1)
        assert total_tag_chars < 500, f"Tags character count exceeds 500: {total_tag_chars}"

        return {
            "title": title,
            "description": description,
            "tags": tags,
            "category_id": "24",  # Entertainment
            "default_language": "en",
            "default_audio_language": "en",
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    def _load_dossier(self, case_dossier: Union[str, Dict[str, Any]]) -> Dict[str, Any]:
        if isinstance(case_dossier, dict):
            return case_dossier
        if isinstance(case_dossier, str):
            if os.path.isfile(case_dossier):
                with open(case_dossier, "r", encoding="utf-8") as f:
                    return json.load(f)
            else:
                try:
                    return json.loads(case_dossier)
                except Exception:
                    return {"case_name": case_dossier}
        return {}

    def _build_title(self, raw_case_name: str) -> str:
        """
        Builds title strictly under 100 characters with required hooks and emojis.
        Formula: Forensic Files 2026 FULL EPISODE 💀 The {hook} Mystery 🆘 True Crime Documentary
        """
        # Clean case name
        clean_name = re.sub(r"[^\w\s\-]", "", str(raw_case_name)).strip()
        words = clean_name.split()
        if len(words) > 4:
            hook = " ".join(words[:4])
        else:
            hook = clean_name or "Vanished"

        template_prefix = "Forensic Files 2026 FULL EPISODE 💀 The "
        template_suffix = " Mystery 🆘 True Crime Documentary"
        candidate = f"{template_prefix}{hook}{template_suffix}"

        # If too long, trim hook
        if len(candidate) >= 100:
            allowed_hook_len = 100 - len(template_prefix) - len(template_suffix) - 1
            if allowed_hook_len > 3:
                hook = hook[:allowed_hook_len].strip()
                candidate = f"{template_prefix}{hook}{template_suffix}"
            else:
                # Minimal fallback title under 100 chars
                candidate = f"Forensic Files 2026 FULL EPISODE 💀 The {hook[:20]} Case 🆘 True Crime"

        # Final assertion guarantee
        assert len(candidate) < 100, f"Title length ({len(candidate)}) must be < 100 characters"
        return candidate

    def _build_description(
        self,
        title: str,
        victim_name: str,
        suspect_name: str,
        jurisdiction: str,
        key_evidence: str,
    ) -> str:
        """
        Builds standardized 1-paragraph factual description.
        """
        summary_paragraph = (
            f"{victim_name} disappeared from {jurisdiction} under suspicious circumstances. "
            f"When investigators uncovered {key_evidence}, forensic science provided the breakthrough "
            f"that linked {suspect_name} to the crime."
        )

        return f"{title}\n\n{summary_paragraph}\n\n{MANDATORY_HASHTAGS}"


class YouTubeMetadataGenerator:
    """
    Production Adapter routing YouTube metadata generation requests.
    Uses DeterministicDossierMetadataGenerator as primary offline engine.
    """

    def __init__(self, offline_only: bool = True) -> None:
        self.offline_only = offline_only
        self._generator = DeterministicDossierMetadataGenerator()

    def generate_metadata(
        self,
        case_dossier: Union[str, Dict[str, Any]],
        episode_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generates YouTube metadata from case dossier.
        """
        return self._generator.generate(
            case_dossier=case_dossier,
            episode_id=episode_id,
        )
