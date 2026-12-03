# core/adapters/__init__.py
"""
Core Adapters Package: Deterministic local offline engines and production adapters.
"""

from core.adapters.speaker_classifier_adapter import (
    CANONICAL_SPEAKER_ROLES,
    DeterministicRegexSpeakerClassifier,
    SpeakerClassifierAdapter,
)
from core.adapters.forensic_noun_disambiguator import (
    POLYSEMOUS_FORENSIC_NOUNS,
    DeterministicCollocationDisambiguator,
    ForensicNounDisambiguator,
)
from core.adapters.youtube_metadata_generator import (
    CANONICAL_22_COMPETITOR_TAGS,
    DeterministicDossierMetadataGenerator,
    YouTubeMetadataGenerator,
)

__all__ = [
    "CANONICAL_SPEAKER_ROLES",
    "DeterministicRegexSpeakerClassifier",
    "SpeakerClassifierAdapter",
    "POLYSEMOUS_FORENSIC_NOUNS",
    "DeterministicCollocationDisambiguator",
    "ForensicNounDisambiguator",
    "CANONICAL_22_COMPETITOR_TAGS",
    "DeterministicDossierMetadataGenerator",
    "YouTubeMetadataGenerator",
]
