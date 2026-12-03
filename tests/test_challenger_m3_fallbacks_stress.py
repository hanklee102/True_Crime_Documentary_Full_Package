"""
tests/test_challenger_m3_fallbacks_stress.py
============================================
Adversarial Stress-Testing Suite for Milestone 3 Offline Fallback Adapters:
1. Speaker Classifier Fuzzing & Ambiguity Stress (DeterministicRegexSpeakerClassifier / SpeakerClassifierAdapter)
2. Forensic Noun Disambiguator Collision & Boundary Stress (DeterministicCollocationDisambiguator / ForensicNounDisambiguator)
3. YouTube Metadata Generator Extreme Payload & Invariant Stress (DeterministicDossierMetadataGenerator / YouTubeMetadataGenerator)

Enforces 100% offline isolation, zero unhandled exceptions, canonical bounds, and exact quotas.
"""

from __future__ import annotations

import json
import os
import random
import socket
import string
import tempfile
from typing import Any, Dict, List

import pytest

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


# ==============================================================================
# Pytest Fixture: Strict Network Blackhole
# ==============================================================================

@pytest.fixture(autouse=True)
def guard_zero_network(monkeypatch):
    """
    Guarantees 100% offline isolation. Any socket connect attempt immediately
    raises RuntimeError to fail the test.
    """
    def guarded_connect(*args, **kwargs):
        raise RuntimeError(
            "ADVERSARIAL VETO: Network connection attempted during offline fallback execution!"
        )
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


# ==============================================================================
# SECTION 1: Speaker Classifier Fuzzing & Boundary Stress Tests
# ==============================================================================

class TestSpeakerClassifierAdversarialStress:
    """Stress tests and fuzzing for SpeakerClassifierAdapter."""

    @pytest.fixture(autouse=True)
    def setup_adapters(self):
        self.engine = DeterministicRegexSpeakerClassifier()
        self.adapter = SpeakerClassifierAdapter(offline_only=True)

    @pytest.mark.parametrize("chyron,dialogue", [
        (None, None),
        ("", ""),
        ("   ", "   "),
        ("\t\n\r  ", "\n\r\t"),
        (None, "   "),
        ("   ", None),
        ("", "   "),
    ])
    def test_empty_and_whitespace_inputs(self, chyron, dialogue):
        """Empty and whitespace inputs must never crash and must safely return canonical witness fallback."""
        res_engine = self.engine.classify(chyron_text=chyron, dialogue_text=dialogue)
        res_adapter = self.adapter.classify_speaker(chyron_text=chyron, dialogue_text=dialogue)

        for res in (res_engine, res_adapter):
            assert isinstance(res, dict)
            assert res["role"] == "witness"
            assert res["role"] in CANONICAL_SPEAKER_ROLES
            assert res["method"] == "default_fallback"
            assert res["confidence"] == 0.5
            assert res["matched_pattern"] is None

    @pytest.mark.parametrize("text", [
        # Vietnamese
        "Thám tử điều tra và giám định viên pháp y thu thập mẫu vật tại hiện trường.",
        # Cyrillic
        "Детектив полиции и судмедэксперт осматривают место преступления.",
        # Chinese
        "警探和法医专家正在犯罪现场检查物证和指纹。",
        # Japanese
        "警察官と法医学者が現場検証を行い、指紋とDNAを採取しました。",
        # Arabic
        "المحقق والمدعي العام يفحصان أدلة مسرح الجريمة في المختبر الجنائي.",
        # Emojis & Symbols
        "🕵️‍♂️ 🚔 ⚖️ 🩸 🔬 🏛️ 💀 🆘 🚨 📑",
        # Control characters and math symbols
        "\x00\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c\x0e\x0f ∑ ∏ ∫ √ ∞ ≈ ≠ ≤ ≥",
    ])
    def test_non_english_and_unicode_fuzzing(self, text):
        """Non-English text, complex Unicode, emojis, and control chars must not cause unhandled exceptions."""
        # Test as chyron
        res_chyron = self.adapter.classify_speaker(chyron_text=text, dialogue_text=None)
        assert res_chyron["role"] in CANONICAL_SPEAKER_ROLES
        assert 0.0 <= res_chyron["confidence"] <= 1.0

        # Test as dialogue
        res_dialogue = self.adapter.classify_speaker(chyron_text=None, dialogue_text=text)
        assert res_dialogue["role"] in CANONICAL_SPEAKER_ROLES
        assert 0.0 <= res_dialogue["confidence"] <= 1.0

        # Test as both
        res_both = self.adapter.classify_speaker(chyron_text=text, dialogue_text=text)
        assert res_both["role"] in CANONICAL_SPEAKER_ROLES
        assert 0.0 <= res_both["confidence"] <= 1.0

    def test_massive_text_block_stress(self):
        """A 100,000-character payload must execute in < 100ms without catastrophic backtracking (ReDoS)."""
        import time
        massive_block = ("When our detectives arrived at the crime scene, we immediately executed a search warrant. " * 1200)
        assert len(massive_block) > 100000

        start_time = time.perf_counter()
        res = self.adapter.classify_speaker(chyron_text=None, dialogue_text=massive_block)
        elapsed = time.perf_counter() - start_time

        assert elapsed < 0.1, f"Execution took {elapsed:.4f}s, potential ReDoS!"
        assert res["role"] in CANONICAL_SPEAKER_ROLES
        assert res["role"] == "investigator"
        assert res["method"] == "dialogue_rule"

    def test_ambiguous_sentence_chyron_vs_dialogue_handling(self):
        """
        Adversarial test on the exact prompt example:
        'The detective talked to the prosecutor about the suspect and his mother'
        - As Chyron: 'prosecutor' matches regex with highest precedence among chyron patterns.
        - As Dialogue: Third-person descriptive sentence contains no first-person cues,
          safely falling through to canonical witness fallback without crashing.
        """
        ambiguous_text = "The detective talked to the prosecutor about the suspect and his mother"

        # 1. Chyron evaluation
        res_chyron = self.adapter.classify_speaker(chyron_text=ambiguous_text, dialogue_text=None)
        assert res_chyron["role"] == "prosecutor"
        assert res_chyron["method"] == "chyron_regex"
        assert res_chyron["confidence"] == 1.0

        # 2. Dialogue evaluation (safe default fallback)
        res_dialogue = self.adapter.classify_speaker(chyron_text=None, dialogue_text=ambiguous_text)
        assert res_dialogue["role"] == "witness"
        assert res_dialogue["method"] == "default_fallback"
        assert res_dialogue["confidence"] == 0.5

    @pytest.mark.parametrize("dialogue,expected_role", [
        # Hierarchy: victim_family (0) > investigator (4)
        (
            "We miss her every day, but our detectives told us they found the crime scene.",
            "victim_family",
        ),
        # Hierarchy: forensic_expert (1) > investigator (4)
        (
            "When our detectives arrived at the crime scene, the DNA profile matched under the microscope.",
            "forensic_expert",
        ),
        # Hierarchy: prosecutor (2) > investigator (4)
        (
            "The grand jury returned a capital murder indictment after our detectives found the crime scene.",
            "prosecutor",
        ),
        # Hierarchy: defense (3) > investigator (4)
        (
            "My client was falsely accused when our detectives arrived at the crime scene.",
            "defense",
        ),
        # Hierarchy: investigator (4) > suspect (5)
        (
            "When our detectives arrived at the crime scene, he shouted: I didn't kill her!",
            "investigator",
        ),
        # Hierarchy: suspect (5) > narrator (6)
        (
            "I didn't kill her, but the case went cold.",
            "suspect",
        ),
    ])
    def test_ambiguous_dialogue_rule_precedence(self, dialogue, expected_role):
        """Verifies deterministic hierarchy resolution when multiple dialogue keywords co-occur."""
        res = self.adapter.classify_speaker(chyron_text=None, dialogue_text=dialogue)
        assert res["role"] in CANONICAL_SPEAKER_ROLES
        assert res["role"] == expected_role
        assert res["confidence"] == 0.85
        assert res["method"] == "dialogue_rule"

    def test_chyron_vs_dialogue_precedence(self):
        """Chyron MUST take precedence when it matches, but fall through to dialogue when chyron is generic."""
        # 1. Chyron is decisive -> dialogue is ignored even if dialogue matches another role
        res1 = self.adapter.classify_speaker(
            chyron_text="Detective Mark Fuhrman / LAPD Homicide",
            dialogue_text="We miss our daughter every single day, she was the light of our family.",
        )
        assert res1["role"] == "investigator"
        assert res1["method"] == "chyron_regex"
        assert res1["confidence"] == 1.0

        # 2. Chyron is generic / uninformative -> falls through to dialogue
        res2 = self.adapter.classify_speaker(
            chyron_text="John Doe / Resident",
            dialogue_text="When our detectives arrived at the crime scene, we immediately executed a search warrant.",
        )
        assert res2["role"] == "investigator"
        assert res2["method"] == "dialogue_rule"
        assert res2["confidence"] == 0.85

        # 3. Both chyron and dialogue are uninformative -> falls through to default witness
        res3 = self.adapter.classify_speaker(
            chyron_text="Jane Roe / Local Resident",
            dialogue_text="It was raining outside that evening.",
        )
        assert res3["role"] == "witness"
        assert res3["method"] == "default_fallback"
        assert res3["confidence"] == 0.5

    def test_randomized_fuzzing_corpus(self):
        """Generates 200 random noisy inputs and asserts 100% adherence to schema and 0 exceptions."""
        rng = random.Random(42)
        words_pool = [
            "detective", "dr.", "pathologist", "prosecutor", "defense", "mother",
            "suspect", "inmate", "narrator", "witness", "neighbor", "autopsy",
            "dna", "blood", "court", "client", "kill", "baffled", "evidence",
            "123", "!@#$", "null", "None", "undefined", "true", "false",
            "thám tử", "суд", "法医", "المحقق", "🔥", "💀"
        ]

        for _ in range(200):
            k = rng.randint(0, 15)
            selected_words = rng.choices(words_pool, k=k)
            noisy_text = " ".join(selected_words) + ("   \n" if rng.random() > 0.5 else "")

            res = self.adapter.classify_speaker(
                chyron_text=noisy_text if rng.random() > 0.3 else None,
                dialogue_text=noisy_text if rng.random() > 0.3 else None,
            )
            assert isinstance(res, dict)
            assert res["role"] in CANONICAL_SPEAKER_ROLES
            assert 0.0 <= res["confidence"] <= 1.0
            assert res["method"] in ("chyron_regex", "dialogue_rule", "default_fallback")


# ==============================================================================
# SECTION 2: Forensic Noun Disambiguator Collision & Boundary Stress Tests
# ==============================================================================

class TestForensicNounDisambiguatorAdversarialStress:
    """Stress tests and boundary tests for ForensicNounDisambiguator."""

    @pytest.fixture(autouse=True)
    def setup_disambiguators(self):
        self.disambiguator = ForensicNounDisambiguator(offline_only=True, window_size=5)

    def test_multi_polysemous_simultaneous_collision(self):
        """
        Adversarial test: A single sentence containing all 6 polysemous nouns simultaneously.
        Verifies that each noun is resolved cleanly without interference or exceptions.
        """
        sentence = (
            "The forensic scientist collected tissue from the plant near the river bank "
            "to cast the cells and print the report."
        )

        # 1. Target: tissue
        # Collocations: "forensic", "scientist" -> TISSUE_BIOLOGICAL_HISTOLOGY
        res_tissue = self.disambiguator.disambiguate("tissue", sentence)
        assert res_tissue["sense"] == "TISSUE_BIOLOGICAL_HISTOLOGY"
        assert res_tissue["is_forensic"] is True
        assert res_tissue["route_target"] == "PATHOLOGY_AUTOPSY_EXHIBITS"
        assert "kleenex" in res_tissue["negative_veto_keywords"]

        # 2. Target: bank
        # Collocations: "river" -> BANK_RIVER_EMBANKMENT
        res_bank = self.disambiguator.disambiguate("bank", sentence)
        assert res_bank["sense"] == "BANK_RIVER_EMBANKMENT"
        assert res_bank["is_forensic"] is True
        assert res_bank["route_target"] == "WATER_EMBANKMENT_SEARCH_FOOTAGE"

        # 3. Target: plant
        # No industrial or botanical keywords in [-5, +5] window -> safe default fallback
        res_plant = self.disambiguator.disambiguate("plant", sentence)
        assert res_plant["sense"] == "PLANT_INDUSTRIAL_FACILITY"
        assert res_plant["confidence"] == 0.4
        assert res_plant["matched_collocations"] == []

        # 4. Target: cast
        # No impression/spatter/orthopedic keywords in [-5, +5] window -> safe default fallback
        res_cast = self.disambiguator.disambiguate("cast", sentence)
        assert res_cast["sense"] == "CAST_FORENSIC_IMPRESSION"
        assert res_cast["confidence"] == 0.4

        # 5. Target: cell
        # In sentence: 'cells' matches 'cell' substring -> safe default fallback
        res_cell = self.disambiguator.disambiguate("cell", sentence)
        assert res_cell["sense"] == "CELL_BIOLOGICAL_CYTOLOGY"
        assert res_cell["confidence"] == 0.4

        # 6. Target: prints
        # In sentence: 'print' -> no exact match for 'prints' -> fallback window used -> safe default
        res_prints = self.disambiguator.disambiguate("prints", sentence)
        assert res_prints["sense"] == "PRINTS_FINGERPRINT_LATENT"
        assert res_prints["confidence"] == 0.4

    @pytest.mark.parametrize("noun,full_text,first_sense,second_context,second_sense", [
        (
            "cell",
            "The inmate sat in his jail cell while serologists examined the blood cell under a microscope.",
            "CELL_PRISON_INCARCERATION",
            ["serologists", "examined", "the", "blood", "cell", "under", "a", "microscope"],
            "CELL_BIOLOGICAL_CYTOLOGY",
        ),
        (
            "bank",
            "He withdrew money from his bank account before fleeing toward the muddy river bank.",
            "BANK_FINANCIAL_INSTITUTION",
            ["fleeing", "toward", "the", "muddy", "river", "bank", "where", "divers", "searched"],
            "BANK_RIVER_EMBANKMENT",
        ),
        (
            "plant",
            "Workers at the chemical power plant facility found plant pollen and seeds on the victim.",
            "PLANT_INDUSTRIAL_FACILITY",
            ["found", "botanical", "plant", "pollen", "and", "seeds", "on", "the", "victim"],
            "PLANT_BOTANICAL_EVIDENCE",
        ),
        (
            "cast",
            "Investigators poured dental stone plaster to cast the footprint while bloodstain experts found cast-off blood spatter.",
            "CAST_FORENSIC_IMPRESSION",
            ["bloodstain", "experts", "found", "cast-off", "blood", "spatter", "on", "the", "ceiling"],
            "CAST_OFF_BLOODSTAIN",
        ),
        (
            "tissue",
            "She grabbed a box of paper tissue to wipe away tears. Meanwhile the coroner took soft tissue samples for the autopsy.",
            "TISSUE_PAPER_HYGIENE",
            ["meanwhile", "the", "coroner", "took", "soft", "tissue", "samples", "for", "the", "autopsy"],
            "TISSUE_BIOLOGICAL_HISTOLOGY",
        ),
        (
            "prints",
            "Detectives lifted latent prints from the glass with black powder before discovering muddy footwear prints in the snow.",
            "PRINTS_FINGERPRINT_LATENT",
            ["discovering", "muddy", "footwear", "prints", "in", "the", "snow", "outside"],
            "PRINTS_FOOTWEAR_IMPRESSION",
        ),
    ])
    def test_target_word_multiple_occurrences_different_senses(
        self, noun, full_text, first_sense, second_context, second_sense
    ):
        """
        When a word appears multiple times with different senses in the same passage:
        - Full text scan extracts the first occurrence cleanly.
        - Scoped/segmented context extracts the second occurrence with its distinct sense.
        """
        # First occurrence via full text
        res1 = self.disambiguator.disambiguate(noun, full_text)
        assert res1["sense"] == first_sense
        assert res1["confidence"] >= 0.7

        # Second occurrence via localized window
        res2 = self.disambiguator.disambiguate(noun, second_context)
        assert res2["sense"] == second_sense
        assert res2["confidence"] >= 0.7
        assert res1["sense"] != res2["sense"]

    def test_window_clipping_boundaries_start_and_end(self):
        """Target word at token 0 (start clipping) or token -1 (end clipping) must not raise IndexError."""
        # 1. Target at index 0 (start clipping)
        res_start = self.disambiguator.disambiguate(
            "tissue", "Tissue histology samples from the autopsy confirmed decomposition."
        )
        assert res_start["sense"] == "TISSUE_BIOLOGICAL_HISTOLOGY"
        assert res_start["is_forensic"] is True
        assert len(res_start["window_tokens"]) <= 5

        # 2. Target at index -1 (end clipping)
        res_end = self.disambiguator.disambiguate(
            "tissue", "The coroner took an autopsy sample of the soft tissue"
        )
        assert res_end["sense"] == "TISSUE_BIOLOGICAL_HISTOLOGY"
        assert res_end["is_forensic"] is True
        assert len(res_end["window_tokens"]) <= 5

        # 3. Dynamic window size parameter
        res_wide = self.disambiguator.disambiguate(
            "tissue",
            "Tissue histology samples from the autopsy confirmed decomposition and necrosis.",
            window_size=10,
        )
        assert res_wide["sense"] == "TISSUE_BIOLOGICAL_HISTOLOGY"
        assert len(res_wide["window_tokens"]) <= 10

    @pytest.mark.parametrize("noun", POLYSEMOUS_FORENSIC_NOUNS)
    def test_zero_context_and_empty_fallbacks(self, noun):
        """Zero context (just the noun itself, empty string, or whitespace) must safely yield default fallback."""
        # Noun alone
        res_noun_alone = self.disambiguator.disambiguate(noun, noun)
        assert res_noun_alone["confidence"] == 0.4
        assert res_noun_alone["matched_collocations"] == []
        assert res_noun_alone["window_tokens"] == []

        # Empty string
        res_empty = self.disambiguator.disambiguate(noun, "")
        assert res_empty["confidence"] == 0.4
        assert res_empty["matched_collocations"] == []
        assert res_empty["window_tokens"] == []

        # Whitespace
        res_ws = self.disambiguator.disambiguate(noun, "    \n\t   ")
        assert res_ws["confidence"] == 0.4
        assert res_ws["matched_collocations"] == []

    def test_missing_and_unknown_target_nouns(self):
        """Unknown or non-canonical nouns must not raise KeyError and return generic fallback."""
        res_unknown = self.disambiguator.disambiguate(
            "shotgun", "The suspect fired the shotgun at the vehicle."
        )
        assert res_unknown["noun"] == "shotgun"
        assert res_unknown["sense"] == "SHOTGUN_GENERIC"
        assert res_unknown["is_forensic"] is False
        assert res_unknown["confidence"] == 0.5
        assert res_unknown["route_target"] == "GENERIC_BROLL"
        assert res_unknown["negative_veto_keywords"] == []


# ==============================================================================
# SECTION 3: YouTube Metadata Generator Boundary & Extreme Payload Stress
# ==============================================================================

class TestYouTubeMetadataGeneratorAdversarialStress:
    """Stress tests and boundary invariants for YouTubeMetadataGenerator."""

    @pytest.fixture(autouse=True)
    def setup_generator(self):
        self.generator = YouTubeMetadataGenerator(offline_only=True)

    @pytest.mark.parametrize("malformed_dossier", [
        # Empty dict
        {},
        # All keys set to None
        {
            "case_name": None,
            "victim_name": None,
            "suspect_name": None,
            "jurisdiction": None,
            "forensic_evidence_items": None,
            "key_evidence": None,
        },
        # Empty lists and weird evidence items
        {
            "case_name": "",
            "victim_name": "",
            "forensic_evidence_items": [],
            "key_evidence": [],
        },
        {
            "forensic_evidence_items": [None, {}, 12345, ""],
        },
        # Non-list evidence items
        {
            "forensic_evidence_items": "a single blood spatter exhibit",
        },
        # Non-string scalar fields
        {
            "case_name": 123456789,
            "victim_name": True,
            "suspect_name": False,
            "jurisdiction": 3.14159,
        },
    ])
    def test_malformed_and_empty_dossier_tolerance(self, malformed_dossier):
        """Malformed dossiers with None, empty, or unexpected types must never crash."""
        pkg = self.generator.generate_metadata(case_dossier=malformed_dossier, episode_id="S99E99")

        assert isinstance(pkg, dict)
        assert "title" in pkg
        assert "description" in pkg
        assert "tags" in pkg

        # Assert Title < 100
        assert len(pkg["title"]) < 100
        assert "Forensic Files" in pkg["title"]
        assert "FULL EPISODE" in pkg["title"]

        # Assert Exactly 22 tags
        assert len(pkg["tags"]) == 22
        assert pkg["tags"] == CANONICAL_22_COMPETITOR_TAGS

        # Assert total tag character length < 500
        total_tag_chars = sum(len(t) for t in pkg["tags"]) + (len(pkg["tags"]) - 1)
        assert total_tag_chars < 500

    @pytest.mark.parametrize("extreme_name", [
        # 500-character alphanumeric block
        "A" * 500,
        # 1000-character spaced string
        "The Mysterious Case of the Cold Case Murder " * 25,
        # Zero alphanumeric characters (only punctuation)
        "!@#$%^&*()_+=-~`{}[]|:;'<>,.?/",
        # Unicode emojis only
        "💀 🆘 🔥 🕵️‍♂️ 🚨 ⚖️ 🩸 🔬 🏛️",
        # Non-Latin scripts
        "Vụ án mạng kinh hoàng tại thị trấn Oakville",
        "Дело об убийстве в тихом городке",
        "发生在宁静小镇的神秘连环谋杀案",
        # Control characters and newlines
        "Case\nWith\r\nMultiple\tNewlines\x00And\x1bEscapes",
    ])
    def test_extreme_case_names_boundary_trimming(self, extreme_name):
        """Extreme case names (500+ chars, non-alphanumeric, emojis, newlines) must strictly yield title < 100 chars."""
        dossier = {
            "case_name": extreme_name,
            "victim_name": "Jane Doe",
            "suspect_name": "John Smith",
            "jurisdiction": "Washington",
        }
        pkg = self.generator.generate_metadata(case_dossier=dossier)

        title = pkg["title"]
        assert len(title) < 100, f"Title length {len(title)} violates < 100 char limit: {title}"
        assert "Forensic Files" in title
        assert "FULL EPISODE" in title

    def test_non_existent_and_invalid_json_file_inputs(self):
        """Invalid file paths or invalid JSON strings must be handled gracefully without crashing."""
        # Non-existent file path string
        pkg1 = self.generator.generate_metadata("non_existent_dossier_path.json")
        assert len(pkg1["title"]) < 100
        assert len(pkg1["tags"]) == 22

        # Invalid JSON string
        pkg2 = self.generator.generate_metadata('{"malformed": invalid_json_syntax')
        assert len(pkg2["title"]) < 100
        assert len(pkg2["tags"]) == 22

        # Non-string, non-dict input (e.g. list, integer)
        pkg3 = self.generator.generate_metadata([1, 2, 3])  # type: ignore
        assert len(pkg3["title"]) < 100
        assert len(pkg3["tags"]) == 22

    def test_dossier_from_valid_temp_file(self):
        """Verifies loading from an actual file on disk."""
        dossier_data = {
            "case_name": "Guy Matthew Rasmussen",
            "victim_name": "Cynthia Allinger",
            "suspect_name": "Guy Rasmussen",
            "jurisdiction": "Oakville, WA",
            "forensic_evidence_items": [{"name": "nylon rope and carpet fibers"}],
        }

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(dossier_data, tmp)
            tmp_path = tmp.name

        try:
            pkg = self.generator.generate_metadata(tmp_path, episode_id="S13E19")
            assert len(pkg["title"]) < 100
            assert "Cynthia Allinger" in pkg["description"]
            assert len(pkg["tags"]) == 22
        finally:
            if os.path.isfile(tmp_path):
                os.remove(tmp_path)

    def test_strict_youtube_tags_invariants(self):
        """
        YouTube Packaging Quantitative Gate:
        - EXACTLY 22 tags
        - Canonical competitor tags present
        - Total tag character length strictly < 500 chars (YouTube API limit)
        - Every tag is non-empty
        """
        pkg = self.generator.generate_metadata({})
        tags = pkg["tags"]

        assert len(tags) == 22, f"Expected 22 tags, got {len(tags)}"
        for tag in tags:
            assert isinstance(tag, str)
            assert len(tag.strip()) > 0

        # YouTube comma-separated character limit check
        total_len = sum(len(t) for t in tags) + (len(tags) - 1)
        assert total_len < 500, f"Total tags length {total_len} exceeds 500 chars"
        assert "forensic files" in tags
        assert "peter thomas" in tags
        assert "forensic files 2026" in tags
