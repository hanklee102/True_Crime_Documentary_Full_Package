import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { URL } from "node:url";
import {
  MEDIA_BUCKETS,
  resolveMediaBucketFile,
  getProjectStatus,
  listCompositions,
  getTimeline,
  listMediaAssets,
  updateOverlaySlot,
  addOverlaySlot,
  getSlotAlternatives,
  swapBrollSlot,
  deleteOverlaySlot,
  listWitnessGaps,
  openWitnessGap,
  trimTimelineEdge,
  getAudioWaveformPeaks,
  rebuildPreRenderDraft,
  upsertTextLayer,
  deleteTextLayer,
  getTimelineOverrides,
  upsertTimelineOverrides,
  deleteTimelineOverride,
  isolateVocalsInSegments,
  removeVocalIsolationSegment,
  updateMainTrackAndEffects,
  renderStillPreview,
  renderVideoSegment,
  controlStudioAndApi,
} from "./core_editor.mjs";
import {
  STUDIO_ROOT,
  buildAllTimelines,
} from "./scripts/sync_timelines.mjs";

const PORT = Number(process.env.REMOTION_API_PORT || 3123);
const HOST = process.env.REMOTION_API_HOST || "127.0.0.1";

const MIME_TYPES = {
  ".mp4": "video/mp4",
  ".mov": "video/mp4",
  ".webm": "video/webm",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".png": "image/png",
  ".webp": "image/webp",
  ".wav": "audio/wav",
  ".mp3": "audio/mpeg",
  ".m4a": "audio/mp4",
  ".json": "application/json; charset=utf-8",
};

const renderJobs = new Map();

function sendJson(res, statusCode, payload) {
  const body = JSON.stringify(payload, null, 2);
  res.writeHead(statusCode, {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, HEAD, POST, PATCH, PUT, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Range",
  });
  res.end(body);
}

function streamMediaFileWithRange(req, res, filePath) {
  if (!fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) {
    return sendJson(res, 404, { error: "Media file not found" });
  }

  const stat = fs.statSync(filePath);
  const fileSize = stat.size;
  if (fileSize === 0) {
    return sendJson(res, 422, {
      error: "Corrupted 0-byte media file rejected",
      file: path.basename(filePath),
    });
  }
  const ext = path.extname(filePath).toLowerCase();
  const contentType = MIME_TYPES[ext] || "application/octet-stream";

  const etag = `"${fileSize.toString(16)}-${Math.trunc(stat.mtimeMs).toString(16)}"`;
  const commonHeaders = {
    "Content-Type": contentType,
    "Accept-Ranges": "bytes",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Expose-Headers": "Content-Range, Accept-Ranges, Content-Length, ETag",
    "Cache-Control": "no-cache",
    ETag: etag,
  };

  const range = req.headers.range;
  if (!range && req.headers["if-none-match"] === etag) {
    res.writeHead(304, commonHeaders);
    return res.end();
  }
  if (range) {
    const match = range.match(/bytes=(\d*)-(\d*)/);
    if (!match) {
      res.writeHead(416, {
        ...commonHeaders,
        "Content-Range": `bytes */${fileSize}`,
      });
      return res.end();
    }
    const start = match[1] ? parseInt(match[1], 10) : 0;
    const end = match[2] ? parseInt(match[2], 10) : fileSize - 1;

    if (start >= fileSize || end >= fileSize || start > end) {
      res.writeHead(416, {
        ...commonHeaders,
        "Content-Range": `bytes */${fileSize}`,
      });
      return res.end();
    }

    const chunkSize = end - start + 1;
    res.writeHead(206, {
      ...commonHeaders,
      "Content-Range": `bytes ${start}-${end}/${fileSize}`,
      "Content-Length": chunkSize,
    });
    if (req.method === "HEAD") {
      return res.end();
    }
    const stream = fs.createReadStream(filePath, { start, end });
    const cleanup = () => {
      if (!stream.destroyed) stream.destroy();
    };
    req.on("aborted", cleanup);
    res.on("close", cleanup);
    stream.on("error", () => {
      cleanup();
      res.destroy();
    });
    return stream.pipe(res);
  }

  res.writeHead(200, {
    ...commonHeaders,
    "Content-Length": fileSize,
  });
  if (req.method === "HEAD") {
    return res.end();
  }
  const stream = fs.createReadStream(filePath);
  const cleanup = () => {
    if (!stream.destroyed) stream.destroy();
  };
  req.on("aborted", cleanup);
  res.on("close", cleanup);
  stream.on("error", () => {
    cleanup();
    res.destroy();
  });
  return stream.pipe(res);
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 25 * 1024 * 1024) {
        reject(new Error("Payload too large"));
      }
    });
    req.on("end", () => {
      if (!raw.trim()) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch (e) {
        reject(new Error(`Invalid JSON body: ${e.message}`));
      }
    });
    req.on("error", reject);
  });
}

const server = http.createServer(async (req, res) => {
  if (req.method === "OPTIONS") {
    res.writeHead(204, {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, HEAD, POST, PATCH, PUT, DELETE, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type, Range",
    });
    return res.end();
  }

  const parsedUrl = new URL(req.url || "/", `http://${HOST}:${PORT}`);
  const pathname = parsedUrl.pathname.replace(/\/+$/, "") || "/";

  try {
    // Zero-Copy HTTP 206 Media Streaming: GET/HEAD /media/:bucket/*
    if (
      (req.method === "GET" || req.method === "HEAD") &&
      pathname.startsWith("/media/")
    ) {
      const parts = pathname.slice("/media/".length).split("/");
      const bucketName = decodeURIComponent(parts[0] || "");
      const relParts = parts.slice(1).map((p) => decodeURIComponent(p));
      const resolved = resolveMediaBucketFile(bucketName, relParts);
      if (resolved.unknownBucket) {
        return sendJson(res, 404, { error: `Unknown media bucket: ${bucketName}` });
      }
      if (resolved.forbidden) {
        return sendJson(res, 403, { error: "Forbidden path traversal" });
      }
      return streamMediaFileWithRange(req, res, resolved.filePath);
    }

    // Root / Health
    if (req.method === "GET" && (pathname === "/" || pathname === "/api/health")) {
      const status = await getProjectStatus();
      return sendJson(res, 200, {
        ok: true,
        service: "Forensic Files Remotion REST API & HTTP 206 Media Streamer",
        apiPid: process.pid,
        endpoints: [
          "GET    /api/health",
          "GET    /media/:bucket/* (HTTP 206 Byte-Range Media Streamer + ETag + no-cache)",
          "GET    /api/compositions",
          "GET    /api/assets?category=video_vu_an&topic=&query=&limit=50",
          "GET    /api/timelines/:compositionId?startSec=0&endSec=60",
          "GET    /api/timelines/:compositionId/witness-gaps?minGapSec=0.5",
          "POST   /api/timelines/:compositionId/witness-gaps",
          "POST   /api/timelines/:compositionId/trim-edge",
          "GET    /api/timelines/:compositionId/slot-alternatives?slot=:slot",
          "POST   /api/timelines/:compositionId/swap-slot",
          "GET    /api/timelines/:compositionId/waveform?bins=2400",
          "POST   /api/draft/:episodeId/rebuild",
          "PATCH  /api/timelines/:compositionId/settings",
          "POST   /api/timelines/:compositionId/overlays",
          "PATCH  /api/timelines/:compositionId/overlays/:slotOrId",
          "DELETE /api/timelines/:compositionId/overlays/:slotOrId",
          "POST   /api/timelines/:compositionId/texts",
          "DELETE /api/timelines/:compositionId/texts/:textId",
          "GET    /api/timelines/:compositionId/overrides",
          "POST   /api/timelines/:compositionId/overrides",
          "DELETE /api/timelines/:compositionId/overrides",
          "POST   /api/timelines/:compositionId/vocal-isolation",
          "DELETE /api/timelines/:compositionId/vocal-isolation/:segmentId",
          "POST   /api/timelines/reset",
          "POST   /api/render/still",
          "POST   /api/render/video",
          "GET    /api/render/jobs/:jobId",
          "POST   /api/studio/control (status|start|stop|stop_api|restart_api|restart)",
        ],
        ...status,
      });
    }

    // List Compositions
    if (req.method === "GET" && pathname === "/api/compositions") {
      return sendJson(res, 200, { compositions: listCompositions() });
    }

    // List Media Assets
    if (req.method === "GET" && pathname === "/api/assets") {
      const category = parsedUrl.searchParams.get("category") || "all";
      const topic = parsedUrl.searchParams.get("topic") || "";
      const query = parsedUrl.searchParams.get("query") || "";
      const limit = Number(parsedUrl.searchParams.get("limit") || 60);
      return sendJson(res, 200, listMediaAssets({ category, topic, query, limit }));
    }

    // Reset / Sync Registered Timelines (never recreates obsolete legacy templates unless includeLegacyTemplates=true)
    if (req.method === "POST" && pathname === "/api/timelines/reset") {
      const body = await readJsonBody(req);
      const rebuilt = buildAllTimelines({
        targetCompositionId: body.compositionId || null,
        includeLegacyTemplates: Boolean(body.includeLegacyTemplates),
      });
      return sendJson(res, 200, { status: "synced", timelines: rebuilt });
    }

    // Studio Control
    if (req.method === "POST" && pathname === "/api/studio/control") {
      const body = await readJsonBody(req);
      const ctrl = await controlStudioAndApi({ action: body.action || "status" });
      return sendJson(res, 200, ctrl);
    }

    // Timeline Routes: /api/timelines/:compositionId...
    const timelineMatch = pathname.match(
      /^\/api\/timelines\/([^/]+)(?:\/([^/]+))?(?:\/([^/]+))?$/
    );
    if (timelineMatch) {
      const compositionId = decodeURIComponent(timelineMatch[1]);
      const subResource = timelineMatch[2] || null;
      const itemId = timelineMatch[3]
        ? decodeURIComponent(timelineMatch[3])
        : null;

      if (req.method === "GET" && !subResource) {
        const sParam = parsedUrl.searchParams.get("startSec");
        const eParam = parsedUrl.searchParams.get("endSec");
        const incParam = parsedUrl.searchParams.get("includeOverlays");
        return sendJson(
          res,
          200,
          getTimeline(compositionId, {
            startSec: sParam !== null ? Number(sParam) : null,
            endSec: eParam !== null ? Number(eParam) : null,
            includeOverlays: incParam !== "false",
          })
        );
      }

      if (
        (req.method === "PATCH" || req.method === "PUT") &&
        subResource === "settings"
      ) {
        const body = await readJsonBody(req);
        return sendJson(
          res,
          200,
          updateMainTrackAndEffects(compositionId, body)
        );
      }

      if (req.method === "GET" && subResource === "witness-gaps" && !itemId) {
        const minGapParam = parsedUrl.searchParams.get("minGapSec");
        return sendJson(
          res,
          200,
          listWitnessGaps(compositionId, {
            minGapSec: minGapParam !== null ? Number(minGapParam) : 0.5,
          })
        );
      }

      const qDryRun =
        parsedUrl.searchParams.get("dryRun") === "true" ||
        parsedUrl.searchParams.get("dryRun") === "1";

      if (req.method === "POST" && subResource === "witness-gaps" && !itemId) {
        const body = await readJsonBody(req);
        return sendJson(
          res,
          200,
          openWitnessGap(compositionId, {
            ...(body || {}),
            ...(qDryRun ? { dryRun: true } : {}),
          })
        );
      }

      if (req.method === "POST" && subResource === "trim-edge" && !itemId) {
        const body = await readJsonBody(req);
        return sendJson(
          res,
          200,
          trimTimelineEdge(compositionId, {
            ...(body || {}),
            ...(qDryRun ? { dryRun: true } : {}),
          })
        );
      }

      if (req.method === "GET" && subResource === "slot-alternatives") {
        const slotParam =
          itemId ||
          parsedUrl.searchParams.get("slot") ||
          parsedUrl.searchParams.get("slotOrId") ||
          "";
        if (!slotParam) {
          return sendJson(res, 400, {
            error: "Missing required 'slot' query parameter",
          });
        }
        const limitParam = parsedUrl.searchParams.get("limit");
        return sendJson(
          res,
          200,
          getSlotAlternatives(compositionId, slotParam, {
            limit: limitParam !== null ? Number(limitParam) : 6,
          })
        );
      }

      if (req.method === "POST" && subResource === "swap-slot" && !itemId) {
        const body = await readJsonBody(req);
        return sendJson(
          res,
          200,
          swapBrollSlot(compositionId, {
            slotOrId: body.slotOrId ?? body.slot ?? body.id,
            newSrc: body.newSrc ?? body.src,
            trimBeforeSec: body.trimBeforeSec ?? 0,
            label: body.label,
            dryRun: Boolean(body.dryRun) || qDryRun,
          })
        );
      }

      if (req.method === "GET" && subResource === "waveform" && !itemId) {
        const binsParam = parsedUrl.searchParams.get("bins");
        return sendJson(
          res,
          200,
          getAudioWaveformPeaks(compositionId, {
            bins: binsParam !== null ? Number(binsParam) : 2400,
          })
        );
      }

      if (req.method === "POST" && subResource === "overlays" && !itemId) {
        const body = await readJsonBody(req);
        const dryRun = Boolean(body?.dryRun) || qDryRun;
        return sendJson(res, 201, {
          status: "added",
          dryRun,
          slot: addOverlaySlot(compositionId, { ...(body || {}), dryRun }),
        });
      }

      if (
        (req.method === "PATCH" || req.method === "PUT") &&
        subResource === "overlays" &&
        itemId
      ) {
        const body = await readJsonBody(req);
        const dryRun = Boolean(body?.dryRun) || qDryRun;
        return sendJson(res, 200, {
          status: "updated",
          dryRun,
          slot: updateOverlaySlot(compositionId, itemId, {
            ...(body || {}),
            dryRun,
          }),
        });
      }

      if (req.method === "DELETE" && subResource === "overlays" && itemId) {
        const body = await readJsonBody(req);
        const dryRun = Boolean(body?.dryRun) || qDryRun;
        return sendJson(
          res,
          200,
          deleteOverlaySlot(compositionId, itemId, { dryRun })
        );
      }

      if (req.method === "POST" && subResource === "texts" && !itemId) {
        const body = await readJsonBody(req);
        const dryRun = Boolean(body?.dryRun) || qDryRun;
        return sendJson(res, 201, {
          status: "upserted",
          dryRun,
          textLayer: upsertTextLayer(compositionId, { ...(body || {}), dryRun }),
        });
      }

      if (req.method === "DELETE" && subResource === "texts" && itemId) {
        const body = await readJsonBody(req);
        const dryRun = Boolean(body?.dryRun) || qDryRun;
        return sendJson(
          res,
          200,
          deleteTextLayer(compositionId, itemId, { dryRun })
        );
      }

      if (req.method === "GET" && subResource === "overrides" && !itemId) {
        return sendJson(res, 200, getTimelineOverrides(compositionId));
      }

      if (
        (req.method === "POST" || req.method === "PUT" || req.method === "PATCH") &&
        subResource === "overrides"
      ) {
        const body = await readJsonBody(req);
        const queryRebuild = parsedUrl.searchParams.get("rebuildDraft");
        const payload =
          Array.isArray(body)
            ? {
                overrides: body,
                rebuildDraft: queryRebuild === "true" || queryRebuild === "1",
                ...(qDryRun ? { dryRun: true } : {}),
              }
            : {
                ...(body || {}),
                ...(itemId && !body?.targetId ? { targetId: itemId } : {}),
                ...(queryRebuild === "true" || queryRebuild === "1"
                  ? { rebuildDraft: true }
                  : {}),
                ...(qDryRun ? { dryRun: true } : {}),
              };
        const updated = await upsertTimelineOverrides(compositionId, payload);
        return sendJson(res, 200, updated);
      }

      if (req.method === "DELETE" && subResource === "overrides") {
        const body = await readJsonBody(req);
        const qType =
          parsedUrl.searchParams.get("targetType") ?? body?.targetType ?? null;
        const qId =
          itemId ??
          parsedUrl.searchParams.get("targetId") ??
          body?.targetId ??
          body?.id ??
          null;
        const qClearAll =
          parsedUrl.searchParams.get("clearAll") === "true" ||
          Boolean(body?.clearAll);
        const qRebuild =
          parsedUrl.searchParams.get("rebuildDraft") === "true" ||
          parsedUrl.searchParams.get("rebuildDraft") === "1" ||
          Boolean(body?.rebuildDraft ?? body?.rebuild_draft);
        const deleted = await deleteTimelineOverride(compositionId, qType, qId, {
          clearAll: qClearAll,
          rebuildDraft: qRebuild,
          dryRun: Boolean(body?.dryRun) || qDryRun,
        });
        return sendJson(res, 200, deleted);
      }

      if (req.method === "POST" && subResource === "vocal-isolation" && !itemId) {
        const body = await readJsonBody(req);
        const resSegs = await isolateVocalsInSegments(compositionId, {
          segments: body.segments || [body],
          denoise: body.denoise !== false,
        });
        return sendJson(res, 200, resSegs);
      }

      if (
        req.method === "DELETE" &&
        subResource === "vocal-isolation" &&
        itemId
      ) {
        return sendJson(
          res,
          200,
          removeVocalIsolationSegment(compositionId, itemId)
        );
      }
    }

    // POST /api/draft/:episodeId/rebuild
    const draftRebuildMatch = pathname.match(/^\/api\/draft\/([^/]+)\/rebuild$/);
    if (req.method === "POST" && draftRebuildMatch) {
      const epId = decodeURIComponent(draftRebuildMatch[1]);
      const rebuilt = await rebuildPreRenderDraft(epId);
      return sendJson(res, 200, rebuilt);
    }

    // POST /api/render/still
    if (req.method === "POST" && pathname === "/api/render/still") {
      const body = await readJsonBody(req);
      const result = await renderStillPreview(body);
      return sendJson(res, 200, result);
    }

    // POST /api/render/video
    if (req.method === "POST" && pathname === "/api/render/video") {
      const body = await readJsonBody(req);
      if (body.async === true) {
        const jobId = crypto.randomUUID();
        const job = {
          jobId,
          status: "running",
          progress: 0,
          startedAt: new Date().toISOString(),
          request: body,
          result: null,
          error: null,
        };
        renderJobs.set(jobId, job);
        renderVideoSegment({
          ...body,
          onProgress: (p) => {
            job.progress = Number((p * 100).toFixed(1));
          },
        })
          .then((r) => {
            job.status = "completed";
            job.progress = 100;
            job.result = r;
            job.completedAt = new Date().toISOString();
          })
          .catch((e) => {
            job.status = "failed";
            job.error = e?.message || String(e);
            job.completedAt = new Date().toISOString();
          });
        return sendJson(res, 202, job);
      }

      const result = await renderVideoSegment(body);
      return sendJson(res, 200, result);
    }

    // GET /api/render/jobs/:jobId
    const jobMatch = pathname.match(/^\/api\/render\/jobs\/([^/]+)$/);
    if (req.method === "GET" && jobMatch) {
      const job = renderJobs.get(jobMatch[1]);
      if (!job) {
        return sendJson(res, 404, { error: "Render job not found" });
      }
      return sendJson(res, 200, job);
    }

    return sendJson(res, 404, {
      error: `Route not found: ${req.method} ${pathname}`,
    });
  } catch (err) {
    return sendJson(res, 400, {
      error: err?.message || String(err),
    });
  }
});

server.listen(PORT, HOST, () => {
  try {
    const pidFile = path.join(STUDIO_ROOT, ".daemons.json");
    const pids = fs.existsSync(pidFile)
      ? JSON.parse(fs.readFileSync(pidFile, "utf-8"))
      : {};
    pids.apiPid = process.pid;
    fs.writeFileSync(pidFile, JSON.stringify(pids, null, 2), "utf-8");
  } catch {
    // ignore pid persistence failure
  }
  console.log(
    `[Remotion REST API & Media Streamer] Listening on http://${HOST}:${PORT} (PID ${process.pid})`
  );
});
