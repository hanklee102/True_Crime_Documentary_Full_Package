"""
core/adapters/speaker_classifier_adapter.py
===========================================
Deterministic local offline speaker classification engine supporting the 8 canonical roles:
- investigator
- prosecutor
- defense
- forensic_expert
- victim_family
- suspect
- narrator
- witness

Operates 100% offline with zero external network calls and 0ms latency.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


CANONICAL_SPEAKER_ROLES: List[str] = [
    "investigator",
    "prosecutor",
    "defense",
    "forensic_expert",
    "victim_family",
    "suspect",
    "narrator",
    "witness",
]

# Ordered regexes for Chyron inspection (lower-thirds)
CHYRON_ROLE_PATTERNS: List[Tuple[str, re.Pattern]] = [
    (
        "defense",
        re.compile(
            r"(?:\bdefense\b|\bpublic defender\b|\battorney for\b|\bcounsel for\b|\bdefense counsel\b|\bdefense attorney\b|\bcounsel for defense\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "prosecutor",
        re.compile(
            r"(?:\bprosecutor\b|\bdistrict attorney\b|\bstate attorney\b|\bprosecution\b|\bd\.a\.|\bassistant d\.a\.|\bdeputy district attorney\b|\bspecial prosecutor\b|\bcommonwealth attorney\b|\bcounty attorney\b|\bassistant state attorney\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "investigator",
        re.compile(
            r"(?:\bdetective\b|\bofficer\b|\bdeputy\b|\bpolice\b|\bsheriff\b|\bagent\b|\binvestigator\b|\binspector\b|\btrooper\b|\bspecial agent\b|\blead investigator\b|\bspecial agent in charge\b|\bsgt\b|\bsgt\.|\blt\b|\blt\.|\blieutenant\b|\bsergeant\b|\bhomicide\b|\bcaptain\b|\bchief of police\b|\branger\b|\bfbi\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "forensic_expert",
        re.compile(
            r"(?:\bdr\.|\bdr\b|\bm\.d\.|\bm\.d\b|\bpathologist\b|\btoxicologist\b|\bserologist\b|\bcriminalist\b|\bcoroner\b|\bmedical examiner\b|\bchemist\b|\blab director\b|\bforensic\b|\bscientist\b|\banthropologist\b|\bodontologist\b|\bballistics\b|\bdna analyst\b|\btrace evidence\b|\bexaminer\b|\bcriminologist\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "victim_family",
        re.compile(
            r"\b(mother|father|sister|brother|husband|wife|son|daughter|family|cousin|aunt|uncle|grandmother|grandfather|widow|parent|stepparent|brother-in-law|sister-in-law)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "suspect",
        re.compile(
            r"\b(suspect|defendant|inmate|convicted|perpetrator|killer|accused|convicted killer|inmate #|death row|murderer)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "narrator",
        re.compile(
            r"\b(narrator|peter thomas|voiceover|voice-over|host)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "witness",
        re.compile(
            r"\b(witness|eyewitness|neighbor|coworker|friend|bystander|landlord|roommate|bartender|acquaintance|colleague|customer|passerby)\b",
            re.IGNORECASE,
        ),
    ),
]

# Ordered regexes for Dialogue content analysis when Chyron is absent or non-conclusive
DIALOGUE_ROLE_PATTERNS: List[Tuple[str, re.Pattern]] = [
    (
        "victim_family",
        re.compile(
            r"\b(my daughter|my son|my husband|my wife|my mother|my father|my sister|my brother|our family|we miss her|we miss him|she was my|he was my)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "forensic_expert",
        re.compile(
            r"\b(dna|blood spatter|autopsy|microscope|toxicology|chemical analysis|cause of death|pathology|fingerprint match|striations|caliper|chromatography|spectrometry|ballistics)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prosecutor",
        re.compile(
            r"\b(the state proves|the jury found|the grand jury|we prosecuted|the charge of murder|beyond a reasonable doubt|capital murder indictment)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "defense",
        re.compile(
            r"\b(my client|innocent until proven|false confession|he was not there|framed|we appealed the verdict|the defense argued)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "investigator",
        re.compile(
            r"\b(crime scene|search warrant|we interviewed|interrogation|investigation|we arrived at the scene|we processed|our detectives|we canvassed)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "suspect",
        re.compile(
            r"\b(i didn't do it|i was somewhere else|i didn't kill|they set me up|i loved her|i loved him|why would i)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "narrator",
        re.compile(
            r"\b(investigators were baffled|it was a quiet morning|on that fateful night|the town of|the case went cold|in the summer of|forensic science would)\b",
            re.IGNORECASE,
        ),
    ),
]


class DeterministicRegexSpeakerClassifier:
    """
    Offline Rule-based classifier mapping chyrons and dialogue to 8 canonical speaker roles.
    """

    def classify(
        self,
        chyron_text: Optional[str] = None,
        dialogue_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Classifies speaker into one of 8 canonical roles.
        """
        # Step 1: Evaluate chyron if available
        if chyron_text and chyron_text.strip():
            clean_chyron = chyron_text.strip()
            for role, pattern in CHYRON_ROLE_PATTERNS:
                m = pattern.search(clean_chyron)
                if m:
                    return {
                        "role": role,
                        "confidence": 1.0,
                        "method": "chyron_regex",
                        "matched_pattern": m.group(0),
                        "input_chyron": clean_chyron,
                    }

        # Step 2: Evaluate dialogue patterns
        if dialogue_text and dialogue_text.strip():
            clean_dialogue = dialogue_text.strip()
            for role, pattern in DIALOGUE_ROLE_PATTERNS:
                m = pattern.search(clean_dialogue)
                if m:
                    return {
                        "role": role,
                        "confidence": 0.85,
                        "method": "dialogue_rule",
                        "matched_pattern": m.group(0),
                        "input_dialogue": clean_dialogue,
                    }

        # Step 3: Default fallback
        return {
            "role": "witness",
            "confidence": 0.5,
            "method": "default_fallback",
            "matched_pattern": None,
            "input_chyron": chyron_text,
            "input_dialogue": dialogue_text,
        }


class SpeakerClassifierAdapter:
    """
    Production Adapter routing speaker classification.
    Uses DeterministicRegexSpeakerClassifier as primary offline fallback.
    """

    def __init__(self, offline_only: bool = True) -> None:
        self.offline_only = offline_only
        self._fallback_engine = DeterministicRegexSpeakerClassifier()

    def classify_speaker(
        self,
        chyron_text: Optional[str] = None,
        dialogue_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Executes speaker classification.
        """
        # Always use deterministic offline engine
        return self._fallback_engine.classify(
            chyron_text=chyron_text,
            dialogue_text=dialogue_text,
        )
