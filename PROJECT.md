# Project: Forensic Files iOS 27 Desktop Application

## Architecture
The application is a standalone desktop software combining a rich client interface with a Python service layer:
- **Presentation Layer (iOS 27 Minimalist White UI)**: Hosted inside Microsoft Edge WebView2 via PyWebView 6.2.1. Pure alabaster/white canvas (`#FFFFFF` / `#F8FAFC`), multi-layered frosted glass panels (`backdrop-filter: blur(24px) saturate(180%)`), continuous squircle geometry, segmented pill controls, spring animations, and an embedded HTML5 video preview player.
- **IPC / Bridge Layer (`api_bridge.py`)**: Exposes Python controller methods to JavaScript (`window.pywebview.api`) with asynchronous event emission for live download progress, speed, ETA, and real-time FFmpeg terminal logs.
- **Catalog Resolver (`catalog.py`)**: Bundled offline catalog (`catalog.json`, 423 KB, 402 canonical episodes across S01-S14 + Specials) ensuring instant 0ms load time, search filtering by title/season/code, and verified Archive.org URL resolution.
- **Downloader Engine (`downloader.py`)**: High-performance HTTP 206 resumable streaming with `.part` staging, 64 KB chunking, rolling-window speed/ETA metrics, pause/cancel/resume controls, and atomic file finalization.
- **Black-Screen & Copyright Bypass Studio (`copyright_engine.py`)**:
  - *Mode 1 (Fast Stream Copy)*: Uses a pre-encoded 1080p black template (`black_template_1080p.mp4`) with `-stream_loop -1 -c copy` to generate solid black (#000000) MP4 with untouched audio in **< 1 second** (>2,000x speed).
  - *Mode 2 (Audio Copyright Bypass DSP)*: Applies a 5-stage filter chain (gain -8 dB, 8 ms Haas delay, 0.25 dB stereo asymmetry, 1.05x tempo, -0.5 semitone pitch shift, 85 Hz - 14 kHz bandpass) with `ffprobe` and `astats` verification.
- **Launcher**: Double-clickable `Start_Forensic_Files_App.bat` ensuring zero-dependency, one-click execution.

## Feature Inventory
| # | Feature | Description | Milestone | Source |
|---|---------|-------------|-----------|--------|
| F1 | 14-Season Episode Catalog | Complete guide of 402 episodes (S01-S14 + Specials) with code, title, duration, size | M1 | Survey (spec_miner) |
| F2 | Archive.org URL Resolver | Deterministic mapping to direct .mp4 URLs in `forensic-files-collection` and fallback | M1 | Survey (spec_miner) |
| F3 | Search & Season Filter Engine | Instant filtering by Season (S01-S14, Specials), keywords, download status | M1 | Survey (spec_miner) |
| F4 | Resumable Download Manager | HTTP 206 Partial Content chunked downloads, .part staging, pause/resume/cancel | M2 | Survey (spec_miner/desktop) |
| F5 | Live Download Metrics | Real-time percentage, byte counters, speed (KB/s, MB/s), ETA calculation | M2 | Survey (desktop) |
| F6 | Send-to-Studio Integration | Direct action button on downloaded episodes to load immediately into Copyright Studio | M2 & M4 | ORIGINAL_REQUEST R2 |
| F7 | Mode 1 Fast Black-Screen Copy | < 5s generation of solid black 1080p video with original audio stream copy | M3 | Survey (ffmpeg) |
| F8 | Mode 2 Copyright Bypass DSP | Filter chain: -8 dB volume, 8 ms Haas delay, 1.05x tempo, -0.5 semitone, 85Hz-14kHz EQ | M3 | Survey (ffmpeg) |
| F9 | Audio/Video Verification Metrics | Programmatic extraction of Peak/RMS dB via `astats` and black pixels via `blackdetect` | M3 | Survey (ffmpeg) |
| F10 | Standalone Desktop Window | Native Windows desktop window powered by PyWebView and Edge WebView2 runtime | M4 | Survey (desktop) |
| F11 | iOS 27 Minimalist White UI | Translucent frosted glass, squircles, alabaster palette, spring physics, pill tabs | M4 | Survey (desktop) |
| F12 | Turnkey App Launcher | Double-clickable `Start_Forensic_Files_App.bat` script initializing desktop app | M4 | ORIGINAL_REQUEST R4 |
| F13 | E2E Acceptance & Adversarial Tests | 100% pass on Tiers 1-4 tests, Tier 5 adversarial coverage, and Forensic Audit | M5 | ORIGINAL_REQUEST & Pattern |
| F14 | @kibkipzz4112 Technical Breakdown | Deconstructed formula: cadence, decoy watermark, tilt, grid, mirror, static tail, audio DSP | M6 | Survey (explorers) |
| F15 | Source Episode Acquisition | Verification & download of S11E27, S10E25, and tail S05E08/S08E22 from Archive.org | M6 | Survey & ORIGINAL_REQUEST R1.2 |
| F16 | Automated Real Crime Footage Fetcher | `core/footage_fetcher.py`: Wikimedia Commons API + Archive.org, taxonomy, cache, offline bundle | M6 | ORIGINAL_REQUEST R1.3 & R2.1 |
| F17 | Complete 2-Part Replica Video | Render replica MP4 in `Video_Doi_Chieu_Forensic_Files/` (Part 1 visual + Part 2 static tail + audio DSP) | M7 | ORIGINAL_REQUEST R1.4 |
| F18 | Full HD Visual Comparison Board | `Minh_Hoa_Cach_Lach_Hinh_Anh/8_Doi_Chieu_Chi_Tiet_Kenh_kibkipzz4112_vs_Video_Replica.jpg` (1920x1080) | M7 | ORIGINAL_REQUEST R1.5 |
| F19 | Mode 3 Copyright Engine Engine | `core/copyright_engine.py`: `generate_mode3_pro_compilation()`, multi-episode compiler, B-roll & DSP | M8 | ORIGINAL_REQUEST R2.2 |
| F20 | iOS 27 UI & Bridge Integration | `gui/` & `api_bridge.py`: Mode 3 card, multi-episode picker, auto B-roll fetch preview, progress logs | M9 | ORIGINAL_REQUEST R2.3 |
| F21 | E2E Testing & Forensic Audit | Unit, integration, E2E tests for Mode 3 & Fetcher, 100% backward compatibility, Forensic Audit | M10 | ORIGINAL_REQUEST R3 |
| F22 | Real Defect Audio Slice Extraction | Extraction of short test clips from S14E01, S14E09 stems cache reproducing 5 defects | M11 | Survey (explorer 1) |
| F23 | Standalone Synthetic Audio Generators | Pure numpy/scipy deterministic procedural generators simulating 5 defects | M11 | Survey (explorer 3) |
| F24 | Dual-Mode Fast Test Harness | `tests/test_suno_audio_5_defects.py` running synthetic + real slice tests in < 5s | M11 | Survey (explorer 3) |
| F25 | 5 Modular DSP Remediation Algorithms | VAD gate, slew limiter, loop variation, dynamic air filter, SFX transient restoration | M12 | Survey (explorer 2) |
| F26 | Main Pipeline Script Integration | Seamless integration into `scripts/suno_envelope_replace_s14e01_2h.py` | M13 | ORIGINAL_REQUEST R3 |
| F27 | Verification Test Suite & Forensic Audit | Comprehensive test suite pass (100%), 0 runtime errors, and forensic audit | M13 | Acceptance Criteria |

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|------|-------|-------------|--------|
| M1 | Catalog Data & Archive Resolver | `catalog.json`, `catalog.py` (search, filter, resolver, schema validation) | none | DONE |
| M2 | Resumable Downloader Engine | `downloader.py` (HTTP 206 streaming, resume, cancel, speed, queue) | M1 | DONE |
| M3 | Black-Screen & Copyright Studio Engine | `copyright_engine.py`, template generator, Mode 1 & 2 FFmpeg pipeline | none | DONE |
| M4 | iOS 27 White UI & App Shell | `gui/` (HTML/CSS/JS), `api_bridge.py`, `app.py`, `Start_Forensic_Files_App.bat` | M1, M2, M3 | DONE |
| M5 | 100% E2E Test Suite & Hardening | Opaque-box E2E test verification (Tiers 1-4), Tier 5 hardening, Forensic Audit | M4, E2E Track | DONE |
| M6 | Footage Fetcher & Episode Acquisition | `core/footage_fetcher.py`, `assets/broll_cache/`, download/verify S11E27, S10E25, S05E08 | M1, M2 | DONE |
| M7 | Replica Video & Comparison Board | Generate 2-part replica MP4 in `Video_Doi_Chieu_Forensic_Files/` and Comparison Board 8 | M6 | DONE |
| M8 | Mode 3 Copyright Engine Engine | `core/copyright_engine.py` Mode 3 pro compilation, B-roll transforms, static tail loop | M6, M7 | DONE |
| M9 | iOS 27 UI & API Bridge Integration | `gui/index.html`, `gui/js/app.js`, `api_bridge.py` Mode 3 controls & B-roll preview | M8 | DONE |
| M10 | Comprehensive Testing & Audit | Test suite expansion, 100% pass across all tests, forensic integrity audit | M9 | DONE |
| M11 | Real Defect Extraction & Standalone Test Harness | Slices extraction, synthetic generators, test harness (`tests/test_suno_audio_5_defects.py`) | none | IN_PROGRESS |
| M12 | Implementation of 5 DSP Remediation Algorithms | VAD gate, slew limiter, loop variation, dynamic air filter, SFX restoration module | M11 | PLANNED |
| M13 | Pipeline Integration & Quality Verification | Update `scripts/suno_envelope_replace_s14e01_2h.py`, run tests, ensure 0 errors | M12 | PLANNED |

## Interface Contracts
### `catalog.py` ↔ Downloader & UI
```python
class EpisodeCatalog:
    def __init__(self, catalog_path: Optional[str] = None): ...
    def get_seasons(self) -> List[str]: ...
    def get_episodes(self, season: Optional[str] = None, query: Optional[str] = None) -> List[Dict[str, Any]]: ...
    def get_episode_by_id(self, episode_id: str) -> Optional[Dict[str, Any]]: ...
    def resolve_download_url(self, episode_id: str) -> str: ...
```
- Input episode dict structure:
  `{"id": "S01E01", "season": "Season 1", "episode": 1, "code": "S01E01", "title": "The Disappearance of Helle Crafts", "duration": 1320, "size": 28010890, "download_url": "https://archive.org/download/...", "status": "available"}`

### `downloader.py` ↔ UI Bridge
```python
class DownloadTask:
    def __init__(self, episode_id: str, url: str, destination_path: str): ...
    def start(self, progress_callback: Callable[[Dict[str, Any]], None]): ...
    def pause(self): ...
    def resume(self): ...
    def cancel(self): ...
```
- Progress callback payload:
  `{"episode_id": str, "status": "downloading"|"paused"|"completed"|"failed", "bytes_downloaded": int, "total_bytes": int, "percent": float, "speed_bytes_sec": float, "speed_formatted": str, "eta_seconds": int, "file_path": Optional[str]}`

### `copyright_engine.py` ↔ UI Bridge
```python
class CopyrightStudioEngine:
    def __init__(self, ffmpeg_path: Optional[str] = None, ffprobe_path: Optional[str] = None): ...
    def ensure_black_template(self, resolution: str = "1080p") -> str: ...
    def generate_mode1_black_video(self, input_path: str, output_path: str, progress_callback: Optional[Callable[[str], None]] = None) -> Dict[str, Any]: ...
    def generate_mode2_copyright_bypass(self, input_path: str, output_path: str, params: Optional[Dict[str, Any]] = None, progress_callback: Optional[Callable[[str], None]] = None) -> Dict[str, Any]: ...
    def generate_mode3_pro_compilation(self, part1_inputs: List[str], part2_inputs: List[str], output_path: str, broll_assets: Optional[List[Any]] = None, tail_image_path: Optional[str] = None, watermark_text: str = "HOMICIDE HUNTER", audio_params: Optional[Dict[str, Any]] = None, progress_callback: Optional[Callable[[str], None]] = None) -> Dict[str, Any]: ...
    def verify_media(self, media_path: str) -> Dict[str, Any]: ...
```

### `footage_fetcher.py` ↔ Copyright Engine & UI
```python
@dataclass
class BrollAsset:
    id: str
    url: str
    local_filename: str
    local_path: str
    media_type: str                  # "image" or "video"
    mime_type: str
    width: int
    height: int
    duration: float = 0.0
    size_bytes: int = 0
    license: str = "Public domain"
    attribution: str = ""
    keywords: List[str] = field(default_factory=list)
    source: str = "wikimedia"        # "wikimedia", "archive_org", "fallback"
    date_cached: str = ""

class FootageFetcher:
    def __init__(self, cache_dir: Optional[str] = None): ...
    def fetch_broll(self, keywords: List[str], count: int = 15, media_type: str = "all", use_cache_first: bool = True) -> List[BrollAsset]: ...
    def search_wikimedia(self, query: str, limit: int = 10, media_type: str = "all") -> List[BrollAsset]: ...
    def search_archive_org(self, query: str, limit: int = 10) -> List[BrollAsset]: ...
    def get_cached_assets(self) -> List[BrollAsset]: ...
    def ensure_fallback_bundle(self) -> List[BrollAsset]: ...
```

### `api_bridge.py` (JS ↔ Python Extensions)
- JavaScript calls:
  - `window.pywebview.api.get_catalog(season, query)` -> returns episode list
  - `window.pywebview.api.start_download(episode_id)` -> triggers download
  - `window.pywebview.api.cancel_download(episode_id)` -> cancels download
  - `window.pywebview.api.generate_black_screen(input_path, mode, options)` -> triggers Mode 1/2 video generation
  - `window.pywebview.api.generate_mode3_compilation(part1_ids, part2_ids, options)` -> triggers Mode 3 pro compilation
  - `window.pywebview.api.fetch_broll_footage(keywords, count)` -> returns list of fetched B-roll assets
  - `window.pywebview.api.select_file()` -> opens native open file dialog
  - `window.pywebview.api.open_output_folder(path)` -> opens Windows Explorer to file location

## Code Layout
All production code belongs exclusively in:
`d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\`
Deliverables also include:
`d:\True_Crime_Documentary_Full_Package\Video_Doi_Chieu_Forensic_Files\` (Replica MP4)
`d:\True_Crime_Documentary_Full_Package\Minh_Hoa_Cach_Lach_Hinh_Anh\` (Comparison Board 8)

```
Forensic_Files_iOS27_App/
├── Start_Forensic_Files_App.bat     # Turnkey double-clickable launcher
├── app.py                           # PyWebView main application entry point
├── requirements.txt                 # Python dependencies (pywebview, etc.)
├── core/
│   ├── __init__.py
│   ├── catalog.py                  # Catalog loader, search & URL resolver
│   ├── catalog.json                # Pre-compiled 402-episode offline catalog
│   ├── downloader.py               # Resumable HTTP 206 chunked downloader
│   ├── copyright_engine.py         # Mode 1, Mode 2 & Mode 3 Pro Compilation engine
│   └── footage_fetcher.py          # Keyless Wikimedia/Archive.org footage fetcher & cache
├── gui/
│   ├── index.html                  # Minimalist white iOS 27 canvas & 3-mode Studio layout
│   ├── css/
│   │   └── style.css               # Frosted glass, squircles, pill tabs, springs
│   └── js/
│       └── app.js                  # UI controllers, reactive state, bridge events
├── assets/
│   ├── templates/
│   │   ├── black_template_1080p.mp4 # Pre-encoded 1s black video template
│   │   └── static_tail_skyscraper.jpg # High-res static skyscraper tail image
│   ├── broll_cache/                # Cached real crime/forensic photos & videos
│   │   ├── cache_index.json        # Index of cached B-roll assets
│   │   └── fallback/               # Guaranteed 16-asset offline fallback pack
│   └── icons/
├── downloads/                      # Managed local download destination
├── output/                         # Managed Black-Screen & Mode 3 Studio output destination
└── tests/
    ├── __init__.py
    ├── test_catalog.py             # Catalog & Archive.org URL validity tests
    ├── test_downloader.py          # Resumable download & range unit tests
    ├── test_copyright_engine.py    # Mode 1 & Mode 2 execution and astats tests
    ├── test_footage_fetcher.py     # Wikimedia/Archive.org API, caching & fallback tests
    ├── test_mode3_engine.py        # Mode 3 compilation, cadence, watermark & DSP tests
    ├── test_ui_integration.py      # PyWebView window & bridge tests
    └── test_e2e_suite.py           # Master E2E acceptance test runner
```
