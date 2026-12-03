---
description: 7-defect semantic guardrails, Atomic Compound Noun Lock, ActionLevelVetoEngine, 0% synthetic PIL cards, Safe Cold Open (<=24.5s), 4-tier Active Speaker Veto, physical duration >=2.45s, and Timelines/project.json container protection.
trigger: model_decision
globs: "**/core/adapters/**|**/scripts/*cold_open*|**/scripts/*broll*|**/scripts/*audit*"
---

# 7-Defect Semantic, Provenance & Active-Speaker Guardrails

Always enforce these production invariants when modifying semantic matching, asset harvesting, cold open extraction, or timeline generation:

## 4. 7-Defect Semantic, Provenance & Active-Speaker Guardrails
- **Atomic Compound Noun Lock & Action-Level Veto (`core/adapters/spacy_chunker_adapter.py`)**:
  - Always load `spaCy` (`en_core_web_sm` / `en_core_web_md`) with **full Named Entity Recognition (`NER`) enabled** (never pass `disable=["ner"]`) so `PERSON`, `GPE`, `ORG`, and `DATE` entities and syntactic noun chunks are accurately extracted.
  - Combine 384-D neural semantic embeddings (`SentenceTransformer("BAAI/bge-small-en-v1.5")`) and `RapidOCR` (`run_ocr=True` in `core/adapters/open_clip_adapter.py`) with the 32-axis forensic concept ontology for broadcast frame proxy matching.
  - Match keywords strictly on regex word boundaries (`\b{kw}\b`) and lock compound nouns (`chainsaw`, `sign language`, `duct tape`, `blood spatter`).
  - Never match `silver chain` to `chainsaw` or `typewriter` to `sign language`/`pager`.
  - Strip figurative crime idioms (`"smoking gun"`, `"web of lies"`, `"in cold blood"`, `"shot in the dark"`) via `_strip_metaphorical_idioms` before semantic matching, and enforce `ActionLevelVetoEngine` across **both primary matching and all fallback B-roll loops**.
- **100% Real Photographs (`0%` Synthetic PIL Cards, `core/adapters/provenance_verifier_adapter.py`)**:
  - Every `PUBLIC_CASE_IMAGE` and video overlay must be a readable, `> 0`-byte authentic asset (`0` `PIL.ImageDraw` text cards, `0` `unreadable_or_corrupt` headers); apply adaptive `pHash <= 5` (`mean_lum < 32.0`) on low-key nocturnal Storyblocks clips and document-safe luminance bounds on `chung_cu_phap_y/` exhibits.
  - Preserve full multi-word search queries when harvesting from Wikimedia Commons (never split into single-word fallback tokens).
- **Safe Cold Open & 4-Tier Active Speaker Veto (`core/adapters/active_speaker_adapter.py`)**:
  - Cap Cold Open extraction strictly before the episode title card (`<= 24.5s` on Season 14 HD).
  - Run the 4-tier `ActiveSpeakerDetectorAdapter` (including horizontal-flip `cv2.flip` right-facing profile detection and `±0.45s` 9-frame neighborhood fallback on witness reveal windows) so `0` talking-head clips leak onto overlays while genuine profile-angle witnesses pass Gate 4.
- **Zero-Loop Physical Duration (`>= 2.45s`), Full Slot Coverage (`22–33` Unique Clips) & Center Quote-Banner Veto (`Tầng 2`)**:
  - Extract every `COLD_OPEN_CASE_VIDEO` clip with a physical duration of **`2.45s – 2.50s`** (`>= slot_duration`) so `capcut_draft_exporter.py` never invokes `ffmpeg -stream_loop` (`*_loop_5s.mp4`). Zero `*_loop_*.mp4` files are permitted on Track V2 (`Tầng 2`).
  - Always extract at least as many unique clips as there are `COLD_OPEN_CASE_VIDEO` slots in `[00:00 .. 02:30]` (`22–33` unique clips per episode, `max_uses = 1`). Never wrap around slot assignments using modulo (`index % 18`).
  - Enforce multi-feature visual deduplication across all `Tầng 2` clips (`dHash` full + center `dHash` + `HSV [16, 16]` histogram correlation `< 0.88` + `8x8 RGB L1` patch distance + minimum raw broadcast separation `>= 24.0s–28.0s`) and veto center-screen 911 quote banners (`y = 0.35..0.68`, `_has_quote_banner_or_text`).
  - Whenever rebuilding or repairing a CapCut draft, synchronize root `draft_content.json` (+ `.bak`, `draft_info.json`, `template.tmp`, `template-2.tmp`), `Timelines/<main_timeline_id>/draft_content.json` (+ `.bak`, `template.tmp`, `template-2.tmp`), `Timelines/project.json` (which MUST remain the Multi-Timeline container index `{"config": ..., "main_timeline_id": ..., "timelines": [...]}`, NEVER overwritten with `draft_content.json`), and `draft_meta_info.json` (`draft_materials[0].value`) to **both** `d:\True_Crime_Documentary_Full_Package\CapCut_Drafts\<DraftName>\` and `%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\<DraftName>\`. Always encode extracted Cold Open `.mp4` clips in `H.264 (libx264, yuv420p)` and keep `vmat["id"] == vmat["material_id"]` as 32-char lowercase hex (`uuid.uuid4().hex`).
