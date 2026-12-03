import fs from "node:fs";
import path from "node:path";
import net from "node:net";
import crypto from "node:crypto";
import { execFileSync, spawn } from "node:child_process";
import { bundle } from "@remotion/bundler";
import {
  renderMedia,
  renderStill,
  selectComposition,
} from "@remotion/renderer";
import {
  STUDIO_ROOT,
  PKG_ROOT,
  APP_ROOT,
  PUBLIC_DIR,
  TIMELINES_DIR,
  toPublicMediaPath,
  buildAllTimelines,
} from "./scripts/sync_timelines.mjs";

export const OUT_DIR = path.join(STUDIO_ROOT, "out");
export const ENTRY_POINT = path.join(STUDIO_ROOT, "src", "index.ts");
export const NODE_EXE = fs.existsSync("C:\\Program Files\\nodejs\\node.exe")
  ? "C:\\Program Files\\nodejs\\node.exe"
  : process.execPath;

export const VENV_PYTHON_EXE = fs.existsSync(
  path.join(PKG_ROOT, ".venv", "Scripts", "python.exe")
)
  ? path.join(PKG_ROOT, ".venv", "Scripts", "python.exe")
  : fs.existsSync(path.join(STUDIO_ROOT, ".venv", "Scripts", "python.exe"))
    ? path.join(STUDIO_ROOT, ".venv", "Scripts", "python.exe")
    : "python";

// Direct zero-copy media buckets served via HTTP 206 Range streaming on 127.0.0.1:3123/media/:bucket/*
export const MEDIA_BUCKETS = {
  video_vu_an: path.join(PKG_ROOT, "Video_Vu_An"),
  downloads: path.join(APP_ROOT, "downloads"),
  broll_cache: path.join(APP_ROOT, "assets", "broll_cache"),
  templates: path.join(APP_ROOT, "assets", "templates"),
  storyblocks_pack: path.join(APP_ROOT, "assets", "storyblocks_pack"),
  shared_audio: path.join(
    PKG_ROOT,
    "CapCut_Drafts",
    "Shared_Resources",
    "audio"
  ),
  episodes: path.join(PKG_ROOT, "episodes"),
  assets: path.join(APP_ROOT, "assets"),
  shared_assets: path.join(PKG_ROOT, "assets"),
};

export function resolveMediaBucketFile(bucketName, relParts) {
  const bucketRoot = MEDIA_BUCKETS[bucketName];
  if (!bucketRoot || !Array.isArray(relParts) || relParts.length === 0) {
    return { filePath: "", forbidden: false, unknownBucket: true };
  }
  const resolvedPrimary = path.resolve(bucketRoot, ...relParts);
  if (
    !resolvedPrimary
      .toLowerCase()
      .startsWith(path.resolve(bucketRoot).toLowerCase())
  ) {
    return { filePath: "", forbidden: true, unknownBucket: false };
  }
  if (fs.existsSync(resolvedPrimary)) {
    return { filePath: resolvedPrimary, forbidden: false, unknownBucket: false };
  }

  // Fallback 1: media/assets/* -> PKG_ROOT/assets/* (shared_assets) when missing in APP_ROOT/assets
  if (bucketName === "assets" && MEDIA_BUCKETS.shared_assets) {
    const sharedRoot = MEDIA_BUCKETS.shared_assets;
    const altShared = path.resolve(sharedRoot, ...relParts);
    if (
      altShared.toLowerCase().startsWith(path.resolve(sharedRoot).toLowerCase()) &&
      fs.existsSync(altShared)
    ) {
      return { filePath: altShared, forbidden: false, unknownBucket: false };
    }
  }

  // Fallback 2: media/episodes/<EP>/audio/<file> -> episodes/<EP>/thanh_pham_kiem_dinh/<file>
  if (
    bucketName === "episodes" &&
    relParts.length >= 3 &&
    relParts[1].toLowerCase() === "audio"
  ) {
    const altParts = [relParts[0], "thanh_pham_kiem_dinh", ...relParts.slice(2)];
    const altMastered = path.resolve(bucketRoot, ...altParts);
    if (
      altMastered
        .toLowerCase()
        .startsWith(path.resolve(bucketRoot).toLowerCase()) &&
      fs.existsSync(altMastered)
    ) {
      return { filePath: altMastered, forbidden: false, unknownBucket: false };
    }
  }

  return { filePath: resolvedPrimary, forbidden: false, unknownBucket: false };
}

export function resolvePublicMediaToDisk(relOrAbsPath) {
  if (!relOrAbsPath) return "";
  if (path.isAbsolute(relOrAbsPath) && fs.existsSync(relOrAbsPath)) {
    return relOrAbsPath;
  }
  const clean = relOrAbsPath.replace(/\\/g, "/").replace(/^\/+/, "");
  if (clean.startsWith("media/")) {
    const parts = clean.slice("media/".length).split("/");
    const resolved = resolveMediaBucketFile(parts[0], parts.slice(1));
    if (resolved.filePath) {
      return resolved.filePath;
    }
  }
  return path.resolve(PUBLIC_DIR, clean);
}

export const COMPOSITION_MAP = {
  "ForensicFiles-Ep1-Full21m": path.join(TIMELINES_DIR, "ep1_full_21m.json"),
  "ForensicFiles-Replica-360s": path.join(TIMELINES_DIR, "replica_360s.json"),
  "ForensicFiles-Full-2Hours": path.join(TIMELINES_DIR, "full_2hours.json"),
  "ForensicFiles-S14E05": path.join(TIMELINES_DIR, "s14e05.json"),
};

let cachedBundleUrl = null;
let cachedSrcMtimeMs = 0;

function getLatestSrcMtimeMs() {
  const srcDir = path.join(STUDIO_ROOT, "src");
  if (!fs.existsSync(srcDir)) return 0;
  let maxMtime = 0;
  for (const fn of fs.readdirSync(srcDir)) {
    const st = fs.statSync(path.join(srcDir, fn));
    if (st.mtimeMs > maxMtime) maxMtime = st.mtimeMs;
  }
  return maxMtime;
}

export async function ensureBundle({ forceRebuild = false } = {}) {
  const latestMtime = getLatestSrcMtimeMs();
  if (!forceRebuild && cachedBundleUrl && latestMtime <= cachedSrcMtimeMs) {
    return cachedBundleUrl;
  }
  // Note: publicDir only contains lightweight timeline JSON (~90 KB), never gigabytes of MP4s!
  cachedBundleUrl = await bundle({
    entryPoint: ENTRY_POINT,
    publicDir: PUBLIC_DIR,
  });
  cachedSrcMtimeMs = latestMtime;
  return cachedBundleUrl;
}

export const REGISTERED_TIMELINES_MANIFEST = path.join(
  STUDIO_ROOT,
  "src",
  "registered_timelines.json"
);

export function syncRegisteredTimelinesManifest() {
  const discoveredEpisodes = [];
  try {
    if (fs.existsSync(TIMELINES_DIR)) {
      const files = fs.readdirSync(TIMELINES_DIR);
      for (const file of files) {
        if (!file.endsWith(".json")) continue;
        const m = file.match(/^s(\d+)e(\d+)\.json$/i);
        if (m) {
          const epId = `S${m[1].padStart(2, "0").toUpperCase()}E${m[2]
            .padStart(2, "0")
            .toUpperCase()}`;
          const compId = `ForensicFiles-${epId}`;
          COMPOSITION_MAP[compId] = path.join(TIMELINES_DIR, file);
          discoveredEpisodes.push(epId);
        }
      }
    }
  } catch {
    // ignore read errors
  }

  const sortedUnique = Array.from(new Set(discoveredEpisodes)).sort();
  const nextRaw = `${JSON.stringify(sortedUnique, null, 2)}\n`;
  try {
    const prevRaw = fs.existsSync(REGISTERED_TIMELINES_MANIFEST)
      ? fs.readFileSync(REGISTERED_TIMELINES_MANIFEST, "utf-8")
      : "";
    if (prevRaw !== nextRaw) {
      const tmpManifest = `${REGISTERED_TIMELINES_MANIFEST}.${process.pid}.${Date.now()}.tmp`;
      fs.writeFileSync(tmpManifest, nextRaw, "utf-8");
      fs.renameSync(tmpManifest, REGISTERED_TIMELINES_MANIFEST);
    }
  } catch {
    // ignore write errors on read-only fs
  }
  return sortedUnique;
}

export function ensureTimelinesInitialized() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.mkdirSync(TIMELINES_DIR, { recursive: true });
  const defaultTimelines = [
    path.join(TIMELINES_DIR, "ep1_full_21m.json"),
    path.join(TIMELINES_DIR, "replica_360s.json"),
    path.join(TIMELINES_DIR, "full_2hours.json"),
  ];
  for (const filePath of defaultTimelines) {
    if (!fs.existsSync(filePath)) {
      buildAllTimelines();
      break;
    }
  }
  syncRegisteredTimelinesManifest();
}

export function resolveTimelinePath(compositionId) {
  ensureTimelinesInitialized();
  if (COMPOSITION_MAP[compositionId] && fs.existsSync(COMPOSITION_MAP[compositionId])) {
    return COMPOSITION_MAP[compositionId];
  }
  const match = compositionId.match(/^ForensicFiles-S(\d+)E(\d+)$/i);
  if (match) {
    const fn = `s${match[1].toLowerCase()}e${match[2].toLowerCase()}.json`;
    const candidate = path.join(TIMELINES_DIR, fn);
    if (fs.existsSync(candidate)) {
      COMPOSITION_MAP[compositionId] = candidate;
      return candidate;
    }
  }
  const directPath = path.join(TIMELINES_DIR, `${compositionId}.json`);
  if (fs.existsSync(directPath)) {
    COMPOSITION_MAP[compositionId] = directPath;
    return directPath;
  }
  const directLower = path.join(TIMELINES_DIR, `${compositionId.toLowerCase()}.json`);
  if (fs.existsSync(directLower)) {
    COMPOSITION_MAP[compositionId] = directLower;
    return directLower;
  }
  const p = COMPOSITION_MAP[compositionId];
  if (!p || !fs.existsSync(p)) {
    throw new Error(
      `Unknown compositionId '${compositionId}' or timeline file missing. Available: ${Object.keys(
        COMPOSITION_MAP
      ).filter((k) => fs.existsSync(COMPOSITION_MAP[k])).join(", ")}`
    );
  }
  return p;
}

export function readTimelineDisk(compositionId) {
  const filePath = resolveTimelinePath(compositionId);
  return JSON.parse(fs.readFileSync(filePath, "utf-8"));
}

const RUNTIME_LOCKS_DIR = path.join(PKG_ROOT, ".runtime_locks");

function isOsPidAlive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  if (pid === process.pid) return true;
  try {
    process.kill(pid, 0);
    return true;
  } catch (err) {
    return err?.code === "EPERM";
  }
}

export function assertRuntimeLockFree(lockFilename, actionLabel = "studio_operation") {
  const lockPath = path.join(RUNTIME_LOCKS_DIR, lockFilename);
  if (!fs.existsSync(lockPath)) {
    return;
  }
  let holder = {};
  try {
    holder = JSON.parse(fs.readFileSync(lockPath, "utf-8"));
  } catch {
    holder = {};
  }
  const holderPid = Number(holder?.pid);
  if (Number.isInteger(holderPid) && holderPid > 0 && !isOsPidAlive(holderPid)) {
    try {
      fs.unlinkSync(lockPath);
    } catch {
      // ignore concurrent unlink
    }
    return;
  }
  if (holderPid === process.pid) {
    return;
  }
  throw new Error(
    `[LOCK BUSY] Cannot run '${actionLabel}' while ${lockFilename} is held by active process pid=${holder?.pid ?? "unknown"} owner=${JSON.stringify(holder?.owner || "unknown")} since ${holder?.acquired_at || "unknown"}.`
  );
}

export function writeTimelineDisk(compositionId, timelineObj) {
  const filePath = resolveTimelinePath(compositionId);
  const baseLower = path.basename(filePath).toLowerCase();
  if (
    baseLower === "s14e05.json" &&
    process.env.FORENSIC_ALLOW_LOCKED_MUTATION !== "1"
  ) {
    throw new Error(
      "Immutable Reference Lock: ForensicFiles-S14E05 (s14e05.json) is frozen; pass dryRun=true or FORENSIC_ALLOW_LOCKED_MUTATION=1"
    );
  }
  const epMatch = baseLower.match(/^(s\d{2}e\d{2})\.json$/i);
  if (epMatch && process.env.FORENSIC_EPISODE_LOCK_HELD_BY_PARENT !== "1") {
    assertRuntimeLockFree(`episode_${epMatch[1].toUpperCase()}.lock`, `writeTimelineDisk(${compositionId})`);
  }
  timelineObj.updatedAt = new Date().toISOString();
  if (Array.isArray(timelineObj.overlays)) {
    timelineObj.overlays.sort((a, b) => a.startSec - b.startSec);
  }
  const tmpPath = `${filePath}.${process.pid}.${Date.now()}.tmp`;
  fs.writeFileSync(tmpPath, JSON.stringify(timelineObj, null, 2), "utf-8");
  fs.renameSync(tmpPath, filePath);
  return timelineObj;
}

export function checkTcpPort(port, host = "127.0.0.1", timeoutMs = 600) {
  return new Promise((resolve) => {
    const socket = new net.Socket();
    let done = false;
    const finish = (isOpen) => {
      if (!done) {
        done = true;
        socket.destroy();
        resolve(isOpen);
      }
    };
    socket.setTimeout(timeoutMs);
    socket.once("connect", () => finish(true));
    socket.once("timeout", () => finish(false));
    socket.once("error", () => finish(false));
    socket.connect(port, host);
  });
}

export async function ensureMediaApiRunning() {
  const apiUp = await checkTcpPort(3123);
  if (apiUp) return true;

  const pidFile = path.join(STUDIO_ROOT, ".daemons.json");
  const pids = fs.existsSync(pidFile)
    ? JSON.parse(fs.readFileSync(pidFile, "utf-8"))
    : {};

  const apiChild = spawn(NODE_EXE, [path.join(STUDIO_ROOT, "api_server.mjs")], {
    cwd: STUDIO_ROOT,
    detached: true,
    stdio: "ignore",
    windowsHide: true,
  });
  apiChild.unref();
  pids.apiPid = apiChild.pid;
  fs.writeFileSync(pidFile, JSON.stringify(pids, null, 2), "utf-8");

  for (let i = 0; i < 15; i++) {
    await new Promise((r) => setTimeout(r, 200));
    if (await checkTcpPort(3123)) return true;
  }
  return false;
}

export async function getProjectStatus() {
  ensureTimelinesInitialized();
  const [studioRunning, apiRunning] = await Promise.all([
    checkTcpPort(3000),
    checkTcpPort(3123),
  ]);

  const mediaMounts = {};
  for (const [name, dirPath] of Object.entries(MEDIA_BUCKETS)) {
    mediaMounts[name] = fs.existsSync(dirPath);
  }

  const pkgJson = JSON.parse(
    fs.readFileSync(path.join(STUDIO_ROOT, "package.json"), "utf-8")
  );

  return {
    ok: true,
    status: "healthy",
    nodeVersion: process.version,
    remotionVersion: pkgJson.dependencies?.remotion || "4.0.539",
    studioRoot: STUDIO_ROOT,
    studioPreviewUrl: "http://localhost:3000",
    studioRunning,
    restApiUrl: "http://127.0.0.1:3123",
    mediaStreamingOrigin: "http://127.0.0.1:3123/media",
    restApiRunning: apiRunning,
    mediaMounts,
    compositions: listCompositions(),
  };
}

export function listCompositions() {
  ensureTimelinesInitialized();
  return Object.keys(COMPOSITION_MAP)
    .filter((compId) => fs.existsSync(COMPOSITION_MAP[compId]))
    .map((compId) => {
    const data = readTimelineDisk(compId);
    const enabledOverlays = (data.overlays || []).filter(
      (o) => o.enabled !== false
    );
    const videoOverlays = enabledOverlays.filter((o) => o.type === "VIDEO");
    const imageOverlays = enabledOverlays.filter((o) => o.type === "IMAGE");
    return {
      compositionId: compId,
      title: data.title,
      fps: data.fps,
      width: data.width,
      height: data.height,
      durationSec: data.durationSec,
      durationInFrames: Math.round(data.durationSec * (data.fps || 30)),
      timelineFile: data.timelineFile,
      updatedAt: data.updatedAt,
      totalOverlays: (data.overlays || []).length,
      enabledOverlays: enabledOverlays.length,
      videoOverlayCount: videoOverlays.length,
      imageOverlayCount: imageOverlays.length,
      textLayerCount: (data.textLayers || []).length,
      overrideCount: (data.overrides || []).length,
      vocalIsolationCount: (data.vocalIsolationSegments || []).filter(
        (s) => s.enabled !== false
      ).length,
      part1DurationSec: data.mainTrack?.part1DurationSec,
      tailAudioSegmentCount: (data.mainTrack?.tailAudioSegments || []).length,
    };
  });
}

export function getTimeline(
  compositionId,
  { startSec = null, endSec = null, includeOverlays = true } = {}
) {
  const filePath = resolveTimelinePath(compositionId);
  const data = JSON.parse(fs.readFileSync(filePath, "utf-8"));
  const fallbackTimelineFile = `timelines/${path.basename(filePath)}`;
  let overlays = data.overlays || [];
  if (!includeOverlays) {
    overlays = [];
  } else if (startSec !== null || endSec !== null) {
    const minS = startSec ?? 0;
    const maxS = endSec ?? Number.POSITIVE_INFINITY;
    overlays = overlays.filter((o) => o.endSec > minS && o.startSec < maxS);
  }
  return {
    compositionId: data.compositionId,
    title: data.title,
    fps: data.fps,
    width: data.width,
    height: data.height,
    durationSec: data.durationSec,
    timelineFile: data.timelineFile || fallbackTimelineFile,
    updatedAt: data.updatedAt,
    mainTrack: data.mainTrack,
    vocalIsolationSegments: data.vocalIsolationSegments || [],
    globalEffects: data.globalEffects,
    textLayers: data.textLayers || [],
    overrides: Array.isArray(data.overrides) ? data.overrides : [],
    ...(Array.isArray(data.witnessWindows)
      ? { witnessWindows: data.witnessWindows }
      : {}),
    ...(Array.isArray(data.narrativeTensionCurve)
      ? { narrativeTensionCurve: data.narrativeTensionCurve }
      : {}),
    overlayTotalCount: (data.overlays || []).length,
    overlayReturnedCount: overlays.length,
    overlays,
  };
}

const CANONICAL_VIDEO_VU_AN_TOPICS = [
  "Bối cảnh Mở Đầu & Đêm Trước Án Mạng",
  "Tâm Lý Nhân Vật, Bí Mật Đời Tư & Mối Quan Hệ Độc Hại",
  "Rình Rập, Lên Kế Hoạch & Chuẩn Bị Hung Khí",
  "Khoảnh Khắc Gây Án & Hiện Trường Đẫm Máu",
  "Cuộc Gọi 911, Xe Cứu Thương & Giành Giật Sự Sống",
  "Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm",
  "Điều Tra Chuyên Án, Lật Tẩy Lời Nói Dối & Thẩm Vấn",
  "Bắt Giữ, Tranh Tụng Tại Tòa & Bản Án Chung Thân",
];

export function listMediaAssets({
  category = "all",
  topic = "",
  query = "",
  limit = 60,
} = {}) {
  const buckets = [
    {
      cat: "video_vu_an",
      dir: MEDIA_BUCKETS.video_vu_an,
      prefix: "media/video_vu_an",
      recursiveTopics: true,
    },
    {
      cat: "episodes",
      dir: MEDIA_BUCKETS.downloads,
      prefix: "media/downloads",
    },
    {
      cat: "lens_images",
      dir: path.join(MEDIA_BUCKETS.broll_cache, "lens_matched"),
      prefix: "media/broll_cache/lens_matched",
    },
    {
      cat: "similar_videos",
      dir: path.join(MEDIA_BUCKETS.broll_cache, "similar_videos"),
      prefix: "media/broll_cache/similar_videos",
    },
    {
      cat: "ep1_21m_videos",
      dir: path.join(MEDIA_BUCKETS.broll_cache, "ep1_21m_videos"),
      prefix: "media/broll_cache/ep1_21m_videos",
    },
    {
      cat: "ep1_21m_images",
      dir: path.join(MEDIA_BUCKETS.broll_cache, "ep1_21m_images"),
      prefix: "media/broll_cache/ep1_21m_images",
    },
    {
      cat: "harvested",
      dir: path.join(MEDIA_BUCKETS.broll_cache, "harvested"),
      prefix: "media/broll_cache/harvested",
    },
    {
      cat: "storyblocks",
      dir: MEDIA_BUCKETS.storyblocks_pack,
      prefix: "media/storyblocks_pack",
    },
    {
      cat: "templates",
      dir: MEDIA_BUCKETS.templates,
      prefix: "media/templates",
    },
  ];

  const allowedExts = new Set([
    ".mp4",
    ".mov",
    ".webm",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".wav",
    ".mp3",
    ".m4a",
  ]);
  const qLower = String(query || "").toLowerCase().trim();
  const topicLower = String(topic || "").toLowerCase().trim();
  const items = [];
  const videoVuAnTopics = [];
  let totalVideoVuAnClips = 0;

  for (const b of buckets) {
    if (category !== "all" && b.cat !== category) continue;
    if (!fs.existsSync(b.dir)) continue;

    if (b.recursiveTopics) {
      const dirents = fs
        .readdirSync(b.dir, { withFileTypes: true })
        .filter((d) => d.isDirectory());
      dirents.sort((a, d2) => {
        const ia = CANONICAL_VIDEO_VU_AN_TOPICS.indexOf(a.name);
        const ib = CANONICAL_VIDEO_VU_AN_TOPICS.indexOf(d2.name);
        if (ia !== -1 && ib !== -1) return ia - ib;
        if (ia !== -1) return -1;
        if (ib !== -1) return 1;
        return a.name.localeCompare(d2.name);
      });

      for (const subDir of dirents) {
        const subName = subDir.name;
        const subPath = path.join(b.dir, subName);
        const subFiles = fs
          .readdirSync(subPath)
          .filter((fn) => allowedExts.has(path.extname(fn).toLowerCase()))
          .sort();
        videoVuAnTopics.push({ name: subName, count: subFiles.length });
        totalVideoVuAnClips += subFiles.length;

        if (
          topicLower &&
          topicLower !== "all" &&
          !subName.toLowerCase().includes(topicLower)
        ) {
          continue;
        }

        for (const fn of subFiles) {
          if (items.length >= limit) break;
          const ext = path.extname(fn).toLowerCase();
          if (
            qLower &&
            !fn.toLowerCase().includes(qLower) &&
            !subName.toLowerCase().includes(qLower)
          ) {
            continue;
          }
          const fullPath = path.join(subPath, fn);
          const st = fs.statSync(fullPath);
          const mediaType = [".jpg", ".jpeg", ".png", ".webp"].includes(ext)
            ? "IMAGE"
            : [".wav", ".mp3", ".m4a"].includes(ext)
              ? "AUDIO"
              : "VIDEO";
          items.push({
            category: b.cat,
            topic: subName,
            filename: fn,
            type: mediaType,
            src: `${b.prefix}/${subName}/${fn}`,
            sizeBytes: st.size,
          });
        }
      }
      continue;
    }

    if (topicLower && topicLower !== "all") continue;

    for (const fn of fs.readdirSync(b.dir)) {
      const ext = path.extname(fn).toLowerCase();
      if (!allowedExts.has(ext)) {
        continue;
      }
      if (qLower && !fn.toLowerCase().includes(qLower)) continue;
      const fullPath = path.join(b.dir, fn);
      const st = fs.statSync(fullPath);
      if (!st.isFile()) continue;
      const mediaType = [".jpg", ".jpeg", ".png", ".webp"].includes(ext)
        ? "IMAGE"
        : [".wav", ".mp3", ".m4a"].includes(ext)
          ? "AUDIO"
          : "VIDEO";
      items.push({
        category: b.cat,
        filename: fn,
        type: mediaType,
        src: `${b.prefix}/${fn}`,
        sizeBytes: st.size,
      });
      if (items.length >= limit) break;
    }
    if (items.length >= limit) break;
  }

  return {
    totalReturned: items.length,
    category,
    ...(topic ? { topic } : {}),
    query,
    ...(videoVuAnTopics.length > 0
      ? {
          totalVideoVuAnClips,
          videoVuAnTopics,
        }
      : {}),
    assets: items,
  };
}

export function inferCapCutV4TrackIndex(type, startSec, explicitTrackIndex) {
  const explicitNum = Number(explicitTrackIndex);
  if ([2, 3, 4].includes(explicitNum)) {
    return explicitNum;
  }
  if (String(type).toUpperCase() === "IMAGE") {
    return 3; // Tầng 3 — Ảnh Thật Vụ Án (100% Photos)
  }
  return Number(startSec) < 150.0
    ? 2 // Tầng 2 — Video Vụ Án Mở Đầu (00:00–02:30)
    : 4; // Tầng 4 — B-Roll Minh Họa (02:30–End)
}

export function isPortraitMediaSrc(src) {
  const s = String(src || "").replace(/\\/g, "/").toLowerCase();
  return s.includes("/nan_nhan/") || s.includes("/hung_thu/");
}

function slotIdAliases(slotObj) {
  const aliases = new Set();
  if (!slotObj) return aliases;
  if (slotObj.id !== undefined && slotObj.id !== null) {
    aliases.add(String(slotObj.id).trim());
  }
  if (slotObj.slot !== undefined && slotObj.slot !== null && Number.isFinite(Number(slotObj.slot))) {
    const num = Number(slotObj.slot);
    aliases.add(String(num));
    aliases.add(`slot-${String(num).padStart(3, "0")}`);
  }
  return aliases;
}

export function stripStaleVisualMetadataOnSlotChange(
  slotObj,
  patch = {},
  { srcChanged = false } = {}
) {
  if (!slotObj || typeof slotObj !== "object") return slotObj;

  for (const key of [
    "documentHighlights",
    "evidenceCallout",
    "depthMapSrc",
    "focalOrigin",
    "colorGrade",
  ]) {
    if (Object.prototype.hasOwnProperty.call(patch, key) && patch[key] === null) {
      delete slotObj[key];
    }
  }

  const isVideo = String(slotObj.type || "").toUpperCase() === "VIDEO";
  if (isVideo) {
    delete slotObj.documentHighlights;
    delete slotObj.evidenceCallout;
    delete slotObj.depthMapSrc;
    if (patch.focalOrigin === undefined || patch.focalOrigin === null || !patch.focalOrigin) {
      delete slotObj.focalOrigin;
    }
    if (patch.colorGrade === undefined || patch.colorGrade === null) {
      delete slotObj.colorGrade;
    }
    return slotObj;
  }

  if (srcChanged) {
    if (!Array.isArray(patch.documentHighlights)) {
      delete slotObj.documentHighlights;
    }
    if (!patch.evidenceCallout || typeof patch.evidenceCallout !== "object") {
      delete slotObj.evidenceCallout;
    }
    if (!patch.depthMapSrc) {
      delete slotObj.depthMapSrc;
    }
    if (!patch.focalOrigin) {
      delete slotObj.focalOrigin;
    }
    if (!patch.colorGrade || typeof patch.colorGrade !== "object") {
      delete slotObj.colorGrade;
    }
  }

  if (isPortraitMediaSrc(slotObj.src)) {
    delete slotObj.documentHighlights;
    delete slotObj.evidenceCallout;
  }

  if (
    Array.isArray(slotObj.documentHighlights) &&
    slotObj.documentHighlights.length > 0
  ) {
    if (patch.parallaxIntensity === undefined && Number(slotObj.parallaxIntensity ?? 0.32) > 0.14) {
      slotObj.parallaxIntensity = 0.06;
    }
    if (patch.enableMicroDof === undefined) {
      slotObj.enableMicroDof = false;
    }
  }

  return slotObj;
}

function pruneStaleSlotOverrides(data, slotObj, { removedSlot = false } = {}) {
  if (!Array.isArray(data?.overrides) || !slotObj) return;
  const aliases = slotIdAliases(slotObj);
  if (aliases.size === 0) return;
  const hasDocHi =
    !removedSlot &&
    slotObj.type === "IMAGE" &&
    Array.isArray(slotObj.documentHighlights) &&
    slotObj.documentHighlights.length > 0;
  const hasCallout =
    !removedSlot &&
    slotObj.type === "IMAGE" &&
    Boolean(slotObj.evidenceCallout && typeof slotObj.evidenceCallout === "object");

  data.overrides = data.overrides.filter((ov) => {
    if (!ov || !aliases.has(String(ov.targetId || "").trim())) return true;
    if (removedSlot && (ov.targetType === "overlay" || ov.targetType === "highlight" || ov.targetType === "reticle")) {
      return false;
    }
    if (ov.targetType === "highlight" && !hasDocHi) return false;
    if (ov.targetType === "reticle" && !hasCallout) return false;
    return true;
  });
}

export function updateOverlaySlot(compositionId, slotOrId, patch = {}) {
  const { dryRun = false, ...restPatch } = patch || {};
  const data = readTimelineDisk(compositionId);
  const idx = (data.overlays || []).findIndex(
    (o) => o.id === String(slotOrId) || o.slot === Number(slotOrId)
  );
  if (idx === -1) {
    throw new Error(
      `Overlay slot '${slotOrId}' not found in ${compositionId}`
    );
  }
  const existing = data.overlays[idx];
  const prevSrcNorm = toPublicMediaPath(existing.src || "");
  const updated = {
    ...existing,
    ...restPatch,
  };
  let srcChanged = false;
  if (restPatch.src) {
    updated.src = toPublicMediaPath(restPatch.src);
    srcChanged = updated.src !== prevSrcNorm;
    if (!restPatch.type) {
      const ext = path.extname(updated.src).toLowerCase();
      updated.type = [".jpg", ".jpeg", ".png", ".webp"].includes(ext)
        ? "IMAGE"
        : "VIDEO";
    }
  }
  if (restPatch.depthMapSrc) {
    updated.depthMapSrc = toPublicMediaPath(restPatch.depthMapSrc);
  }
  const typeChanged = updated.type !== existing.type;
  const needsProvenanceReinfer =
    restPatch.trackIndex === undefined &&
    (typeChanged ||
      restPatch.type !== undefined ||
      restPatch.startSec !== undefined ||
      (updated.type === "IMAGE" && existing.trackIndex !== 3) ||
      (updated.type === "VIDEO" && existing.trackIndex === 3));
  updated.trackIndex = inferCapCutV4TrackIndex(
    updated.type,
    updated.startSec,
    needsProvenanceReinfer
      ? undefined
      : (restPatch.trackIndex ?? existing.trackIndex)
  );
  if (updated.endSec <= updated.startSec) {
    throw new Error(
      `Invalid time range: endSec (${updated.endSec}) must be > startSec (${updated.startSec})`
    );
  }

  stripStaleVisualMetadataOnSlotChange(updated, restPatch, { srcChanged });
  if (srcChanged || typeChanged || updated.type === "VIDEO") {
    pruneStaleSlotOverrides(data, updated);
  }

  data.overlays[idx] = updated;
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }
  return updated;
}

export function addOverlaySlot(compositionId, slotSpec = {}) {
  const dryRun = Boolean(slotSpec?.dryRun);
  const data = readTimelineDisk(compositionId);
  const overlays = data.overlays || [];
  const maxSlot = overlays.reduce((m, o) => Math.max(m, o.slot || 0), 0);
  const nextSlot = slotSpec.slot ?? maxSlot + 1;
  const startSec = Number(slotSpec.startSec);
  const endSec = Number(slotSpec.endSec);
  if (Number.isNaN(startSec) || Number.isNaN(endSec) || endSec <= startSec) {
    throw new Error("addOverlaySlot requires valid startSec < endSec");
  }
  const src = toPublicMediaPath(slotSpec.src);
  if (!src) {
    throw new Error("addOverlaySlot requires a media 'src' path");
  }
  const ext = path.extname(src).toLowerCase();
  const inferredType = [".jpg", ".jpeg", ".png", ".webp"].includes(ext)
    ? "IMAGE"
    : "VIDEO";
  const resolvedType = slotSpec.type || inferredType;
  const resolvedTrackIndex = inferCapCutV4TrackIndex(
    resolvedType,
    startSec,
    slotSpec.trackIndex
  );

  if (slotSpec.resolveOverlap !== false) {
    for (const o of overlays) {
      if (o.enabled === false) continue;
      if (o.startSec >= startSec && o.endSec <= endSec) {
        o.enabled = false;
      } else if (
        o.startSec < startSec &&
        o.endSec > startSec &&
        o.endSec <= endSec
      ) {
        o.endSec = Number(startSec.toFixed(3));
      } else if (
        o.startSec >= startSec &&
        o.startSec < endSec &&
        o.endSec > endSec
      ) {
        o.startSec = Number(endSec.toFixed(3));
      }
    }
  }

  const isImg = resolvedType === "IMAGE";
  const isPortrait = isPortraitMediaSrc(src);
  const hasDocHighlights =
    isImg &&
    !isPortrait &&
    Array.isArray(slotSpec.documentHighlights) &&
    slotSpec.documentHighlights.length > 0;

  const newSlot = {
    slot: nextSlot,
    id: slotSpec.id || `slot-${String(nextSlot).padStart(3, "0")}`,
    startSec: Number(startSec.toFixed(3)),
    endSec: Number(endSec.toFixed(3)),
    type: resolvedType,
    src,
    sourceMethod: slotSpec.sourceMethod || "Antigravity Custom Edit",
    label: slotSpec.label || path.basename(src),
    trimBeforeSec: Number(slotSpec.trimBeforeSec ?? 0),
    scale: Number(slotSpec.scale ?? 1.0),
    rotationDeg: Number(slotSpec.rotationDeg ?? 0.0),
    opacity: Number(slotSpec.opacity ?? 1.0),
    kenBurns: slotSpec.kenBurns || (isImg ? "zoom-in" : "none"),
    ...(slotSpec.zoomStart !== undefined
      ? { zoomStart: Number(slotSpec.zoomStart) }
      : {}),
    ...(slotSpec.zoomEnd !== undefined
      ? { zoomEnd: Number(slotSpec.zoomEnd) }
      : {}),
    ...(slotSpec.panXStart !== undefined
      ? { panXStart: Number(slotSpec.panXStart) }
      : {}),
    ...(slotSpec.panXEnd !== undefined
      ? { panXEnd: Number(slotSpec.panXEnd) }
      : {}),
    ...(slotSpec.panYStart !== undefined
      ? { panYStart: Number(slotSpec.panYStart) }
      : {}),
    ...(slotSpec.panYEnd !== undefined
      ? { panYEnd: Number(slotSpec.panYEnd) }
      : {}),
    ...(isImg && slotSpec.focalOrigin
      ? { focalOrigin: String(slotSpec.focalOrigin) }
      : {}),
    ...(isImg &&
    !isPortrait &&
    slotSpec.evidenceCallout &&
    typeof slotSpec.evidenceCallout === "object"
      ? { evidenceCallout: slotSpec.evidenceCallout }
      : {}),
    ...(hasDocHighlights
      ? { documentHighlights: slotSpec.documentHighlights }
      : {}),
    ...(slotSpec.emotionHold !== undefined
      ? { emotionHold: Boolean(slotSpec.emotionHold) }
      : {}),
    transitionFrames: Number(slotSpec.transitionFrames ?? 0),
    ...(slotSpec.transitionPreset
      ? { transitionPreset: String(slotSpec.transitionPreset) }
      : {}),
    ...(slotSpec.transitionDurationFrames !== undefined
      ? { transitionDurationFrames: Number(slotSpec.transitionDurationFrames) }
      : {}),
    ...(isImg && slotSpec.depthMapSrc
      ? { depthMapSrc: toPublicMediaPath(slotSpec.depthMapSrc) }
      : {}),
    ...(isImg &&
    (slotSpec.parallaxIntensity !== undefined || hasDocHighlights)
      ? {
          parallaxIntensity: Number(
            slotSpec.parallaxIntensity ?? (hasDocHighlights ? 0.06 : 0.32)
          ),
        }
      : {}),
    ...(isImg &&
    (slotSpec.enableMicroDof !== undefined || hasDocHighlights)
      ? {
          enableMicroDof: Boolean(
            slotSpec.enableMicroDof ?? (hasDocHighlights ? false : false)
          ),
        }
      : {}),
    ...(isImg && slotSpec.reticlePlane
      ? { reticlePlane: String(slotSpec.reticlePlane) }
      : {}),
    ...(isImg && slotSpec.colorGrade && typeof slotSpec.colorGrade === "object"
      ? { colorGrade: slotSpec.colorGrade }
      : {}),
    trackIndex: resolvedTrackIndex,
    enabled: slotSpec.enabled ?? true,
  };

  overlays.push(newSlot);
  data.overlays = overlays;
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }
  return newSlot;
}

let openclipMetaCache = { mtimeMs: 0, entries: [], byPublicSrc: new Map() };

function loadOpenClipMetaCached() {
  const metaPath = path.join(
    PKG_ROOT,
    "assets",
    "visual_index",
    "openclip_broll_meta.json"
  );
  if (!fs.existsSync(metaPath)) {
    return { entries: [], byPublicSrc: new Map() };
  }
  const stat = fs.statSync(metaPath);
  if (
    openclipMetaCache.entries.length > 0 &&
    openclipMetaCache.mtimeMs === stat.mtimeMs
  ) {
    return openclipMetaCache;
  }
  try {
    const raw = JSON.parse(fs.readFileSync(metaPath, "utf-8"));
    const entries = Array.isArray(raw.entries) ? raw.entries : [];
    const byPublicSrc = new Map();
    for (const e of entries) {
      const pub = toPublicMediaPath(e.public_src || e.rel_path || "");
      if (pub) byPublicSrc.set(pub, e);
    }
    openclipMetaCache = { mtimeMs: stat.mtimeMs, entries, byPublicSrc };
    return openclipMetaCache;
  } catch {
    return { entries: [], byPublicSrc: new Map() };
  }
}

function extractEpisodeIdFromComposition(compositionId, data) {
  const str = `${data?.compositionId || ""} ${compositionId || ""}`;
  const m = str.match(/S\d{2}E\d{2}/i);
  return m ? m[0].toUpperCase() : "";
}

function normalizeCandidateItem(rawCand, metaByPublicSrc, activeVideoSrcSet, activeBasenames) {
  const rawSrc =
    rawCand.public_src ||
    rawCand.src ||
    rawCand.new_src ||
    rawCand.media_path ||
    rawCand.path ||
    rawCand.rel_path ||
    "";
  const publicSrc = toPublicMediaPath(rawSrc);
  if (!publicSrc) return null;
  const meta = metaByPublicSrc.get(publicSrc) || {};
  const filename = path.basename(publicSrc);
  const topic =
    rawCand.topic ||
    rawCand.category ||
    meta.category ||
    (publicSrc.startsWith("media/video_vu_an/")
      ? publicSrc.split("/")[2] || ""
      : "");
  const netScore = Number(
    rawCand.net_score ??
      rawCand.netScore ??
      rawCand.positive_similarity ??
      rawCand.score ??
      (meta.anachronism_max_score !== undefined
        ? Math.max(0.05, 0.32 - Number(meta.anachronism_max_score))
        : 0.22)
  );
  const cctK = Number(
    rawCand.cct_kelvin ??
      rawCand.cct_k ??
      rawCand.cctK ??
      meta.cct_kelvin ??
      meta.cct_k ??
      0
  );
  const motionFlowPxS = Number(
    rawCand.motion_flow_px_s ??
      rawCand.optical_flow_px_s ??
      rawCand.motionFlowPxS ??
      meta.motion_flow_px_s ??
      meta.optical_flow_px_s ??
      0
  );
  const durationSec = Number(
    rawCand.duration_sec ?? rawCand.durationSec ?? meta.duration_sec ?? 0
  );
  const inUseOnTimeline =
    activeVideoSrcSet.has(publicSrc) ||
    activeBasenames.has(filename.toLowerCase());
  return {
    src: publicSrc,
    previewUrl: `http://127.0.0.1:3123/${publicSrc
      .split("/")
      .map((seg) => encodeURIComponent(seg))
      .join("/")}?cf=h264v1`,
    filename,
    topic,
    netScore: Number(netScore.toFixed(4)),
    cctK: cctK > 0 ? Math.round(cctK) : null,
    motionFlowPxS: motionFlowPxS > 0 ? Number(motionFlowPxS.toFixed(2)) : null,
    durationSec: durationSec > 0 ? Number(durationSec.toFixed(2)) : null,
    isBrowserH264: Boolean(
      rawCand.is_browser_h264 ?? meta.is_browser_h264 ?? true
    ),
    inUseOnTimeline,
  };
}

export function getSlotAlternatives(
  compositionId,
  slotOrId,
  { limit = 6 } = {}
) {
  const maxItems = Math.max(1, Math.min(12, Number(limit) || 6));
  const data = readTimelineDisk(compositionId);
  const overlays = data.overlays || [];
  const idx = overlays.findIndex(
    (o) => o.id === String(slotOrId) || o.slot === Number(slotOrId)
  );
  if (idx === -1) {
    throw new Error(
      `Overlay slot '${slotOrId}' not found in ${compositionId}`
    );
  }
  const target = overlays[idx];
  const slotDur = Number((target.endSec - target.startSec).toFixed(3));
  const currentPubSrc = toPublicMediaPath(target.src);

  const activeVideoSrcSet = new Set();
  const activeBasenames = new Set();
  for (let i = 0; i < overlays.length; i++) {
    const o = overlays[i];
    if (i === idx || o.enabled === false || o.type !== "VIDEO") continue;
    const pub = toPublicMediaPath(o.src);
    if (pub) {
      activeVideoSrcSet.add(pub);
      activeBasenames.add(path.basename(pub).toLowerCase());
    }
  }

  const { entries: metaEntries, byPublicSrc: metaByPublicSrc } =
    loadOpenClipMetaCached();
  const epId = extractEpisodeIdFromComposition(compositionId, data);

  let rawPrecomputedList = [];
  let transcriptContext = target.label || "";
  let sourceArtifact = "openclip_broll_meta_fallback";

  if (epId) {
    const altJsonPath = path.join(
      PKG_ROOT,
      "episodes",
      epId,
      "ho_so_tai_lieu",
      "openclip_slot_alternatives.json"
    );
    if (fs.existsSync(altJsonPath)) {
      try {
        const altRaw = JSON.parse(fs.readFileSync(altJsonPath, "utf-8"));
        const buckets = [
          altRaw.slots,
          altRaw.alternatives_by_slot,
          altRaw.slot_alternatives,
          altRaw,
        ];
        for (const container of buckets) {
          if (!container) continue;
          if (Array.isArray(container)) {
            const hit = container.find(
              (s) =>
                s &&
                (s.id === target.id ||
                  s.slotId === target.id ||
                  Number(s.slot ?? s.slotIndex) === Number(target.slot))
            );
            if (hit) {
              rawPrecomputedList =
                hit.alternatives || hit.candidates || hit.top_alternatives || [];
              if (hit.transcript_context || hit.transcriptContext) {
                transcriptContext =
                  hit.transcript_context || hit.transcriptContext;
              }
              sourceArtifact = "openclip_slot_alternatives.json";
              break;
            }
          } else if (typeof container === "object") {
            const hit =
              container[target.id] ||
              container[String(target.slot)] ||
              container[`slot-${String(target.slot).padStart(3, "0")}`];
            if (hit) {
              rawPrecomputedList = Array.isArray(hit)
                ? hit
                : hit.alternatives || hit.candidates || hit.top_alternatives || [];
              if (!Array.isArray(hit) && (hit.transcript_context || hit.transcriptContext)) {
                transcriptContext =
                  hit.transcript_context || hit.transcriptContext;
              }
              sourceArtifact = "openclip_slot_alternatives.json";
              break;
            }
          }
        }
      } catch {
        // fallback cleanly to openclip_broll_meta.json
      }
    }

    if (!transcriptContext || transcriptContext === target.label) {
      const groundingPath = path.join(
        PKG_ROOT,
        "episodes",
        epId,
        "ho_so_tai_lieu",
        "visual_ai_grounding.json"
      );
      if (fs.existsSync(groundingPath)) {
        try {
          const gRaw = JSON.parse(fs.readFileSync(groundingPath, "utf-8"));
          const audits = gRaw?.broll_audit?.slot_audits || gRaw?.slot_audits || [];
          const hit = audits.find(
            (a) =>
              a &&
              (a.id === target.id || Number(a.slot) === Number(target.slot))
          );
          if (hit?.transcript_context) {
            transcriptContext = hit.transcript_context;
          }
        } catch {
          // ignore
        }
      }
    }
  }

  const seenSrcs = new Set([currentPubSrc]);
  const normalized = [];

  for (const rawC of rawPrecomputedList) {
    const item = normalizeCandidateItem(
      rawC,
      metaByPublicSrc,
      activeVideoSrcSet,
      activeBasenames
    );
    if (!item || seenSrcs.has(item.src)) continue;
    if (
      item.durationSec !== null &&
      item.durationSec > 0 &&
      item.durationSec < slotDur + 0.02
    ) {
      continue;
    }
    const disk = resolvePublicMediaToDisk(item.src);
    if (!disk || !fs.existsSync(disk)) continue;
    seenSrcs.add(item.src);
    normalized.push(item);
  }

  // Top-up from openclip_broll_meta.json reusable H.264 B-Roll pool when needed
  if (normalized.length < maxItems && metaEntries.length > 0) {
    const currentTopic = currentPubSrc.startsWith("media/video_vu_an/")
      ? currentPubSrc.split("/")[2] || ""
      : target.topic || "";
    const queryTokens = `${transcriptContext} ${target.label || ""}`
      .toLowerCase()
      .split(/[^a-z0-9]+/)
      .filter((w) => w.length >= 4);

    const fallbackScored = [];
    for (const e of metaEntries) {
      if (
        !e.is_reusable_broll ||
        e.is_browser_h264 === false ||
        e.anachronism_vetoed ||
        e.stock_cliche_filename_veto
      ) {
        continue;
      }
      if (Number(e.duration_sec || 0) < slotDur + 0.03) continue;
      const pub = toPublicMediaPath(e.public_src || e.rel_path || "");
      if (!pub || seenSrcs.has(pub)) continue;
      if (target.startSec < 150.0 && pub.startsWith("media/video_vu_an/")) {
        continue;
      }
      const fnLow = String(e.filename || "").toLowerCase();
      let kwHits = 0;
      for (const tok of queryTokens) {
        if (fnLow.includes(tok)) kwHits += 1;
      }
      const sameTopicBonus =
        currentTopic && e.category === currentTopic ? 0.06 : 0.0;
      const cleanBonus = Math.max(
        0,
        0.26 - Number(e.anachronism_max_score ?? 0.14)
      );
      const pseudoScore = Number(
        (0.18 + sameTopicBonus + cleanBonus * 0.5 + Math.min(0.18, kwHits * 0.045)).toFixed(
          4
        )
      );
      fallbackScored.push({
        ...e,
        public_src: pub,
        net_score: pseudoScore,
      });
    }

    fallbackScored.sort((a, b) => {
      const aUsed =
        activeVideoSrcSet.has(a.public_src) ||
        activeBasenames.has(String(a.filename || "").toLowerCase());
      const bUsed =
        activeVideoSrcSet.has(b.public_src) ||
        activeBasenames.has(String(b.filename || "").toLowerCase());
      if (aUsed !== bUsed) return aUsed ? 1 : -1;
      return b.net_score - a.net_score;
    });

    for (const cand of fallbackScored) {
      if (normalized.length >= maxItems) break;
      const item = normalizeCandidateItem(
        cand,
        metaByPublicSrc,
        activeVideoSrcSet,
        activeBasenames
      );
      if (!item || seenSrcs.has(item.src)) continue;
      const disk = resolvePublicMediaToDisk(item.src);
      if (!disk || !fs.existsSync(disk)) continue;
      seenSrcs.add(item.src);
      normalized.push(item);
    }
  }

  normalized.sort((a, b) => {
    if (a.inUseOnTimeline !== b.inUseOnTimeline) {
      return a.inUseOnTimeline ? 1 : -1;
    }
    return b.netScore - a.netScore;
  });

  return {
    compositionId: data.compositionId,
    slot: target.slot,
    id: target.id,
    startSec: target.startSec,
    endSec: target.endSec,
    durationSec: slotDur,
    trackIndex: target.trackIndex ?? 4,
    currentSrc: currentPubSrc,
    transcriptContext,
    sourceArtifact,
    alternatives: normalized.slice(0, maxItems),
  };
}

export function swapBrollSlot(
  compositionId,
  { slotOrId, newSrc, trimBeforeSec = 0, label, dryRun = false } = {}
) {
  if (!newSrc) {
    throw new Error("swapBrollSlot requires a non-empty 'newSrc'");
  }
  const data = readTimelineDisk(compositionId);
  const overlays = data.overlays || [];
  const idx = overlays.findIndex(
    (o) => o.id === String(slotOrId) || o.slot === Number(slotOrId)
  );
  if (idx === -1) {
    throw new Error(
      `Overlay slot '${slotOrId}' not found in ${compositionId}`
    );
  }
  const target = overlays[idx];

  const publicSrc = toPublicMediaPath(newSrc);
  if (target.startSec < 150.0 && publicSrc.startsWith("media/video_vu_an/")) {
    throw new Error(
      `Gate 5 Veto: Generic Storyblocks B-Roll ('${publicSrc}') is prohibited in Cold Open [00:00-02:30]`
    );
  }

  const diskPath = resolvePublicMediaToDisk(publicSrc);
  if (!diskPath || !fs.existsSync(diskPath)) {
    throw new Error(`New media file not found on disk: ${newSrc}`);
  }
  const stat = fs.statSync(diskPath);
  if (!stat.isFile() || stat.size < 256) {
    throw new Error(`New media file is empty or unreadable: ${diskPath}`);
  }
  const ext = path.extname(diskPath).toLowerCase();
  const isImageExt = [".jpg", ".jpeg", ".png", ".webp"].includes(ext);
  const isVideoExt = [".mp4", ".mov", ".webm"].includes(ext);
  if (!isVideoExt && !isImageExt) {
    throw new Error(
      `Unsupported media extension '${ext}' for slot swap (expected .mp4/.mov/.webm or .jpg/.jpeg/.png/.webp)`
    );
  }
  if (isVideoExt && stat.size < 1024) {
    throw new Error(`New B-Roll video file is empty or unreadable: ${diskPath}`);
  }

  const nextType = isImageExt ? "IMAGE" : "VIDEO";
  const slotDur = Number((target.endSec - target.startSec).toFixed(3));
  const nextTrim = nextType === "VIDEO" ? Math.max(0, Number(trimBeforeSec || 0)) : 0;
  let physDur = 0;
  if (nextType === "VIDEO") {
    physDur = probePhysicalMediaDurationSec(publicSrc);
    if (physDur > 0 && physDur - nextTrim < slotDur - 0.02) {
      throw new Error(
        `Physical clip duration (${physDur.toFixed(2)}s - trim ${nextTrim.toFixed(2)}s) is shorter than slot duration (${slotDur.toFixed(2)}s)`
      );
    }
  }

  const candBaseLower = path.basename(publicSrc).toLowerCase();
  const dup = overlays.find(
    (o, i) =>
      i !== idx &&
      o.enabled !== false &&
      o.type === nextType &&
      (toPublicMediaPath(o.src) === publicSrc ||
        path.basename(String(o.src || "")).toLowerCase() === candBaseLower)
  );
  if (dup) {
    throw new Error(
      `Zero-Duplicate Veto: '${path.basename(publicSrc)}' is already used in slot #${dup.slot} (${dup.startSec}s-${dup.endSec}s)`
    );
  }

  const previousSrc = target.src;
  const srcChanged = toPublicMediaPath(previousSrc || "") !== publicSrc;
  target.type = nextType;
  target.trackIndex = inferCapCutV4TrackIndex(nextType, target.startSec);
  target.src = publicSrc;
  target.trimBeforeSec = Number(nextTrim.toFixed(3));
  if (publicSrc.startsWith("media/video_vu_an/")) {
    const parts = publicSrc.split("/");
    if (parts.length >= 4) {
      target.topic = parts[2];
    }
    target.sourceMethod = "Video_Vu_An Storyblocks HD";
  }
  if (label !== undefined && String(label).trim()) {
    target.label = String(label).trim();
  }

  stripStaleVisualMetadataOnSlotChange(target, {}, { srcChanged: true });
  if (nextType === "VIDEO") {
    target.kenBurns = "none";
    delete target.zoomStart;
    delete target.zoomEnd;
    delete target.panXStart;
    delete target.panXEnd;
    delete target.panYStart;
    delete target.panYEnd;
    delete target.parallaxIntensity;
    delete target.enableMicroDof;
    delete target.reticlePlane;
  } else if (!target.kenBurns || target.kenBurns === "none") {
    target.kenBurns = "zoom-in";
  }
  if (srcChanged || nextType === "VIDEO") {
    pruneStaleSlotOverrides(data, target);
  }

  let manifestSynced = false;
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);

    // Sync episodes/<EP>/ho_so_tai_lieu/overlay_manifest.json (+ .sha256) if present
    const epId = extractEpisodeIdFromComposition(compositionId, data);
    if (epId) {
      const manifestPath = path.join(
        PKG_ROOT,
        "episodes",
        epId,
        "ho_so_tai_lieu",
        "overlay_manifest.json"
      );
      if (fs.existsSync(manifestPath)) {
        try {
          const rawArr = JSON.parse(fs.readFileSync(manifestPath, "utf-8"));
          if (Array.isArray(rawArr)) {
            const normDisk = diskPath.replace(/\\/g, "/");
            let touched = false;
            for (const entry of rawArr) {
              const eSlot = Number(entry.slot ?? entry.slot_id ?? -1);
              const eStart = Number(entry.start_sec ?? entry.start ?? -999);
              if (
                eSlot === Number(target.slot) ||
                Math.abs(eStart - target.startSec) < 0.05
              ) {
                entry.media_path = normDisk;
                entry.path = normDisk;
                delete entry.document_highlights;
                delete entry.documentHighlights;
                delete entry.evidence_callout;
                delete entry.evidenceCallout;
                delete entry.depth_map_src;
                delete entry.depthMapSrc;
                delete entry.focal_origin;
                delete entry.focalOrigin;
                delete entry.color_grade;
                delete entry.colorGrade;
                touched = true;
                break;
              }
            }
            if (touched) {
              const nextManifestStr = `${JSON.stringify(rawArr, null, 2)}\n`;
              fs.writeFileSync(manifestPath, nextManifestStr, "utf-8");
              const shaPath = `${manifestPath}.sha256`;
              if (fs.existsSync(shaPath)) {
                const digest = crypto
                  .createHash("sha256")
                  .update(nextManifestStr, "utf-8")
                  .digest("hex");
                fs.writeFileSync(
                  shaPath,
                  `${digest}  overlay_manifest.json\n`,
                  "utf-8"
                );
              }
              manifestSynced = true;
            }
          }
        } catch {
          // non-fatal if manifest is locked
        }
      }
    }
  }

  return {
    status: "swapped",
    dryRun: Boolean(dryRun),
    compositionId: data.compositionId,
    slot: target.slot,
    id: target.id,
    previousSrc,
    newSrc: publicSrc,
    physicalDurationSec: physDur,
    manifestSynced,
    updatedSlot: target,
  };
}

export function computeWitnessGapsFromData(data, { minGapSec = 0.5 } = {}) {
  const enabled = (data?.overlays || [])
    .filter((o) => o && o.enabled !== false && Number(o.endSec) > Number(o.startSec))
    .sort((a, b) => a.startSec - b.startSec);
  const dur = Number(data?.durationSec || 0);
  const gaps = [];
  let cursor = 0.0;
  for (const ov of enabled) {
    if (ov.startSec - cursor >= minGapSec) {
      gaps.push({
        index: gaps.length + 1,
        startSec: Number(cursor.toFixed(3)),
        endSec: Number(ov.startSec.toFixed(3)),
        durationSec: Number((ov.startSec - cursor).toFixed(3)),
      });
    }
    if (ov.endSec > cursor) {
      cursor = ov.endSec;
    }
  }
  if (dur - cursor >= minGapSec) {
    gaps.push({
      index: gaps.length + 1,
      startSec: Number(cursor.toFixed(3)),
      endSec: Number(dur.toFixed(3)),
      durationSec: Number((dur - cursor).toFixed(3)),
    });
  }
  return gaps;
}

export function computeAudioWaveformWindowBins(
  compositionId,
  data,
  startSec,
  endSec,
  numBins = 48
) {
  const bins = Math.max(16, Math.min(256, Math.round(Number(numBins) || 48)));
  const epMatch = String(data?.compositionId || compositionId || "").match(
    /S\d{2}E\d{2}/i
  );
  const epUp = epMatch ? epMatch[0].toUpperCase() : "";
  const audioRel =
    data?.mainTrack?.audioSrc ||
    (epUp
      ? `media/episodes/${epUp}/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav`
      : "");
  const wavPath = resolvePublicMediaToDisk(audioRel);
  if (!wavPath || !fs.existsSync(wavPath)) {
    return null;
  }

  let stat;
  try {
    stat = fs.statSync(wavPath);
  } catch {
    return null;
  }
  if (!stat.isFile() || stat.size < 64) return null;

  const fd = fs.openSync(wavPath, "r");
  try {
    const hdrBuf = Buffer.alloc(Math.min(131072, stat.size));
    const hdrRead = fs.readSync(fd, hdrBuf, 0, hdrBuf.length, 0);
    if (
      hdrRead < 44 ||
      hdrBuf.toString("ascii", 0, 4) !== "RIFF" ||
      hdrBuf.toString("ascii", 8, 12) !== "WAVE"
    ) {
      return null;
    }

    let offset = 12;
    let audioFormat = 1;
    let channels = 2;
    let sampleRate = 48000;
    let bitsPerSample = 16;
    let blockAlign = 4;
    let dataOffset = 44;
    let dataSize = Math.max(0, stat.size - 44);

    while (offset + 8 <= hdrRead) {
      const chunkId = hdrBuf.toString("ascii", offset, offset + 4);
      const chunkSize = hdrBuf.readUInt32LE(offset + 4);
      const bodyStart = offset + 8;
      if (chunkId === "fmt " && bodyStart + 16 <= hdrRead) {
        audioFormat = hdrBuf.readUInt16LE(bodyStart);
        channels = Math.max(1, hdrBuf.readUInt16LE(bodyStart + 2));
        sampleRate = Math.max(8000, hdrBuf.readUInt32LE(bodyStart + 4));
        blockAlign = Math.max(1, hdrBuf.readUInt16LE(bodyStart + 12));
        bitsPerSample = Math.max(8, hdrBuf.readUInt16LE(bodyStart + 14));
      } else if (chunkId === "data") {
        dataOffset = bodyStart;
        dataSize = Math.min(chunkSize || stat.size - bodyStart, stat.size - bodyStart);
        break;
      }
      offset = bodyStart + chunkSize + (chunkSize % 2);
    }

    const bytesPerSample = Math.max(1, Math.floor(bitsPerSample / 8));
    const totalFrames = Math.max(1, Math.floor(dataSize / blockAlign));
    const i0 = Math.max(
      0,
      Math.min(totalFrames - 1, Math.round(Math.max(0, Number(startSec || 0)) * sampleRate))
    );
    const i1 = Math.max(
      i0 + 1,
      Math.min(
        totalFrames,
        Math.round(Math.max(Number(startSec || 0) + 0.1, Number(endSec || 0)) * sampleRate)
      )
    );
    const totalWinFrames = Math.max(1, i1 - i0);
    const rms = new Array(bins).fill(0);
    const maxSamplePerBin = 4096;
    const sampleBuf = Buffer.alloc(maxSamplePerBin * blockAlign);

    for (let b = 0; b < bins; b++) {
      const bStart = i0 + Math.floor((b * totalWinFrames) / bins);
      const bEnd = Math.max(bStart + 1, i0 + Math.floor(((b + 1) * totalWinFrames) / bins));
      const spanFrames = bEnd - bStart;
      const readFrames = Math.min(maxSamplePerBin, spanFrames);
      const stepOffset =
        spanFrames > readFrames ? Math.floor((spanFrames - readFrames) / 2) : 0;
      const bytePos = dataOffset + (bStart + stepOffset) * blockAlign;
      const got = fs.readSync(fd, sampleBuf, 0, readFrames * blockAlign, bytePos);
      const framesGot = Math.floor(got / blockAlign);
      if (framesGot <= 0) continue;

      let sumSq = 0;
      for (let f = 0; f < framesGot; f++) {
        const base = f * blockAlign;
        let mono = 0;
        for (let ch = 0; ch < channels; ch++) {
          const p = base + ch * bytesPerSample;
          let sVal = 0;
          if (audioFormat === 3 && bitsPerSample === 32) {
            sVal = sampleBuf.readFloatLE(p);
          } else if (bitsPerSample === 24) {
            const v =
              sampleBuf[p] |
              (sampleBuf[p + 1] << 8) |
              ((sampleBuf[p + 2] << 24) >> 8);
            sVal = v / 8388608.0;
          } else if (bitsPerSample === 16) {
            sVal = sampleBuf.readInt16LE(p) / 32768.0;
          } else if (bitsPerSample === 32) {
            sVal = sampleBuf.readInt32LE(p) / 2147483648.0;
          }
          mono += sVal;
        }
        mono /= channels;
        sumSq += mono * mono;
      }
      rms[b] = Math.sqrt(sumSq / framesGot);
    }

    const localMax = Math.max(...rms, 0);
    if (localMax <= 1e-6) {
      return null;
    }
    const denom = Math.max(localMax * 1.02, 1e-5);
    let normed = rms.map((v) =>
      Number(Math.max(0.09, Math.min(0.99, Math.pow(v / denom, 0.72))).toFixed(3))
    );
    const lo = Math.min(...normed);
    const hi = Math.max(...normed);
    if (hi - lo < 0.08) {
      const rLo = Math.min(...rms);
      const rHi = Math.max(...rms);
      const span = Math.max(rHi - rLo, 1e-6);
      if (rHi - rLo > 1e-7) {
        normed = rms.map((v) =>
          Number(
            (0.14 + 0.76 * Math.pow(Math.max(0, (v - rLo) / span), 0.78)).toFixed(3)
          )
        );
      }
    }
    return normed;
  } catch {
    return null;
  } finally {
    fs.closeSync(fd);
  }
}

export function reconcileTextLayersAgainstWitnessGaps(
  data,
  freshGaps,
  compositionId
) {
  if (!data || !Array.isArray(data.textLayers) || data.textLayers.length === 0) {
    return 0;
  }
  const fps = Math.max(1, Number(data.fps || 30));
  const totalDur = Math.max(30, Number(data.durationSec || 1200));
  const snapF = (t) => Number((Math.round(Number(t) * fps) / fps).toFixed(3));

  const disabledTextOverrideIds = new Set();
  for (const ov of data.overrides || []) {
    if (ov && ov.targetType === "text" && ov.enabled === false && ov.targetId) {
      disabledTextOverrideIds.add(String(ov.targetId).trim());
    }
  }

  // Merge fresh witness gaps with explicit data.witnessWindows
  const rawForbidden = [];
  for (const g of freshGaps || []) {
    const gs = Number(g?.startSec);
    const ge = Number(g?.endSec);
    if (Number.isFinite(gs) && Number.isFinite(ge) && ge - gs > 0.3) {
      rawForbidden.push([gs, ge]);
    }
  }
  for (const ww of data.witnessWindows || []) {
    const ws = Number(ww?.startSec ?? ww?.start_sec);
    const we = Number(ww?.endSec ?? ww?.end_sec);
    if (Number.isFinite(ws) && Number.isFinite(we) && we - ws > 0.3) {
      rawForbidden.push([ws, we]);
    }
  }
  rawForbidden.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const mergedForbidden = [];
  for (const [gs, ge] of rawForbidden) {
    if (
      mergedForbidden.length === 0 ||
      gs > mergedForbidden[mergedForbidden.length - 1][1] + 0.02
    ) {
      mergedForbidden.push([gs, ge]);
    } else {
      mergedForbidden[mergedForbidden.length - 1][1] = Math.max(
        mergedForbidden[mergedForbidden.length - 1][1],
        ge
      );
    }
  }

  const overlapsForbidden = (s, e, pad) =>
    mergedForbidden.some(([gs, ge]) => s < ge + pad && e > gs - pad);

  const placedSameCorner = [];
  const overlapsSameCorner = (s, e, pos, pad) =>
    placedSameCorner.some(
      (p) => p.position === pos && s < p.endSec + pad && e > p.startSec - pad
    );

  // Register witness-chyrons first so shifted HUDs never collide with bottom-left chyrons
  for (const tl of data.textLayers) {
    if (!tl || tl.enabled === false) continue;
    if (tl.id && disabledTextOverrideIds.has(String(tl.id).trim())) continue;
    if (tl.stylePreset === "witness-chyron") {
      placedSameCorner.push({
        startSec: Number(tl.startSec || 0),
        endSec: Number(tl.endSec || 0),
        position: tl.position || "bottom-left",
      });
    }
  }

  let shiftedCount = 0;
  const cornerFallbacks = ["top-right", "bottom-right", "top-left", "bottom-left"];

  for (const tl of data.textLayers) {
    if (!tl || tl.enabled === false) continue;
    if (tl.id && disabledTextOverrideIds.has(String(tl.id).trim())) continue;
    const preset = String(tl.stylePreset || "forensic-lower-third");
    if (preset === "witness-chyron" || preset === "watermark") {
      continue;
    }

    const origStart = Number(tl.startSec || 0);
    const origEnd = Number(tl.endSec || 0);
    const dur = Math.max(1.2, Number((origEnd - origStart).toFixed(3)));
    const origPos = tl.position || "bottom-left";

    const hitsWitness = overlapsForbidden(origStart, origEnd, 0.08);
    const hitsCorner = overlapsSameCorner(origStart, origEnd, origPos, 0.25);

    if (!hitsWitness && !hitsCorner) {
      placedSameCorner.push({
        startSec: origStart,
        endSec: origEnd,
        position: origPos,
      });
      continue;
    }

    const origMid = 0.5 * (origStart + origEnd);
    const minBound = Math.min(origStart, 4.0);
    const maxBound = Math.max(origEnd, totalDur - 4.0);
    const candidatePositions =
      preset === "crime-scene-map" ||
      preset === "forensic-waveform" ||
      preset === "forensic-hud" ||
      preset === "quote-callout"
        ? [origPos, ...cornerFallbacks.filter((c) => c !== origPos)]
        : [origPos];

    let bestPlacement = null;

    for (const [witPad, hudPad] of [
      [0.3, 0.35],
      [0.14, 0.25],
    ]) {
      // Build clean spans inside [minBound, maxBound]
      const cleanSpans = [];
      let cur = minBound;
      for (const [gs, ge] of mergedForbidden) {
        const blockS = gs - witPad;
        const blockE = ge + witPad;
        if (blockE <= cur) continue;
        if (blockS > cur) {
          const spanEnd = Math.min(maxBound, blockS);
          if (spanEnd - cur >= dur) {
            cleanSpans.push([cur, spanEnd]);
          }
        }
        cur = Math.max(cur, blockE);
        if (cur >= maxBound) break;
      }
      if (maxBound - cur >= dur) {
        cleanSpans.push([cur, maxBound]);
      }

      for (const pos of candidatePositions) {
        for (const [spS, spE] of cleanSpans) {
          const idealStart = Math.max(spS, Math.min(spE - dur, origMid - 0.5 * dur));
          const maxShiftInSpan = Math.max(idealStart - spS, spE - dur - idealStart);
          const steps = Math.max(1, Math.ceil(maxShiftInSpan / 0.25));
          for (let k = 0; k <= steps; k++) {
            const deltas = k === 0 ? [0] : [-k * 0.25, k * 0.25];
            for (const d of deltas) {
              const candS = snapF(idealStart + d);
              const candE = snapF(candS + dur);
              if (candS < spS - 0.002 || candE > spE + 0.002) continue;
              if (overlapsForbidden(candS, candE, 0.08)) continue;
              if (overlapsSameCorner(candS, candE, pos, hudPad)) continue;
              const dist =
                Math.abs(0.5 * (candS + candE) - origMid) +
                (pos === origPos ? 0 : 8.0);
              if (!bestPlacement || dist < bestPlacement.dist) {
                bestPlacement = { startSec: candS, endSec: candE, position: pos, dist };
              }
            }
            if (bestPlacement && bestPlacement.position === origPos && k > 2) {
              break;
            }
          }
        }
        if (bestPlacement && bestPlacement.position === origPos) {
          break;
        }
      }
      if (bestPlacement) break;
    }

    if (bestPlacement) {
      const movedTime =
        Math.abs(bestPlacement.startSec - origStart) > 0.005 ||
        Math.abs(bestPlacement.endSec - origEnd) > 0.005;
      tl.startSec = bestPlacement.startSec;
      tl.endSec = bestPlacement.endSec;
      tl.position = bestPlacement.position;
      if (movedTime && preset === "forensic-waveform") {
        const targetBins =
          Array.isArray(tl.waveformBins) && tl.waveformBins.length >= 16
            ? tl.waveformBins.length
            : 48;
        const freshBins = computeAudioWaveformWindowBins(
          compositionId,
          data,
          tl.startSec,
          tl.endSec,
          targetBins
        );
        if (freshBins) {
          tl.waveformBins = freshBins;
        }
      }
      shiftedCount += 1;
      placedSameCorner.push({
        startSec: tl.startSec,
        endSec: tl.endSec,
        position: tl.position,
      });
    } else {
      placedSameCorner.push({
        startSec: origStart,
        endSec: origEnd,
        position: origPos,
      });
    }
  }

  return shiftedCount;
}

export function listWitnessGaps(compositionId, { minGapSec = 0.5 } = {}) {
  const data = readTimelineDisk(compositionId);
  const gaps = computeWitnessGapsFromData(data, { minGapSec });
  return {
    compositionId: data.compositionId,
    totalGaps: gaps.length,
    gaps,
  };
}

export function openWitnessGap(
  compositionId,
  { startSec, endSec, minRemainingSec = 1.0, dryRun = false } = {}
) {
  const gStart = Number(startSec);
  const gEnd = Number(endSec);
  if (Number.isNaN(gStart) || Number.isNaN(gEnd) || gEnd <= gStart) {
    throw new Error("openWitnessGap requires valid startSec < endSec");
  }
  const data = readTimelineDisk(compositionId);
  const nextOverlays = [];
  const removedSlots = [];
  let trimmedCount = 0;
  let removedCount = 0;
  let splitCount = 0;
  let maxSlot = (data.overlays || []).reduce(
    (m, o) => Math.max(m, Number(o.slot || 0)),
    0
  );

  const stripHighlightCalloutCopy = (obj) => {
    const copy = { ...obj };
    delete copy.documentHighlights;
    delete copy.evidenceCallout;
    return copy;
  };

  for (const ov of data.overlays || []) {
    if (ov.enabled === false || ov.endSec <= gStart || ov.startSec >= gEnd) {
      nextOverlays.push(ov);
      continue;
    }
    // Completely covered by witness gap
    if (ov.startSec >= gStart && ov.endSec <= gEnd) {
      removedCount += 1;
      removedSlots.push(ov);
      continue;
    }
    // Spans completely across witness gap -> split into left + right if long enough;
    // keep documentHighlights/evidenceCallout ONLY on the longer split segment (>= 2.2s)
    if (ov.startSec < gStart && ov.endSec > gEnd) {
      const leftDur = gStart - ov.startSec;
      const rightDur = ov.endSec - gEnd;
      const keepOnLeft = leftDur >= rightDur && leftDur >= 2.2;
      const keepOnRight = rightDur > leftDur && rightDur >= 2.2;

      if (leftDur >= minRemainingSec) {
        const baseLeft = keepOnLeft ? { ...ov } : stripHighlightCalloutCopy(ov);
        const leftObj = {
          ...baseLeft,
          endSec: Number(gStart.toFixed(3)),
        };
        if (!keepOnLeft) {
          pruneStaleSlotOverrides(data, leftObj);
        }
        nextOverlays.push(leftObj);
        trimmedCount += 1;
      } else {
        removedCount += 1;
        if (!keepOnRight) {
          removedSlots.push(ov);
        }
      }
      if (rightDur >= minRemainingSec) {
        maxSlot += 1;
        const consumedSec = gEnd - ov.startSec;
        const rightStartSec = Number(gEnd.toFixed(3));
        const baseRight = keepOnRight ? { ...ov } : stripHighlightCalloutCopy(ov);
        nextOverlays.push({
          ...baseRight,
          slot: maxSlot,
          id: `slot-${String(maxSlot).padStart(3, "0")}`,
          startSec: rightStartSec,
          endSec: Number(ov.endSec.toFixed(3)),
          trackIndex: inferCapCutV4TrackIndex(ov.type, rightStartSec),
          trimBeforeSec:
            ov.type === "VIDEO"
              ? Number((Number(ov.trimBeforeSec || 0) + consumedSec).toFixed(3))
              : 0,
        });
        splitCount += 1;
      }
      continue;
    }
    // Overlaps left edge of gap
    if (ov.startSec < gStart && ov.endSec > gStart && ov.endSec <= gEnd) {
      const remDur = gStart - ov.startSec;
      if (remDur >= minRemainingSec) {
        const baseObj = remDur >= 2.2 ? { ...ov } : stripHighlightCalloutCopy(ov);
        const trimmedObj = {
          ...baseObj,
          endSec: Number(gStart.toFixed(3)),
        };
        if (remDur < 2.2) {
          pruneStaleSlotOverrides(data, trimmedObj);
        }
        nextOverlays.push(trimmedObj);
        trimmedCount += 1;
      } else {
        removedCount += 1;
        removedSlots.push(ov);
      }
      continue;
    }
    // Overlaps right edge of gap
    if (ov.startSec >= gStart && ov.startSec < gEnd && ov.endSec > gEnd) {
      const remDur = ov.endSec - gEnd;
      if (remDur >= minRemainingSec) {
        const shiftSec = gEnd - ov.startSec;
        const shiftedStartSec = Number(gEnd.toFixed(3));
        const baseObj = remDur >= 2.2 ? { ...ov } : stripHighlightCalloutCopy(ov);
        const trimmedObj = {
          ...baseObj,
          startSec: shiftedStartSec,
          trackIndex: inferCapCutV4TrackIndex(ov.type, shiftedStartSec),
          trimBeforeSec:
            ov.type === "VIDEO"
              ? Number((Number(ov.trimBeforeSec || 0) + shiftSec).toFixed(3))
              : 0,
        };
        if (remDur < 2.2) {
          pruneStaleSlotOverrides(data, trimmedObj);
        }
        nextOverlays.push(trimmedObj);
        trimmedCount += 1;
      } else {
        removedCount += 1;
        removedSlots.push(ov);
      }
    }
  }

  for (const rem of removedSlots) {
    pruneStaleSlotOverrides(data, rem, { removedSlot: true });
  }

  data.overlays = nextOverlays;
  const freshGaps = computeWitnessGapsFromData(data, { minGapSec: 0.5 });
  const shiftedTextLayerCount = reconcileTextLayersAgainstWitnessGaps(
    data,
    freshGaps,
    compositionId
  );

  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }
  return {
    status: "witness_gap_opened",
    dryRun: Boolean(dryRun),
    compositionId,
    gap: {
      startSec: Number(gStart.toFixed(3)),
      endSec: Number(gEnd.toFixed(3)),
      durationSec: Number((gEnd - gStart).toFixed(3)),
    },
    trimmedCount,
    splitCount,
    removedCount,
    shiftedTextLayerCount,
    remainingOverlays: data.overlays.length,
    witnessGaps: freshGaps,
    textLayers: data.textLayers || [],
  };
}

const mediaDurationCache = new Map();
const waveformCache = new Map();

export function probePhysicalMediaDurationSec(publicOrDiskSrc) {
  const diskPath = resolvePublicMediaToDisk(publicOrDiskSrc);
  if (!diskPath || !fs.existsSync(diskPath)) return 0;
  let stat;
  try {
    stat = fs.statSync(diskPath);
  } catch {
    return 0;
  }
  const cacheKey = `${diskPath}|${stat.size}|${stat.mtimeMs}`;
  if (mediaDurationCache.has(cacheKey)) {
    return mediaDurationCache.get(cacheKey);
  }
  try {
    const out = execFileSync(
      "ffprobe",
      [
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=nw=1:nk=1",
        diskPath,
      ],
      { encoding: "utf-8", windowsHide: true, timeout: 4000 }
    ).trim();
    const dur = parseFloat(out);
    const cleanDur = Number.isFinite(dur) && dur > 0 ? dur : 0;
    mediaDurationCache.set(cacheKey, cleanDur);
    return cleanDur;
  } catch {
    return 0;
  }
}

export function trimTimelineEdge(
  compositionId,
  {
    targetType = "overlay",
    idOrIndex,
    edge = "end",
    newTimeSec,
    minClipSec = 0.4,
    dryRun = false,
  } = {}
) {
  if (!["overlay", "witness_gap"].includes(String(targetType))) {
    throw new Error(
      `Invalid targetType '${targetType}' (expected 'overlay' or 'witness_gap')`
    );
  }
  if (!["start", "end"].includes(String(edge))) {
    throw new Error(`Invalid edge '${edge}' (expected 'start' or 'end')`);
  }
  const rawNewT = Number(newTimeSec);
  if (!Number.isFinite(rawNewT)) {
    throw new Error(`Invalid newTimeSec '${newTimeSec}'`);
  }

  const data = readTimelineDisk(compositionId);
  const fps = Number(data.fps || 30);
  const totalDur = Number(data.durationSec || 1200);
  const snapF = (t) => Number((Math.round(Number(t) * fps) / fps).toFixed(3));
  const minDur = Math.max(0.2, Number(minClipSec || 0.4));

  let updatedSlot = null;
  let updatedGap = null;

  if (targetType === "overlay") {
    const overlays = data.overlays || [];
    const idx = overlays.findIndex(
      (o) => o.id === String(idOrIndex) || o.slot === Number(idOrIndex)
    );
    if (idx === -1) {
      throw new Error(
        `Overlay '${idOrIndex}' not found in ${compositionId}`
      );
    }
    const target = overlays[idx];
    const enabledOthers = overlays.filter(
      (o, i) => i !== idx && o.enabled !== false && o.endSec > o.startSec
    );

    if (edge === "start") {
      let s = snapF(
        Math.max(0, Math.min(target.endSec - minDur, rawNewT))
      );
      let nextTrim = Number(target.trimBeforeSec || 0);
      if (target.type === "VIDEO") {
        const physDur = probePhysicalMediaDurationSec(target.src);
        const delta = s - target.startSec;
        nextTrim = Math.max(0, snapF(nextTrim + delta));
        if (physDur > 0 && target.endSec - s + nextTrim > physDur - 0.017) {
          const maxSpan = Math.max(minDur, physDur - 0.017);
          s = Math.max(s, snapF(target.endSec - maxSpan));
          nextTrim = Math.max(
            0,
            Math.min(nextTrim, snapF(physDur - 0.017 - (target.endSec - s)))
          );
        }
      }
      // Trim or clamp left neighbor so zero unintended overlaps occur (except intentional Stage-1 transition overlap)
      for (const prev of enabledOthers) {
        if (
          prev.startSec < target.startSec &&
          prev.endSec > s &&
          (target.transitionFrames || 0) === 0
        ) {
          if (s - prev.startSec >= minDur) {
            prev.endSec = s;
          } else {
            s = snapF(prev.startSec + minDur);
            prev.endSec = s;
          }
        }
      }
      target.startSec = s;
      if (target.type === "VIDEO") {
        target.trimBeforeSec = nextTrim;
      }
      target.trackIndex = inferCapCutV4TrackIndex(
        target.type,
        target.startSec,
        target.type === "IMAGE" ? 3 : undefined
      );
    } else {
      let e = snapF(
        Math.max(target.startSec + minDur, Math.min(totalDur, rawNewT))
      );
      if (target.type === "VIDEO") {
        const physDur = probePhysicalMediaDurationSec(target.src);
        const trimB = Number(target.trimBeforeSec || 0);
        if (physDur > 0) {
          const maxEnd = snapF(
            target.startSec + Math.max(minDur, physDur - trimB - 0.017)
          );
          e = Math.min(e, maxEnd);
        }
      }
      for (const nxt of enabledOthers) {
        if (
          nxt.endSec > target.endSec &&
          nxt.startSec < e &&
          (nxt.transitionFrames || 0) === 0
        ) {
          if (nxt.endSec - e >= minDur) {
            const shift = e - nxt.startSec;
            if (nxt.type === "VIDEO") {
              const nPhys = probePhysicalMediaDurationSec(nxt.src);
              const nTrim = Math.max(
                0,
                snapF(Number(nxt.trimBeforeSec || 0) + shift)
              );
              if (nPhys <= 0 || nxt.endSec - e + nTrim <= nPhys - 0.017) {
                nxt.trimBeforeSec = nTrim;
                nxt.startSec = e;
                nxt.trackIndex = inferCapCutV4TrackIndex(nxt.type, e);
              } else {
                e = snapF(nxt.startSec);
              }
            } else {
              nxt.startSec = e;
            }
          } else {
            e = snapF(Math.max(target.startSec + minDur, nxt.endSec - minDur));
            nxt.startSec = e;
          }
        }
      }
      target.endSec = e;
    }
    updatedSlot = target;
  } else {
    // targetType === "witness_gap"
    const currentGaps = computeWitnessGapsFromData(data, { minGapSec: 0.3 });
    const rawNum = Number(String(idOrIndex).replace(/^#?W/i, ""));
    const gap =
      currentGaps.find((g) => g.index === rawNum) ||
      (Number.isFinite(rawNum) && rawNum >= 1 ? currentGaps[rawNum - 1] : null);
    if (!gap) {
      throw new Error(
        `Witness gap '${idOrIndex}' not found in ${compositionId}`
      );
    }

    const enabled = (data.overlays || []).filter(
      (o) => o.enabled !== false && o.endSec > o.startSec
    );
    const minGap = 1.5;
    const maxGap = 4.85;

    if (edge === "start") {
      let gStart = snapF(
        Math.max(
          0,
          Math.min(gap.endSec - minGap, Math.max(gap.endSec - maxGap, rawNewT))
        )
      );
      if (gStart < gap.startSec) {
        // Widening witness gap to the left -> trim overlays intruding into [gStart, gap.endSec)
        for (const ov of enabled) {
          if (ov.endSec > gStart && ov.startSec < gap.endSec) {
            const safeEnd = Math.max(snapF(ov.startSec + minDur), gStart);
            ov.endSec = safeEnd;
            gStart = Math.max(gStart, safeEnd);
          }
        }
      } else if (gStart > gap.startSec) {
        // Narrowing witness gap from the left -> extend left-bounding overlay's endSec
        const leftNeighbors = enabled.filter(
          (o) => Math.abs(o.endSec - gap.startSec) <= 0.08
        );
        for (const ov of leftNeighbors) {
          let targetEnd = gStart;
          if (ov.type === "VIDEO") {
            const phys = probePhysicalMediaDurationSec(ov.src);
            if (phys > 0) {
              const maxEnd = snapF(
                ov.startSec +
                  Math.max(minDur, phys - Number(ov.trimBeforeSec || 0) - 0.017)
              );
              targetEnd = Math.min(targetEnd, maxEnd);
            }
          }
          ov.endSec = targetEnd;
          gStart = targetEnd;
        }
      }
      updatedGap = {
        index: gap.index,
        id: `W${String(gap.index).padStart(2, "0")}`,
        startSec: gStart,
        endSec: gap.endSec,
        durationSec: Number((gap.endSec - gStart).toFixed(3)),
      };
    } else {
      let gEnd = snapF(
        Math.min(
          totalDur,
          Math.max(
            gap.startSec + minGap,
            Math.min(gap.startSec + maxGap, rawNewT)
          )
        )
      );
      if (gEnd > gap.endSec) {
        // Widening witness gap to the right -> push right-bounding overlays later
        for (const ov of enabled) {
          if (ov.startSec < gEnd && ov.endSec > gap.startSec) {
            const safeStart = Math.min(snapF(ov.endSec - minDur), gEnd);
            const delta = safeStart - ov.startSec;
            if (ov.type === "VIDEO") {
              const phys = probePhysicalMediaDurationSec(ov.src);
              let nTrim = Math.max(
                0,
                snapF(Number(ov.trimBeforeSec || 0) + delta)
              );
              if (phys > 0 && ov.endSec - safeStart + nTrim > phys - 0.017) {
                nTrim = Math.max(
                  0,
                  snapF(phys - 0.017 - (ov.endSec - safeStart))
                );
              }
              ov.trimBeforeSec = nTrim;
            }
            ov.startSec = safeStart;
            ov.trackIndex = inferCapCutV4TrackIndex(
              ov.type,
              safeStart,
              ov.type === "IMAGE" ? 3 : undefined
            );
            gEnd = Math.min(gEnd, safeStart);
          }
        }
      } else if (gEnd < gap.endSec) {
        // Narrowing witness gap from the right -> pull right-bounding overlay's startSec earlier
        const rightNeighbors = enabled.filter(
          (o) => Math.abs(o.startSec - gap.endSec) <= 0.08
        );
        for (const ov of rightNeighbors) {
          let targetStart = gEnd;
          if (ov.type === "VIDEO") {
            const phys = probePhysicalMediaDurationSec(ov.src);
            const pull = ov.startSec - targetStart;
            let nTrim = Math.max(
              0,
              snapF(Number(ov.trimBeforeSec || 0) - pull)
            );
            if (phys > 0 && ov.endSec - targetStart + nTrim > phys - 0.017) {
              targetStart = snapF(
                Math.max(targetStart, ov.endSec + nTrim - (phys - 0.017))
              );
            }
            ov.trimBeforeSec = nTrim;
          }
          ov.startSec = targetStart;
          ov.trackIndex = inferCapCutV4TrackIndex(
            ov.type,
            targetStart,
            ov.type === "IMAGE" ? 3 : undefined
          );
          gEnd = targetStart;
        }
      }
      updatedGap = {
        index: gap.index,
        id: `W${String(gap.index).padStart(2, "0")}`,
        startSec: gap.startSec,
        endSec: gEnd,
        durationSec: Number((gEnd - gap.startSec).toFixed(3)),
      };
    }
  }

  const freshGaps = computeWitnessGapsFromData(data, { minGapSec: 0.5 });
  const shiftedTextLayerCount = reconcileTextLayersAgainstWitnessGaps(
    data,
    freshGaps,
    compositionId
  );
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }
  return {
    status: "trimmed",
    dryRun: Boolean(dryRun),
    compositionId: data.compositionId,
    targetType,
    idOrIndex,
    edge,
    updatedSlot,
    updatedGap,
    shiftedTextLayerCount,
    witnessGaps: freshGaps,
    textLayers: data.textLayers || [],
    overlays: (data.overlays || []).filter((o) => o.enabled !== false),
  };
}

export function getAudioWaveformPeaks(compositionId, { bins = 2400 } = {}) {
  const numBins = Math.max(64, Math.min(8000, Math.round(Number(bins) || 2400)));
  const data = readTimelineDisk(compositionId);
  const epMatch = String(data.compositionId || compositionId).match(
    /S\d{2}E\d{2}/i
  );
  const epUp = epMatch ? epMatch[0].toUpperCase() : "";
  const audioRel =
    data.mainTrack?.audioSrc ||
    (epUp
      ? `media/episodes/${epUp}/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav`
      : "");
  const wavPath = resolvePublicMediaToDisk(audioRel);
  if (!wavPath || !fs.existsSync(wavPath)) {
    throw new Error(
      `Master audio WAV not found for ${compositionId}: ${audioRel || "(empty)"}`
    );
  }

  const stat = fs.statSync(wavPath);
  const cacheKey = `${wavPath}|${stat.size}|${stat.mtimeMs}|${numBins}`;
  if (waveformCache.has(cacheKey)) {
    return {
      ...waveformCache.get(cacheKey),
      witnessGaps: listWitnessGaps(compositionId, { minGapSec: 0.5 }).gaps,
    };
  }

  const fd = fs.openSync(wavPath, "r");
  try {
    const hdrBuf = Buffer.alloc(Math.min(65536, stat.size));
    const hdrRead = fs.readSync(fd, hdrBuf, 0, hdrBuf.length, 0);
    if (
      hdrRead < 44 ||
      hdrBuf.toString("ascii", 0, 4) !== "RIFF" ||
      hdrBuf.toString("ascii", 8, 12) !== "WAVE"
    ) {
      throw new Error(`Unsupported audio container (expected RIFF WAVE): ${wavPath}`);
    }

    let offset = 12;
    let audioFormat = 1;
    let channels = 2;
    let sampleRate = 48000;
    let bitsPerSample = 16;
    let blockAlign = 4;
    let dataOffset = 44;
    let dataSize = Math.max(0, stat.size - 44);

    while (offset + 8 <= hdrRead) {
      const chunkId = hdrBuf.toString("ascii", offset, offset + 4);
      const chunkSize = hdrBuf.readUInt32LE(offset + 4);
      const bodyStart = offset + 8;
      if (chunkId === "fmt " && bodyStart + 16 <= hdrRead) {
        audioFormat = hdrBuf.readUInt16LE(bodyStart);
        channels = Math.max(1, hdrBuf.readUInt16LE(bodyStart + 2));
        sampleRate = Math.max(8000, hdrBuf.readUInt32LE(bodyStart + 4));
        blockAlign = Math.max(1, hdrBuf.readUInt16LE(bodyStart + 12));
        bitsPerSample = Math.max(8, hdrBuf.readUInt16LE(bodyStart + 14));
      } else if (chunkId === "data") {
        dataOffset = bodyStart;
        dataSize = Math.min(chunkSize || stat.size - bodyStart, stat.size - bodyStart);
        break;
      }
      offset = bodyStart + chunkSize + (chunkSize % 2);
    }

    const bytesPerSample = Math.max(1, Math.floor(bitsPerSample / 8));
    const totalFrames = Math.max(1, Math.floor(dataSize / blockAlign));
    const durationSec = Number((totalFrames / sampleRate).toFixed(3));
    const windowFrames = Math.min(256, Math.max(16, Math.floor(totalFrames / numBins)));
    const sampleBuf = Buffer.alloc(windowFrames * blockAlign);
    const rawPeaks = new Float32Array(numBins);
    let globalMax = 1e-6;

    for (let i = 0; i < numBins; i++) {
      const startFrame = Math.min(
        Math.max(0, totalFrames - windowFrames),
        Math.floor((i * totalFrames) / numBins)
      );
      const bytePos = dataOffset + startFrame * blockAlign;
      const got = fs.readSync(fd, sampleBuf, 0, sampleBuf.length, bytePos);
      const framesGot = Math.floor(got / blockAlign);
      let binMax = 0;
      for (let f = 0; f < framesGot; f++) {
        const base = f * blockAlign;
        for (let ch = 0; ch < channels; ch++) {
          const p = base + ch * bytesPerSample;
          let amp = 0;
          if (audioFormat === 3 && bitsPerSample === 32) {
            amp = Math.abs(sampleBuf.readFloatLE(p));
          } else if (bitsPerSample === 24) {
            const v =
              sampleBuf[p] |
              (sampleBuf[p + 1] << 8) |
              ((sampleBuf[p + 2] << 24) >> 8);
            amp = Math.abs(v) / 8388608.0;
          } else if (bitsPerSample === 16) {
            amp = Math.abs(sampleBuf.readInt16LE(p)) / 32768.0;
          } else if (bitsPerSample === 32) {
            amp = Math.abs(sampleBuf.readInt32LE(p)) / 2147483648.0;
          }
          if (amp > binMax) binMax = amp;
        }
      }
      rawPeaks[i] = binMax;
      if (binMax > globalMax) globalMax = binMax;
    }

    const peaks = Array.from(rawPeaks, (v) =>
      Number(Math.min(1, v / globalMax).toFixed(3))
    );
    const payload = {
      compositionId: data.compositionId,
      audioSrc: audioRel,
      durationSec,
      sampleRate,
      channels,
      bitsPerSample,
      bins: numBins,
      maxAbsSample: Number(globalMax.toFixed(4)),
      peaks,
    };
    waveformCache.set(cacheKey, payload);
    return {
      ...payload,
      witnessGaps: listWitnessGaps(compositionId, { minGapSec: 0.5 }).gaps,
    };
  } finally {
    fs.closeSync(fd);
  }
}

export async function rebuildPreRenderDraft(episodeIdOrCompId) {
  const raw = String(episodeIdOrCompId || "").trim();
  const epMatch = raw.match(/S\d{2}E\d{2}/i);
  const epId = epMatch
    ? epMatch[0].toUpperCase()
    : raw.replace(/^ForensicFiles-/i, "").toUpperCase();
  if (!/^[A-Z0-9_-]{3,20}$/.test(epId)) {
    throw new Error(`Invalid episodeId '${episodeIdOrCompId}'`);
  }

  const cliPath = path.join(
    PKG_ROOT,
    ".agents",
    "skills",
    "forensic-remotion-v5-winning-formula",
    "scripts",
    "remotion_v5_winning_formula_cli.py"
  );
  if (!fs.existsSync(cliPath)) {
    throw new Error(`Pre-render CLI script not found: ${cliPath}`);
  }

  await new Promise((resolve, reject) => {
    const child = spawn(
      VENV_PYTHON_EXE,
      ["-X", "utf8", cliPath, "build-prerender-draft", "--episode-id", epId],
      {
        cwd: PKG_ROOT,
        windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
      }
    );
    let stderr = "";
    let stdout = "";
    child.stdout.on("data", (d) => {
      stdout += d.toString();
    });
    child.stderr.on("data", (d) => {
      stderr += d.toString();
    });
    child.on("error", reject);
    child.on("close", (code) => {
      if (code !== 0) {
        reject(
          new Error(
            `build-prerender-draft exited with code ${code}: ${(stderr || stdout).slice(-600)}`
          )
        );
      } else {
        resolve();
      }
    });
  });

  const manifestPath = path.join(
    PKG_ROOT,
    "episodes",
    epId,
    "thanh_pham_kiem_dinh",
    "prerender_draft_manifest.json"
  );
  if (!fs.existsSync(manifestPath)) {
    throw new Error(`Pre-render manifest was not generated: ${manifestPath}`);
  }
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf-8"));
  const compId = `ForensicFiles-${epId}`;
  const tlPath = resolveTimelinePath(compId);
  const tlBytes = fs.readFileSync(tlPath);
  const diskTimelineSha256 = crypto
    .createHash("sha256")
    .update(tlBytes)
    .digest("hex");
  if (!manifest.timeline_sha256 || manifest.timeline_sha256 !== diskTimelineSha256) {
    throw new Error(
      `Pre-render manifest timeline_sha256 mismatch for ${epId}: manifest=${manifest.timeline_sha256 || "(empty)"} vs disk=${diskTimelineSha256}`
    );
  }
  const tlData = JSON.parse(tlBytes.toString("utf-8"));
  const passed = Boolean(manifest.witness_gate_passed);
  const token = manifest.approval_token || "";
  const renderCommand = passed
    ? `.venv\\Scripts\\python.exe scripts/render_remotion_episode.py --episode-id ${epId} --concurrency 2 --approve-draft ${token}`
    : `# LOCKED (gate_failures=${JSON.stringify(manifest.gate_failures || [])})`;

  return {
    status: "rebuilt",
    episodeId: epId,
    compositionId: tlData.compositionId || compId,
    witnessGatePassed: passed,
    approvalToken: token,
    elapsedSec: manifest.elapsed_sec,
    timelineSha256: manifest.timeline_sha256,
    gateFailures: manifest.gate_failures || [],
    renderCommand,
    overlays: Array.isArray(tlData.overlays) ? tlData.overlays : [],
    textLayers: Array.isArray(tlData.textLayers) ? tlData.textLayers : [],
    overrides: Array.isArray(tlData.overrides) ? tlData.overrides : [],
    witnessGaps: Array.isArray(manifest.witness_gaps)
      ? manifest.witness_gaps
      : computeWitnessGapsFromData(tlData, { minGapSec: 0.5 }),
    manifest,
  };
}

export function deleteOverlaySlot(compositionId, slotOrId, { dryRun = false } = {}) {
  const data = readTimelineDisk(compositionId);
  const overlays = data.overlays || [];
  const removed = [];
  const kept = [];
  for (const o of overlays) {
    if (o.id === String(slotOrId) || o.slot === Number(slotOrId)) {
      removed.push(o);
    } else {
      kept.push(o);
    }
  }
  if (removed.length === 0) {
    throw new Error(`Overlay slot '${slotOrId}' not found in ${compositionId}`);
  }
  data.overlays = kept;
  for (const r of removed) {
    pruneStaleSlotOverrides(data, r, { removedSlot: true });
  }
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }
  return {
    deleted: slotOrId,
    dryRun: Boolean(dryRun),
    remainingOverlays: data.overlays.length,
  };
}

export const VALID_TEXT_STYLE_PRESETS = [
  "forensic-lower-third",
  "forensic-hud",
  "watermark",
  "chapter-title",
  "subtitle",
  "act-chapter-stamp",
  "evidence-chain-badge",
  "witness-chyron",
  "crime-scene-map",
  "forensic-waveform",
  "quote-callout",
];

export const VALID_TEXT_POSITIONS = [
  "top-left",
  "top-right",
  "bottom-left",
  "bottom-center",
  "bottom-right",
  "center",
];

export function upsertTextLayer(compositionId, textSpec = {}) {
  const dryRun = Boolean(textSpec?.dryRun);
  const data = readTimelineDisk(compositionId);
  const layers = data.textLayers || [];
  const id = textSpec.id || `text-${Date.now()}`;
  const existingIdx = layers.findIndex((t) => t.id === id);
  const prev = existingIdx >= 0 ? layers[existingIdx] : {};

  if (
    textSpec.stylePreset !== undefined &&
    !VALID_TEXT_STYLE_PRESETS.includes(String(textSpec.stylePreset))
  ) {
    throw new Error(
      `Invalid stylePreset '${textSpec.stylePreset}' (expected one of: ${VALID_TEXT_STYLE_PRESETS.join(", ")})`
    );
  }
  if (
    textSpec.position !== undefined &&
    !VALID_TEXT_POSITIONS.includes(String(textSpec.position))
  ) {
    throw new Error(
      `Invalid position '${textSpec.position}' (expected one of: ${VALID_TEXT_POSITIONS.join(", ")})`
    );
  }

  const nextStart = Number(textSpec.startSec ?? prev.startSec ?? 0);
  const nextEnd = Number(textSpec.endSec ?? prev.endSec ?? 6);
  if (!Number.isFinite(nextStart) || !Number.isFinite(nextEnd) || nextEnd <= nextStart) {
    throw new Error(
      `Invalid text layer time range: startSec (${nextStart}) must be < endSec (${nextEnd})`
    );
  }

  const nextStyle =
    textSpec.stylePreset || prev.stylePreset || "forensic-lower-third";

  const merged = {
    ...prev,
    id,
    text: textSpec.text ?? prev.text ?? "FORENSIC CASE FILE",
    subtext: textSpec.subtext ?? prev.subtext ?? "",
    ...(textSpec.badge !== undefined
      ? textSpec.badge === null
        ? {}
        : { badge: String(textSpec.badge) }
      : prev.badge !== undefined
        ? { badge: prev.badge }
        : {}),
    ...(Array.isArray(textSpec.lines)
      ? { lines: textSpec.lines }
      : textSpec.lines === null
        ? {}
        : Array.isArray(prev.lines)
          ? { lines: prev.lines }
          : {}),
    startSec: Number(nextStart.toFixed(3)),
    endSec: Number(nextEnd.toFixed(3)),
    position: textSpec.position || prev.position || "bottom-left",
    stylePreset: nextStyle,
    ...(textSpec.actNumber !== undefined
      ? textSpec.actNumber === null
        ? {}
        : { actNumber: Number(textSpec.actNumber) }
      : prev.actNumber !== undefined
        ? { actNumber: prev.actNumber }
        : {}),
    ...(textSpec.actProgress !== undefined
      ? textSpec.actProgress === null
        ? {}
        : { actProgress: Number(textSpec.actProgress) }
      : prev.actProgress !== undefined
        ? { actProgress: prev.actProgress }
        : {}),
    ...(textSpec.ocrVerifiedClean !== undefined
      ? { ocrVerifiedClean: Boolean(textSpec.ocrVerifiedClean) }
      : prev.ocrVerifiedClean !== undefined
        ? { ocrVerifiedClean: prev.ocrVerifiedClean }
        : {}),
    fontSize: Number(textSpec.fontSize ?? prev.fontSize ?? 34),
    color: textSpec.color || prev.color || "#FFFFFF",
    backgroundColor:
      textSpec.backgroundColor ||
      prev.backgroundColor ||
      "rgba(8, 14, 26, 0.92)",
    opacity: Number(textSpec.opacity ?? prev.opacity ?? 1.0),
    enabled: textSpec.enabled ?? prev.enabled ?? true,
  };

  if (textSpec.badge === null) delete merged.badge;
  if (textSpec.lines === null) delete merged.lines;
  if (textSpec.actNumber === null) delete merged.actNumber;
  if (textSpec.actProgress === null) delete merged.actProgress;

  // Persist or clear V6.2 mapMeta
  if (textSpec.mapMeta === null) {
    delete merged.mapMeta;
  } else if (textSpec.mapMeta && typeof textSpec.mapMeta === "object") {
    const nextMapMeta = {
      ...(prev.mapMeta && typeof prev.mapMeta === "object" ? prev.mapMeta : {}),
      ...textSpec.mapMeta,
    };
    if (!nextMapMeta.originLabel) {
      nextMapMeta.originLabel = "PRIMARY CRIME SCENE";
    }
    if (nextMapMeta.showRoute === undefined) {
      nextMapMeta.showRoute = Boolean(nextMapMeta.destLabel);
    }
    merged.mapMeta = nextMapMeta;
  } else if (prev.mapMeta && typeof prev.mapMeta === "object") {
    merged.mapMeta = prev.mapMeta;
  }

  // Persist, clear, or auto-refresh V6.2 waveformBins
  if (textSpec.waveformBins === null) {
    delete merged.waveformBins;
  } else if (Array.isArray(textSpec.waveformBins)) {
    merged.waveformBins = textSpec.waveformBins.map((v) => {
      const n = Number(v);
      if (!Number.isFinite(n)) {
        throw new Error("waveformBins entries must be finite numbers in [0..1]");
      }
      return Number(Math.max(0, Math.min(1, n)).toFixed(3));
    });
  } else if (nextStyle === "forensic-waveform") {
    const windowChanged =
      prev.startSec === undefined ||
      prev.endSec === undefined ||
      Math.abs(merged.startSec - Number(prev.startSec)) > 0.005 ||
      Math.abs(merged.endSec - Number(prev.endSec)) > 0.005;
    if (windowChanged || !Array.isArray(prev.waveformBins) || prev.waveformBins.length < 8) {
      const targetBins =
        Array.isArray(prev.waveformBins) && prev.waveformBins.length >= 16
          ? prev.waveformBins.length
          : 48;
      const computedBins = computeAudioWaveformWindowBins(
        compositionId,
        data,
        merged.startSec,
        merged.endSec,
        targetBins
      );
      if (computedBins) {
        merged.waveformBins = computedBins;
      } else if (Array.isArray(prev.waveformBins)) {
        merged.waveformBins = prev.waveformBins;
      }
    } else {
      merged.waveformBins = prev.waveformBins;
    }
  } else if (Array.isArray(prev.waveformBins)) {
    merged.waveformBins = prev.waveformBins;
  }

  if (existingIdx >= 0) {
    layers[existingIdx] = merged;
  } else {
    layers.push(merged);
  }
  data.textLayers = layers;
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }
  return merged;
}

export function deleteTextLayer(compositionId, textId, { dryRun = false } = {}) {
  const data = readTimelineDisk(compositionId);
  const before = (data.textLayers || []).length;
  data.textLayers = (data.textLayers || []).filter((t) => t.id !== textId);
  if (data.textLayers.length === before) {
    throw new Error(`Text layer '${textId}' not found in ${compositionId}`);
  }
  if (Array.isArray(data.overrides)) {
    data.overrides = data.overrides.filter(
      (o) => !(o && o.targetType === "text" && o.targetId === textId)
    );
  }
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }
  return {
    deleted: textId,
    dryRun: Boolean(dryRun),
    remainingTextLayers: data.textLayers.length,
  };
}

export const VALID_OVERRIDE_TARGET_TYPES = [
  "text",
  "overlay",
  "reticle",
  "highlight",
];

function slotIdsMatchOnTimeline(idA, idB, timelineData) {
  const a = String(idA || "").trim();
  const b = String(idB || "").trim();
  if (!a || !b) return false;
  if (a === b) return true;
  for (const ov of timelineData?.overlays || []) {
    const aliases = slotIdAliases(ov);
    if (aliases.has(a) && aliases.has(b)) return true;
  }
  return false;
}

function inferOverrideTargetType(rawTargetType, targetId, timelineData) {
  if (
    rawTargetType !== undefined &&
    rawTargetType !== null &&
    String(rawTargetType).trim() !== ""
  ) {
    const cleanType = String(rawTargetType).trim().toLowerCase();
    if (!VALID_OVERRIDE_TARGET_TYPES.includes(cleanType)) {
      throw new Error(
        `Invalid override targetType '${rawTargetType}' (expected one of: ${VALID_OVERRIDE_TARGET_TYPES.join(", ")})`
      );
    }
    return cleanType;
  }
  const idStr = String(targetId || "").trim();
  if (idStr.startsWith("highlight:")) {
    return "highlight";
  }
  if (idStr.startsWith("reticle:")) {
    return "reticle";
  }
  if (idStr.startsWith("overlay:")) {
    return "overlay";
  }
  if (idStr.startsWith("text:")) {
    return "text";
  }
  if ((timelineData?.textLayers || []).some((t) => t && t.id === idStr)) {
    return "text";
  }
  if (
    (timelineData?.overlays || []).some(
      (o) => o && (o.id === idStr || String(o.slot) === idStr)
    )
  ) {
    return "overlay";
  }
  return "text";
}

function normalizeTimelineOverrideItem(raw, timelineData, existing = null) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("Override entry must be a JSON object");
  }
  let targetId = String(raw.targetId ?? raw.id ?? existing?.targetId ?? "").trim();
  let explicitType = raw.targetType ?? existing?.targetType;
  if (targetId.startsWith("highlight:")) {
    explicitType = explicitType || "highlight";
    targetId = targetId.slice("highlight:".length).trim();
  } else if (targetId.startsWith("reticle:")) {
    explicitType = explicitType || "reticle";
    targetId = targetId.slice("reticle:".length).trim();
  } else if (targetId.startsWith("text:")) {
    explicitType = explicitType || "text";
    targetId = targetId.slice("text:".length).trim();
  } else if (targetId.startsWith("overlay:")) {
    explicitType = explicitType || "overlay";
    targetId = targetId.slice("overlay:".length).trim();
  }
  if (!targetId) {
    throw new Error("Timeline override requires a non-empty 'targetId'");
  }
  const targetType = inferOverrideTargetType(explicitType, targetId, timelineData);

  const checkExplicitNum = (val, fieldName, requirePositive = false) => {
    if (val === undefined || val === null) return;
    const n = Number(val);
    if (typeof val === "boolean" || val === "" || !Number.isFinite(n) || (requirePositive && n <= 0)) {
      throw new Error(`Invalid numeric override '${fieldName}': ${val}`);
    }
  };
  checkExplicitNum(raw.offsetX ?? raw.dx, "offsetX");
  checkExplicitNum(raw.offsetY ?? raw.dy, "offsetY");
  checkExplicitNum(raw.scale, "scale", true);
  if (
    raw.enabled !== undefined &&
    raw.enabled !== null &&
    typeof raw.enabled !== "boolean"
  ) {
    throw new Error(`Invalid boolean override 'enabled': ${raw.enabled}`);
  }

  const rawOx = Number(
    raw.offsetX ?? raw.dx ?? existing?.offsetX ?? 0
  );
  const rawOy = Number(
    raw.offsetY ?? raw.dy ?? existing?.offsetY ?? 0
  );
  const rawScale = Number(raw.scale ?? existing?.scale ?? 1.0);

  const offsetX = Math.max(
    -960,
    Math.min(960, Number.isFinite(rawOx) ? Number(rawOx.toFixed(2)) : 0)
  );
  const offsetY = Math.max(
    -540,
    Math.min(540, Number.isFinite(rawOy) ? Number(rawOy.toFixed(2)) : 0)
  );
  const scale = Math.max(
    0.25,
    Math.min(3.0, Number.isFinite(rawScale) ? Number(rawScale.toFixed(4)) : 1.0)
  );

  const normalized = {
    ...(existing || {}),
    targetType,
    targetId,
    offsetX,
    offsetY,
    scale,
    updatedAt: new Date().toISOString(),
  };

  if (raw.text !== undefined) {
    if (raw.text === null) {
      delete normalized.text;
    } else {
      normalized.text = String(raw.text);
    }
  }
  if (raw.subtext !== undefined) {
    if (raw.subtext === null) {
      delete normalized.subtext;
    } else {
      normalized.subtext = String(raw.subtext);
    }
  }
  if (raw.badge !== undefined) {
    if (raw.badge === null) {
      delete normalized.badge;
    } else {
      normalized.badge = String(raw.badge);
    }
  }
  if (raw.enabled !== undefined) {
    if (raw.enabled === null) {
      delete normalized.enabled;
    } else {
      normalized.enabled = Boolean(raw.enabled);
    }
  }

  return normalized;
}

export function getTimelineOverrides(compositionId) {
  const data = readTimelineDisk(compositionId);
  const overrides = Array.isArray(data.overrides) ? data.overrides : [];
  return {
    compositionId: data.compositionId,
    count: overrides.length,
    overrides,
  };
}

export async function upsertTimelineOverrides(compositionId, payload = {}) {
  const data = readTimelineDisk(compositionId);
  const current = Array.isArray(data.overrides) ? [...data.overrides] : [];

  const dryRun = Boolean(payload?.dryRun ?? false);
  const merge = payload?.merge !== false;
  const rebuildDraft = Boolean(
    !dryRun && (payload?.rebuildDraft ?? payload?.rebuild_draft ?? false)
  );

  let incomingList = [];
  if (Array.isArray(payload)) {
    incomingList = payload;
  } else if (Array.isArray(payload?.overrides)) {
    incomingList = payload.overrides;
  } else if (payload?.override && typeof payload.override === "object") {
    incomingList = [payload.override];
  } else if (
    payload &&
    typeof payload === "object" &&
    (payload.targetId !== undefined || payload.id !== undefined)
  ) {
    incomingList = [payload];
  } else if (
    payload &&
    typeof payload === "object" &&
    payload.targetType !== undefined
  ) {
    // Trigger strict targetType / targetId validation even if targetId was omitted
    incomingList = [payload];
  }

  let nextOverrides = merge ? current : [];
  for (const rawItem of incomingList) {
    const probeId = String(rawItem?.targetId ?? rawItem?.id ?? "")
      .replace(/^(?:text|overlay|reticle|highlight):/i, "")
      .trim();
    const probeType = inferOverrideTargetType(
      rawItem?.targetType,
      rawItem?.targetId ?? rawItem?.id,
      data
    );
    const existingIdx = nextOverrides.findIndex((o) => {
      if (!o || o.targetType !== probeType) return false;
      if (o.targetId === probeId) return true;
      return probeType !== "text" && slotIdsMatchOnTimeline(o.targetId, probeId, data);
    });
    const prev = existingIdx >= 0 ? nextOverrides[existingIdx] : null;
    const cleanItem = normalizeTimelineOverrideItem(rawItem, data, prev);
    if (existingIdx >= 0) {
      nextOverrides[existingIdx] = cleanItem;
    } else {
      nextOverrides.push(cleanItem);
    }
  }

  data.overrides = nextOverrides;
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }

  let draftResult = null;
  if (rebuildDraft) {
    draftResult = await rebuildPreRenderDraft(compositionId);
  }

  return {
    status: "updated",
    dryRun,
    compositionId: data.compositionId,
    overrideCount: data.overrides.length,
    overrides: data.overrides,
    ...(draftResult
      ? {
          rebuiltDraft: true,
          approvalToken: draftResult.approvalToken,
          approval_token: draftResult.approvalToken,
          renderCommand: draftResult.renderCommand,
          render_command: draftResult.renderCommand,
          timelineSha256: draftResult.timelineSha256,
          draft: draftResult,
        }
      : {}),
  };
}

export async function deleteTimelineOverride(
  compositionId,
  targetType = null,
  targetId = null,
  { clearAll = false, rebuildDraft = false, dryRun = false } = {}
) {
  const data = readTimelineDisk(compositionId);
  const current = Array.isArray(data.overrides) ? data.overrides : [];
  const beforeCount = current.length;

  let rawId = targetId !== null && targetId !== undefined ? String(targetId).trim() : "";
  let rawType =
    targetType !== null && targetType !== undefined
      ? String(targetType).trim().toLowerCase()
      : "";

  if (rawId.includes(":") && !rawType) {
    const [prefix, rest] = rawId.split(":", 2);
    if (VALID_OVERRIDE_TARGET_TYPES.includes(prefix.toLowerCase())) {
      rawType = prefix.toLowerCase();
      rawId = rest.trim();
    }
  }

  if (rawType && rawType !== "*" && !VALID_OVERRIDE_TARGET_TYPES.includes(rawType)) {
    throw new Error(
      `Invalid override targetType '${targetType}' (expected one of: ${VALID_OVERRIDE_TARGET_TYPES.join(", ")})`
    );
  }

  const shouldClearAll =
    Boolean(clearAll) ||
    rawId === "*" ||
    rawId.toLowerCase() === "all" ||
    (!rawId && !rawType);

  let nextOverrides = [];
  if (!shouldClearAll) {
    nextOverrides = current.filter((o) => {
      if (!o) return false;
      const typeMatches = !rawType || rawType === "*" || o.targetType === rawType;
      const idMatches =
        !rawId ||
        o.targetId === rawId ||
        (o.targetType !== "text" && slotIdsMatchOnTimeline(o.targetId, rawId, data));
      return !(typeMatches && idMatches);
    });
  }

  const removedCount = beforeCount - nextOverrides.length;
  data.overrides = nextOverrides;
  if (!dryRun) {
    writeTimelineDisk(compositionId, data);
  }

  let draftResult = null;
  if (rebuildDraft && !dryRun) {
    draftResult = await rebuildPreRenderDraft(compositionId);
  }

  return {
    status: "deleted",
    dryRun: Boolean(dryRun),
    compositionId: data.compositionId,
    removedCount,
    overrideCount: data.overrides.length,
    overrides: data.overrides,
    ...(draftResult
      ? {
          rebuiltDraft: true,
          approvalToken: draftResult.approvalToken,
          approval_token: draftResult.approvalToken,
          renderCommand: draftResult.renderCommand,
          render_command: draftResult.renderCommand,
          timelineSha256: draftResult.timelineSha256,
          draft: draftResult,
        }
      : {}),
  };
}

export function isolateVocalsInSegments(
  compositionId,
  { segments = [], denoise = true } = {}
) {
  return new Promise((resolve, reject) => {
    const data = readTimelineDisk(compositionId);
    const videoDiskPath = resolvePublicMediaToDisk(data.mainTrack?.videoSrc);
    if (!videoDiskPath || !fs.existsSync(videoDiskPath)) {
      return reject(
        new Error(
          `Main track video not found on disk: ${data.mainTrack?.videoSrc}`
        )
      );
    }
    if (!Array.isArray(segments) || segments.length === 0) {
      return reject(
        new Error("segments must be a non-empty array of {startSec, endSec}")
      );
    }

    const pyScript = path.join(
      STUDIO_ROOT,
      "scripts",
      "selective_vocal_separator.py"
    );
    const payload = {
      compositionId,
      videoPath: videoDiskPath,
      trimBeforeSec: Number(data.mainTrack?.trimBeforeSec ?? 5.383),
      denoise: Boolean(denoise),
      segments: segments.map((s) => ({
        ...s,
        bgmAudioSrc: s.bgmAudioSrc ? toPublicMediaPath(s.bgmAudioSrc) : "",
      })),
    };

    const child = spawn(VENV_PYTHON_EXE, [pyScript], {
      cwd: STUDIO_ROOT,
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
      env: { ...process.env, PYTHONIOENCODING: "utf-8" },
    });

    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (d) => {
      stdout += d.toString("utf-8");
    });
    child.stderr.on("data", (d) => {
      stderr += d.toString("utf-8");
    });
    child.on("error", (err) => reject(err));
    child.on("close", (code) => {
      if (code !== 0) {
        return reject(
          new Error(
            `selective_vocal_separator.py exited with code ${code}: ${stderr || stdout}`
          )
        );
      }
      try {
        const result = JSON.parse(stdout.trim());
        const existing = (data.vocalIsolationSegments || []).filter((oldSeg) => {
          // Remove any old segment with same ID or exact overlapping bounds
          return !result.segments.some(
            (newSeg) =>
              newSeg.id === oldSeg.id ||
              (Math.abs(newSeg.startSec - oldSeg.startSec) < 0.01 &&
                Math.abs(newSeg.endSec - oldSeg.endSec) < 0.01)
          );
        });

        const toStore = result.segments.map((s) => ({
          id: s.id,
          startSec: s.startSec,
          endSec: s.endSec,
          vocalAudioSrc: s.vocalAudioSrc,
          volume: s.volume,
          originalDuckLevel: s.originalDuckLevel,
          bgmAudioSrc: s.bgmAudioSrc,
          bgmVolume: s.bgmVolume,
          label: s.label,
          modelUsed: s.modelUsed,
          enabled: s.enabled,
        }));

        data.vocalIsolationSegments = [...existing, ...toStore].sort(
          (a, b) => a.startSec - b.startSec
        );
        writeTimelineDisk(compositionId, data);

        resolve({
          ...result,
          totalActiveVocalSegmentsOnTimeline:
            data.vocalIsolationSegments.filter((s) => s.enabled !== false)
              .length,
        });
      } catch (parseErr) {
        reject(
          new Error(
            `Failed to parse separator output: ${parseErr.message}\nOutput: ${stdout}`
          )
        );
      }
    });

    child.stdin.write(JSON.stringify(payload));
    child.stdin.end();
  });
}

export function removeVocalIsolationSegment(compositionId, segmentIdOrAll) {
  const data = readTimelineDisk(compositionId);
  const before = (data.vocalIsolationSegments || []).length;
  if (segmentIdOrAll === "all" || segmentIdOrAll === "*") {
    data.vocalIsolationSegments = [];
  } else {
    data.vocalIsolationSegments = (data.vocalIsolationSegments || []).filter(
      (s) => s.id !== String(segmentIdOrAll)
    );
    if (data.vocalIsolationSegments.length === before) {
      throw new Error(
        `Vocal isolation segment '${segmentIdOrAll}' not found in ${compositionId}`
      );
    }
  }
  writeTimelineDisk(compositionId, data);
  return {
    removed: segmentIdOrAll,
    remainingVocalIsolationSegments: data.vocalIsolationSegments.length,
  };
}

export function updateMainTrackAndEffects(
  compositionId,
  {
    mainTrack = null,
    globalEffects = null,
    durationSec = null,
    title = null,
  } = {}
) {
  const data = readTimelineDisk(compositionId);
  if (durationSec !== null && Number(durationSec) > 0) {
    data.durationSec = Number(durationSec);
  }
  if (title !== null) {
    data.title = String(title);
  }
  if (mainTrack && typeof mainTrack === "object") {
    const nextMain = { ...data.mainTrack, ...mainTrack };
    if (mainTrack.videoSrc) {
      nextMain.videoSrc = toPublicMediaPath(mainTrack.videoSrc);
    }
    if (mainTrack.audioSrc) {
      nextMain.audioSrc = toPublicMediaPath(mainTrack.audioSrc);
    }
    if (mainTrack.tailImageSrc) {
      nextMain.tailImageSrc = toPublicMediaPath(mainTrack.tailImageSrc);
    }
    data.mainTrack = nextMain;
  }
  if (globalEffects && typeof globalEffects === "object") {
    data.globalEffects = { ...data.globalEffects, ...globalEffects };
  }
  writeTimelineDisk(compositionId, data);
  return {
    compositionId,
    durationSec: data.durationSec,
    mainTrack: data.mainTrack,
    globalEffects: data.globalEffects,
  };
}

export async function renderStillPreview({
  compositionId = "ForensicFiles-Ep1-Full21m",
  timeSec = 5.0,
  outputFilename = null,
  imageFormat = "jpeg",
  showDebugHud = false,
} = {}) {
  assertRuntimeLockFree("gpu_nvenc_render.lock", `renderStillPreview(${compositionId})`);
  await ensureMediaApiRunning();
  const timeline = readTimelineDisk(compositionId);
  const inputProps = {
    ...timeline,
    globalEffects: {
      ...timeline.globalEffects,
      showDebugHud: Boolean(showDebugHud),
    },
  };

  const serveUrl = await ensureBundle();
  const composition = await selectComposition({
    serveUrl,
    id: compositionId,
    inputProps,
  });

  const fps = composition.fps || 30;
  const frame = Math.min(
    composition.durationInFrames - 1,
    Math.max(0, Math.round(Number(timeSec) * fps))
  );

  const ext = imageFormat === "png" ? "png" : "jpg";
  const safeName =
    outputFilename ||
    `preview_${compositionId}_${Number(timeSec).toFixed(2).replace(".", "p")}s.${ext}`;
  const outPath = path.isAbsolute(safeName)
    ? safeName
    : path.join(OUT_DIR, safeName);
  fs.mkdirSync(path.dirname(outPath), { recursive: true });

  const t0 = Date.now();
  await renderStill({
    composition,
    serveUrl,
    output: outPath,
    frame,
    imageFormat: imageFormat === "png" ? "png" : "jpeg",
    inputProps,
  });

  const stat = fs.statSync(outPath);
  return {
    status: "rendered",
    compositionId,
    timeSec: Number(timeSec),
    frame,
    outputPath: outPath,
    sizeBytes: stat.size,
    elapsedMs: Date.now() - t0,
  };
}

export async function renderVideoSegment({
  compositionId = "ForensicFiles-Ep1-Full21m",
  startSec = 0,
  endSec = null,
  outputFilename = null,
  hardwareAcceleration = "if-possible",
  videoBitrate = "6000k",
  concurrency = null,
  approveDraft = null,
  turbo = false,
  qualityMode = null,
  onProgress = null,
} = {}) {
  const timeline = readTimelineDisk(compositionId);
  const totalDurSec = Number(timeline.durationSec || 0);
  const startVal = Math.max(0, Number(startSec || 0));
  const epMatch = String(compositionId || "").match(/^ForensicFiles-(S\d{2}E\d{2})$/i);
  const isFullEpisodeRender =
    Boolean(epMatch) &&
    (endSec === null ||
      endSec === undefined ||
      (totalDurSec > 10 && Number(endSec) - startVal >= totalDurSec - 1.0));

  if (!isFullEpisodeRender) {
    assertRuntimeLockFree("gpu_nvenc_render.lock", `renderVideoSegment(${compositionId})`);
  }

  if (isFullEpisodeRender) {
    const epId = epMatch[1].toUpperCase();
    const token = String(approveDraft || "").trim().toLowerCase();
    if (!/^[0-9a-f]{16}$/.test(token)) {
      throw new Error(
        `[PRE-RENDER GATE BLOCKED] Full-episode render for ${compositionId} requires a valid 16-char cryptographic approveDraft token and routes exclusively through scripts/render_remotion_episode.py (short preview slices with startSec/endSec remain allowed).`
      );
    }
    const renderScript = path.join(PKG_ROOT, "scripts", "render_remotion_episode.py");
    const args = [
      "-X",
      "utf8",
      renderScript,
      "--episode-id",
      epId,
      "--approve-draft",
      token,
      "--force",
      "--hardware-acceleration",
      String(hardwareAcceleration || "if-possible"),
    ];
    if (turbo) {
      args.push("--turbo");
    }
    if (concurrency !== null && concurrency !== undefined) {
      args.push("--concurrency", String(Number(concurrency)));
    }
    if (qualityMode) {
      args.push("--quality-mode", String(qualityMode));
    } else if (videoBitrate && String(videoBitrate) !== "6000k") {
      args.push("--video-bitrate", String(videoBitrate));
    }
    if (outputFilename) {
      const targetOut = path.isAbsolute(outputFilename)
        ? outputFilename
        : path.join(OUT_DIR, outputFilename);
      args.push("--output", targetOut);
    }

    const t0 = Date.now();
    await new Promise((resolve, reject) => {
      const child = spawn(VENV_PYTHON_EXE, args, {
        cwd: PKG_ROOT,
        windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
      });
      let stdout = "";
      let stderr = "";
      child.stdout.on("data", (d) => {
        const s = d.toString("utf8");
        stdout += s;
        if (typeof onProgress === "function") {
          const m = s.match(/\[Remotion\s+\w+\s+(\d+)%\]/);
          if (m) {
            onProgress(Math.min(1, Number(m[1]) / 100));
          }
        }
      });
      child.stderr.on("data", (d) => {
        stderr += d.toString("utf8");
      });
      child.on("error", reject);
      child.on("close", (code) => {
        if (code !== 0) {
          reject(
            new Error(
              `Canonical render_remotion_episode.py failed (exit ${code}): ${(stderr || stdout).slice(-1200)}`
            )
          );
        } else {
          resolve();
        }
      });
    });

    const canonicalOut = outputFilename
      ? path.isAbsolute(outputFilename)
        ? outputFilename
        : path.join(OUT_DIR, outputFilename)
      : path.join(
          PKG_ROOT,
          "episodes",
          epId,
          "video_xuat",
          `Forensic_Files_${epId}_Remotion_NVENC.mp4`
        );
    const stat = fs.statSync(canonicalOut);
    return {
      status: "rendered",
      routedVia: "scripts/render_remotion_episode.py",
      compositionId,
      episodeId: epId,
      outputPath: canonicalOut,
      sizeBytes: stat.size,
      elapsedMs: Date.now() - t0,
    };
  }

  await ensureMediaApiRunning();
  const serveUrl = await ensureBundle();
  const composition = await selectComposition({
    serveUrl,
    id: compositionId,
    inputProps: timeline,
  });

  const fps = composition.fps || 30;
  const startFrame = Math.max(0, Math.round(Number(startSec || 0) * fps));
  const endFrame =
    endSec !== null && endSec !== undefined
      ? Math.min(
          composition.durationInFrames - 1,
          Math.max(startFrame, Math.round(Number(endSec) * fps) - 1)
        )
      : composition.durationInFrames - 1;

  const rangeLabel =
    endSec !== null && endSec !== undefined
      ? `_${startSec}s_to_${endSec}s`
      : "_full";
  const safeName = outputFilename || `${compositionId}${rangeLabel}.mp4`;
  const outPath = path.isAbsolute(safeName)
    ? safeName
    : path.join(OUT_DIR, safeName);
  fs.mkdirSync(path.dirname(outPath), { recursive: true });

  const t0 = Date.now();
  await renderMedia({
    composition,
    serveUrl,
    codec: "h264",
    hardwareAcceleration: hardwareAcceleration || "if-possible",
    videoBitrate: videoBitrate || "6000k",
    outputLocation: outPath,
    inputProps: timeline,
    frameRange: [startFrame, endFrame],
    pixelFormat: "yuv420p",
    ...(concurrency ? { concurrency: Number(concurrency) } : {}),
    onProgress: ({ progress }) => {
      if (typeof onProgress === "function") {
        onProgress(progress);
      }
    },
  });

  const stat = fs.statSync(outPath);
  return {
    status: "rendered",
    compositionId,
    frameRange: [startFrame, endFrame],
    renderedDurationSec: Number(((endFrame - startFrame + 1) / fps).toFixed(2)),
    outputPath: outPath,
    sizeBytes: stat.size,
    elapsedMs: Date.now() - t0,
  };
}

export function findListeningPidsOnPort(port) {
  const targetPort = Number(port);
  if (!Number.isFinite(targetPort) || targetPort <= 0) return [];
  const pids = new Set();
  try {
    if (process.platform === "win32") {
      const out = execFileSync("netstat", ["-ano", "-p", "tcp"], {
        encoding: "utf-8",
        windowsHide: true,
        timeout: 4000,
      });
      const portSuffix = `:${targetPort}`;
      for (const rawLine of out.split(/\r?\n/)) {
        const line = rawLine.trim();
        if (!line.startsWith("TCP")) continue;
        const cols = line.split(/\s+/);
        if (cols.length < 5) continue;
        const localAddr = cols[1] || "";
        const state = (cols[3] || "").toUpperCase();
        const pidNum = Number(cols[4]);
        if (
          state === "LISTENING" &&
          localAddr.endsWith(portSuffix) &&
          Number.isInteger(pidNum) &&
          pidNum > 0
        ) {
          pids.add(pidNum);
        }
      }
    } else {
      const out = execFileSync("lsof", ["-ti", `tcp:${targetPort}`, "-sTCP:LISTEN"], {
        encoding: "utf-8",
        timeout: 4000,
      });
      for (const tok of out.split(/\s+/)) {
        const pidNum = Number(tok);
        if (Number.isInteger(pidNum) && pidNum > 0) pids.add(pidNum);
      }
    }
  } catch {
    // ignore lookup errors when no process is bound
  }
  return Array.from(pids);
}

function terminatePidSafe(pid) {
  const pidNum = Number(pid);
  if (!Number.isInteger(pidNum) || pidNum <= 0 || pidNum === process.pid) {
    return false;
  }
  try {
    process.kill(pidNum);
    return true;
  } catch {
    if (process.platform === "win32") {
      try {
        execFileSync("taskkill", ["/PID", String(pidNum), "/T", "/F"], {
          stdio: "ignore",
          windowsHide: true,
          timeout: 4000,
        });
        return true;
      } catch {
        return false;
      }
    }
    return false;
  }
}

async function stopDaemonsOnPort(port, recordedPid = null) {
  const candidates = new Set(
    [recordedPid, ...findListeningPidsOnPort(port)]
      .map((x) => Number(x))
      .filter((x) => Number.isInteger(x) && x > 0)
  );
  const selfBound = candidates.has(process.pid);
  for (const pid of candidates) {
    if (pid !== process.pid) {
      terminatePidSafe(pid);
    }
  }
  if (!selfBound) {
    for (let i = 0; i < 15; i++) {
      if (!(await checkTcpPort(port))) break;
      for (const pid of findListeningPidsOnPort(port)) {
        terminatePidSafe(pid);
      }
      await new Promise((r) => setTimeout(r, 200));
    }
  }
  return { selfBound, terminatedPids: Array.from(candidates).filter((p) => p !== process.pid) };
}

async function ensureStudioDaemonRunning(pids, writePids) {
  const studioUp = await checkTcpPort(3000);
  if (studioUp) {
    const liveStudioPids = findListeningPidsOnPort(3000);
    if (liveStudioPids.length > 0 && pids.studioPid !== liveStudioPids[0]) {
      pids.studioPid = liveStudioPids[0];
      writePids(pids);
    }
    return true;
  }
  const remotionCliJs = path.join(
    STUDIO_ROOT,
    "node_modules",
    "@remotion",
    "cli",
    "remotion-cli.js"
  );
  const studioChild = spawn(
    NODE_EXE,
    [remotionCliJs, "studio", "src/index.ts", "--port", "3000", "--no-open"],
    {
      cwd: STUDIO_ROOT,
      detached: true,
      stdio: "ignore",
      windowsHide: true,
    }
  );
  studioChild.unref();
  pids.studioPid = studioChild.pid;
  writePids(pids);

  for (let i = 0; i < 20; i++) {
    await new Promise((r) => setTimeout(r, 400));
    if (await checkTcpPort(3000)) return true;
  }
  return false;
}

export async function controlStudioAndApi({ action = "status" } = {}) {
  const pidFile = path.join(STUDIO_ROOT, ".daemons.json");
  const readPids = () => {
    try {
      return fs.existsSync(pidFile)
        ? JSON.parse(fs.readFileSync(pidFile, "utf-8"))
        : {};
    } catch {
      return {};
    }
  };
  const writePids = (obj) =>
    fs.writeFileSync(pidFile, JSON.stringify(obj, null, 2), "utf-8");

  if (action === "start" || action === "start_all") {
    await ensureMediaApiRunning();
    const pids = readPids();
    const liveApiPids = findListeningPidsOnPort(3123);
    if (liveApiPids.length > 0) {
      pids.apiPid = liveApiPids[0];
      writePids(pids);
    }
    await ensureStudioDaemonRunning(pids, writePids);
  } else if (action === "stop_api") {
    const pids = readPids();
    const { selfBound } = await stopDaemonsOnPort(3123, pids.apiPid);
    delete pids.apiPid;
    writePids(pids);
    if (selfBound) {
      setTimeout(() => process.exit(0), 150).unref();
    }
  } else if (action === "restart_api") {
    const pids = readPids();
    const { selfBound } = await stopDaemonsOnPort(3123, pids.apiPid);
    if (selfBound) {
      // Called via HTTP POST /api/studio/control on :3123 itself: spawn out-of-process restarter so HTTP 200 flushes first!
      const helperScript = `
        setTimeout(() => {
          try { process.kill(${process.pid}); } catch {}
          setTimeout(() => {
            import("./core_editor.mjs").then((m) => m.ensureMediaApiRunning());
          }, 450);
        }, 180);
      `;
      const restarter = spawn(NODE_EXE, ["--input-type=module", "-e", helperScript], {
        cwd: STUDIO_ROOT,
        detached: true,
        stdio: "ignore",
        windowsHide: true,
      });
      restarter.unref();
      return {
        action,
        scheduledSelfRestart: true,
        previousApiPid: process.pid,
        studioUrl: "http://localhost:3000",
        studioRunning: await checkTcpPort(3000),
        restApiUrl: "http://127.0.0.1:3123",
        restApiRunning: true,
      };
    }
    delete pids.apiPid;
    writePids(pids);
    await ensureMediaApiRunning();
  } else if (action === "restart") {
    const pids = readPids();
    await stopDaemonsOnPort(3000, pids.studioPid);
    const { selfBound } = await stopDaemonsOnPort(3123, pids.apiPid);
    writePids({});
    if (!selfBound) {
      await ensureMediaApiRunning();
      const freshPids = readPids();
      await ensureStudioDaemonRunning(freshPids, writePids);
    }
  } else if (action === "stop") {
    const pids = readPids();
    await stopDaemonsOnPort(3000, pids.studioPid);
    const { selfBound } = await stopDaemonsOnPort(3123, pids.apiPid);
    writePids({});
    if (selfBound) {
      setTimeout(() => process.exit(0), 150).unref();
    }
  }

  const [studioRunning, apiRunning] = await Promise.all([
    checkTcpPort(3000),
    checkTcpPort(3123),
  ]);

  return {
    action,
    studioUrl: "http://localhost:3000",
    studioRunning,
    studioPids: findListeningPidsOnPort(3000),
    restApiUrl: "http://127.0.0.1:3123",
    restApiRunning: apiRunning,
    apiPids: findListeningPidsOnPort(3123),
  };
}
