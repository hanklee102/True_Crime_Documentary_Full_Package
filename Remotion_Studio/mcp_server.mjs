import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import {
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
  ensureMediaApiRunning,
} from "./core_editor.mjs";
import { buildAllTimelines } from "./scripts/sync_timelines.mjs";

const McpEvidenceCalloutSchema = z
  .object({
    cx: z.number().min(0).max(1),
    cy: z.number().min(0).max(1),
    w: z.number().min(0).max(1),
    h: z.number().min(0).max(1),
    label: z.string().optional(),
    confidence: z.number().optional(),
  })
  .passthrough();

const McpDocumentHighlightBoxSchema = z
  .object({
    x: z.number().min(0).max(1),
    y: z.number().min(0).max(1),
    w: z.number().min(0).max(1),
    h: z.number().min(0).max(1),
    rotDeg: z.number().optional(),
    color: z.string().optional(),
    underlineColor: z.string().optional(),
    label: z.string().optional(),
    delayFrac: z.number().optional(),
  })
  .passthrough();

const McpColorGradeSchema = z
  .object({
    brightness: z.number().min(1.0).max(1.25).optional(),
    contrast: z.number().optional(),
    saturate: z.number().optional(),
    sepia: z.number().optional(),
    hueRotateDeg: z.number().optional(),
    cctPreset: z.string().optional(),
  })
  .passthrough();

const McpMapMetaSchema = z
  .object({
    sectorTitle: z.string().optional(),
    mapVariant: z.enum(["legacy_s13e01", "perimeter_sector", "route_corridor"]).optional(),
    originLabel: z.string().optional(),
    destLabel: z.string().optional(),
    coords: z.string().optional(),
    distanceMiles: z.string().optional(),
    distanceLabel: z.string().optional(),
    corridorLabel: z.string().optional(),
    showRoute: z.boolean().optional(),
    waterPaths: z.array(z.string()).optional(),
    roadPaths: z.array(z.string()).optional(),
    secondaryPaths: z.array(z.string()).optional(),
    bridgeLine: z.tuple([z.number(), z.number(), z.number(), z.number()]).nullable().optional(),
    originXY: z.tuple([z.number(), z.number()]).optional(),
    destXY: z.tuple([z.number(), z.number()]).optional(),
    routePath: z.string().optional(),
    perimeterRadius: z.number().optional(),
  })
  .passthrough();

const McpTextStylePresetEnum = z.enum([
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
]);

const McpOverrideTargetTypeEnum = z.enum([
  "text",
  "overlay",
  "reticle",
  "highlight",
]);

const server = new McpServer({
  name: "remotion-mcp-studio",
  version: "6.5.0",
});

function jsonResult(data) {
  return {
    content: [
      {
        type: "text",
        text: JSON.stringify(data, null, 2),
      },
    ],
  };
}

// 1. Project & Health Status
server.tool(
  "remotion_get_project_status",
  "Kiểm tra trạng thái hệ thống Remotion Studio, REST API (cổng 3123), Studio Live Preview (cổng 3000), các media junctions và danh sách compositions của dự án.",
  {},
  async () => jsonResult(await getProjectStatus())
);

// 2. List Compositions
server.tool(
  "remotion_list_compositions",
  "Liệt kê toàn bộ các Remotion Compositions (tự động phát hiện các tập ForensicFiles-S13E01, S14E01, S14E05... từ public/timelines/ cùng các bản mẫu demo) với thông số FPS, thời lượng và số lượng clip Tầng 2/3/4.",
  {},
  async () => jsonResult({ compositions: listCompositions() })
);

// 3. Get Timeline
server.tool(
  "remotion_get_timeline",
  "Đọc dữ liệu timeline JSON chuẩn CapCut V4 4-Layer của một Composition (Tầng 1 mainTrack + coupled audioSrc, Tầng 2/3/4 overlays, Text/HUD textLayers, globalEffects). Hỗ trợ lọc theo startSec..endSec.",
  {
    compositionId: z
      .string()
      .default("ForensicFiles-S13E01")
      .describe("ID của Composition cần đọc (VD: ForensicFiles-S13E01)"),
    startSec: z
      .number()
      .optional()
      .describe("Giây bắt đầu lọc các overlay slots (tùy chọn)"),
    endSec: z
      .number()
      .optional()
      .describe("Giây kết thúc lọc các overlay slots (tùy chọn)"),
    includeOverlays: z
      .boolean()
      .default(true)
      .describe("Có trả về mảng overlays hay không"),
  },
  async ({ compositionId, startSec, endSec, includeOverlays }) =>
    jsonResult(
      getTimeline(compositionId, {
        startSec: startSec ?? null,
        endSec: endSec ?? null,
        includeOverlays,
      })
    )
);

// 4. List Media Assets
server.tool(
  "remotion_list_media_assets",
  "Duyệt kho tư liệu media có sẵn trong dự án (video_vu_an gồm 504 footage thật phân loại theo 8 chủ đề vụ án, episodes, lens_images, similar_videos, ep1_21m_videos, ep1_21m_images, harvested, storyblocks, templates) để chèn hoặc thay thế lên timeline Remotion.",
  {
    category: z
      .enum([
        "all",
        "video_vu_an",
        "episodes",
        "lens_images",
        "similar_videos",
        "ep1_21m_videos",
        "ep1_21m_images",
        "harvested",
        "storyblocks",
        "templates",
      ])
      .default("all"),
    topic: z
      .string()
      .default("")
      .describe(
        "Tên (hoặc một phần tên) thư mục chủ đề tiếng Việt trong Video_Vu_An, VD: 'Pháp Y', 'Đêm Trước Án Mạng', 'Thẩm Vấn', 'Tòa'"
      ),
    query: z.string().default("").describe("Từ khóa tìm kiếm theo tên file hoặc chủ đề"),
    limit: z.number().default(50).describe("Số lượng kết quả tối đa"),
  },
  async ({ category, topic, query, limit }) =>
    jsonResult(listMediaAssets({ category, topic, query, limit }))
);

// 5. Update Overlay Slot
server.tool(
  "remotion_update_overlay_slot",
  "Chỉnh sửa một B-roll video hoặc ảnh vụ án trên Tầng 2/3/4 (đổi thời gian startSec/endSec, trackIndex 2|3|4, thay nguồn media src, scale, rotationDeg, opacity, kenBurns, zoomStart/zoomEnd, documentHighlights, evidenceCallout, transitionFrames hoặc bật/tắt enabled). Tự động xóa metadata highlight/reticle/depth cũ khi đổi src.",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    slotOrId: z
      .union([z.number(), z.string()])
      .describe("Số thứ tự slot (VD: 1, 2, 3) hoặc chuỗi ID (VD: 'slot-001')"),
    startSec: z.number().optional(),
    endSec: z.number().optional(),
    src: z.string().optional().describe("Đường dẫn file mới hoặc media/..."),
    type: z.enum(["IMAGE", "VIDEO"]).optional(),
    trackIndex: z
      .number()
      .int()
      .min(2)
      .max(4)
      .optional()
      .describe("2 = Tầng 2 Video Mở Đầu (<150s), 3 = Tầng 3 Ảnh Vụ Án, 4 = Tầng 4 B-Roll (>=150s)"),
    label: z.string().optional(),
    trimBeforeSec: z.number().optional(),
    scale: z.number().optional(),
    rotationDeg: z.number().optional(),
    opacity: z.number().optional(),
    kenBurns: z
      .enum(["none", "zoom-in", "zoom-out", "pan-left", "pan-right"])
      .optional(),
    zoomStart: z.number().optional(),
    zoomEnd: z.number().optional(),
    focalOrigin: z.string().nullable().optional(),
    evidenceCallout: McpEvidenceCalloutSchema.nullable().optional(),
    documentHighlights: z
      .array(McpDocumentHighlightBoxSchema)
      .nullable()
      .optional(),
    colorGrade: McpColorGradeSchema.nullable().optional(),
    transitionFrames: z.number().optional(),
    transitionPreset: z
      .enum([
        "none",
        "evidence-flashbulb",
        "act-optical-dissolve",
        "crime-shutter",
      ])
      .optional(),
    transitionDurationFrames: z.number().optional(),
    depthMapSrc: z.string().nullable().optional(),
    parallaxIntensity: z.number().optional(),
    enableMicroDof: z.boolean().optional(),
    reticlePlane: z.enum(["foreground", "background"]).optional(),
    enabled: z.boolean().optional(),
    dryRun: z.boolean().optional(),
  },
  async ({ compositionId, slotOrId, ...patch }) => {
    const cleanPatch = Object.fromEntries(
      Object.entries(patch).filter(([, v]) => v !== undefined)
    );
    return jsonResult({
      status: "updated",
      dryRun: Boolean(cleanPatch.dryRun),
      slot: updateOverlaySlot(compositionId, slotOrId, cleanPatch),
    });
  }
);

// 5b. OpenCLIP Top-6 Alternatives & 1-Click B-Roll Slot Swap
server.tool(
  "remotion_swap_broll_slot",
  "Lấy danh sách Top-6 video B-Roll thay thế được xếp hạng ngữ nghĩa OpenCLIP + CCT Kelvin (action='list_alternatives') hoặc tráo nóng B-Roll/ảnh cho 1 slot (action='swap'), tự động dọn sạch documentHighlights/evidenceCallout/depthMapSrc cũ, kiểm tra độ dài vật lý, chống trùng lặp clip trong tập và đồng bộ overlay_manifest.json + HMR :3000.",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    action: z.enum(["list_alternatives", "swap"]).default("list_alternatives"),
    slotOrId: z
      .union([z.number(), z.string()])
      .describe("Số thứ tự slot (VD: 218) hoặc chuỗi ID (VD: 'slot-218')"),
    newSrc: z
      .string()
      .optional()
      .describe("Đường dẫn B-Roll/media thay thế (bắt buộc khi action='swap')"),
    trimBeforeSec: z.number().default(0),
    label: z.string().optional(),
    limit: z.number().int().min(1).max(12).default(6),
    dryRun: z.boolean().optional(),
  },
  async ({
    compositionId,
    action,
    slotOrId,
    newSrc,
    trimBeforeSec,
    label,
    limit,
    dryRun,
  }) => {
    if (action === "swap") {
      return jsonResult(
        swapBrollSlot(compositionId, {
          slotOrId,
          newSrc,
          trimBeforeSec,
          label,
          dryRun: Boolean(dryRun),
        })
      );
    }
    return jsonResult(getSlotAlternatives(compositionId, slotOrId, { limit }));
  }
);

// 6. Add Overlay Slot
server.tool(
  "remotion_add_overlay_slot",
  "Thêm mới một B-roll video hoặc ảnh vụ án vào đúng Tầng 2/3/4 tại khoảng thời gian [startSec, endSec]. Tự động gán Tầng chuẩn CapCut V4, bảo toàn documentHighlights/evidenceCallout cho ảnh tài liệu và cắt slot cũ bị đè nếu resolveOverlap=true.",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    startSec: z.number().describe("Thời điểm bắt đầu (giây)"),
    endSec: z.number().describe("Thời điểm kết thúc (giây)"),
    src: z
      .string()
      .describe("Đường dẫn media (VD: 'media/episodes/S13E01/...' hoặc đường dẫn tuyệt đối)"),
    type: z.enum(["IMAGE", "VIDEO"]).optional(),
    trackIndex: z
      .number()
      .int()
      .min(2)
      .max(4)
      .optional()
      .describe("Tùy chọn: 2 = Tầng 2 Video Mở Đầu, 3 = Tầng 3 Ảnh, 4 = Tầng 4 B-Roll"),
    label: z.string().optional(),
    trimBeforeSec: z.number().default(0),
    scale: z.number().default(1.0),
    rotationDeg: z.number().default(0.0),
    opacity: z.number().default(1.0),
    kenBurns: z
      .enum(["none", "zoom-in", "zoom-out", "pan-left", "pan-right"])
      .default("none"),
    zoomStart: z.number().optional(),
    zoomEnd: z.number().optional(),
    focalOrigin: z.string().optional(),
    evidenceCallout: McpEvidenceCalloutSchema.optional(),
    documentHighlights: z.array(McpDocumentHighlightBoxSchema).optional(),
    depthMapSrc: z.string().optional(),
    parallaxIntensity: z.number().optional(),
    enableMicroDof: z.boolean().optional(),
    reticlePlane: z.enum(["foreground", "background"]).optional(),
    colorGrade: McpColorGradeSchema.optional(),
    transitionFrames: z.number().default(0),
    transitionPreset: z
      .enum([
        "none",
        "evidence-flashbulb",
        "act-optical-dissolve",
        "crime-shutter",
      ])
      .optional(),
    transitionDurationFrames: z.number().optional(),
    resolveOverlap: z.boolean().default(true),
    dryRun: z.boolean().optional(),
  },
  async ({ compositionId, ...slotSpec }) =>
    jsonResult({
      status: "added",
      dryRun: Boolean(slotSpec.dryRun),
      slot: addOverlaySlot(compositionId, slotSpec),
    })
);

// 6b. Open or Inspect Witness Cutaway Gaps on Track V1
server.tool(
  "remotion_witness_gaps",
  "Liệt kê (action='list') hoặc mở/nới rộng khoảng hở nhân chứng nói (action='open') trên Tầng 1 (Track V1), tự động dịch các thẻ HUD/map/waveform ra khỏi vùng #W và làm mới waveformBins.",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    action: z.enum(["list", "open"]).default("list"),
    startSec: z.number().optional().describe("Giây bắt đầu mở khoảng hở nhân chứng (khi action='open')"),
    endSec: z.number().optional().describe("Giây kết thúc mở khoảng hở nhân chứng (khi action='open')"),
    minRemainingSec: z.number().default(1.0),
    dryRun: z.boolean().optional(),
  },
  async ({ compositionId, action, startSec, endSec, minRemainingSec, dryRun }) => {
    if (action === "open") {
      return jsonResult(
        openWitnessGap(compositionId, {
          startSec,
          endSec,
          minRemainingSec,
          dryRun: Boolean(dryRun),
        })
      );
    }
    return jsonResult(listWitnessGaps(compositionId));
  }
);

// 6c. Interactive Edge Trim (Overlay Clip or Witness Cutaway Gap)
server.tool(
  "remotion_trim_timeline_edge",
  "Kéo chỉnh chính xác biên đầu (start) hoặc biên cuối (end) của một clip Tầng 2/3/4 (targetType='overlay') hoặc khoảng hở nhân chứng #W (targetType='witness_gap') khớp lưới 1/30s frame, tự động dịch HUD/map/waveform tránh #W và làm mới waveformBins.",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    targetType: z.enum(["overlay", "witness_gap"]).default("overlay"),
    idOrIndex: z.union([z.number(), z.string()]),
    edge: z.enum(["start", "end"]),
    newTimeSec: z.number(),
    minClipSec: z.number().default(0.4),
    dryRun: z.boolean().optional(),
  },
  async ({
    compositionId,
    targetType,
    idOrIndex,
    edge,
    newTimeSec,
    minClipSec,
    dryRun,
  }) =>
    jsonResult(
      trimTimelineEdge(compositionId, {
        targetType,
        idOrIndex,
        edge,
        newTimeSec,
        minClipSec,
        dryRun: Boolean(dryRun),
      })
    )
);

// 6d. Audio Waveform Peaks & Rebuild Pre-Render Draft Token
server.tool(
  "remotion_prerender_draft_tools",
  "Trích xuất biên độ sóng âm 2400 cột (action='waveform') hoặc chạy lại build-prerender-draft làm mới cryptographic approval_token sau khi kéo chỉnh timeline (action='rebuild_draft').",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    action: z.enum(["waveform", "rebuild_draft"]).default("rebuild_draft"),
    bins: z.number().int().min(64).max(8000).default(2400),
  },
  async ({ compositionId, action, bins }) => {
    if (action === "waveform") {
      return jsonResult(getAudioWaveformPeaks(compositionId, { bins }));
    }
    return jsonResult(await rebuildPreRenderDraft(compositionId));
  }
);

// 7. Delete Overlay Slot
server.tool(
  "remotion_delete_overlay_slot",
  "Xóa một overlay slot khỏi Tầng 2/3/4 theo số thứ tự slot hoặc ID.",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    slotOrId: z.union([z.number(), z.string()]),
    dryRun: z.boolean().optional(),
  },
  async ({ compositionId, slotOrId, dryRun }) =>
    jsonResult(deleteOverlaySlot(compositionId, slotOrId, { dryRun: Boolean(dryRun) }))
);

// 8. Upsert Text / Lower-Third / Forensic HUD / Map / Waveform Layer
server.tool(
  "remotion_upsert_text_layer",
  "Thêm mới hoặc cập nhật lớp chữ / thẻ Forensic HUD / Crime-Scene Map / Forensic Waveform / Quote Callout trên tầng Text / HUD — Thẻ Thông Tin (bảo toàn mapMeta & waveformBins).",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    id: z.string().optional().describe("ID của text layer (để cập nhật lại sau này)"),
    badge: z.string().nullable().optional().describe("Nhãn phía trên thẻ (VD: 'FORENSIC HUD #01')"),
    text: z.string().optional().describe("Nội dung dòng chữ chính"),
    subtext: z.string().optional().describe("Dòng chữ phụ bên dưới (tùy chọn)"),
    lines: z
      .array(z.string())
      .nullable()
      .optional()
      .describe("Các dòng bullet chi tiết cho thẻ forensic-hud"),
    startSec: z.number().optional().describe("Giây bắt đầu hiển thị"),
    endSec: z.number().optional().describe("Giây kết thúc hiển thị"),
    position: z
      .enum([
        "top-left",
        "top-right",
        "bottom-left",
        "bottom-center",
        "bottom-right",
        "center",
      ])
      .optional(),
    stylePreset: McpTextStylePresetEnum.optional(),
    actNumber: z.number().nullable().optional(),
    actProgress: z.number().nullable().optional(),
    ocrVerifiedClean: z.boolean().optional(),
    mapMeta: McpMapMetaSchema.nullable().optional(),
    waveformBins: z
      .array(z.number().min(0).max(1))
      .min(8)
      .max(256)
      .nullable()
      .optional(),
    fontSize: z.number().optional(),
    color: z.string().optional(),
    backgroundColor: z.string().optional(),
    opacity: z.number().optional(),
    enabled: z.boolean().optional(),
    dryRun: z.boolean().optional(),
  },
  async ({ compositionId, ...textSpec }) => {
    const cleanSpec = Object.fromEntries(
      Object.entries(textSpec).filter(([, v]) => v !== undefined)
    );
    return jsonResult({
      status: "upserted",
      dryRun: Boolean(cleanSpec.dryRun),
      textLayer: upsertTextLayer(compositionId, cleanSpec),
    });
  }
);

// 9. Delete Text Layer
server.tool(
  "remotion_delete_text_layer",
  "Xóa một text layer khỏi Track T1 theo ID.",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    textId: z.string(),
    dryRun: z.boolean().optional(),
  },
  async ({ compositionId, textId, dryRun }) =>
    jsonResult(deleteTextLayer(compositionId, textId, { dryRun: Boolean(dryRun) }))
);

// 9a. Manage Interactive HUD / Overlay / Reticle / Highlight Overrides
server.tool(
  "remotion_manage_overrides",
  "Đọc (action='get'), thêm/cập nhật (action='upsert'), hoặc xóa (action='delete') các tinh chỉnh vị trí/tỷ lệ/nội dung (overrides[]) cho HUD/map/waveform/chyron (targetType='text'), B-Roll/ảnh (targetType='overlay'), khung bằng chứng (targetType='reticle'), hoặc bút dạ quang tài liệu (targetType='highlight'), tùy chọn làm mới approval_token (rebuildDraft=true).",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    action: z.enum(["get", "upsert", "delete"]).default("get"),
    targetType: McpOverrideTargetTypeEnum.optional(),
    targetId: z
      .string()
      .optional()
      .describe("ID của text layer ('v62-map-01'), slot ID ('slot-086') hoặc số slot ('86')"),
    offsetX: z.number().min(-960).max(960).optional(),
    offsetY: z.number().min(-540).max(540).optional(),
    scale: z.number().min(0.25).max(3.0).optional(),
    text: z.string().nullable().optional(),
    subtext: z.string().nullable().optional(),
    badge: z.string().nullable().optional(),
    enabled: z.boolean().nullable().optional(),
    overrides: z
      .array(
        z.object({
          targetType: McpOverrideTargetTypeEnum.optional(),
          targetId: z.string(),
          offsetX: z.number().min(-960).max(960).optional(),
          offsetY: z.number().min(-540).max(540).optional(),
          scale: z.number().min(0.25).max(3.0).optional(),
          text: z.string().nullable().optional(),
          subtext: z.string().nullable().optional(),
          badge: z.string().nullable().optional(),
          enabled: z.boolean().nullable().optional(),
        })
      )
      .optional(),
    merge: z.boolean().default(true),
    clearAll: z.boolean().default(false),
    rebuildDraft: z.boolean().default(false),
    dryRun: z.boolean().optional(),
  },
  async ({
    compositionId,
    action,
    targetType,
    targetId,
    offsetX,
    offsetY,
    scale,
    text,
    subtext,
    badge,
    enabled,
    overrides,
    merge,
    clearAll,
    rebuildDraft,
    dryRun,
  }) => {
    if (action === "get") {
      return jsonResult(getTimelineOverrides(compositionId));
    }
    if (action === "delete") {
      return jsonResult(
        await deleteTimelineOverride(compositionId, targetType ?? null, targetId ?? null, {
          clearAll,
          rebuildDraft,
          dryRun: Boolean(dryRun),
        })
      );
    }
    const payload = Array.isArray(overrides)
      ? { overrides, merge, rebuildDraft, dryRun: Boolean(dryRun) }
      : {
          targetType,
          targetId,
          offsetX,
          offsetY,
          scale,
          text,
          subtext,
          badge,
          enabled,
          merge,
          rebuildDraft,
          dryRun: Boolean(dryRun),
        };
    return jsonResult(await upsertTimelineOverrides(compositionId, payload));
  }
);

// 9b. Selective Segment AI Vocal Isolation (Remove Music, Keep 100% Lip-Sync Voice)
server.tool(
  "remotion_isolate_vocals_in_segments",
  "Tách bỏ 100% nhạc nền bản quyền CHỈ ở những khoảng thời gian chỉ định [startSec, endSec] bằng mô hình AI UVR5 Kim_Vocal_2.onnx (GPU RTX 2060 DirectML) và giữ nguyên 100% giọng nói khớp khẩu hình (0.00ms drift). Các đoạn ngoài khoảng chỉ định giữ nguyên âm thanh gốc.",
  {
    compositionId: z.string().default("ForensicFiles-Ep1-Full21m"),
    segments: z
      .array(
        z.object({
          id: z.string().optional(),
          startSec: z.number().describe("Giây bắt đầu tách nhạc nền"),
          endSec: z.number().describe("Giây kết thúc tách nhạc nền"),
          volume: z
            .number()
            .default(1.0)
            .describe("Âm lượng giọng nói sau khi tách nhạc"),
          originalDuckLevel: z
            .number()
            .default(0.0)
            .describe("Mức giữ âm thanh gốc (0.0 = tắt sạch nhạc bản quyền 100%)"),
          bgmAudioSrc: z
            .string()
            .default("")
            .describe("Tùy chọn: chèn nhạc nền ambient không bản quyền lót nhẹ bên dưới"),
          bgmVolume: z.number().default(0.15),
          label: z.string().optional(),
        })
      )
      .describe("Danh sách các khoảng thời gian cần xóa nhạc nền & giữ giọng nói"),
    denoise: z
      .boolean()
      .default(true)
      .describe("Khử nhiễu nền bằng UVR5 phase-inversion"),
  },
  async ({ compositionId, segments, denoise }) =>
    jsonResult(
      await isolateVocalsInSegments(compositionId, { segments, denoise })
    )
);

// 9c. Remove Vocal Isolation Segment (Restore Original Audio)
server.tool(
  "remotion_remove_vocal_isolation_segment",
  "Xóa thiết lập tách nhạc ở một đoạn theo segmentId (hoặc truyền 'all' để khôi phục 100% âm thanh gốc cho toàn bộ video).",
  {
    compositionId: z.string().default("ForensicFiles-Ep1-Full21m"),
    segmentIdOrAll: z
      .string()
      .describe("ID của đoạn tách nhạc (VD: 'vocal-0p00s-15p00s') hoặc 'all'"),
  },
  async ({ compositionId, segmentIdOrAll }) =>
    jsonResult(removeVocalIsolationSegment(compositionId, segmentIdOrAll))
);

// 10. Update Main Track & Global Effects
server.tool(
  "remotion_set_main_track_and_effects",
  "Cập nhật Tầng 1 Track V1 (video tập gốc, audioSrc âm thanh đã master, điểm cắt trimBeforeSec, volume, tốc độ, ảnh nền tĩnh Part 2) và hiệu ứng tổng thể (brightness, contrast, saturation, vignetteIntensity, filmGrainIntensity, globalZoom, globalTiltDeg).",
  {
    compositionId: z.string().default("ForensicFiles-S13E01"),
    durationSec: z.number().optional(),
    videoSrc: z.string().optional(),
    audioSrc: z.string().optional(),
    trimBeforeSec: z.number().optional(),
    part1DurationSec: z.number().optional(),
    volume: z.number().optional(),
    playbackRate: z.number().optional(),
    tailImageSrc: z.string().optional(),
    brightness: z.number().optional(),
    contrast: z.number().optional(),
    saturation: z.number().optional(),
    vignetteIntensity: z.number().optional(),
    filmGrainIntensity: z.number().optional(),
    globalZoom: z.number().optional(),
    globalTiltDeg: z.number().optional(),
    showDebugHud: z.boolean().optional(),
  },
  async ({
    compositionId,
    durationSec,
    videoSrc,
    audioSrc,
    trimBeforeSec,
    part1DurationSec,
    volume,
    playbackRate,
    tailImageSrc,
    brightness,
    contrast,
    saturation,
    vignetteIntensity,
    filmGrainIntensity,
    globalZoom,
    globalTiltDeg,
    showDebugHud,
  }) => {
    const mainTrack = Object.fromEntries(
      Object.entries({
        videoSrc,
        audioSrc,
        trimBeforeSec,
        part1DurationSec,
        volume,
        playbackRate,
        tailImageSrc,
      }).filter(([, v]) => v !== undefined)
    );
    const globalEffects = Object.fromEntries(
      Object.entries({
        brightness,
        contrast,
        saturation,
        vignetteIntensity,
        filmGrainIntensity,
        globalZoom,
        globalTiltDeg,
        showDebugHud,
      }).filter(([, v]) => v !== undefined)
    );
    return jsonResult(
      updateMainTrackAndEffects(compositionId, {
        durationSec: durationSec ?? null,
        mainTrack: Object.keys(mainTrack).length ? mainTrack : null,
        globalEffects: Object.keys(globalEffects).length ? globalEffects : null,
      })
    );
  }
);

// 11. Render Still Frame Preview
server.tool(
  "remotion_render_still_preview",
  "Render nhanh 1 khung hình 1920x1080 (JPG/PNG) tại giây timeSec qua REST HTTP daemon (:3123) để bảo vệ MCP stdio khỏi Webpack bundling logs.",
  {
    compositionId: z.string().default("ForensicFiles-Ep1-Full21m"),
    timeSec: z.number().default(5.0).describe("Thời điểm cần chụp frame (giây)"),
    outputFilename: z.string().optional(),
    imageFormat: z.enum(["jpeg", "png"]).default("jpeg"),
    showDebugHud: z
      .boolean()
      .default(false)
      .describe("Hiển thị thanh thông tin timecode & slot đang active trên ảnh"),
  },
  async (args) => {
    await ensureMediaApiRunning();
    const res = await fetch("http://127.0.0.1:3123/api/render/still", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(args),
    });
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`Render still failed (${res.status}): ${errText}`);
    }
    return jsonResult(await res.json());
  }
);

// 12. Render Video Segment or Gated Full Composition
server.tool(
  "remotion_render_video",
  "Render xuất file MP4 (H.264/AAC 1080p @ 30fps) cho một đoạn trích (startSec..endSec) hoặc toàn bộ Composition qua REST HTTP daemon (:3123). LƯU Ý: Render toàn bộ tập ForensicFiles-SxxExx BẮT BUỘC truyền `approveDraft` (16-char SHA-256 token) và sẽ định tuyến về bộ render chuẩn `scripts/render_remotion_episode.py` (NVENC CQ18, timescale=15360, fail-fast verification).",
  {
    compositionId: z.string().default("ForensicFiles-Ep1-Full21m"),
    startSec: z.number().default(0).describe("Giây bắt đầu render"),
    endSec: z
      .number()
      .optional()
      .describe("Giây kết thúc render (bỏ trống nếu muốn xuất toàn bộ video — yêu cầu approveDraft)"),
    outputFilename: z.string().optional(),
    videoBitrate: z.string().default("6000k").describe("Bitrate video NVENC (mặc định 6000k)"),
    approveDraft: z
      .string()
      .optional()
      .describe("Bắt buộc khi render toàn bộ tập ForensicFiles-SxxExx: 16-char SHA-256 approval_token"),
    turbo: z.boolean().default(false).describe("Bật V6.5 Turbo khi render toàn tập"),
    async: z.boolean().default(false).describe("Chạy bất đồng bộ trả về jobId"),
  },
  async ({ compositionId, startSec, endSec, outputFilename, videoBitrate, approveDraft, turbo, async: isAsync }) => {
    await ensureMediaApiRunning();
    const res = await fetch("http://127.0.0.1:3123/api/render/video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        compositionId,
        startSec,
        endSec: endSec ?? null,
        outputFilename: outputFilename ?? null,
        hardwareAcceleration: "if-possible",
        videoBitrate: videoBitrate || "6000k",
        approveDraft: approveDraft ?? null,
        turbo: Boolean(turbo),
        async: isAsync ?? false,
      }),
    });
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`Render video failed (${res.status}): ${errText}`);
    }
    return jsonResult(await res.json());
  }
);

// 13. Control Live Remotion Studio & REST API Daemons + Reset Timelines
server.tool(
  "remotion_studio_control",
  "Khởi động (start), dừng (stop/stop_api), khởi động lại nóng REST API (restart_api) hoặc toàn bộ hệ thống (restart), kiểm tra trạng thái (status) của Remotion Studio (http://localhost:3000) & REST API (http://127.0.0.1:3123), hoặc khôi phục timeline mẫu (reset_timelines).",
  {
    action: z
      .enum([
        "status",
        "start",
        "stop",
        "stop_api",
        "restart_api",
        "restart",
        "reset_timelines",
      ])
      .default("status"),
    compositionId: z
      .string()
      .optional()
      .describe("Chỉ dùng khi action='reset_timelines' nếu muốn reset 1 composition"),
  },
  async ({ action, compositionId }) => {
    if (action === "reset_timelines") {
      const rebuilt = buildAllTimelines({
        targetCompositionId: compositionId || null,
      });
      return jsonResult({ status: "rebuilt", timelines: rebuilt });
    }
    return jsonResult(await controlStudioAndApi({ action }));
  }
);

async function main() {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch((err) => {
  process.stderr.write(`Remotion MCP Server fatal error: ${err?.stack || err}\n`);
  process.exit(1);
});
