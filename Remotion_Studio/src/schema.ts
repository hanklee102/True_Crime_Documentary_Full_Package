import { z } from "zod";

export const TailAudioSegmentSchema = z.object({
  id: z.string(),
  audioSrc: z.string(),
  startSec: z.number(),
  durationSec: z.number(),
  trimBeforeSec: z.number().default(0),
  volume: z.number().default(1.0),
});

export const VocalIsolationSegmentSchema = z.object({
  id: z.string(),
  startSec: z.number(),
  endSec: z.number(),
  vocalAudioSrc: z.string(),
  volume: z.number().default(1.0),
  originalDuckLevel: z.number().default(0.0),
  bgmAudioSrc: z.string().default(""),
  bgmVolume: z.number().default(0.15),
  label: z.string().default(""),
  modelUsed: z.string().default("UVR-MDX-NET-Kim_Vocal_2"),
  enabled: z.boolean().default(true),
});

export const EvidenceCalloutSchema = z
  .object({
    cx: z.number(),
    cy: z.number(),
    w: z.number(),
    h: z.number(),
    label: z.string().optional(),
    confidence: z.number().optional(),
  })
  .passthrough();

export const DocumentHighlightBoxSchema = z
  .object({
    x: z.number(),
    y: z.number(),
    w: z.number(),
    h: z.number(),
    rotDeg: z.number().default(0),
    color: z.string().default("rgba(250, 204, 21, 0.58)"),
    underlineColor: z.string().default("#F43F5E"),
    label: z.string().optional(),
    delayFrac: z.number().default(0.08),
  })
  .passthrough();

export const MapMetaSchema = z
  .object({
    originLabel: z.string().default("PRIMARY CRIME SCENE"),
    destLabel: z.string().optional(),
    coords: z.string().optional(),
    distanceLabel: z.string().optional(),
    corridorLabel: z.string().optional(),
    sectorTitle: z.string().optional(),
    showRoute: z.boolean().default(false),
    mapVariant: z
      .enum(["legacy_s13e01", "perimeter_sector", "route_corridor"])
      .optional(),
    waterPaths: z.array(z.string()).optional(),
    roadPaths: z.array(z.string()).optional(),
    secondaryPaths: z.array(z.string()).optional(),
    bridgeLine: z
      .tuple([z.number(), z.number(), z.number(), z.number()])
      .nullable()
      .optional(),
    originXY: z.tuple([z.number(), z.number()]).optional(),
    destXY: z.tuple([z.number(), z.number()]).optional(),
    routePath: z.string().optional(),
    perimeterRadius: z.number().optional(),
  })
  .passthrough();

export const WitnessWindowMetaSchema = z
  .object({
    id: z.string().optional(),
    startSec: z.number(),
    endSec: z.number(),
    emotionHold: z.boolean().optional(),
    emotionScore: z.number().optional(),
    emotionLabel: z.string().optional(),
    speaker: z.string().optional(),
    hasBakedChyron: z.boolean().optional(),
    bakedChyronText: z.string().optional(),
    isFirstAppearance: z.boolean().optional(),
    needsVectorChyron: z.boolean().optional(),
  })
  .passthrough();

export const ColorGradeSchema = z
  .object({
    brightness: z.number().min(1.0).max(1.25).default(1.0),
    contrast: z.number().default(1.0),
    saturate: z.number().default(1.0),
    sepia: z.number().default(0.0),
    hueRotateDeg: z.number().default(0.0),
    cctPreset: z.string().optional(),
  })
  .passthrough();

export const OverlaySlotSchema = z
  .object({
    slot: z.number(),
    id: z.string(),
    startSec: z.number(),
    endSec: z.number(),
    type: z.enum(["IMAGE", "VIDEO"]),
    src: z.string(),
    sourceMethod: z.string().default("B-Roll"),
    label: z.string().default(""),
    trimBeforeSec: z.number().default(0),
    scale: z.number().default(1.0),
    rotationDeg: z.number().default(0.0),
    opacity: z.number().default(1.0),
    kenBurns: z
      .enum(["none", "zoom-in", "zoom-out", "pan-left", "pan-right"])
      .default("none"),
    zoomStart: z.number().optional(),
    zoomEnd: z.number().optional(),
    panXStart: z.number().optional(),
    panXEnd: z.number().optional(),
    panYStart: z.number().optional(),
    panYEnd: z.number().optional(),
    focalOrigin: z.string().optional(),
    evidenceCallout: EvidenceCalloutSchema.optional(),
    documentHighlights: z.array(DocumentHighlightBoxSchema).optional(),
    emotionHold: z.boolean().optional(),
    transitionFrames: z.number().default(0),
    transitionPreset: z
      .enum([
        "none",
        "evidence-flashbulb",
        "act-optical-dissolve",
        "crime-shutter",
      ])
      .default("none"),
    transitionDurationFrames: z.number().default(0),
    depthMapSrc: z.string().optional(),
    parallaxIntensity: z.number().default(0.32),
    enableMicroDof: z.boolean().default(false),
    reticlePlane: z.enum(["foreground", "background"]).default("foreground"),
    colorGrade: ColorGradeSchema.optional(),
    trackIndex: z.number().default(2),
    enabled: z.boolean().default(true),
  })
  .passthrough();

export const TextLayerSchema = z
  .object({
    id: z.string(),
    text: z.string(),
    subtext: z.string().default(""),
    badge: z.string().optional(),
    lines: z.array(z.string()).optional(),
    startSec: z.number(),
    endSec: z.number(),
    position: z
      .enum([
        "top-left",
        "top-right",
        "bottom-left",
        "bottom-center",
        "bottom-right",
        "center",
      ])
      .default("bottom-left"),
    stylePreset: z
      .enum([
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
      ])
      .default("forensic-lower-third"),
    actNumber: z.number().optional(),
    actProgress: z.number().optional(),
    ocrVerifiedClean: z.boolean().optional(),
    mapMeta: MapMetaSchema.optional(),
    waveformBins: z.array(z.number()).optional(),
    fontSize: z.number().default(34),
    color: z.string().default("#FFFFFF"),
    backgroundColor: z.string().default("rgba(8, 14, 26, 0.92)"),
    opacity: z.number().default(1.0),
    enabled: z.boolean().default(true),
  })
  .passthrough();

export const TimelineOverrideSchema = z
  .object({
    targetType: z.enum(["text", "overlay", "reticle", "highlight"]),
    targetId: z.string(),
    offsetX: z.number().min(-960).max(960).default(0),
    offsetY: z.number().min(-540).max(540).default(0),
    scale: z.number().min(0.25).max(3.0).default(1.0),
    text: z.string().optional(),
    subtext: z.string().optional(),
    badge: z.string().optional(),
    enabled: z.boolean().optional(),
    updatedAt: z.string().optional(),
  })
  .passthrough();

export const MainTrackSchema = z.object({
  videoSrc: z.string(),
  audioSrc: z.string().optional(),
  trimBeforeSec: z.number().default(5.383),
  part1DurationSec: z.number().default(1260.0),
  volume: z.number().default(1.0),
  playbackRate: z.number().default(1.0),
  scale: z.number().default(1.0),
  transX: z.number().default(0),
  transY: z.number().default(0),
  rotationDeg: z.number().default(0.0),
  tailImageSrc: z
    .string()
    .default("media/templates/static_tail_skyscraper.jpg"),
  tailAudioSegments: z.array(TailAudioSegmentSchema).default([]),
});

export const GlobalEffectsSchema = z.object({
  brightness: z.number().default(1.0),
  contrast: z.number().default(1.0),
  saturation: z.number().default(1.0),
  vignetteIntensity: z.number().default(0.0),
  filmGrainIntensity: z.number().default(0.024),
  globalZoom: z.number().default(1.0),
  globalTiltDeg: z.number().default(0.0),
  showDebugHud: z.boolean().default(false),
});

export const ForensicTimelineSchema = z
  .object({
    compositionId: z.string(),
    title: z.string(),
    fps: z.number().default(30),
    width: z.number().default(1920),
    height: z.number().default(1080),
    durationSec: z.number(),
    timelineFile: z.string(),
    updatedAt: z.string().optional(),
    mainTrack: MainTrackSchema,
    vocalIsolationSegments: z.array(VocalIsolationSegmentSchema).default([]),
    overlays: z.array(OverlaySlotSchema).default([]),
    textLayers: z.array(TextLayerSchema).default([]),
    overrides: z.array(TimelineOverrideSchema).default([]),
    witnessWindows: z.array(WitnessWindowMetaSchema).optional(),
    narrativeTensionCurve: z.array(z.number()).optional(),
    skipInternalAudio: z.boolean().optional(),
    disableV1Culling: z.boolean().optional(),
    globalEffects: GlobalEffectsSchema.default({
      brightness: 1.0,
      contrast: 1.0,
      saturation: 1.0,
      vignetteIntensity: 0.0,
      filmGrainIntensity: 0.024,
      globalZoom: 1.0,
      globalTiltDeg: 0.0,
      showDebugHud: false,
    }),
  })
  .passthrough();

export type TailAudioSegment = z.infer<typeof TailAudioSegmentSchema>;
export type VocalIsolationSegment = z.infer<typeof VocalIsolationSegmentSchema>;
export type EvidenceCallout = z.infer<typeof EvidenceCalloutSchema>;
export type DocumentHighlightBox = z.infer<typeof DocumentHighlightBoxSchema>;
export type MapMeta = z.infer<typeof MapMetaSchema>;
export type WitnessWindowMeta = z.infer<typeof WitnessWindowMetaSchema>;
export type ColorGrade = z.infer<typeof ColorGradeSchema>;
export type OverlaySlot = z.infer<typeof OverlaySlotSchema>;
export type TextLayer = z.infer<typeof TextLayerSchema>;
export type TimelineOverride = z.infer<typeof TimelineOverrideSchema>;
export type MainTrack = z.infer<typeof MainTrackSchema>;
export type GlobalEffects = z.infer<typeof GlobalEffectsSchema>;
export type ForensicTimelineProps = z.infer<typeof ForensicTimelineSchema>;
