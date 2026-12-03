"""
core/adapters/forensic_noun_disambiguator.py
============================================
Deterministic local offline noun disambiguation engine for the 6 core polysemous nouns:
- tissue
- plant
- bank
- cast
- cell
- prints

Inspects token window [-5, +5] around target noun, calculates collocation overlap,
and emits explicit semantic sense tags and negative veto profiles for ActionLevelVetoEngine.
Operates 100% offline with zero external network calls.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Union


POLYSEMOUS_FORENSIC_NOUNS: List[str] = [
    "tissue",
    "plant",
    "bank",
    "cast",
    "cell",
    "prints",
]


@dataclass
class SenseProfile:
    sense: str
    is_forensic: bool
    route_target: str
    collocations: Set[str]
    negative_veto_keywords: List[str]


# Detailed collocation profiles for each noun sense
NOUN_SENSE_PROFILES: Dict[str, List[SenseProfile]] = {
    "tissue": [
        SenseProfile(
            sense="TISSUE_BIOLOGICAL_HISTOLOGY",
            is_forensic=True,
            route_target="PATHOLOGY_AUTOPSY_EXHIBITS",
            collocations={
                "autopsy", "remains", "bone", "bones", "pathologist", "flesh",
                "biological", "histology", "soft", "sample", "organ", "specimen",
                "necrosis", "forensic", "muscle", "adipose", "decomposition",
                "body", "coroner", "skin", "connective", "exam", "microscopic",
            },
            negative_veto_keywords=[
                "kleenex", "paper towel", "facial tissue", "sneeze", "napkin",
                "wipe", "handkerchief", "box of tissue",
            ],
        ),
        SenseProfile(
            sense="TISSUE_PAPER_HYGIENE",
            is_forensic=False,
            route_target="GENERIC_DOMESTIC_OBJECTS",
            collocations={
                "box", "sneeze", "wipe", "nose", "dry", "paper", "tears",
                "handkerchief", "crying", "sobbing", "allergy", "bathroom",
            },
            negative_veto_keywords=[
                "autopsy", "pathology", "organ", "histology", "remains",
                "flesh", "decomposition",
            ],
        ),
    ],
    "plant": [
        SenseProfile(
            sense="PLANT_INDUSTRIAL_FACILITY",
            is_forensic=False,
            route_target="INDUSTRIAL_FACILITY_BROLL",
            collocations={
                "coal", "power", "industrial", "manufacturing", "facility",
                "machinery", "factory", "workers", "processing", "chemical",
                "nuclear", "refinery", "treatment", "steel", "assembly",
                "shift", "smoke", "pipes", "cooling", "generator", "employee",
            },
            negative_veto_keywords=[
                "houseplants", "garden", "flower", "pot", "botanical",
                "foliage", "botany", "flora", "pollen",
            ],
        ),
        SenseProfile(
            sense="PLANT_BOTANICAL_EVIDENCE",
            is_forensic=True,
            route_target="BOTANICAL_TRACE_EVIDENCE",
            collocations={
                "pollen", "seeds", "botanical", "leaves", "vegetation",
                "spores", "botany", "hemlock", "soil", "microscopic", "moss",
                "algae", "flora", "bark", "undergrowth", "woods", "foliage",
            },
            negative_veto_keywords=[
                "factory", "industrial", "manufacturing", "power", "refinery",
                "machinery", "smoke",
            ],
        ),
    ],
    "bank": [
        SenseProfile(
            sense="BANK_RIVER_EMBANKMENT",
            is_forensic=True,
            route_target="WATER_EMBANKMENT_SEARCH_FOOTAGE",
            collocations={
                "river", "creek", "water", "mud", "shore", "drowned",
                "embankment", "search", "divers", "stream", "lake", "body",
                "drainage", "ditch", "bridge", "current", "steep", "waterway",
            },
            negative_veto_keywords=[
                "atm", "deposit", "cash", "loan", "teller", "robbery",
                "vault", "checking", "wire transfer", "money",
            ],
        ),
        SenseProfile(
            sense="BANK_FINANCIAL_INSTITUTION",
            is_forensic=False,
            route_target="FINANCIAL_DOCUMENTS_BROLL",
            collocations={
                "account", "money", "deposit", "check", "wire", "transfer",
                "financial", "embezzlement", "atm", "teller", "robbery",
                "vault", "fraud", "funds", "withdrawal", "statement", "credit",
            },
            negative_veto_keywords=[
                "river", "stream", "creek", "drowned", "embankment", "divers",
                "mud", "shore",
            ],
        ),
    ],
    "cast": [
        SenseProfile(
            sense="CAST_FORENSIC_IMPRESSION",
            is_forensic=True,
            route_target="PLASTER_CAST_EXHIBITS",
            collocations={
                "footprint", "shoe", "impression", "plaster", "tire", "tread",
                "dentition", "bite", "mark", "dental", "stone", "alginate",
                "boot", "casting", "ground", "dirt", "snow", "track",
            },
            negative_veto_keywords=[
                "arm", "leg", "fracture", "orthopedic", "actor", "theater",
                "movie", "hospital", "broadway", "play",
            ],
        ),
        SenseProfile(
            sense="CAST_OFF_BLOODSTAIN",
            is_forensic=True,
            route_target="BLOOD_SPATTER_EXHIBITS",
            collocations={
                "blood", "spatter", "cast-off", "castoff", "droplet", "ceiling",
                "wall", "impact", "blunt", "force", "velocity", "swing",
                "arc", "bloodstain", "pattern",
            },
            negative_veto_keywords=[
                "plaster", "fracture", "theater", "alginate", "stone", "impression",
            ],
        ),
        SenseProfile(
            sense="CAST_MEDICAL_ORTHOPEDIC",
            is_forensic=False,
            route_target="MEDICAL_ORTHOPEDIC_RECORDS",
            collocations={
                "fracture", "arm", "leg", "orthopedic", "broken", "bone",
                "wrist", "fiberglass", "hospital", "doctor", "sling", "injury",
            },
            negative_veto_keywords=[
                "plaster impression", "bloodstain", "actor", "theater",
                "spatter", "footprint",
            ],
        ),
    ],
    "cell": [
        SenseProfile(
            sense="CELL_BIOLOGICAL_CYTOLOGY",
            is_forensic=True,
            route_target="MICROSCOPE_CYTOLOGY_EXHIBITS",
            collocations={
                "dna", "nucleus", "biological", "epithelial", "blood",
                "microscope", "slide", "serology", "sperm", "swab",
                "chromosomes", "staining", "cytology", "genetic", "smear",
                "sample",
            },
            negative_veto_keywords=[
                "prison", "jail", "inmate", "bars", "phone", "mobile",
                "tower", "cellblock", "penitentiary",
            ],
        ),
        SenseProfile(
            sense="CELL_PRISON_INCARCERATION",
            is_forensic=False,
            route_target="PRISON_INTERIOR_BROLL",
            collocations={
                "prison", "jail", "bars", "inmate", "penitentiary",
                "solitary", "lockup", "guard", "cellblock", "warden",
                "maximum", "security", "bunk", "behind",
            },
            negative_veto_keywords=[
                "microscope", "dna", "cytology", "phone", "mobile", "tower",
                "epithelial", "nucleus",
            ],
        ),
        SenseProfile(
            sense="CELL_PHONE_TELECOM",
            is_forensic=True,
            route_target="TELECOM_CELL_TOWER_BROLL",
            collocations={
                "phone", "tower", "ping", "call", "cellular", "records",
                "mobile", "text", "gps", "triangulation", "carrier",
                "device", "call-detail", "tower-dump",
            },
            negative_veto_keywords=[
                "microscope", "cytology", "inmate", "prison", "bars",
                "epithelial", "nucleus",
            ],
        ),
    ],
    "prints": [
        SenseProfile(
            sense="PRINTS_FINGERPRINT_LATENT",
            is_forensic=True,
            route_target="FINGERPRINT_LATENT_EXHIBITS",
            collocations={
                "fingerprint", "palm", "latent", "afis", "ridge", "powder",
                "brush", "cyanoacrylate", "superglue", "whorl", "loop",
                "arch", "glass", "doorknob", "dactyloscopy", "matching",
            },
            negative_veto_keywords=[
                "shoe", "boot", "tire", "photographic print", "art print",
                "tread", "mud", "snow",
            ],
        ),
        SenseProfile(
            sense="PRINTS_FOOTWEAR_IMPRESSION",
            is_forensic=True,
            route_target="FOOTWEAR_TIRE_IMPRESSION_EXHIBITS",
            collocations={
                "shoe", "boot", "tread", "tire", "impression", "dirt",
                "mud", "snow", "footwear", "wheelbase", "sneaker",
                "outsole", "tracks", "ground",
            },
            negative_veto_keywords=[
                "fingerprint", "palm", "latent", "afis", "cyanoacrylate",
                "powder brush", "whorl", "ridge",
            ],
        ),
    ],
}


def tokenize(text: str) -> List[str]:
    """Simple lowercase word tokenizer."""
    return re.findall(r"\b[a-zA-Z0-9_\-]+\b", text.lower())


class DeterministicCollocationDisambiguator:
    """
    Offline disambiguation engine based on token collocation scoring within [-window, +window].
    """

    def __init__(self, window_size: int = 5) -> None:
        self.window_size = window_size

    def extract_context_window(
        self,
        tokens: List[str],
        target_noun: str,
        window_size: Optional[int] = None,
    ) -> List[str]:
        """
        Extracts tokens in [-window_size, +window_size] around the target noun.
        Uses a two-pass search:
        - Pass 1: exact match or direct plural (e.g. 'cast' or 'casts')
        - Pass 2: fallback to substring match only if exact match absent
        This avoids false window anchoring on preceding compound words like 'broadcast' or 'bankrupt'.
        """
        win = window_size or self.window_size
        target_noun_lower = target_noun.lower()
        target_plural = target_noun_lower + "s"

        # Pass 1: Exact match or direct plural
        target_idx = -1
        for idx, token in enumerate(tokens):
            if token == target_noun_lower or token == target_plural:
                target_idx = idx
                break

        # Pass 2: Fallback to substring search only if exact match was not found
        if target_idx == -1:
            for idx, token in enumerate(tokens):
                if target_noun_lower in token:
                    target_idx = idx
                    break

        if target_idx == -1:
            # Fallback: return all tokens up to 2 * win + 1
            return tokens[: 2 * win + 1]

        start = max(0, target_idx - win)
        end = min(len(tokens), target_idx + win + 1)
        window = [tokens[i] for i in range(start, end) if i != target_idx]
        return window

    def disambiguate(
        self,
        target_noun: str,
        context: Union[str, List[str]],
        window_size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Disambiguates target noun against its collocation profiles.
        """
        target_noun_clean = target_noun.lower().strip()
        win = window_size or self.window_size

        if isinstance(context, str):
            tokens = tokenize(context)
        else:
            tokens = [t.lower().strip() for t in context]

        window_tokens = self.extract_context_window(tokens, target_noun_clean, window_size=win)
        window_set = set(window_tokens)

        profiles = NOUN_SENSE_PROFILES.get(target_noun_clean)
        if not profiles:
            # Not in canonical polysemous noun list: return generic default
            return {
                "noun": target_noun_clean,
                "sense": f"{target_noun_clean.upper()}_GENERIC",
                "is_forensic": False,
                "confidence": 0.5,
                "route_target": "GENERIC_BROLL",
                "negative_veto_keywords": [],
                "matched_collocations": [],
                "window_tokens": window_tokens,
            }

        best_profile: Optional[SenseProfile] = None
        best_matches: List[str] = []
        max_score = 0

        for profile in profiles:
            matches = [token for token in window_tokens if token in profile.collocations]
            score = len(matches)
            if score > max_score:
                max_score = score
                best_profile = profile
                best_matches = matches

        if best_profile is None or max_score == 0:
            # Default to first profile (typically primary forensic sense) with lower confidence
            default_profile = profiles[0]
            return {
                "noun": target_noun_clean,
                "sense": default_profile.sense,
                "is_forensic": default_profile.is_forensic,
                "confidence": 0.4,
                "route_target": default_profile.route_target,
                "negative_veto_keywords": default_profile.negative_veto_keywords,
                "matched_collocations": [],
                "window_tokens": window_tokens,
            }

        # Calculate confidence based on matches count (1 match -> 0.75, >=2 matches -> 0.95)
        confidence = min(0.99, 0.70 + (0.15 * max_score))

        return {
            "noun": target_noun_clean,
            "sense": best_profile.sense,
            "is_forensic": best_profile.is_forensic,
            "confidence": round(confidence, 2),
            "route_target": best_profile.route_target,
            "negative_veto_keywords": best_profile.negative_veto_keywords,
            "matched_collocations": best_matches,
            "window_tokens": window_tokens,
        }


class ForensicNounDisambiguator:
    """
    Production Adapter routing forensic noun disambiguation requests.
    Uses DeterministicCollocationDisambiguator as primary offline engine.
    """

    def __init__(self, offline_only: bool = True, window_size: int = 5) -> None:
        self.offline_only = offline_only
        self._disambiguator = DeterministicCollocationDisambiguator(window_size=window_size)

    def disambiguate(
        self,
        target_noun: str,
        context: Union[str, List[str]],
        window_size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Disambiguates target noun.
        """
        return self._disambiguator.disambiguate(
            target_noun=target_noun,
            context=context,
            window_size=window_size,
        )
