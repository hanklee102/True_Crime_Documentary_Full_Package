#!/usr/bin/env node
/**
 * brain_mcp_server.mjs
 * ====================
 * ESM Stdio MCP Server ("forensic-remotion-brain-mcp") for the Forensic Remotion V6.5 Brain Plugin.
 *
 * Exposes 11 showrunner orchestration tools that wrap `scripts/forensic_brain_cli.py`
 * (enshrining the S13E01 + S05E01 V6.5 Gold-Standard Pre-Render Draft Formula alongside S14E05)
 * with zero collision against `remotion-mcp-studio` and hard cryptographic safety blocks
 * against unapproved GPU NVENC rendering or CapCut draft mutation:
 *   1. brain_episode_status
 *   2. brain_audit_episode
 *   3. brain_produce_episode
 *   4. brain_upgrade_episode_v6
 *   5. brain_batch_draft
 *   6. brain_acquire_media
 *   7. brain_batch_warehouse
 *   8. brain_render_approved
 *   9. brain_batch_render_approved
 *  10. brain_assemble_marathon
 *  11. brain_publish_check
 */

import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

function resolveRepoRoot() {
  const envRoot = (process.env.FORENSIC_BRAIN_REPO_ROOT || "").trim();
  if (envRoot && fs.existsSync(path.join(envRoot, "Remotion_Studio"))) {
    return path.resolve(envRoot);
  }
  try {
    const realSelf = fs.realpathSync(fileURLToPath(import.meta.url));
    // <repo>/.agents/plugins/forensic-remotion-brain/scripts/brain_mcp_server.mjs
    const candidate = path.resolve(path.dirname(realSelf), "..", "..", "..", "..");
    if (fs.existsSync(path.join(candidate, "Remotion_Studio"))) {
      return candidate;
    }
  } catch {
    // Fall back to canonical Windows workspace path
  }
  return path.resolve("d:/True_Crime_Documentary_Full_Package");
}

const REPO_ROOT = resolveRepoRoot();
const REMOTION_NM = path.join(REPO_ROOT, "Remotion_Studio", "node_modules");
const VENV_PY_WIN = path.join(REPO_ROOT, ".venv", "Scripts", "python.exe");
const VENV_PY_POSIX = path.join(REPO_ROOT, ".venv", "bin", "python");
const PYTHON_EXE = fs.existsSync(VENV_PY_WIN)
  ? VENV_PY_WIN
  : fs.existsSync(VENV_PY_POSIX)
  ? VENV_PY_POSIX
  : "python";
const BRAIN_CLI = path.join(REPO_ROOT, "scripts", "forensic_brain_cli.py");

const { McpServer } = await import(
  pathToFileURL(
    path.join(REMOTION_NM, "@modelcontextprotocol", "sdk", "dist", "esm", "server", "mcp.js")
  ).href
);
const { StdioServerTransport } = await import(
  pathToFileURL(
    path.join(REMOTION_NM, "@modelcontextprotocol", "sdk", "dist", "esm", "server", "stdio.js")
  ).href
);
const { z } = await import(pathToFileURL(path.join(REMOTION_NM, "zod", "index.js")).href);

function runBrainCli(cliArgs, timeoutMs = 3_600_000) {
  return new Promise((resolve) => {
    const fullArgs = ["-X", "utf8", BRAIN_CLI, ...cliArgs, "--json"];
    const venvBinDir = path.dirname(PYTHON_EXE);
    const childEnv = { ...process.env };
    let rawPath = "";
    for (const k of Object.keys(childEnv)) {
      if (k.toLowerCase() === "path") {
        if (!rawPath && childEnv[k]) {
          rawPath = String(childEnv[k]);
        }
        delete childEnv[k];
      }
    }
    const mergedPath = rawPath.toLowerCase().includes(venvBinDir.toLowerCase())
      ? rawPath
      : `${venvBinDir}${path.delimiter}${rawPath}`;
    childEnv.PATH = mergedPath;
    childEnv.PYTHONIOENCODING = "utf-8";
    childEnv.FORENSIC_BRAIN_REPO_ROOT = REPO_ROOT;

    const child = spawn(PYTHON_EXE, fullArgs, {
      cwd: REPO_ROOT,
      env: childEnv,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });

    let stdout = "";
    let stderr = "";
    let timedOut = false;

    const timer = setTimeout(() => {
      timedOut = true;
      try {
        child.kill("SIGTERM");
      } catch {
        // ignore
      }
    }, timeoutMs);

    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString("utf8");
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString("utf8");
    });

    child.on("close", (code) => {
      clearTimeout(timer);
      const trimmed = stdout.trim();
      let parsed = null;
      if (trimmed) {
        try {
          parsed = JSON.parse(trimmed);
        } catch {
          // If upstream subcommands printed progress lines before final JSON object, parse trailing JSON block
          const lastBrace = trimmed.lastIndexOf("\n{");
          if (lastBrace >= 0) {
            try {
              parsed = JSON.parse(trimmed.slice(lastBrace + 1));
            } catch {
              parsed = null;
            }
          }
        }
      }
      resolve({
        exitCode: timedOut ? 124 : code ?? 1,
        timedOut,
        payload:
          parsed ?? {
            rawStdout: trimmed.slice(-8000),
            rawStderr: stderr.trim().slice(-4000),
          },
        stderrTail: stderr.trim().slice(-2000),
      });
    });

    child.on("error", (err) => {
      clearTimeout(timer);
      resolve({
        exitCode: 1,
        timedOut: false,
        payload: { error: String(err?.message || err) },
        stderrTail: "",
      });
    });
  });
}

async function probeLocalUrl(url, timeoutMs = 1200) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, { signal: ctrl.signal });
    let body = null;
    if (res.ok && (res.headers.get("content-type") || "").includes("application/json")) {
      body = await res.json();
    }
    return { reachable: res.ok || res.status < 500, status: res.status, body };
  } catch {
    return { reachable: false, status: null, body: null };
  } finally {
    clearTimeout(t);
  }
}

function mcpJsonResponse(obj, isError = false) {
  return {
    isError,
    content: [
      {
        type: "text",
        text: JSON.stringify(obj, null, 2),
      },
    ],
  };
}

const server = new McpServer({
  name: "forensic-remotion-brain-mcp",
  version: "6.5.0",
});

// 1. brain_episode_status
server.tool(
  "brain_episode_status",
  "Kiểm tra nhanh (0% GPU, <1s) trạng thái sẵn sàng Remotion V6.4 và toolchain_capabilities (aria2c, yt_dlp, pyscenedetect, trafilatura, imagehash, siglip_index_ready, storyblocks_bridge_present) của một tập cụ thể (VD: S13E01, S13E02, S05E01) hoặc toàn bộ kho tập phim S01..S14 (9 thư mục chuẩn, Depth-Anything-V2 mattes, OpenCLIP+SigLIP Top-6, Narrative Tension Curve, V6.2 documentHighlights/crime-scene-map/forensic-waveform, cổng kiểm định 8/8, Pre-Render Draft approval_token và kết nối trực tiếp tới :3123 / :3000).",
  {
    episode: z
      .string()
      .optional()
      .describe("Mã tập phim (VD: 'S13E01', 'S13E02', 'S12E01'). Bỏ trống và bật all=true để xem toàn bộ kho."),
    all: z
      .boolean()
      .default(false)
      .describe("Quét toàn bộ các tập trong episodes/ và downloads/"),
    includeLiveDaemons: z
      .boolean()
      .default(true)
      .describe("Kiểm tra thêm trạng thái sống của REST API (:3123) và Remotion Studio (:3000)"),
  },
  async ({ episode, all, includeLiveDaemons }) => {
    const args = ["status"];
    if (all || !episode) {
      args.push("--all");
    } else {
      args.push("--episode", episode);
    }
    const cliRes = await runBrainCli(args, 30_000);
    let liveDaemons = undefined;
    if (includeLiveDaemons) {
      const [apiHealth, studioHealth] = await Promise.all([
        probeLocalUrl("http://127.0.0.1:3123/api/health"),
        probeLocalUrl("http://127.0.0.1:3000"),
      ]);
      liveDaemons = {
        mediaRestApi3123: {
          reachable: apiHealth.reachable,
          status: apiHealth.status,
          apiPid: apiHealth.body?.apiPid ?? null,
        },
        remotionStudio3000: {
          reachable: studioHealth.reachable,
          status: studioHealth.status,
          episodePreviewUrl: episode
            ? `http://localhost:3000/ForensicFiles-${episode.trim().toUpperCase()}`
            : "http://localhost:3000",
        },
      };
    }
    return mcpJsonResponse(
      {
        tool: "brain_episode_status",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
        ...(liveDaemons ? { liveDaemons } : {}),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 2. brain_audit_episode
server.tool(
  "brain_audit_episode",
  "Chạy kiểm định nghiêm ngặt tập phim theo chuẩn Remotion V6/V6.2 (18+ Audience Screening Room Checks + 8 Cổng Đối Kháng Adversarial Gates + 10 V6/V6.2 Showrunner Invariants bao gồm documentHighlights, crime-scene-map, 48-bin PCM_24 forensic-waveform & 0 #W overlaps + xác thực cryptographic Pre-Render Draft approval_token, 0% sửa CapCut_Drafts).",
  {
    episode: z.string().describe("Mã tập phim cần kiểm định (VD: 'S13E01', 'S14E05')"),
    strictV6: z
      .boolean()
      .default(true)
      .describe("Bật kiểm tra đầy đủ 10 tiêu chuẩn V6/V6.2 (2.5D Depth Mattes, 0 lặp B-Roll, OpenCLIP Top-6, Chromatic Continuity, Tension Curve, RapidOCR Chyron, Micro-Transitions, V6.2 Document Highlighter/Map/Waveform)"),
  },
  async ({ episode, strictV6 }) => {
    const args = ["audit", "--episode", episode];
    if (strictV6) {
      args.push("--strict-v6");
    }
    const cliRes = await runBrainCli(args, 900_000);
    return mcpJsonResponse(
      {
        tool: "brain_audit_episode",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 3. brain_produce_episode
server.tool(
  "brain_produce_episode",
  "Điều phối trọn gói 8 bước sản xuất tập phim Forensic Files (tập mới từ downloads/ S01..S14 hoặc tập đã có): Hồ sơ vụ án -> Ảnh thật & Thumbnail 3-badge -> Quét Single-Shot -> V6 Depth/OpenCLIP/Color -> V6 Tension Pacing/RapidOCR Chyron/Micro-Transitions + V6.2 Document Highlighter/Map/Waveform -> Mastering UVR5+Suno Sub-Bass (kèm refresh 48-bin PCM_24 waveformBins) -> Kiểm định 8 Cổng -> Xuất Bản Nháp Tương Tác Pre-Render Draft (DỪNG TRƯỚC KHI RENDER MP4).",
  {
    episode: z.string().describe("Mã tập phim cần sản xuất (VD: 'S13E02', 'S12E01')"),
    fromStage: z
      .number()
      .int()
      .min(1)
      .max(8)
      .default(1)
      .describe("Bước bắt đầu trong chuỗi 1..8 (mặc định: 1)"),
    refreshAi: z
      .boolean()
      .default(false)
      .describe("Buộc chạy lại GPU OpenCLIP / GroundingDINO / Depth-Anything-V2 kể cả khi đã có cache"),
    mode: z
      .string()
      .default("suno_4act")
      .describe("Chế độ mastering âm thanh (mặc định: 'suno_4act')"),
    autoDownloadSource: z
      .boolean()
      .default(true)
      .describe("Tự động tải video gốc tập phim từ Archive.org HTTP 206 / aria2c / yt-dlp nếu chưa có trong downloads/"),
    autoStoryblocksTopup: z
      .boolean()
      .default(true)
      .describe("Tự động tải bù B-roll 1080p từ Storyblocks MCP + cập nhật OpenCLIP index (<0.8s) cho các slot Tầng 4 điểm thấp"),
  },
  async ({ episode, fromStage, refreshAi, mode, autoDownloadSource, autoStoryblocksTopup }) => {
    const args = [
      "produce",
      "--episode",
      episode,
      "--from-stage",
      String(fromStage),
      "--mode",
      mode,
    ];
    if (refreshAi) {
      args.push("--refresh-ai");
    }
    if (autoDownloadSource === false) {
      args.push("--no-auto-download");
    }
    if (autoStoryblocksTopup === false) {
      args.push("--no-storyblocks-topup");
    }
    const cliRes = await runBrainCli(args, 3_600_000);
    return mcpJsonResponse(
      {
        tool: "brain_produce_episode",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 4. brain_upgrade_episode_v6
server.tool(
  "brain_upgrade_episode_v6",
  "Nâng cấp sạch (upgrade-v6) một tập phim đã có thư mục tư liệu (VD: S05E01, S13E02..S13E50, S14E01..S14E21, S11E27) lên chuẩn Remotion V6.5 Interactive Draft (2.5D Depth, OpenCLIP+SigLIP Top-6, V6.2 Document Highlighter, Dynamic OSM Map, 48-bin PCM_24 Waveform & 0% Episode-ID Leak) mà KHÔNG đụng chạm CapCut_Drafts và KHÔNG tự ý render full MP4.",
  {
    episode: z.string().describe("Mã tập phim cần nâng cấp lên Remotion V6.5 (VD: 'S13E02', 'S05E01')"),
    refreshAi: z
      .boolean()
      .default(false)
      .describe("Buộc chạy lại GPU grounding & depth mattes"),
    rebuildTimeline: z
      .boolean()
      .default(false)
      .describe("Buộc dựng lại toàn bộ overlay slots từ thư mục sạch"),
    remasterAudio: z
      .boolean()
      .default(true)
      .describe("Master lại âm thanh UVR5 + Suno V6 Sub-Bass và remux 1:1 vào TrackV1_Synced.mp4"),
    skipAudioRemaster: z
      .boolean()
      .default(false)
      .describe("Tái sử dụng warm 48kHz mastered WAV + Whisper transcript khi hợp lệ"),
    autoDownloadSource: z
      .boolean()
      .default(true)
      .describe("Tự động tải video gốc nếu chưa có trong downloads/"),
    autoStoryblocksTopup: z
      .boolean()
      .default(true)
      .describe("Tự động tải bù Storyblocks MCP B-roll cho các slot Tầng 4 điểm thấp"),
  },
  async ({
    episode,
    refreshAi,
    rebuildTimeline,
    remasterAudio,
    skipAudioRemaster,
    autoDownloadSource,
    autoStoryblocksTopup,
  }) => {
    const args = ["upgrade-v6", "--episode", episode];
    if (refreshAi) {
      args.push("--refresh-ai");
    }
    if (rebuildTimeline) {
      args.push("--rebuild-timeline");
    }
    if (remasterAudio) {
      args.push("--remaster-audio");
    } else {
      args.push("--no-remaster-audio");
    }
    if (skipAudioRemaster) {
      args.push("--skip-audio-remaster");
    }
    if (autoDownloadSource === false) {
      args.push("--no-auto-download");
    }
    if (autoStoryblocksTopup === false) {
      args.push("--no-storyblocks-topup");
    }
    const cliRes = await runBrainCli(args, 3_600_000);
    return mcpJsonResponse(
      {
        tool: "brain_upgrade_episode_v6",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 5. brain_batch_draft
server.tool(
  "brain_batch_draft",
  "Tạo hàng loạt Bản Nháp Tương Tác Pre-Render Draft chuẩn Remotion V6 tuần tự (0% lag CPU desktop, 0% render full MP4, 0% sửa CapCut_Drafts) theo danh sách tập hoặc dải tập (VD: range='S13E02..S13E05').",
  {
    episodes: z
      .string()
      .optional()
      .describe("Danh sách mã tập cách nhau dấu phẩy (VD: 'S13E02,S13E03,S13E04')"),
    range: z
      .string()
      .optional()
      .describe("Dải tập liên tiếp (VD: 'S13E02..S13E05')"),
    continueOnError: z
      .boolean()
      .default(true)
      .describe("Tiếp tục tập kế tiếp nếu 1 tập bị vướng cổng kiểm định"),
    dryRun: z
      .boolean()
      .default(false)
      .describe("Chỉ lập kế hoạch và kiểm tra tư liệu đầu vào (0% GPU, chạy tức thì)"),
    autoDownloadSource: z
      .boolean()
      .default(true)
      .describe("Tự động tải video gốc cho các tập chưa có trong downloads/"),
    autoStoryblocksTopup: z
      .boolean()
      .default(true)
      .describe("Tự động tải bù B-roll Storyblocks MCP cho các slot Tầng 4 thiếu cảnh phù hợp"),
  },
  async ({ episodes, range, continueOnError, dryRun, autoDownloadSource, autoStoryblocksTopup }) => {
    if (!episodes && !range) {
      return mcpJsonResponse(
        { error: "Phải cung cấp ít nhất `episodes` (VD: 'S13E02,S13E03') hoặc `range` (VD: 'S13E02..S13E05')." },
        true
      );
    }
    const args = ["batch-draft"];
    if (episodes) {
      args.push("--episodes", episodes);
    }
    if (range) {
      args.push("--range", range);
    }
    if (continueOnError) {
      args.push("--continue-on-error");
    }
    if (dryRun) {
      args.push("--dry-run");
    }
    if (autoDownloadSource === false) {
      args.push("--no-auto-download");
    }
    if (autoStoryblocksTopup === false) {
      args.push("--no-storyblocks-topup");
    }
    const cliRes = await runBrainCli(args, 7_200_000);
    return mcpJsonResponse(
      {
        tool: "brain_batch_draft",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 6. brain_acquire_media
server.tool(
  "brain_acquire_media",
  "Stage 0A Closed-Loop Upstream Media Acquirer: tự động tải video tập gốc từ Archive.org (aria2c 8x / yt-dlp fallback) và/hoặc tải bù B-roll 1080p từ Storyblocks MCP + conform NVENC + cập nhật OpenCLIP+SigLIP index.",
  {
    episode: z
      .string()
      .optional()
      .describe("Mã tập cần tải video gốc (VD: 'S05E01')"),
    storyblocksQuery: z
      .string()
      .optional()
      .describe("Truy vấn tìm kiếm Storyblocks MCP để tải bù B-roll pháp y"),
    context: z
      .string()
      .default("")
      .describe("Ngữ cảnh lời thoại để xếp hạng OpenCLIP/SigLIP"),
    maxDownloads: z
      .number()
      .int()
      .min(1)
      .max(10)
      .default(1)
      .describe("Số clip Storyblocks tải tối đa (mặc định: 1)"),
    probeRemote: z
      .boolean()
      .default(false)
      .describe("Kiểm tra HTTP Range 206 trên Archive.org"),
    dryRun: z
      .boolean()
      .default(false)
      .describe("Chỉ lập kế hoạch không ghi file media"),
  },
  async ({ episode, storyblocksQuery, context, maxDownloads, probeRemote, dryRun }) => {
    if (!episode && !storyblocksQuery) {
      return mcpJsonResponse(
        { error: "Phải cung cấp ít nhất `episode` hoặc `storyblocksQuery`." },
        true
      );
    }
    const args = ["acquire"];
    if (episode) {
      args.push("--episode", episode);
    }
    if (storyblocksQuery) {
      args.push("--storyblocks-query", storyblocksQuery);
    }
    if (context) {
      args.push("--context", context);
    }
    if (maxDownloads) {
      args.push("--max-downloads", String(maxDownloads));
    }
    if (probeRemote) {
      args.push("--probe-remote");
    }
    if (dryRun) {
      args.push("--dry-run");
    }
    const cliRes = await runBrainCli(args, 1_800_000);
    return mcpJsonResponse(
      {
        tool: "brain_acquire_media",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 7. brain_batch_warehouse
server.tool(
  "brain_batch_warehouse",
  "Chạy hàng đợi kho V6.5 có checkpoint/resume (dừng sạch ở Stage 8 Pre-Render Draft, 0 render MP4 mù, xuất HTML Dashboard). Hỗ trợ lọc theo mùa (--seasons), giới hạn số tập (--limit), và --dry-run.",
  {
    seasons: z
      .string()
      .optional()
      .describe("Lọc mùa (VD: 'S13,S14' hoặc '5,13')"),
    includeCatalog: z
      .boolean()
      .default(false)
      .describe("Bao gồm các tập chưa tải trong 402-episode catalog"),
    limit: z
      .number()
      .int()
      .min(0)
      .default(0)
      .describe("Giới hạn số tập chạy đợt này (0 = không giới hạn)"),
    skipAudioRemaster: z
      .boolean()
      .default(false)
      .describe("Tái sử dụng warm 48kHz mastered WAV khi hợp lệ"),
    dryRun: z
      .boolean()
      .default(false)
      .describe("Chỉ xuất kế hoạch & Warehouse Dashboard (0% GPU)"),
  },
  async ({ seasons, includeCatalog, limit, skipAudioRemaster, dryRun }) => {
    const args = ["batch-warehouse", "--all-unfinished", "--resume", "--continue-on-error"];
    if (seasons) {
      args.push("--seasons", seasons);
    }
    if (includeCatalog) {
      args.push("--include-catalog");
    }
    if (limit > 0) {
      args.push("--limit", String(limit));
    }
    if (skipAudioRemaster) {
      args.push("--skip-audio-remaster");
    }
    if (dryRun) {
      args.push("--dry-run");
    }
    const cliRes = await runBrainCli(args, 7_200_000);
    return mcpJsonResponse(
      {
        tool: "brain_batch_warehouse",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 8. brain_render_approved
server.tool(
  "brain_render_approved",
  "Stage 9 Standalone GPU NVENC Render (~20 phút, High@L4.0 CQ 18, timescale=15360, fail-fast hậu kiểm render_verification_report.json). BẮT BUỘC có 16-char cryptographic `approveDraft` token sau khi người dùng duyệt Pre-Render Draft.",
  {
    episode: z.string().describe("Mã tập phim (VD: 'S13E01')"),
    approveDraft: z
      .string()
      .describe("BẮT BUỘC: 16-char SHA-256 approval_token khớp prerender_draft_manifest.json sau khi user duyệt"),
    turbo: z
      .boolean()
      .default(true)
      .describe("Bật V6.5 Turbo (concurrency=6, offthread=4, có 6GB VRAM Guard)"),
    qualityMode: z
      .enum(["cq18", "abr"])
      .default("cq18")
      .describe("Chế độ mã hóa NVENC ('cq18' mặc định hoặc 'abr')"),
  },
  async ({ episode, approveDraft, turbo, qualityMode }) => {
    const args = [
      "render-approved",
      "--episode",
      episode,
      "--approve-draft",
      String(approveDraft || "").trim(),
      "--quality-mode",
      qualityMode,
    ];
    if (turbo) {
      args.push("--turbo");
    }
    const cliRes = await runBrainCli(args, 7_200_000);
    return mcpJsonResponse(
      {
        tool: "brain_render_approved",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 9. brain_batch_render_approved
server.tool(
  "brain_batch_render_approved",
  "Stage 9 Batch Sequential GPU NVENC Renderer: xác thực toàn bộ map `EP=16_hex_token` trong <2s trước khi dựng 1 Rspack bundle chung trên C: NVMe và render tuần tự từng tập (hỗ trợ dryRun & skipExistingVerified).",
  {
    approveMap: z
      .string()
      .describe("Danh sách cặp EP=16_hex_token cách nhau dấu phẩy (VD: 'S13E01=e68e0cf36f947a49,S13E02=5932cb3caf204d70')"),
    turbo: z
      .boolean()
      .default(true)
      .describe("Bật V6.5 Turbo (concurrency=6, offthread=4, 6GB VRAM Guard)"),
    qualityMode: z
      .enum(["cq18", "abr"])
      .default("cq18")
      .describe("Chế độ NVENC ('cq18' hoặc 'abr')"),
    skipExistingVerified: z
      .boolean()
      .default(true)
      .describe("Bỏ qua tập đã có NVENC MP4 đạt PASS seal"),
    continueOnError: z
      .boolean()
      .default(true)
      .describe("Tiếp tục các tập kế tiếp nếu 1 tập gặp lỗi"),
    dryRun: z
      .boolean()
      .default(false)
      .describe("Chỉ kiểm tra pre-flight toàn bộ token & file nguồn (<2s, 0% GPU)"),
  },
  async ({ approveMap, turbo, qualityMode, skipExistingVerified, continueOnError, dryRun }) => {
    const args = [
      "batch-render-approved",
      "--approve-map",
      String(approveMap || "").trim(),
      "--quality-mode",
      qualityMode,
    ];
    if (turbo) {
      args.push("--turbo");
    } else {
      args.push("--no-turbo");
    }
    if (skipExistingVerified) {
      args.push("--skip-existing-verified");
    }
    if (continueOnError) {
      args.push("--continue-on-error");
    }
    if (dryRun) {
      args.push("--dry-run");
    }
    const cliRes = await runBrainCli(args, 28_800_000);
    return mcpJsonResponse(
      {
        tool: "brain_batch_render_approved",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 10. brain_assemble_marathon
server.tool(
  "brain_assemble_marathon",
  "Stage 9B Zero-Reencode 2-Hour Marathon Stream-Copy Assembler: kiểm định SHA-256 sổ cái Paula Zahn + Virgin Pool anti-repeat + render_verification_report PASS (tuyệt đối chặn TrackV1_Synced.mp4), ghép FF1+B1+FF2+B2+PZ1+B3+PZ2 chuẩn timescale=15360, ghi chapters 2H thật và đồng bộ youtube_packaging.json.",
  {
    episodes: z.string().describe("2 tập Forensic Files cách nhau dấu phẩy (VD: 'S13E01,S13E02')"),
    tails: z
      .string()
      .default("AUTO")
      .describe("2 tập Paula Zahn: 'AUTO' (tự chọn Virgin Pool) hoặc 'S29E07,S29E08'"),
    syncYoutubePackaging: z
      .boolean()
      .default(true)
      .describe("Tự động đồng bộ mốc thời gian 4 vụ án 2H vào youtube_packaging.json"),
    dryRun: z
      .boolean()
      .default(false)
      .describe("Chỉ kiểm định sổ cái, Virgin Pool và stream parity (0% ghép file)"),
  },
  async ({ episodes, tails, syncYoutubePackaging, dryRun }) => {
    const args = ["assemble-marathon", "--episodes", String(episodes).trim(), "--tails", String(tails || "AUTO").trim()];
    if (syncYoutubePackaging === false) {
      args.push("--no-sync-youtube-packaging");
    }
    if (dryRun) {
      args.push("--dry-run");
    }
    const cliRes = await runBrainCli(args, 1_800_000);
    return mcpJsonResponse(
      {
        tool: "brain_assemble_marathon",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

// 11. brain_publish_check
server.tool(
  "brain_publish_check",
  "Stage 10 Zero-GPU Pre-Upload Readiness Gate: kiểm tra trọn gói MP4 NVENC (hoặc Marathon 2H) PASS, Thumbnail 1280x720, tiêu đề <= 98 UTF-16 & 0% 'FULL EPISODE', đủ 22 tags <= 500 ký tự, timestamps thật, trạng thái nhạc Suno và kết nối GPM profile trước khi đăng YouTube.",
  {
    episode: z.string().describe("Mã tập phim (VD: 'S13E01', 'S05E01')"),
    marathon: z
      .boolean()
      .default(false)
      .describe("Bật kiểm tra thêm file Marathon 2 giờ và mốc chapters 4 vụ án"),
  },
  async ({ episode, marathon }) => {
    const args = ["publish-check", "--episode", String(episode).trim()];
    if (marathon) {
      args.push("--marathon");
    }
    const cliRes = await runBrainCli(args, 30_000);
    return mcpJsonResponse(
      {
        tool: "brain_publish_check",
        exitCode: cliRes.exitCode,
        ...(typeof cliRes.payload === "object" && cliRes.payload ? cliRes.payload : { result: cliRes.payload }),
      },
      cliRes.exitCode !== 0
    );
  }
);

async function main() {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch((err) => {
  process.stderr.write(`Forensic Brain MCP fatal error: ${err?.stack || err}\n`);
  process.exit(1);
});
