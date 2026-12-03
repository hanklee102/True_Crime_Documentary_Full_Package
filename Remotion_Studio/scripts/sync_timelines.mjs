import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

export const STUDIO_ROOT = path.resolve(__dirname, "..");
export const PKG_ROOT = path.resolve(STUDIO_ROOT, "..");
export const APP_ROOT = path.join(PKG_ROOT, "Forensic_Files_iOS27_App");
export const PUBLIC_DIR = path.join(STUDIO_ROOT, "public");
export const TIMELINES_DIR = path.join(PUBLIC_DIR, "timelines");

const DOWNLOADS_DIR = path.join(APP_ROOT, "downloads");
const ASSETS_DIR = path.join(APP_ROOT, "assets");
const BROLL_CACHE_DIR = path.join(ASSETS_DIR, "broll_cache");
const TEMPLATES_DIR = path.join(ASSETS_DIR, "templates");
const STORYBLOCKS_DIR = path.join(ASSETS_DIR, "storyblocks_pack");
export const VIDEO_VU_AN_DIR = path.join(PKG_ROOT, "Video_Vu_An");
const SHARED_AUDIO_DIR = path.join(
  PKG_ROOT,
  "CapCut_Drafts",
  "Shared_Resources",
  "audio"
);

/**
 * Converts an absolute disk path inside the project into a Remotion `public/` relative path
 * (e.g. "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/clip.mp4").
 */
export function toPublicMediaPath(absOrRelPath) {
  if (!absOrRelPath) return "";
  const norm = absOrRelPath.replace(/\\/g, "/");
  if (norm.startsWith("media/") || norm.startsWith("http")) {
    return norm;
  }

  const mappings = [
    { dir: path.join(PKG_ROOT, "episodes"), prefix: "media/episodes" },
    { dir: VIDEO_VU_AN_DIR, prefix: "media/video_vu_an" },
    { dir: DOWNLOADS_DIR, prefix: "media/downloads" },
    { dir: BROLL_CACHE_DIR, prefix: "media/broll_cache" },
    { dir: TEMPLATES_DIR, prefix: "media/templates" },
    { dir: STORYBLOCKS_DIR, prefix: "media/storyblocks_pack" },
    { dir: SHARED_AUDIO_DIR, prefix: "media/shared_audio" },
    { dir: ASSETS_DIR, prefix: "media/assets" },
    { dir: path.join(PKG_ROOT, "assets"), prefix: "media/assets" },
  ];

  const absResolved = path.resolve(absOrRelPath).toLowerCase();
  for (const m of mappings) {
    const baseLower = path.resolve(m.dir).toLowerCase();
    if (absResolved.startsWith(baseLower)) {
      const sub = path
        .resolve(absOrRelPath)
        .slice(path.resolve(m.dir).length)
        .replace(/^[\\/]+/, "")
        .replace(/\\/g, "/");
      return `${m.prefix}/${sub}`;
    }
  }
  return norm;
}

function loadManifestJson(manifestPath) {
  if (!fs.existsSync(manifestPath)) {
    return [];
  }
  const raw = JSON.parse(fs.readFileSync(manifestPath, "utf-8"));
  if (!Array.isArray(raw)) return [];

  return raw
    .map((item, idx) => {
      const slotNum = Number(item.slot ?? item.slot_id ?? idx + 1);
      const startSec = Number(item.start ?? item.start_sec ?? item.startSec ?? 0);
      const endSec = Number(
        item.end ?? item.end_sec ?? item.endSec ?? startSec + Number(item.duration ?? item.duration_sec ?? 4)
      );
      const rawType = String(item.type || item.media_type || "IMAGE").toUpperCase();
      const type = rawType === "VIDEO" ? "VIDEO" : "IMAGE";
      const src = toPublicMediaPath(item.path || item.media_path || item.src || "");
      const isVuAn = src.startsWith("media/video_vu_an/");
      const vuAnParts = isVuAn ? src.split("/") : [];
      const topic = vuAnParts.length >= 4 ? vuAnParts[2] : (item.topic || "");
      return {
        slot: slotNum,
        id: `slot-${String(slotNum).padStart(3, "0")}`,
        startSec: Number(startSec.toFixed(3)),
        endSec: Number(endSec.toFixed(3)),
        type,
        src,
        ...(topic ? { topic } : {}),
        sourceMethod:
          item.source_method ||
          item.sourceMethod ||
          (isVuAn ? "Video_Vu_An Storyblocks HD" : "B-Roll"),
        label: item.desc || item.transcript_text || item.label || item.query || `Overlay #${slotNum}`,
        trimBeforeSec: Number(item.trimBeforeSec ?? 0),
        scale: 1.0,
        rotationDeg: 0.0,
        opacity: 1.0,
        kenBurns: type === "IMAGE" ? (idx % 2 === 0 ? "zoom-in" : "zoom-out") : "none",
        transitionFrames: 0,
        trackIndex: type === "IMAGE" ? 3 : startSec < 150.0 ? 2 : 4,
        enabled: true,
      };
    })
    .filter((o) => o.src && o.endSec > o.startSec);
}

function findAvailableTailEpisodes() {
  if (!fs.existsSync(DOWNLOADS_DIR)) return [];
  const files = fs
    .readdirSync(DOWNLOADS_DIR)
    .filter((f) => f.toLowerCase().endsWith(".mp4"))
    .sort();
  // Prefer S05E08 first, then other episodes for continuous 2-hour tail audio
  const preferred = files.filter((f) =>
    /season 5- episode 8|season 12|season 13/i.test(f)
  );
  const rest = files.filter((f) => !preferred.includes(f));
  return [...preferred, ...rest].map((f) => `media/downloads/${f}`);
}

export function buildAllTimelines({
  targetCompositionId = null,
  includeLegacyTemplates = false,
} = {}) {
  fs.mkdirSync(TIMELINES_DIR, { recursive: true });
  const written = [];

  if (includeLegacyTemplates || (targetCompositionId && !/^ForensicFiles-S\d{2}E\d{2}$/i.test(targetCompositionId))) {
    const mainVideoRel =
      "media/downloads/Medical Detectives -Forensic Files- - Season 11- Episode 27 - Killer Impression.mp4";
    const tailImageRel = "media/templates/static_tail_skyscraper.jpg";

    const full21mManifestPath = path.join(
      BROLL_CACHE_DIR,
      "ep1_s11e27_full_21m_manifest.json"
    );
    const slots33ManifestPath = path.join(
      BROLL_CACHE_DIR,
      "overlay_manifest_33slots.json"
    );

    const overlays21m = loadManifestJson(full21mManifestPath);
    const overlays33 = loadManifestJson(slots33ManifestPath);
    const tailEpisodes = findAvailableTailEpisodes();
    const primaryTailAudio =
      tailEpisodes[0] || mainVideoRel;

    const nowIso = new Date().toISOString();
    const defaultGlobalEffects = {
      brightness: 1.0,
      contrast: 1.0,
      saturation: 1.0,
      vignetteIntensity: 0.0,
      globalZoom: 1.0,
      globalTiltDeg: 0.0,
      showDebugHud: false,
    };

    const ep1FullTimeline = {
      compositionId: "ForensicFiles-Ep1-Full21m",
      title: "Criminalistics Archive — Legacy 21m Reference",
      fps: 30,
      width: 1920,
      height: 1080,
      durationSec: 1260,
      timelineFile: "timelines/ep1_full_21m.json",
      updatedAt: nowIso,
      mainTrack: {
        videoSrc: mainVideoRel,
        trimBeforeSec: 5.383,
        part1DurationSec: 1260,
        volume: 1.0,
        playbackRate: 1.0,
        scale: 1.0,
        rotationDeg: 0.0,
        tailImageSrc: tailImageRel,
        tailAudioSegments: [],
      },
      overlays: overlays21m.length > 0 ? overlays21m : overlays33,
      textLayers: [],
      globalEffects: defaultGlobalEffects,
    };

    const replicaOverlays = (overlays33.length > 0 ? overlays33 : overlays21m).filter(
      (o) => o.startSec < 270
    );
    const replica360Timeline = {
      compositionId: "ForensicFiles-Replica-360s",
      title: "Criminalistics Archive — Legacy 360s Reference",
      fps: 30,
      width: 1920,
      height: 1080,
      durationSec: 360,
      timelineFile: "timelines/replica_360s.json",
      updatedAt: nowIso,
      mainTrack: {
        videoSrc: mainVideoRel,
        trimBeforeSec: 5.383,
        part1DurationSec: 270,
        volume: 1.0,
        playbackRate: 1.0,
        scale: 1.0,
        rotationDeg: 0.0,
        tailImageSrc: tailImageRel,
        tailAudioSegments: [
          {
            id: "tail-audio-01",
            audioSrc: primaryTailAudio,
            startSec: 270,
            durationSec: 90,
            trimBeforeSec: 10,
            volume: 1.0,
          },
        ],
      },
      overlays: replicaOverlays,
      textLayers: [],
      globalEffects: defaultGlobalEffects,
    };

    const allSpecs = [
      {
        id: "ForensicFiles-Ep1-Full21m",
        file: path.join(TIMELINES_DIR, "ep1_full_21m.json"),
        data: ep1FullTimeline,
      },
      {
        id: "ForensicFiles-Replica-360s",
        file: path.join(TIMELINES_DIR, "replica_360s.json"),
        data: replica360Timeline,
      },
    ];

    for (const spec of allSpecs) {
      if (targetCompositionId && spec.id !== targetCompositionId) {
        continue;
      }
      const tmpSpec = `${spec.file}.${process.pid}.${Date.now()}.tmp`;
      fs.writeFileSync(tmpSpec, JSON.stringify(spec.data, null, 2), "utf-8");
      fs.renameSync(tmpSpec, spec.file);
      written.push({
        compositionId: spec.id,
        file: spec.file,
        durationSec: spec.data.durationSec,
        overlayCount: spec.data.overlays.length,
        tailAudioSegments: spec.data.mainTrack.tailAudioSegments.length,
      });
    }
  }

  // Atomically synchronize src/registered_timelines.json from public/timelines/sXXeXX.json
  if (fs.existsSync(TIMELINES_DIR)) {
    const foundIds = new Set();
    for (const fn of fs.readdirSync(TIMELINES_DIR)) {
      const m = /^s(\d+)e(\d+)\.json$/i.exec(fn);
      if (m) {
        const sNum = String(Number(m[1])).padStart(2, "0");
        const eNum = String(Number(m[2])).padStart(2, "0");
        foundIds.add(`S${sNum}E${eNum}`);
      }
    }
    const sortedIds = Array.from(foundIds).sort();
    const manifestPath = path.join(STUDIO_ROOT, "src", "registered_timelines.json");
    const nextRaw = `${JSON.stringify(sortedIds, null, 2)}\n`;
    let prevRaw = "";
    try {
      if (fs.existsSync(manifestPath)) {
        prevRaw = fs.readFileSync(manifestPath, "utf-8");
      }
    } catch {
      prevRaw = "";
    }
    if (prevRaw !== nextRaw) {
      const tmpManifest = `${manifestPath}.${process.pid}.${Date.now()}.${Math.random().toString(16).slice(2, 8)}.tmp`;
      fs.writeFileSync(tmpManifest, nextRaw, "utf-8");
      fs.renameSync(tmpManifest, manifestPath);
    }
  }

  return written;
}

if (process.argv[1] && path.resolve(process.argv[1]) === __filename) {
  const res = buildAllTimelines();
  console.log(JSON.stringify({ status: "ok", timelines: res }, null, 2));
}
