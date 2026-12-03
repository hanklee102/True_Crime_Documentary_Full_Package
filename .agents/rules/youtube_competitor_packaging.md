---
description: YouTube packaging & V4 Mobile-Bold AI-8K thumbnail standards — High-CTR titles, 4-archetype 1280x720 real-likeness AI documentary thumbnails (64-68px crimson hook + 2026 gold + compact FORENSIC|FILES logo, SFace >= 0.363), descriptions, and 22 tags.
trigger: model_decision
globs: "**/channel_branding_niedergrayson/**|**/episodes/*/ho_so_tai_lieu/youtube_packaging.json"
---

# YouTube Competitor Packaging Standards

Always enforce the competitor packaging formula learned from `@AmericanMonster-h7y` (`UCAVppq-vOZ0ub_tBYDCtcUg`), `@InsideTrueCrimeTV`, and `@kibkipzz4112`:

## 6. YouTube Competitor Packaging (`@AmericanMonster-h7y`, `@InsideTrueCrimeTV` & `@kibkipzz4112` Standard)
When generating or updating YouTube titles, thumbnails, descriptions, or tags for *Forensic Files* videos, strictly enforce the competitor packaging formula learned from `@AmericanMonster-h7y` (`UCAVppq-vOZ0ub_tBYDCtcUg`), `@InsideTrueCrimeTV`, and `@kibkipzz4112`:
- **Title Formula (`High-CTR Narrative Case Hook Standard — No "FULL EPISODE"`, `88–96` chars, `<= 98` UTF-16 units)**:
  - `Forensic Files 2026 💀 [Human Drama / Betrayal + Specific Stakes/Number + Forensic Twist, 38–46 chars] 🆘 True Crime Documentary`
  - **Strict Hard Cap `<= 96` Chars (`<= 98` UTF-16 units)**: Each emoji (`💀`, `🆘`) occupies 2 UTF-16 code units on YouTube Studio. Any title exceeding 100 UTF-16 units triggers the `101+/100` error and silently disables the Save button (`aria-disabled="true"`). Keep the full title strictly `<= 96` characters.
  - Strictly omit `FULL EPISODE` so the entire gripping human case hook (`chars 23..71`) stays 100% readable in 2-line Mobile & Smart TV previews (`79%` of viewers).
  - Never use dry 3-word technical/pun titles (`The Frozen Assets Murder`, `The Model Home Ambush`). Build an emotional curiosity gap tailored to the core audience (`65%+` US Female `45–64+`) that **complements** (rather than repeats verbatim) the thumbnail's crimson hook badge.
  - Examples:
    - `Forensic Files 2026 💀 She Caught Him Stealing $100K — One Bag on Ice 🆘 True Crime Documentary` (88 chars / 90 UTF-16, with thumbnail pill `$100K BETRAYAL`)
    - `Forensic Files 2026 💀 She Showed a Model Home to a Killer — One Trace 🆘 True Crime Documentary` (94 chars / 96 UTF-16, with thumbnail pill `NOT A BUYER`)
    - `Forensic Files 2026 💀 He Flew 1,500 Miles to Kill His Father — One Hair 🆘 True Crime Documentary` (96 chars / 98 UTF-16, with thumbnail pill `1,500-MILE ALIBI`)
- **Thumbnail Formula (`1280x720` V4 Mobile-Bold AI-8K Documentary Standard)**:
  - **Native `16:9` 35mm Documentary AI Base (`0%` OpenCV Cut-Paste Collage, `0%` Black Voids)**: Render seamless `16:9` base photography via `image-generator` rotating across 4 case-driven archetypes matched to each episode's primary forensic clue: `corkboard` (pinned blank-margin Victim Polaroid + desk clue), `split` (warm Victim left + macro forensic divider + gritty Suspect right), `lab_frame` (framed Victim + crime-lab instrument/UV clue), and `dusk_scene` (red-clipped Victim evidence sleeve + dusk crime scene). Enforce gritty 35mm documentary lighting & subtle film grain (`mean_luma >= 78`, `0%` text/numbers/watermarks in base, `0%` artificial neon red/blue skin tinting).
  - **100% Broadcast-Verified Real Identity (`SFace >= 0.363`)**: Both Victim and Suspect reference portraits must be verified against the episode's broadcast `.mp4` and Whisper transcript (excluding witness interviews and common-name web-scrape false positives). Final rendered Suspect face must achieve `YuNet + SFace` cosine similarity `>= 0.363` against the verified killer portrait and occupy **`48%–65%` of frame height** (`x = 56%..81%`, leaving top-right `[79%..100%, 0%..24%]` clear).
  - **V4 Mobile-Bold Overlays (`american_monster_2026_overlays.npz`)**:
    1. **Case-Specific High-Impact Crimson Slash Hook (`64–68px` Impact Bold, `+50%` Mobile-Bold)**:
       - **Single-Portrait Layout (Face on right)**: Placed cleanly above `FORENSIC | FILES` (`pill_x = 22, pill_y = 492`, font `64–68px`) with `0.0px` face/photo occlusion. Examples: `$100K BETRAYAL` (gold `$100K`), `NOT A BUYER`.
       - **Dual-Portrait Layout (Victim on left `x=153..419`, Suspect on right `x=856..1133`)**: **NEVER use `pill_x = 22`** (which occludes the victim's chin/face). Always place the hook inside the center gutter (`center_x ≈ 635, center_y ≈ 440..475`) using 1-line (`68px`) or 2-line stacked (`64px` with top line in gold `#FFE034` and bottom in white `#FFFFFF`, e.g. `1,500-MILE` / `ALIBI`), verifying `0.0px` intersection with both face bounding boxes.
       - Parallelogram slash banner in `#D60C1A` angled `1.2°` with `#FFD626` gold left accent edge and `0.0px` glyph-ink optical centering.
  - **Anti-Overwrite Lock**: `youtube_packaging.json` records `"thumbnail_style": "ai_8k_bespoke_cinematic_v4_mobile_bold"`; `build_true_crime_ctr_thumbnail.py` must preserve existing `ai_8k_*` thumbnails unless `--force-overwrite-ai8k` is explicitly passed.
- **Description & Tags Formula**:
  - **Description**: Line 1 must repeat the exact clean video Title (`Forensic Files 2026 💀 ... 🆘 True Crime Documentary`) without long case synopses or extraneous hashtags, strictly matching the 71–84 char clean formula of top surviving competitors.
  - **Video Tags (`22` exact tags from `@AmericanMonster-h7y`, `449/500` chars)**:
    `Forensic Files, Forensic Files full episodes, Forensic Files 2026, Forensic Files true crime, Forensic Files documentary, true crime, true crime documentary, forensic investigation, forensic evidence, criminal investigation, murder investigation, real murder cases, cold cases, criminal forensics, true crime stories, famous murder cases, forensic detective, investigation documentary, true crime series, medical investigation, crime TV shows, Forensic Files episodes`
