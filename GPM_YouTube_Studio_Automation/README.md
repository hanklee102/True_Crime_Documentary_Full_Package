# GPM YouTube Studio Automation

[![Platform](https://img.shields.io/badge/Platform-Windows%2011-blue.svg)](#)
[![Python](https://img.shields.io/badge/Python-3.10%2B-green.svg)](#)
[![GPM Login](https://img.shields.io/badge/GPM%20Login-Chromium%20142-orange.svg)](#)
[![Playwright CDP](https://img.shields.io/badge/Playwright-CDP-red.svg)](#)

> **Enterprise-grade automation framework for GPM Login anti-detect browser profiles and YouTube Studio.**  
> Built for automated Brand Account channel creation, safe-zone branding, high-CTR metadata packaging, and multi-GB video uploads over Chrome DevTools Protocol.

---

## 🌟 Key Features

1. **GPM Profile Discovery & Session Preservation**:
   - Auto-discovers profile UUIDs from `profile_data.db` (`Profiles` table) and local API port (`19995`).
   - Clean restart recovery on `PROFILE_ALREADY_OPEN`.
   - **Zero-tab-loss safety**: Preserves user's open tabs (`suno.com`, Gmail, downloads).

2. **Multi-Channel Brand Account Routing**:
   - Automated routing via `/channel_switcher` and explicit `/channel/<UC_ID>/...` paths.
   - Prevents accidental modifications to the account's primary channel.

3. **Raw CDP Multi-GB Video Upload (>50 MB to 10+ GB)**:
   - Direct `DOM.setFileInputFiles` bypassing Playwright's 50MB WebSocket file transfer cap.
   - Automatic upload progress tracking to 100% (`Checks complete` / `Processing`).

4. **High-CTR Metadata & Chiaroscuro 3-Badge Thumbnails**:
   - Title UTF-16 code unit validation (keeps titles `<= 96` chars, `<= 98` UTF-16 units; 0% "FULL EPISODE").
   - 0% AI star (✦) bottom-right watermark stripper.
   - 3-Badge composite: `NEW` crimson brush top-left, `2026` gold top-right, `FORENSIC | FILES` bottom-left.
   - Dual-Portrait Center Hook Standard (`64-68px`, angled $1.2^\circ$ crimson slash `#D60C1A` with yellow edge `#FFD626`, $0.0\text{px}$ face occlusion).

5. **Safe-Zone Channel Branding**:
   - 1024x1024 circular-safe Avatar.
   - 2560x1440 Banner strictly within the **1235x338 cross-device safe gutter** (`x: 663..1897, y: 551..889`).

6. **YouTube Studio UI Trap Workarounds**:
   - Handles hidden Done button ghost modals when uploading Avatar after Banner.
   - Handles thumbnail preview button pointer interception on `/video/<id>/edit`.
   - Auto-dismisses feature notification popups (`Đã hiểu` / `Got it`).
   - Detects Intermediate Features (Tier 2) phone verification gates.

---

## 📁 Project Architecture

```
D:\GPM_YouTube_Studio_Automation\
├── core\
│   ├── __init__.py               # Unified package exports
│   ├── gpm_client.py            # Local GPM API & SQLite profile manager
│   ├── cdp_helper.py            # Playwright CDP session & raw DOM file transfer
│   ├── channel_manager.py       # Channel switcher, creation & branding upload
│   ├── seo_manager.py           # Channel settings (US, keywords, tags, defaults)
│   ├── thumbnail_engine.py      # Chiaroscuro 3-badge renderer & title validator
│   ├── video_uploader.py        # Multi-GB video uploader via raw CDP
│   └── video_editor.py          # Video metadata & thumbnail updater on edit page
├── scripts\
│   └── gpm_cli.py               # Master CLI entrypoint
├── resources\
│   ├── american_monster_2026_overlays.npz  # 3-badge asset bundle
│   └── logo.svg                 # SVG brand logo
├── docs\
│   ├── KNOWLEDGE_BASE.md        # Comprehensive technical engineering manual
│   ├── OPERATIONAL_GUARDRAILS.md# 6 operational safety invariants checklist
│   └── TROUBLESHOOTING.md       # Root-cause analysis of common Studio bugs
├── tests\
│   └── test_title_validation.py # Unit tests for UTF-16 code units & rules
├── requirements.txt
└── README.md
```

---

## 🚀 Quickstart & CLI Usage

### 1. Installation
```powershell
pip install -r requirements.txt
playwright install chromium
```

### 2. Profile Management
```powershell
# List all profiles from SQLite DB
python scripts/gpm_cli.py profile list

# Start a profile by email or name
python scripts/gpm_cli.py profile start --target "bt40@ichhieu.com"
```

### 3. Channel Creation & Safe-Zone Branding
```powershell
# Create Brand Account
python scripts/gpm_cli.py channel-create `
  --cdp 127.0.0.1:64405 `
  --name "Cold Case Detective TV" `
  --fallback "Cold Case Detective 2026 TV" `
  --handle "ColdCaseDetectiveTV"

# Upload Avatar & Banner
python scripts/gpm_cli.py channel-brand `
  --cdp 127.0.0.1:64405 `
  --channel-id "UCPWM6mzTAExYC3TF7U6_jYg" `
  --avatar "path/to/avatar_1024x1024.png" `
  --banner "path/to/banner_2560x1440.png" `
  --description "Channel description <= 950 characters..."

# Configure Channel-Level SEO (US Country, 18+ Keywords, 22 Tags)
python scripts/gpm_cli.py channel-seo `
  --cdp 127.0.0.1:64405 `
  --channel-id "UCPWM6mzTAExYC3TF7U6_jYg" `
  --visibility "Unlisted"
```

### 4. Uploading Multi-GB Videos
```powershell
python scripts/gpm_cli.py video-upload `
  --cdp 127.0.0.1:64405 `
  --channel-id "UCPWM6mzTAExYC3TF7U6_jYg" `
  --video "path/to/video_3.7GB.mp4" `
  --thumbnail "path/to/thumbnail_1280x720.jpg" `
  --title "Forensic Files 2026 💀 Narrative Hook — Clue 🆘 True Crime Documentary" `
  --description-file "path/to/description.txt" `
  --visibility "PUBLIC" `
  --screenshot "path/to/proof.png"
```

### 5. Updating Published Video Metadata & Thumbnail
```powershell
python scripts/gpm_cli.py video-edit `
  --cdp 127.0.0.1:64405 `
  --video-id "cIyT4B07Vcg" `
  --title "Updated Title <= 96 Chars" `
  --thumbnail "path/to/new_thumbnail_1280x720.jpg" `
  --visibility "PUBLIC"
```

---

## 📚 Technical Documentation
- [Comprehensive Knowledge Base](docs/KNOWLEDGE_BASE.md)
- [Operational Guardrails Checklist](docs/OPERATIONAL_GUARDRAILS.md)
- [Troubleshooting & Bug Fixes](docs/TROUBLESHOOTING.md)

---
*Built with ❤️ for Autonomous True Crime Media Operations.*
