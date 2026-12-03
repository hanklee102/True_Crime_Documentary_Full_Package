import React, { useCallback, useMemo } from "react";
import {
  Audio,
  Easing,
  Img,
  OffthreadVideo,
  Sequence,
  Series,
  getRemotionEnvironment,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  ACCENT_AMBER,
  ACCENT_AMBER_BORDER,
  ACCENT_CYAN,
  ACCENT_ROSE_AA,
  ACCENT_ROSE_BADGE_BG,
  ACCENT_ROSE_BORDER,
  FORENSIC_ENTER_EASE,
  FORENSIC_EXIT_EASE,
  FORENSIC_LINE_STAGGER_FRAMES,
  FORENSIC_TYPOGRAPHY,
  PILL_BG_DARK,
  PILL_BG_ELEVATED,
  TEXT_PRIMARY,
  TEXT_SECONDARY,
  TEXT_SUB,
  computeStaggeredEnvelope,
  ensureWcagPillBg,
  fitChyronText,
  getStaticNoiseTileDataUri,
  interpolatePerceptualScale,
  useForensicFontsReady,
} from "./forensicTheme";
import {
  ColorGrade,
  DocumentHighlightBox,
  EvidenceCallout,
  ForensicTimelineProps,
  OverlaySlot,
  TextLayer,
  TimelineOverride,
  VocalIsolationSegment,
} from "./schema";

export const MEDIA_SERVER_ORIGIN = "http://127.0.0.1:3123";

const encodeMediaRoute = (parts: string[]): string =>
  `${MEDIA_SERVER_ORIGIN}/${parts
    .filter(Boolean)
    .map((seg) => encodeURIComponent(seg))
    .join("/")}?cf=h264v1`;

export const resolveMediaUrl = (src: string): string => {
  if (!src) return "";
  if (src.startsWith("http://") || src.startsWith("https://")) {
    return src;
  }
  const clean = src
    .replace(/\\/g, "/")
    .replace(
      /^[a-zA-Z]:\/(?:[^/]*\/)*True_Crime_Documentary_Full_Package\//i,
      ""
    )
    .replace(/^[a-zA-Z]:\//, "")
    .replace(/^\/+/, "");

  if (clean.startsWith("Forensic_Files_iOS27_App/downloads/")) {
    const rel = clean.slice("Forensic_Files_iOS27_App/downloads/".length);
    return encodeMediaRoute(["media", "downloads", ...rel.split("/")]);
  }
  if (clean.startsWith("Forensic_Files_iOS27_App/assets/broll_cache/")) {
    const rel = clean.slice(
      "Forensic_Files_iOS27_App/assets/broll_cache/".length
    );
    return encodeMediaRoute(["media", "broll_cache", ...rel.split("/")]);
  }
  if (clean.startsWith("Forensic_Files_iOS27_App/assets/templates/")) {
    const rel = clean.slice(
      "Forensic_Files_iOS27_App/assets/templates/".length
    );
    return encodeMediaRoute(["media", "templates", ...rel.split("/")]);
  }
  if (clean.startsWith("Forensic_Files_iOS27_App/assets/storyblocks_pack/")) {
    const rel = clean.slice(
      "Forensic_Files_iOS27_App/assets/storyblocks_pack/".length
    );
    return encodeMediaRoute(["media", "storyblocks_pack", ...rel.split("/")]);
  }
  if (clean.startsWith("Video_Vu_An/")) {
    const rel = clean.slice("Video_Vu_An/".length);
    return encodeMediaRoute(["media", "video_vu_an", ...rel.split("/")]);
  }
  if (clean.startsWith("episodes/")) {
    const rel = clean.slice("episodes/".length);
    return encodeMediaRoute(["media", "episodes", ...rel.split("/")]);
  }
  if (clean.startsWith("media/")) {
    return encodeMediaRoute(clean.split("/"));
  }
  return staticFile(clean);
};

const secToFrames = (sec: number, fps: number): number =>
  Math.max(0, Math.round(sec * fps));

const FULL_LAYER_BOX: React.CSSProperties = {
  position: "absolute",
  top: 0,
  right: 0,
  bottom: 0,
  left: 0,
  width: "100%",
  height: "100%",
};

export const computeOverlayVisualZIndex = (
  item: OverlaySlot,
  chronoRank: number
): number => {
  if (item.startSec < 25.0) {
    // Stage-1 chronological beat-synced transitions: incoming cut always fades IN above outgoing cut across Tầng 2/3
    return Math.min(449, 200 + chronoRank);
  }
  if ((item.transitionFrames ?? 0) > 0) {
    return Math.min(1089, 450 + chronoRank);
  }
  if (
    item.transitionPreset === "act-optical-dissolve" &&
    (item.transitionDurationFrames || 6) > 0
  ) {
    // Act-boundary optical dissolve: incoming upper cut always composites above outgoing T3/T4 cut (< 1100 so Text/HUD >= 1200 is never eclipsed)
    return Math.min(1099, 480 + chronoRank);
  }
  return Math.min(449, (item.trackIndex ?? 2) * 100 + (chronoRank % 100));
};

const lookupTimelineOverride = (
  overrideMap: Map<string, TimelineOverride>,
  targetType: TimelineOverride["targetType"],
  primaryId: string,
  slotNumber?: number
): TimelineOverride | undefined => {
  if (overrideMap.size === 0) return undefined;
  const direct = overrideMap.get(`${targetType}:${primaryId}`);
  if (direct) return direct;
  if (slotNumber !== undefined) {
    const byNum = overrideMap.get(`${targetType}:${slotNumber}`);
    if (byNum) return byNum;
    const byPadded = overrideMap.get(
      `${targetType}:slot-${String(slotNumber).padStart(3, "0")}`
    );
    if (byPadded) return byPadded;
  }
  return undefined;
};

const buildSlotColorFilter = (
  colorGrade?: ColorGrade,
  extraBrightness = 1.0,
  blurPx = 0
): string | undefined => {
  const parts: string[] = [];
  // Hard invariant: brightness >= 1.0 across all tracks (0% sleep_graded darkening)
  const safeBrightness = Math.max(
    1.0,
    Number.isFinite(extraBrightness) ? extraBrightness : 1.0
  );
  if (safeBrightness > 1.002) {
    parts.push(`brightness(${safeBrightness.toFixed(4)})`);
  }
  if (colorGrade) {
    const c = Math.max(0.9, Math.min(1.15, colorGrade.contrast ?? 1.0));
    const s = Math.max(0.8, Math.min(1.2, colorGrade.saturate ?? 1.0));
    const sep = Math.max(0.0, Math.min(0.14, colorGrade.sepia ?? 0.0));
    const hue = Math.max(-18, Math.min(18, colorGrade.hueRotateDeg ?? 0.0));
    if (Math.abs(c - 1.0) > 0.002) parts.push(`contrast(${c.toFixed(4)})`);
    if (Math.abs(s - 1.0) > 0.002) parts.push(`saturate(${s.toFixed(4)})`);
    if (sep > 0.002) parts.push(`sepia(${sep.toFixed(4)})`);
    if (Math.abs(hue) > 0.05) parts.push(`hue-rotate(${hue.toFixed(2)}deg)`);
  }
  if (blurPx > 0.03) {
    parts.push(`blur(${blurPx.toFixed(2)}px)`);
  }
  return parts.length > 0 ? parts.join(" ") : undefined;
};

const computeOverscanMetrics = (
  rawTx: number,
  rawTy: number,
  baseScale: number,
  oxFrac: number,
  oyFrac: number
): {
  txStr: string;
  tyStr: string;
  scaleStr: string;
  minEdgeMarginPx: number;
} => {
  let safeScale = Math.max(1.0, baseScale);
  if (Math.abs(rawTx) > 0.2 || Math.abs(rawTy) > 0.2) {
    const minDenomX = Math.max(0.08, rawTx >= 0 ? oxFrac : 1.0 - oxFrac);
    const minDenomY = Math.max(0.08, rawTy >= 0 ? oyFrac : 1.0 - oyFrac);
    const reqScaleX = 1.0 + (Math.abs(rawTx) + 2) / (1920 * minDenomX);
    const reqScaleY = 1.0 + (Math.abs(rawTy) + 2) / (1080 * minDenomY);
    safeScale = Math.max(safeScale, reqScaleX, reqScaleY);
  }
  const maxPosPanX = Math.max(0, oxFrac * 1920 * (safeScale - 1.0));
  const maxNegPanX = Math.max(0, (1.0 - oxFrac) * 1920 * (safeScale - 1.0));
  const maxPosPanY = Math.max(0, oyFrac * 1080 * (safeScale - 1.0));
  const maxNegPanY = Math.max(0, (1.0 - oyFrac) * 1080 * (safeScale - 1.0));
  const clampedTx = Math.max(-maxNegPanX, Math.min(maxPosPanX, rawTx));
  const clampedTy = Math.max(-maxNegPanY, Math.min(maxPosPanY, rawTy));
  const txStr = clampedTx.toFixed(2);
  const tyStr = clampedTy.toFixed(2);
  const scaleStr = safeScale.toFixed(5);
  const fmtTx = Number(txStr);
  const fmtTy = Number(tyStr);
  const fmtScale = Number(scaleStr);
  const leftMarginPx = oxFrac * 1920 * (fmtScale - 1.0) - fmtTx;
  const rightMarginPx = (1.0 - oxFrac) * 1920 * (fmtScale - 1.0) + fmtTx;
  const topMarginPx = oyFrac * 1080 * (fmtScale - 1.0) - fmtTy;
  const bottomMarginPx = (1.0 - oyFrac) * 1080 * (fmtScale - 1.0) + fmtTy;
  const minEdgeMarginPx = Math.min(
    leftMarginPx,
    rightMarginPx,
    topMarginPx,
    bottomMarginPx
  );
  return { txStr, tyStr, scaleStr, minEdgeMarginPx };
};

const computeOverscanTransform = (
  rawTx: number,
  rawTy: number,
  baseScale: number,
  oxFrac: number,
  oyFrac: number,
  rotDeg: number
): string => {
  const { txStr, tyStr, scaleStr } = computeOverscanMetrics(
    rawTx,
    rawTy,
    baseScale,
    oxFrac,
    oyFrac
  );
  return `translate(${txStr}px, ${tyStr}px) scale(${scaleStr}) rotate(${rotDeg}deg)`;
};

const parseFocalOriginFractions = (originStr: string): [number, number] => {
  const parts = String(originStr || "center center")
    .trim()
    .split(/\s+/);
  const parseAxis = (tok: string | undefined, isY: boolean): number => {
    if (!tok) return 0.5;
    const low = tok.toLowerCase();
    if (low === "center") return 0.5;
    if (low === "left" || low === "top") return 0.0;
    if (low === "right" || low === "bottom") return 1.0;
    if (low.endsWith("%")) {
      const v = parseFloat(low.slice(0, -1));
      if (!Number.isNaN(v)) return Math.max(0, Math.min(1, v / 100));
    }
    const px = parseFloat(low);
    if (!Number.isNaN(px)) {
      return Math.max(0, Math.min(1, px / (isY ? 1080 : 1920)));
    }
    return 0.5;
  };
  return [parseAxis(parts[0], false), parseAxis(parts[1] ?? parts[0], true)];
};

const ForensicEvidenceReticle = React.memo<{
  callout: EvidenceCallout;
  frame: number;
  durationInFrames: number;
  override?: TimelineOverride;
}>(({ callout, frame, durationInFrames, override }) => {
  if (override?.enabled === false) {
    return null;
  }

  const wFrac = Math.max(0.08, Math.min(0.8, callout.w));
  const hFrac = Math.max(0.09, Math.min(0.8, callout.h));
  const cxFrac = Math.max(
    wFrac / 2 + 0.03,
    Math.min(0.97 - wFrac / 2, callout.cx)
  );
  const cyFrac = Math.max(
    hFrac / 2 + 0.04,
    Math.min(0.96 - hFrac / 2, callout.cy)
  );

  const leftPct = (cxFrac - wFrac / 2) * 100;
  const topPct = (cyFrac - hFrac / 2) * 100;

  const safeDur = Math.max(4, durationInFrames);
  const enterEnd = Math.max(3, Math.min(20, Math.floor(safeDur * 0.45)));
  const exitStart = Math.max(enterEnd + 1, safeDur - Math.min(10, Math.floor(safeDur * 0.28)));

  const enterAlpha = interpolate(frame, [2, enterEnd], [0, 1], {
    easing: FORENSIC_ENTER_EASE,
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const exitAlpha = interpolate(
    frame,
    [exitStart, Math.max(exitStart + 1, safeDur)],
    [1, 0],
    {
      easing: FORENSIC_EXIT_EASE,
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    }
  );
  const lockScale = interpolate(frame, [2, enterEnd], [1.08, 1.0], {
    easing: FORENSIC_ENTER_EASE,
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const elbowDraw = interpolate(
    frame,
    [4, Math.max(5, enterEnd + 2)],
    [0, 1],
    {
      easing: FORENSIC_ENTER_EASE,
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    }
  );

  const reticleAlpha = enterAlpha * exitAlpha * 0.96;
  if (reticleAlpha <= 0.01) return null;

  const ovDx = override?.offsetX ?? 0;
  const ovDy = override?.offsetY ?? 0;
  const ovScale = override?.scale ?? 1.0;

  const cornerBase: React.CSSProperties = {
    position: "absolute",
    width: 24,
    height: 24,
    borderColor: ACCENT_CYAN,
    borderStyle: "solid",
    borderWidth: 0,
    filter: "drop-shadow(0 2px 6px rgba(0, 0, 0, 0.85))",
  };

  const placeBadgeBelow = topPct < 15;
  const alignRightSide = leftPct > 60;
  const confStr =
    callout.confidence !== undefined
      ? ` · ${Math.round(callout.confidence * 100)}%`
      : "";
  const rawLabel =
    override?.text ?? override?.badge ?? callout.label ?? "FORENSIC EXHIBIT";
  const labelText = rawLabel.toUpperCase();
  const fullBadgeText = `${labelText}${confStr}`;
  const fittedBadgeFontPx = fitChyronText({
    text: fullBadgeText,
    maxWidthPx: 380,
    baseFontSize: 13.5,
    minFontSize: 11,
    fontWeight: 800,
    letterSpacingEm: 0.08,
  });

  // Pattern 11 SVG Elbow Leader Callout connecting bracket corner to telemetry pill
  const elbowSvgWidth = 44;
  const elbowSvgHeight = 24;
  const elbowPath = placeBadgeBelow
    ? alignRightSide
      ? "M 40 2 L 28 16 L 4 16"
      : "M 4 2 L 16 16 L 40 16"
    : alignRightSide
      ? "M 40 22 L 28 8 L 4 8"
      : "M 4 22 L 16 8 L 40 8";
  const anchorCx = alignRightSide ? 40 : 4;
  const anchorCy = placeBadgeBelow ? 2 : 22;

  return (
    <div
      data-forensic-reticle="true"
      style={{
        position: "absolute",
        left: `${leftPct.toFixed(2)}%`,
        top: `${topPct.toFixed(2)}%`,
        width: `${(wFrac * 100).toFixed(2)}%`,
        height: `${(hFrac * 100).toFixed(2)}%`,
        opacity: reticleAlpha,
        transform: `translate(${ovDx.toFixed(1)}px, ${ovDy.toFixed(1)}px) scale(${(
          lockScale * ovScale
        ).toFixed(4)})`,
        transformOrigin: "center center",
        border: "1px dashed rgba(56, 189, 248, 0.44)",
        boxShadow: "inset 0 0 18px rgba(56, 189, 248, 0.10)",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          ...cornerBase,
          top: -2,
          left: -2,
          borderTopWidth: 3.5,
          borderLeftWidth: 3.5,
        }}
      />
      <div
        style={{
          ...cornerBase,
          top: -2,
          right: -2,
          borderTopWidth: 3.5,
          borderRightWidth: 3.5,
        }}
      />
      <div
        style={{
          ...cornerBase,
          bottom: -2,
          left: -2,
          borderBottomWidth: 3.5,
          borderLeftWidth: 3.5,
        }}
      />
      <div
        style={{
          ...cornerBase,
          bottom: -2,
          right: -2,
          borderBottomWidth: 3.5,
          borderRightWidth: 3.5,
        }}
      />

      {/* Pattern 11 SVG Elbow Callout Connector */}
      <svg
        width={elbowSvgWidth}
        height={elbowSvgHeight}
        viewBox={`0 0 ${elbowSvgWidth} ${elbowSvgHeight}`}
        style={{
          position: "absolute",
          ...(placeBadgeBelow
            ? { top: "100%" }
            : { bottom: "100%" }),
          ...(alignRightSide ? { right: 6 } : { left: 6 }),
          overflow: "visible",
          pointerEvents: "none",
          filter: "drop-shadow(0 2px 4px rgba(0, 0, 0, 0.82))",
        }}
      >
        <path
          d={elbowPath}
          fill="none"
          stroke={ACCENT_CYAN}
          strokeWidth={1.8}
          strokeLinecap="round"
          strokeLinejoin="round"
          pathLength={1}
          strokeDasharray="1"
          strokeDashoffset={(1 - elbowDraw).toFixed(4)}
        />
        <circle
          cx={anchorCx}
          cy={anchorCy}
          r={3.2}
          fill={ACCENT_ROSE_BORDER}
          stroke={TEXT_PRIMARY}
          strokeWidth={1}
        />
      </svg>

      <div
        style={{
          position: "absolute",
          ...(placeBadgeBelow
            ? { top: "calc(100% + 18px)" }
            : { bottom: "calc(100% + 18px)" }),
          ...(alignRightSide ? { right: 0 } : { left: 0 }),
          display: "inline-flex",
          alignItems: "center",
          gap: 7,
          backgroundColor: PILL_BG_ELEVATED,
          border: "1px solid rgba(56, 189, 248, 0.62)",
          borderLeft: `4px solid ${ACCENT_ROSE_BORDER}`,
          borderRadius: 5,
          padding: "4px 11px",
          fontFamily: FORENSIC_TYPOGRAPHY.fontSans,
          fontSize: fittedBadgeFontPx,
          fontWeight: 800,
          letterSpacing: "0.08em",
          color: TEXT_PRIMARY,
          whiteSpace: "nowrap",
          boxShadow: "0 6px 18px rgba(0, 0, 0, 0.68)",
          opacity: elbowDraw,
          ...FORENSIC_TYPOGRAPHY.numericStyle,
        }}
      >
        <span
          style={{
            width: 7,
            height: 7,
            borderRadius: "50%",
            backgroundColor: ACCENT_ROSE_BORDER,
            display: "inline-block",
            flexShrink: 0,
          }}
        />
        <span>{fullBadgeText}</span>
      </div>
    </div>
  );
});
ForensicEvidenceReticle.displayName = "ForensicEvidenceReticle";

const computeDocHighlightSweep = (
  frame: number,
  durationInFrames: number,
  delayFrac: number,
  idx: number
): { sweep: number; fadeOut: number } => {
  const safeDur = Math.max(12, durationInFrames);
  const startF = Math.min(
    safeDur - 8,
    Math.max(2, Math.round(safeDur * (delayFrac || 0.08)) + idx * 10)
  );
  const endF = Math.min(safeDur - 3, startF + 16);
  const sweep = interpolate(frame, [startF, Math.max(startF + 1, endF)], [0, 1], {
    easing: FORENSIC_ENTER_EASE,
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const fadeOut = interpolate(
    frame,
    [Math.max(0, safeDur - 8), safeDur],
    [1, 0],
    { easing: FORENSIC_EXIT_EASE, extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  return { sweep, fadeOut };
};

const ForensicDocumentHighlighterInk: React.FC<{
  highlights: DocumentHighlightBox[];
  frame: number;
  durationInFrames: number;
}> = ({ highlights, frame, durationInFrames }) => (
  <>
    {highlights.map((box, idx) => {
      const { sweep, fadeOut } = computeDocHighlightSweep(
        frame,
        durationInFrames,
        box.delayFrac ?? 0.08,
        idx
      );
      if (sweep <= 0.005 || fadeOut <= 0.01) return null;
      return (
        <div
          key={`hl-ink-${idx}`}
          data-doc-highlight-ink={idx}
          style={{
            position: "absolute",
            left: `${(box.x * 100).toFixed(2)}%`,
            top: `${(box.y * 100).toFixed(2)}%`,
            width: `${(box.w * 100).toFixed(2)}%`,
            height: `${(box.h * 100).toFixed(2)}%`,
            backgroundColor: box.color || "rgba(250, 204, 21, 0.62)",
            borderRadius: 4,
            transformOrigin: "left center",
            transform: `rotate(${(box.rotDeg ?? 0).toFixed(2)}deg) scaleX(${sweep.toFixed(4)})`,
            opacity: fadeOut,
            pointerEvents: "none",
          }}
        />
      );
    })}
  </>
);

const ForensicDocumentHighlighterChrome: React.FC<{
  highlights: DocumentHighlightBox[];
  frame: number;
  durationInFrames: number;
  override?: TimelineOverride;
}> = ({ highlights, frame, durationInFrames, override }) => {
  const first = highlights[0];
  const firstTiming = first
    ? computeDocHighlightSweep(
        frame,
        durationInFrames,
        first.delayFrac ?? 0.08,
        0
      )
    : { sweep: 0, fadeOut: 0 };
  const activeLabel =
    [...highlights]
      .reverse()
      .find((b, rIdx) => {
        const origIdx = highlights.length - 1 - rIdx;
        return (
          computeDocHighlightSweep(
            frame,
            durationInFrames,
            b.delayFrac ?? 0.08,
            origIdx
          ).sweep > 0.25 && Boolean(b.label)
        );
      })?.label || first?.label;
  const overrideLabel =
    override?.text !== undefined && override.text.trim().length > 0
      ? override.text.trim()
      : activeLabel;
  const badgePrefix =
    override?.badge !== undefined && override.badge.trim().length > 0
      ? override.badge.trim().toUpperCase()
      : "OCR EXHIBIT HIGHLIGHT";
  const showBadge =
    Boolean(first) &&
    firstTiming.sweep > 0.15 &&
    Boolean(
      overrideLabel ||
        (override?.badge !== undefined && override.badge.trim().length > 0)
    );
  const fullHighlightBadgeText = overrideLabel
    ? `${badgePrefix} · ${overrideLabel.toUpperCase()}`
    : badgePrefix;
  const fittedHighlightBadgePx = fitChyronText({
    text: fullHighlightBadgeText,
    maxWidthPx: 620,
    baseFontSize: 13.5,
    minFontSize: 10.5,
    fontWeight: 800,
    isMono: true,
    letterSpacingEm: 0.08,
  });

  return (
    <>
      {highlights.map((box, idx) => {
        const { sweep, fadeOut } = computeDocHighlightSweep(
          frame,
          durationInFrames,
          box.delayFrac ?? 0.08,
          idx
        );
        if (sweep <= 0.01 || fadeOut <= 0.01) return null;
        return (
          <div
            key={`hl-chrome-${idx}`}
            style={{
              position: "absolute",
              left: `${(box.x * 100).toFixed(2)}%`,
              top: `${(box.y * 100).toFixed(2)}%`,
              width: `${(box.w * 100).toFixed(2)}%`,
              height: `${(box.h * 100).toFixed(2)}%`,
              borderLeft: "4px solid #F59E0B",
              borderBottom: `2.5px solid ${box.underlineColor || "#F43F5E"}`,
              boxShadow: "0 2px 8px rgba(250, 204, 21, 0.22)",
              transformOrigin: "left center",
              transform: `rotate(${(box.rotDeg ?? 0).toFixed(2)}deg) scaleX(${sweep.toFixed(4)})`,
              opacity: fadeOut * 0.96,
              pointerEvents: "none",
            }}
          />
        );
      })}
      {showBadge && first ? (
        <div
          data-doc-highlight-badge="true"
          style={{
            position: "absolute",
            left: `${Math.max(3, Math.min(62, first.x * 100)).toFixed(2)}%`,
            top: `${Math.max(3.5, first.y * 100 - 5.2).toFixed(2)}%`,
            display: "inline-flex",
            alignItems: "center",
            gap: 8,
            backgroundColor: PILL_BG_ELEVATED,
            border: "1px solid rgba(250, 204, 21, 0.72)",
            borderLeft: "4px solid #FACC15",
            borderRadius: 5,
            padding: "4px 12px",
            fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
            fontSize: fittedHighlightBadgePx,
            fontWeight: 800,
            letterSpacing: "0.08em",
            color: TEXT_PRIMARY,
            whiteSpace: "nowrap",
            boxShadow: "0 8px 22px rgba(0, 0, 0, 0.68)",
            opacity: Math.min(1, firstTiming.sweep * 1.4) * firstTiming.fadeOut,
            pointerEvents: "none",
            ...FORENSIC_TYPOGRAPHY.numericStyle,
          }}
        >
          <span
            style={{
              width: 9,
              height: 9,
              borderRadius: 2,
              backgroundColor: "#FACC15",
              boxShadow: "0 0 8px rgba(250, 204, 21, 0.85)",
              display: "inline-block",
              flexShrink: 0,
            }}
          />
          <span>{fullHighlightBadgeText}</span>
        </div>
      ) : null}
    </>
  );
};

const OverlayClipItem = React.memo<{
  item: OverlaySlot;
  durationInFrames: number;
  visualZIndex: number;
  overlayOverride?: TimelineOverride;
  reticleOverride?: TimelineOverride;
  highlightOverride?: TimelineOverride;
}>(
  ({
    item,
    durationInFrames,
    visualZIndex,
    overlayOverride,
    reticleOverride,
    highlightOverride,
  }) => {
    const frame = useCurrentFrame();
    const { fps } = useVideoConfig();
    const safeDurF = Math.max(1, durationInFrames);

    let fadeAlpha = item.opacity ?? 1.0;
    if (item.transitionFrames > 0 && durationInFrames > item.transitionFrames) {
      // Fade IN only so the outgoing underlying clip stays at opacity 1.0 (0% Track V1 3-way ghost bleed!)
      const fadeIn = interpolate(
        frame,
        [0, item.transitionFrames],
        [0, 1],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
      );
      fadeAlpha = (item.opacity ?? 1.0) * fadeIn;
    }

    // Zero-Bleed Motivated Micro-Transitions (Gate 3 compliant: transitionFrames remains 0 for startSec > 20s)
    const preset = item.transitionPreset ?? "none";
    let shutterScale = 1.0;
    let extraBrightness = 1.0;
    let flashAlpha = 0.0;

    if (preset === "act-optical-dissolve") {
      const durF = Math.min(
        Math.max(1, safeDurF - 1),
        Math.max(2, item.transitionDurationFrames || 6)
      );
      if (safeDurF > durF) {
        const optFade = interpolate(frame, [0, durF], [0, 1], {
          easing: Easing.inOut(Easing.quad),
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
        fadeAlpha *= optFade;
        extraBrightness = interpolate(frame, [0, durF], [1.1, 1.0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
      }
    } else if (preset === "evidence-flashbulb") {
      // Base fadeAlpha stays 1.0 from frame 0 -> 0% Track V1 ghost bleed even right after a Witness Cutaway gap!
      const durF = Math.min(
        Math.max(1, safeDurF - 1),
        Math.max(2, item.transitionDurationFrames || 4)
      );
      shutterScale = interpolate(frame, [0, durF], [1.026, 1.0], {
        easing: Easing.out(Easing.cubic),
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      extraBrightness = interpolate(frame, [0, durF], [1.18, 1.0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      flashAlpha = interpolate(frame, [0, durF], [0.54, 0.0], {
        easing: Easing.out(Easing.quad),
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    } else if (preset === "crime-shutter") {
      // Base fadeAlpha stays 1.0 from frame 0 -> 0% Track V1 ghost bleed!
      const durF = Math.min(
        Math.max(1, safeDurF - 1),
        Math.max(2, item.transitionDurationFrames || 3)
      );
      shutterScale = interpolate(frame, [0, durF], [1.016, 1.0], {
        easing: Easing.out(Easing.cubic),
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      extraBrightness = interpolate(frame, [0, durF], [1.08, 1.0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      flashAlpha = interpolate(frame, [0, durF], [0.26, 0.0], {
        easing: Easing.out(Easing.quad),
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    }

    const kbEase = Easing.inOut(Easing.sin);
    let kbScale = 1.0;
    let kbTranslateX = 0;
    let kbTranslateY = 0;

    if (item.kenBurns === "pan-left") {
      kbScale = 1.06;
      kbTranslateX = interpolate(frame, [0, safeDurF], [25, -25], {
        easing: kbEase,
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    } else if (item.kenBurns === "pan-right") {
      kbScale = 1.06;
      kbTranslateX = interpolate(frame, [0, safeDurF], [-25, 25], {
        easing: kbEase,
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    } else if (item.kenBurns === "zoom-in") {
      const zs = item.zoomStart ?? 1.0;
      const ze = item.zoomEnd ?? 1.08;
      kbScale = interpolatePerceptualScale(frame, safeDurF, zs, ze, kbEase);
    } else if (item.kenBurns === "zoom-out") {
      const zs = item.zoomStart ?? 1.08;
      const ze = item.zoomEnd ?? 1.0;
      kbScale = interpolatePerceptualScale(frame, safeDurF, zs, ze, kbEase);
    }

    // Explicit zoomStart/zoomEnd override works across ALL kenBurns modes via exponential perceptual scale
    if (item.zoomStart !== undefined || item.zoomEnd !== undefined) {
      const zs = item.zoomStart ?? (item.kenBurns === "zoom-out" ? 1.08 : 1.0);
      const ze = item.zoomEnd ?? (item.kenBurns === "zoom-in" ? 1.08 : zs);
      kbScale = interpolatePerceptualScale(frame, safeDurF, zs, ze, kbEase);
    }

    const hasCustomPanX =
      item.panXStart !== undefined || item.panXEnd !== undefined;
    const hasCustomPanY =
      item.panYStart !== undefined || item.panYEnd !== undefined;
    if (hasCustomPanX) {
      kbTranslateX = interpolate(
        frame,
        [0, safeDurF],
        [item.panXStart ?? 0, item.panXEnd ?? 0],
        { easing: kbEase, extrapolateLeft: "clamp", extrapolateRight: "clamp" }
      );
    }
    if (hasCustomPanY) {
      kbTranslateY = interpolate(
        frame,
        [0, safeDurF],
        [item.panYStart ?? 0, item.panYEnd ?? 0],
        { easing: kbEase, extrapolateLeft: "clamp", extrapolateRight: "clamp" }
      );
    }

    const srcLower = (item.src || "").toLowerCase();
    const isPortrait =
      srcLower.includes("/nan_nhan/") || srcLower.includes("/hung_thu/");
    const originStr =
      item.focalOrigin || (isPortrait ? "center 28%" : "center center");
    const [oxFrac, oyFrac] = parseFocalOriginFractions(originStr);

    const ovDx = overlayOverride?.offsetX ?? 0;
    const ovDy = overlayOverride?.offsetY ?? 0;
    const ovScale = overlayOverride?.scale ?? 1.0;

    const rawTx = kbTranslateX + ovDx;
    const rawTy = kbTranslateY + ovDy;
    const baseTargetScale =
      (item.scale ?? 1.0) * kbScale * shutterScale * ovScale;
    const finalRotate = item.rotationDeg ?? 0.0;
    const trimBeforeFrames = secToFrames(item.trimBeforeSec || 0, fps);

    const motionTransform = computeOverscanTransform(
      rawTx,
      rawTy,
      baseTargetScale,
      oxFrac,
      oyFrac,
      finalRotate
    );
    const resolvedSrc = resolveMediaUrl(item.src);
    const docHighlights = item.documentHighlights ?? [];
    const rawHasDocHighlights =
      item.type === "IMAGE" && docHighlights.length > 0 && !isPortrait;
    const effectiveHighlightOverride = highlightOverride ?? reticleOverride;
    const hasDocHighlights =
      rawHasDocHighlights && effectiveHighlightOverride?.enabled !== false;
    const showReticle =
      item.type === "IMAGE" &&
      Boolean(item.evidenceCallout) &&
      !rawHasDocHighlights &&
      !isPortrait &&
      reticleOverride?.enabled !== false;
    const slotColorFilter = buildSlotColorFilter(
      item.colorGrade,
      extraBrightness,
      0
    );

    const hlDx = effectiveHighlightOverride?.offsetX ?? 0;
    const hlDy = effectiveHighlightOverride?.offsetY ?? 0;
    const hlScale = effectiveHighlightOverride?.scale ?? 1.0;
    const hlTransform =
      Math.abs(hlDx) > 0.05 ||
      Math.abs(hlDy) > 0.05 ||
      Math.abs(hlScale - 1.0) > 0.001
        ? `translate(${hlDx.toFixed(1)}px, ${hlDy.toFixed(1)}px) scale(${hlScale.toFixed(4)})`
        : undefined;
    const hlOrigin =
      docHighlights.length > 0
        ? `${((docHighlights[0].x + docHighlights[0].w * 0.5) * 100).toFixed(2)}% ${((docHighlights[0].y + docHighlights[0].h * 0.5) * 100).toFixed(2)}%`
        : "center center";

    // 2.5D Dual-Plane Depth-Matte Parallax (gated off on flat OCR-highlighted documents for 0.0px optical lock)
    const pInt = Math.max(0, Math.min(0.65, item.parallaxIntensity ?? 0.32));
    const hasDepthParallax =
      item.type === "IMAGE" &&
      Boolean(item.depthMapSrc) &&
      pInt > 0.02 &&
      !rawHasDocHighlights &&
      !hasDocHighlights;
    const depthUrl = hasDepthParallax ? resolveMediaUrl(item.depthMapSrc!) : "";

    return (
      <div
        style={{
          ...FULL_LAYER_BOX,
          backgroundColor: "transparent",
          overflow: "hidden",
          zIndex: visualZIndex,
        }}
      >
        {item.type === "IMAGE" && hasDepthParallax ? (
          <div
            data-depth-parallax="dual-plane"
            style={{
              ...FULL_LAYER_BOX,
              opacity: fadeAlpha,
              overflow: "hidden",
              isolation: "isolate",
            }}
          >
            {/* Hidden 1x1 <Img> guarantees Remotion delayRender() awaits depth matte decode before frame capture */}
            <Img
              showInTimeline={false}
              src={depthUrl}
              style={{
                position: "absolute",
                width: 1,
                height: 1,
                opacity: 0.001,
                pointerEvents: "none",
              }}
            />
            {(() => {
              const gentleDriftX =
                Math.abs(rawTx) < 0.25 && Math.abs(rawTy) < 0.25
                  ? interpolate(
                      frame,
                      [0, safeDurF],
                      [-9 * pInt, 9 * pInt],
                      {
                        easing: kbEase,
                        extrapolateLeft: "clamp",
                        extrapolateRight: "clamp",
                      }
                    )
                  : 0;
              const dofBlur =
                item.enableMicroDof && !isPortrait
                  ? interpolate(
                      frame,
                      [0, Math.min(24, safeDurF)],
                      [1.3, 0.35],
                      { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
                    )
                  : 0;
              const bgPanFactor = 1.0 - 0.85 * pInt;
              const fgPanFactor = 1.0 + 0.85 * pInt;
              const bgScaleTarget =
                (1.0 +
                  (baseTargetScale - 1.0) *
                    Math.max(0.55, 1.0 - 0.65 * pInt)) *
                (dofBlur > 0.03 ? 1.015 : 1.0);
              const fgScaleTarget =
                1.0 + (baseTargetScale - 1.0) * (1.0 + 0.5 * pInt);

              const bgTransform = computeOverscanTransform(
                rawTx * bgPanFactor - gentleDriftX * 0.6,
                rawTy * bgPanFactor,
                bgScaleTarget,
                oxFrac,
                oyFrac,
                finalRotate
              );
              const fgTransform = computeOverscanTransform(
                rawTx * fgPanFactor + gentleDriftX,
                rawTy * fgPanFactor,
                fgScaleTarget,
                oxFrac,
                oyFrac,
                finalRotate
              );
              const bgFilter = buildSlotColorFilter(
                item.colorGrade,
                extraBrightness,
                dofBlur
              );
              const fgFilter = slotColorFilter;
              const reticlePlane = item.reticlePlane ?? "foreground";
              const reticleTransform =
                reticlePlane === "background" ? bgTransform : fgTransform;

              return (
                <>
                  {/* Plane 0: Background Environment Plane (100% opaque base -> 0% Track V1 bleed) */}
                  <div
                    style={{
                      ...FULL_LAYER_BOX,
                      transform: bgTransform,
                      transformOrigin: originStr,
                      filter: bgFilter,
                      willChange: "transform",
                    }}
                  >
                    <Img
                      showInTimeline={false}
                      src={resolvedSrc}
                      style={{
                        width: "100%",
                        height: "100%",
                        objectFit: "cover",
                      }}
                    />
                  </div>

                  {/* Plane 1: Depth-Matte Foreground Subject Plane */}
                  <div
                    style={{
                      ...FULL_LAYER_BOX,
                      transform: fgTransform,
                      transformOrigin: originStr,
                      filter: fgFilter,
                      WebkitMaskImage: `url("${depthUrl}")`,
                      maskImage: `url("${depthUrl}")`,
                      WebkitMaskSize: "100% 100%",
                      maskSize: "100% 100%",
                      WebkitMaskRepeat: "no-repeat",
                      maskRepeat: "no-repeat",
                      willChange: "transform",
                    }}
                  >
                    <Img
                      showInTimeline={false}
                      src={resolvedSrc}
                      style={{
                        width: "100%",
                        height: "100%",
                        objectFit: "cover",
                      }}
                    />
                  </div>

                  {/* Unmasked Document Highlighter Sibling Planes (multiply marker ink + crisp forensic underline) */}
                  {hasDocHighlights ? (
                    <>
                      <div
                        style={{
                          ...FULL_LAYER_BOX,
                          transform: bgTransform,
                          transformOrigin: originStr,
                          mixBlendMode: "multiply",
                          pointerEvents: "none",
                        }}
                      >
                        <div
                          style={{
                            ...FULL_LAYER_BOX,
                            transform: hlTransform,
                            transformOrigin: hlOrigin,
                            pointerEvents: "none",
                          }}
                        >
                          <ForensicDocumentHighlighterInk
                            highlights={docHighlights}
                            frame={frame}
                            durationInFrames={durationInFrames}
                          />
                        </div>
                      </div>
                      <div
                        style={{
                          ...FULL_LAYER_BOX,
                          transform: bgTransform,
                          transformOrigin: originStr,
                          pointerEvents: "none",
                        }}
                      >
                        <div
                          style={{
                            ...FULL_LAYER_BOX,
                            transform: hlTransform,
                            transformOrigin: hlOrigin,
                            pointerEvents: "none",
                          }}
                        >
                          <ForensicDocumentHighlighterChrome
                            highlights={docHighlights}
                            frame={frame}
                            durationInFrames={durationInFrames}
                            override={effectiveHighlightOverride}
                          />
                        </div>
                      </div>
                    </>
                  ) : null}

                  {/* Unmasked Reticle Sibling Plane locked to target plane's exact transform (0.0px slip, 0% mask clip) */}
                  {showReticle && item.evidenceCallout ? (
                    <div
                      style={{
                        ...FULL_LAYER_BOX,
                        transform: reticleTransform,
                        transformOrigin: originStr,
                        pointerEvents: "none",
                      }}
                    >
                      <ForensicEvidenceReticle
                        callout={item.evidenceCallout}
                        frame={frame}
                        durationInFrames={durationInFrames}
                        override={reticleOverride}
                      />
                    </div>
                  ) : null}
                </>
              );
            })()}
          </div>
        ) : item.type === "IMAGE" ? (
          <div
            style={{
              ...FULL_LAYER_BOX,
              opacity: fadeAlpha,
              transform: motionTransform,
              transformOrigin: originStr,
              isolation: "isolate",
              willChange: "transform, opacity",
            }}
          >
            <Img
              showInTimeline={false}
              src={resolvedSrc}
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                filter: slotColorFilter,
              }}
            />
            {hasDocHighlights ? (
              <>
                <div
                  style={{
                    ...FULL_LAYER_BOX,
                    transform: hlTransform,
                    transformOrigin: hlOrigin,
                    mixBlendMode: "multiply",
                    pointerEvents: "none",
                  }}
                >
                  <ForensicDocumentHighlighterInk
                    highlights={docHighlights}
                    frame={frame}
                    durationInFrames={durationInFrames}
                  />
                </div>
                <div
                  style={{
                    ...FULL_LAYER_BOX,
                    transform: hlTransform,
                    transformOrigin: hlOrigin,
                    pointerEvents: "none",
                  }}
                >
                  <ForensicDocumentHighlighterChrome
                    highlights={docHighlights}
                    frame={frame}
                    durationInFrames={durationInFrames}
                    override={effectiveHighlightOverride}
                  />
                </div>
              </>
            ) : null}
            {showReticle && item.evidenceCallout ? (
              <ForensicEvidenceReticle
                callout={item.evidenceCallout}
                frame={frame}
                durationInFrames={durationInFrames}
                override={reticleOverride}
              />
            ) : null}
          </div>
        ) : (
          <OffthreadVideo
            showInTimeline={false}
            src={resolvedSrc}
            startFrom={trimBeforeFrames}
            muted
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              opacity: fadeAlpha,
              transform: motionTransform,
              transformOrigin: originStr,
              filter: slotColorFilter,
            }}
          />
        )}

        {/* Motivated Forensic Flashbulb / Crime-Shutter Additive Highlight (0% Track V1 bleed) */}
        {flashAlpha > 0.01 ? (
          <div
            data-transition-flash={preset}
            style={{
              ...FULL_LAYER_BOX,
              backgroundColor: "#FFFDF5",
              opacity: flashAlpha,
              pointerEvents: "none",
            }}
          />
        ) : null}
      </div>
    );
  }
);
OverlayClipItem.displayName = "OverlayClipItem";

const composeHudTransform = (
  baseTransform: string | undefined,
  motionClause: string,
  ovDx: number,
  ovDy: number,
  ovScale: number
): string => {
  const parts: string[] = [];
  if (baseTransform) parts.push(baseTransform);
  if (motionClause) parts.push(motionClause);
  if (Math.abs(ovDx) > 0.05 || Math.abs(ovDy) > 0.05) {
    parts.push(`translate(${ovDx.toFixed(1)}px, ${ovDy.toFixed(1)}px)`);
  }
  if (Math.abs(ovScale - 1.0) > 0.001) {
    parts.push(`scale(${ovScale.toFixed(4)})`);
  }
  return parts.join(" ");
};

const Pattern11CornerTick: React.FC<{ accentColor: string }> = ({
  accentColor,
}) => (
  <svg
    width={22}
    height={22}
    viewBox="0 0 22 22"
    style={{
      position: "absolute",
      top: -1,
      right: -1,
      pointerEvents: "none",
      opacity: 0.82,
    }}
  >
    <path
      d="M 4 1 L 21 1 L 21 18"
      fill="none"
      stroke={accentColor}
      strokeWidth={2}
      strokeLinecap="square"
    />
  </svg>
);

export interface MapPillRect {
  rx: number;
  ry: number;
  w: number;
  h: number;
  tx: number;
  ty: number;
}

export const computeMapPillRect = (
  px: number,
  py: number,
  textLen: number,
  preferBelow: boolean
): MapPillRect => {
  const w = Math.min(196, Math.max(88, Math.round(textLen * 5.8 + 18)));
  const h = 18;
  const rx = Math.max(6, Math.min(414 - w, Math.round(px - w / 2)));
  const canAbove = py >= 34;
  const canBelow = py <= 112;
  const ry = preferBelow
    ? canBelow
      ? Math.round(py + 10)
      : Math.max(6, Math.round(py - 26))
    : canAbove
      ? Math.round(py - 26)
      : Math.min(122, Math.round(py + 10));
  const tx = Math.round(rx + w / 2);
  const ty = ry + 12;
  return { rx, ry, w, h, tx, ty };
};

const mapPillsOverlap = (a: MapPillRect, b: MapPillRect): boolean =>
  a.rx < b.rx + b.w + 4 &&
  b.rx < a.rx + a.w + 4 &&
  Math.abs(a.ry - b.ry) < 20;

export const resolveDynamicMapPills = (
  ox: number,
  oy: number,
  origLen: number,
  dx: number,
  dy: number,
  destLen: number
): { origPill: MapPillRect; destPill: MapPillRect } => {
  const origPreferBelow =
    Math.abs(oy - dy) < 28 && Math.abs(ox - dx) < 190
      ? oy > dy
        ? true
        : false
      : false;
  let destPreferBelow = false;
  let origPill = computeMapPillRect(ox, oy, origLen, origPreferBelow);
  let destPill = computeMapPillRect(dx, dy, destLen, destPreferBelow);
  if (mapPillsOverlap(origPill, destPill)) {
    destPreferBelow = !destPreferBelow;
    destPill = computeMapPillRect(dx, dy, destLen, destPreferBelow);
  }
  if (mapPillsOverlap(origPill, destPill)) {
    origPill = computeMapPillRect(ox, oy, origLen, !origPreferBelow);
  }
  if (mapPillsOverlap(origPill, destPill)) {
    if (oy <= dy) {
      let ry1 = Math.max(6, Math.min(100, Math.round(oy - 26)));
      const ry2 = Math.min(122, Math.max(ry1 + 22, Math.round(dy + 10)));
      ry1 = Math.max(6, Math.min(ry1, ry2 - 22));
      origPill = { ...origPill, ry: ry1, ty: ry1 + 12 };
      destPill = { ...destPill, ry: ry2, ty: ry2 + 12 };
    } else {
      let ry2 = Math.max(6, Math.min(100, Math.round(dy - 26)));
      const ry1 = Math.min(122, Math.max(ry2 + 22, Math.round(oy + 10)));
      ry2 = Math.max(6, Math.min(ry2, ry1 - 22));
      destPill = { ...destPill, ry: ry2, ty: ry2 + 12 };
      origPill = { ...origPill, ry: ry1, ty: ry1 + 12 };
    }
  }
  return { origPill, destPill };
};

const buildProgressiveRouteDashArray = (routePct: number): string => {
  const pct = Math.max(0, Math.min(100, routePct));
  if (pct <= 0.2) return "0 200";
  const dash = 3.2;
  const gap = 2.2;
  const segs: string[] = [];
  let pos = 0;
  while (pos < pct - 1e-4) {
    const dLen = Math.min(dash, pct - pos);
    segs.push(dLen.toFixed(2));
    pos += dLen;
    if (pos < pct - 1e-4) {
      const gLen = Math.min(gap, pct - pos);
      if (pos + gLen >= pct - 1e-4) {
        segs.push("200");
        return segs.join(" ");
      }
      segs.push(gLen.toFixed(2));
      pos += gLen;
    } else {
      segs.push("200");
      return segs.join(" ");
    }
  }
  if (segs.length % 2 === 1) segs.push("200");
  return segs.join(" ");
};

const TextOverlayItem = React.memo<{
  layer: TextLayer;
  durationInFrames: number;
  override?: TimelineOverride;
}>(({ layer, durationInFrames, override }) => {
  const frame = useCurrentFrame();

  if (override?.enabled === false) {
    return null;
  }

  const effectiveText =
    override?.text !== undefined ? override.text : layer.text;
  const effectiveSubtext =
    override?.subtext !== undefined ? override.subtext : layer.subtext;
  const effectiveBadge =
    override?.badge !== undefined ? override.badge : layer.badge;
  const ovDx = override?.offsetX ?? 0;
  const ovDy = override?.offsetY ?? 0;
  const ovScale = override?.scale ?? 1.0;

  // 20f asymmetric enter ([0.16,1,0.3,1]) + 10f exit ([0.7,0,0.84,0]) + 4f cascading line staggers
  const envCard = computeStaggeredEnvelope(frame, durationInFrames, 0, 16);
  const envHeadline = computeStaggeredEnvelope(
    frame,
    durationInFrames,
    FORENSIC_LINE_STAGGER_FRAMES,
    10
  );
  const envSub = computeStaggeredEnvelope(
    frame,
    durationInFrames,
    FORENSIC_LINE_STAGGER_FRAMES * 2,
    8
  );

  const posStyle: React.CSSProperties = {};
  if (layer.position === "top-left") {
    posStyle.top = FORENSIC_TYPOGRAPHY.safeMarginYTopPx;
    posStyle.left = FORENSIC_TYPOGRAPHY.safeMarginXPx;
  } else if (layer.position === "top-right") {
    posStyle.top = FORENSIC_TYPOGRAPHY.safeMarginYTopPx;
    posStyle.right = FORENSIC_TYPOGRAPHY.safeMarginXPx;
  } else if (layer.position === "bottom-left") {
    posStyle.bottom = 72;
    posStyle.left = FORENSIC_TYPOGRAPHY.safeMarginXPx;
  } else if (layer.position === "bottom-right") {
    posStyle.bottom = 72;
    posStyle.right = FORENSIC_TYPOGRAPHY.safeMarginXPx;
  } else if (layer.position === "bottom-center") {
    posStyle.bottom = FORENSIC_TYPOGRAPHY.safeMarginYBottomPx;
    posStyle.left = "50%";
    posStyle.transform = "translateX(-50%)";
  } else {
    posStyle.top = "50%";
    posStyle.left = "50%";
    posStyle.transform = "translate(-50%, -50%)";
  }

  const isWatermark = layer.stylePreset === "watermark";
  const isHud = layer.stylePreset === "forensic-hud";
  const isChapter = layer.stylePreset === "chapter-title";
  const isActStamp = layer.stylePreset === "act-chapter-stamp";
  const isEvidenceChain = layer.stylePreset === "evidence-chain-badge";
  const isWitnessChyron = layer.stylePreset === "witness-chyron";
  const isCrimeSceneMap = layer.stylePreset === "crime-scene-map";
  const isForensicWaveform = layer.stylePreset === "forensic-waveform";
  const isQuoteCallout = layer.stylePreset === "quote-callout";

  if (isCrimeSceneMap) {
    const mm = layer.mapMeta ?? {
      originLabel: "PRIMARY CRIME SCENE",
      showRoute: false,
    };
    const isDynamicMap = Boolean(
      (mm.roadPaths && mm.roadPaths.length > 0) || mm.routePath
    );
    const showRoute = Boolean(mm.showRoute && mm.destLabel);
    const routeDrawEnd = Math.max(
      12,
      Math.min(48, Math.round(durationInFrames * 0.42))
    );
    const routeProgress = showRoute
      ? interpolate(frame, [6, routeDrawEnd], [0, 1], {
          easing: FORENSIC_ENTER_EASE,
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 0;
    const dynRouteProgress = isDynamicMap
      ? interpolate(frame, [6, routeDrawEnd], [0, 1], {
          easing: FORENSIC_ENTER_EASE,
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 0;
    const routePct = Math.max(0, Math.min(100, dynRouteProgress * 100));
    const pulseRing = 1.0 + 0.55 * ((frame % 36) / 36);
    const pulseAlpha = 0.78 * (1.0 - ((frame % 36) / 36));
    const scanY = Math.round(((frame / 30) * 38) % 146);

    const rawMapHeadline = (effectiveText || mm.sectorTitle || "").trim();
    const resolvedMapHeadline = isDynamicMap
      ? !rawMapHeadline ||
        rawMapHeadline.toUpperCase() === "LOVES PARK · ROCK RIVER SECTOR"
        ? "CRIME SCENE · GEOSPATIAL SECTOR"
        : rawMapHeadline
      : effectiveText;

    const rawCoords = (mm.coords || "").trim();
    const resolvedCoords = isDynamicMap
      ? !rawCoords || rawCoords === "42.34°N · 89.05°W"
        ? "GEOSPATIAL TRACE"
        : rawCoords
      : mm.coords || "SECTOR GRID · VERIFIED";

    const fittedMapHeadlinePx = fitChyronText({
      text: resolvedMapHeadline.toUpperCase(),
      maxWidthPx: 416,
      baseFontSize: layer.fontSize || 21,
      minFontSize: 15,
      fontWeight: 800,
      letterSpacingEm: 0.02,
    });

    const [ox, oy] = mm.originXY ?? [78, 98];
    const [dx, dy] = mm.destXY ?? [334, 46];
    const routeD = mm.routePath || `M ${ox} ${oy} L ${dx} ${dy}`;
    const hasBridgeLine =
      Array.isArray(mm.bridgeLine) &&
      mm.bridgeLine.length === 4 &&
      mm.bridgeLine.every((n) => typeof n === "number" && Number.isFinite(n));
    const perimR = mm.perimeterRadius ?? 0;

    const rawOrigLbl = (mm.originLabel || "").trim();
    const dynOriginLabel = (
      !rawOrigLbl || rawOrigLbl.toUpperCase() === "ORIGIN · RESIDENCE"
        ? "POINT A · ORIGIN"
        : rawOrigLbl
    )
      .slice(0, 28)
      .toUpperCase();

    const rawDestLbl = (mm.destLabel || "").trim();
    const dynDestLabel = (
      !rawDestLbl || rawDestLbl.toUpperCase() === "RECOVERY · ROCK RIVER"
        ? "POINT B · PRIMARY SCENE"
        : rawDestLbl
    )
      .slice(0, 28)
      .toUpperCase();

    const rawCorrLbl = (mm.corridorLabel || "").trim();
    const dynCorridorLabel = (
      !rawCorrLbl || rawCorrLbl.toUpperCase() === "IL-251 / RIVER BANK"
        ? "ARTERIAL CORRIDOR"
        : rawCorrLbl
    )
      .slice(0, 32)
      .toUpperCase();

    const { origPill, destPill } = isDynamicMap
      ? resolveDynamicMapPills(
          ox,
          oy,
          dynOriginLabel.length,
          dx,
          dy,
          dynDestLabel.length
        )
      : {
          origPill: { rx: 0, ry: 0, w: 0, h: 0, tx: 0, ty: 0 },
          destPill: { rx: 0, ry: 0, w: 0, h: 0, tx: 0, ty: 0 },
        };

    return (
      <div
        data-hud-preset="crime-scene-map"
        style={{
          position: "absolute",
          ...posStyle,
          opacity: (layer.opacity ?? 1.0) * envCard.opacity,
          transform: composeHudTransform(
            posStyle.transform,
            `translateY(${envCard.offsetPx.toFixed(2)}px)`,
            ovDx,
            ovDy,
            ovScale
          ),
          backgroundColor: "rgba(8, 14, 26, 0.94)",
          color: TEXT_PRIMARY,
          padding: "14px 18px 14px 18px",
          borderRadius: 11,
          border: "1px solid rgba(56, 189, 248, 0.54)",
          borderLeft: `5px solid ${ACCENT_CYAN}`,
          fontFamily: FORENSIC_TYPOGRAPHY.fontSans,
          boxShadow: "0 18px 44px rgba(0,0,0,0.72)",
          width: 456,
          pointerEvents: "none",
          zIndex: 1218,
          ...FORENSIC_TYPOGRAPHY.numericStyle,
        }}
      >
        <Pattern11CornerTick accentColor={ACCENT_CYAN} />
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            marginBottom: 6,
          }}
        >
          <span
            style={{
              backgroundColor: "rgba(14, 165, 233, 0.22)",
              border: "1px solid rgba(56, 189, 248, 0.70)",
              color: ACCENT_CYAN,
              fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
              fontSize: 12,
              fontWeight: 800,
              letterSpacing: "0.12em",
              padding: "2px 8px",
              borderRadius: 4,
              textTransform: "uppercase",
            }}
          >
            {effectiveBadge || "GEOSPATIAL CASE MAP"}
          </span>
          <span
            style={{
              fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
              fontSize: 12,
              fontWeight: 700,
              color: TEXT_SUB,
              letterSpacing: "0.05em",
            }}
          >
            {resolvedCoords}
          </span>
        </div>

        <div
          style={{
            fontSize: fittedMapHeadlinePx,
            fontWeight: 800,
            letterSpacing: "0.02em",
            lineHeight: 1.2,
            textTransform: "uppercase",
            marginBottom: effectiveSubtext ? 3 : 8,
            opacity: envHeadline.opacity,
          }}
        >
          {resolvedMapHeadline}
        </div>
        {effectiveSubtext ? (
          <div
            style={{
              fontSize: 13.5,
              fontWeight: 600,
              color: TEXT_SUB,
              marginBottom: 9,
              opacity: envSub.opacity,
            }}
          >
            {effectiveSubtext}
          </div>
        ) : null}

        {/* Tactical Geospatial Vector Viewport */}
        <div
          style={{
            position: "relative",
            width: "100%",
            height: 146,
            borderRadius: 8,
            overflow: "hidden",
            backgroundColor: "#050A14",
            border: "1px solid rgba(56, 189, 248, 0.34)",
          }}
        >
          <svg
            width="100%"
            height="100%"
            viewBox="0 0 420 146"
            style={{ display: "block" }}
          >
            {/* Tactical Lat/Lon Grid */}
            {[52, 104, 156, 208, 260, 312, 364].map((gx) => (
              <line
                key={`gx-${gx}`}
                x1={gx}
                y1={0}
                x2={gx}
                y2={146}
                stroke="rgba(56, 189, 248, 0.10)"
                strokeWidth={1}
              />
            ))}
            {[36, 73, 110].map((gy) => (
              <line
                key={`gy-${gy}`}
                x1={0}
                y1={gy}
                x2={420}
                y2={gy}
                stroke="rgba(56, 189, 248, 0.10)"
                strokeWidth={1}
              />
            ))}

            {isDynamicMap ? (
              <>
                {/* Tactical Radar Scanline */}
                <line
                  x1={0}
                  y1={scanY}
                  x2={420}
                  y2={scanY}
                  stroke="rgba(56, 189, 248, 0.16)"
                  strokeWidth="1.2"
                />

                {/* Secondary Street Network */}
                {(mm.secondaryPaths ?? []).map((d, idx) => (
                  <path
                    key={`sec-${idx}`}
                    d={d}
                    fill="none"
                    stroke="rgba(148, 163, 184, 0.18)"
                    strokeWidth="1.0"
                  />
                ))}

                {/* Waterway Hydrography Channels */}
                {(mm.waterPaths ?? []).map((d, idx) => (
                  <React.Fragment key={`wat-${idx}`}>
                    <path
                      d={d}
                      fill="none"
                      stroke="rgba(56, 189, 248, 0.22)"
                      strokeWidth="9"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                    <path
                      d={d}
                      fill="none"
                      stroke="rgba(125, 211, 252, 0.48)"
                      strokeWidth="1.8"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </React.Fragment>
                ))}

                {/* Primary Arterial Roads */}
                {(mm.roadPaths ?? []).map((d, idx) => (
                  <path
                    key={`rd-${idx}`}
                    d={d}
                    fill="none"
                    stroke="rgba(148, 163, 184, 0.42)"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                ))}

                {/* Optional Bridge Span */}
                {hasBridgeLine && mm.bridgeLine ? (
                  <line
                    x1={mm.bridgeLine[0]}
                    y1={mm.bridgeLine[1]}
                    x2={mm.bridgeLine[2]}
                    y2={mm.bridgeLine[3]}
                    stroke="rgba(250, 204, 21, 0.65)"
                    strokeWidth="3.2"
                    strokeLinecap="round"
                  />
                ) : null}

                {/* Forensic Tactical Search-Perimeter Ring */}
                {perimR > 0 ? (
                  <circle
                    cx={dx}
                    cy={dy}
                    r={perimR}
                    fill="rgba(239, 68, 68, 0.08)"
                    stroke="rgba(248, 113, 113, 0.44)"
                    strokeWidth="1.2"
                    strokeDasharray="4 3"
                  />
                ) : null}

                {/* Progressive Forensic Route Trace (Crimson Glow + Dashed Core) */}
                {routePct > 0.2 ? (
                  <>
                    <path
                      d={routeD}
                      pathLength={100}
                      fill="none"
                      stroke="rgba(244, 63, 94, 0.30)"
                      strokeWidth="6.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeDasharray={`${routePct.toFixed(2)} 200`}
                    />
                    <path
                      d={routeD}
                      pathLength={100}
                      fill="none"
                      stroke="#F43F5E"
                      strokeWidth="2.4"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeDasharray={buildProgressiveRouteDashArray(routePct)}
                    />
                  </>
                ) : null}

                {/* Point A Amber Pin + Pulse */}
                <circle
                  cx={ox}
                  cy={oy}
                  r={10.5 * pulseRing}
                  fill="none"
                  stroke="#FBBF24"
                  strokeWidth="1.6"
                  opacity={pulseAlpha}
                />
                <circle
                  cx={ox}
                  cy={oy}
                  r={5.5}
                  fill="#F59E0B"
                  stroke="#FFFFFF"
                  strokeWidth="1.8"
                />

                {/* Point B Crimson Pin + Pulse */}
                <circle
                  cx={dx}
                  cy={dy}
                  r={11.5 * pulseRing}
                  fill="none"
                  stroke={ACCENT_ROSE_BORDER}
                  strokeWidth="1.8"
                  opacity={pulseAlpha}
                />
                <circle
                  cx={dx}
                  cy={dy}
                  r={6}
                  fill={ACCENT_ROSE_BORDER}
                  stroke="#FFFFFF"
                  strokeWidth="1.8"
                />

                {/* Deterministic Collision-Free Origin & Dest Callout Pills */}
                <rect
                  x={origPill.rx}
                  y={origPill.ry}
                  width={origPill.w}
                  height={origPill.h}
                  rx={4}
                  fill="rgba(8, 14, 26, 0.92)"
                  stroke="rgba(251, 191, 36, 0.72)"
                  strokeWidth="1.1"
                />
                <text
                  x={origPill.tx}
                  y={origPill.ty}
                  textAnchor="middle"
                  fill="#FEF08A"
                  fontSize={9.5}
                  fontFamily="Consolas, monospace"
                  fontWeight={800}
                >
                  {dynOriginLabel}
                </text>

                <rect
                  x={destPill.rx}
                  y={destPill.ry}
                  width={destPill.w}
                  height={destPill.h}
                  rx={4}
                  fill="rgba(8, 14, 26, 0.92)"
                  stroke="rgba(244, 63, 94, 0.78)"
                  strokeWidth="1.1"
                />
                <text
                  x={destPill.tx}
                  y={destPill.ty}
                  textAnchor="middle"
                  fill="#FDA4AF"
                  fontSize={9.5}
                  fontFamily="Consolas, monospace"
                  fontWeight={800}
                >
                  {dynDestLabel}
                </text>
              </>
            ) : (
              <>
                {/* Winding Rock River Hydrography Channel */}
                <path
                  d="M 148 -4 C 138 34, 118 62, 104 94 C 92 118, 80 132, 68 152"
                  fill="none"
                  stroke="rgba(14, 165, 233, 0.28)"
                  strokeWidth={22}
                  strokeLinecap="round"
                />
                <path
                  d="M 148 -4 C 138 34, 118 62, 104 94 C 92 118, 80 132, 68 152"
                  fill="none"
                  stroke="rgba(56, 189, 248, 0.62)"
                  strokeWidth={2.2}
                  strokeDasharray="5 4"
                />

                {/* Arterial Road Corridors (IL-251 / N. 2nd St & Riverside Bridge) */}
                <path
                  d="M 232 -4 L 208 150 M 14 54 L 408 42 M 22 104 L 396 92"
                  fill="none"
                  stroke="rgba(148, 163, 184, 0.25)"
                  strokeWidth={2}
                />
                {/* Ice Bridge Crossing Span */}
                <line
                  x1={84}
                  y1={102}
                  x2={126}
                  y2={100}
                  stroke="#94A3B8"
                  strokeWidth={4.5}
                />

                {/* Animated Forensic Route Trace (Point A -> Point B) */}
                {showRoute ? (
                  <>
                    <path
                      d="M 304 42 L 220 45 L 212 97 L 106 101"
                      fill="none"
                      stroke="rgba(244, 63, 94, 0.28)"
                      strokeWidth={7}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      pathLength={1}
                      strokeDasharray="1"
                      strokeDashoffset={(1 - routeProgress).toFixed(4)}
                    />
                    <path
                      d="M 304 42 L 220 45 L 212 97 L 106 101"
                      fill="none"
                      stroke="#FBBF24"
                      strokeWidth={2.8}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      pathLength={1}
                      strokeDasharray="1"
                      strokeDashoffset={(1 - routeProgress).toFixed(4)}
                    />
                  </>
                ) : null}

                {/* Origin Pin (Point A: Al Zullo's Remodeling, Loves Park) */}
                <circle
                  cx={304}
                  cy={42}
                  r={11 * pulseRing}
                  fill="none"
                  stroke={showRoute ? ACCENT_CYAN : ACCENT_ROSE_BORDER}
                  strokeWidth={1.8}
                  opacity={pulseAlpha}
                />
                <circle
                  cx={304}
                  cy={42}
                  r={6.5}
                  fill={showRoute ? ACCENT_CYAN : ACCENT_ROSE_BORDER}
                  stroke="#FFFFFF"
                  strokeWidth={2}
                />

                {/* Destination Pin (Point B: Rock River Ice Bridge Recovery) */}
                {showRoute && routeProgress > 0.65 ? (
                  <>
                    <circle
                      cx={106}
                      cy={101}
                      r={12 * pulseRing}
                      fill="none"
                      stroke={ACCENT_ROSE_BORDER}
                      strokeWidth={2}
                      opacity={pulseAlpha}
                    />
                    <circle
                      cx={106}
                      cy={101}
                      r={7}
                      fill={ACCENT_ROSE_BORDER}
                      stroke="#FFFFFF"
                      strokeWidth={2}
                    />
                  </>
                ) : null}

                {/* Map Labels inside Viewport */}
                <text
                  x={16}
                  y={23}
                  fill="#7DD3FC"
                  fontSize={9.5}
                  fontFamily="Consolas, monospace"
                  fontWeight={700}
                  letterSpacing={1}
                >
                  {(mm.corridorLabel || "CASE SECTOR")
                    .slice(0, 22)
                    .toUpperCase()}
                </text>
                <rect
                  x={196}
                  y={14}
                  width={214}
                  height={19}
                  rx={4}
                  fill="rgba(8, 14, 26, 0.90)"
                  stroke="rgba(56, 189, 248, 0.55)"
                />
                <text
                  x={203}
                  y={27}
                  fill="#F8FAFC"
                  fontSize={10.5}
                  fontFamily="Consolas, monospace"
                  fontWeight={800}
                >
                  {mm.originLabel.slice(0, 28).toUpperCase()}
                </text>

                {showRoute && mm.destLabel ? (
                  <g
                    opacity={Math.min(1, Math.max(0, (routeProgress - 0.5) * 2))}
                  >
                    <rect
                      x={12}
                      y={116}
                      width={216}
                      height={20}
                      rx={4}
                      fill="rgba(8, 14, 26, 0.92)"
                      stroke="rgba(244, 63, 94, 0.72)"
                    />
                    <text
                      x={19}
                      y={129.5}
                      fill="#FDA4AF"
                      fontSize={10.5}
                      fontFamily="Consolas, monospace"
                      fontWeight={800}
                    >
                      {mm.destLabel.slice(0, 28).toUpperCase()}
                    </text>
                  </g>
                ) : null}

                {mm.distanceLabel ? (
                  <g>
                    <rect
                      x={262}
                      y={116}
                      width={148}
                      height={20}
                      rx={4}
                      fill="rgba(8, 14, 26, 0.90)"
                      stroke="rgba(251, 191, 36, 0.58)"
                    />
                    <text
                      x={270}
                      y={129.5}
                      fill="#FDE047"
                      fontSize={10.5}
                      fontFamily="Consolas, monospace"
                      fontWeight={800}
                    >
                      {mm.distanceLabel.slice(0, 20).toUpperCase()}
                    </text>
                  </g>
                ) : null}
              </>
            )}
          </svg>
        </div>

        {isDynamicMap ? (
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 8,
              marginTop: 6,
              fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
              fontSize: 10.5,
              fontWeight: 700,
              letterSpacing: "0.06em",
            }}
          >
            <span style={{ color: "#7DD3FC" }}>▸ {dynCorridorLabel}</span>
            {mm.distanceLabel ? (
              <span style={{ color: "#FDE047", fontWeight: 800 }}>
                {mm.distanceLabel.slice(0, 22).toUpperCase()}
              </span>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  }

  if (isForensicWaveform) {
    const rawBins =
      layer.waveformBins && layer.waveformBins.length >= 8
        ? layer.waveformBins
        : Array.from({ length: 48 }, (_, i) =>
            0.28 + 0.55 * Math.abs(Math.sin(i * 0.47 + 0.8))
          );
    const numBars = rawBins.length;
    const playProgress = Math.max(
      0,
      Math.min(1, frame / Math.max(1, durationInFrames - 1))
    );
    const activeIdx = playProgress * (numBars - 1);
    const recBlink = 0.45 + 0.55 * Math.abs(Math.sin(frame * 0.26));
    const curAbsSec = layer.startSec + frame / 30;
    const mmMin = Math.floor(curAbsSec / 60);
    const mmSec = (curAbsSec % 60).toFixed(2).padStart(5, "0");
    const liveTc = `${String(mmMin).padStart(2, "0")}:${mmSec}`;
    const fittedWfTitlePx = fitChyronText({
      text: effectiveText.toUpperCase(),
      maxWidthPx: 416,
      baseFontSize: layer.fontSize || 21,
      minFontSize: 15,
      fontWeight: 800,
      letterSpacingEm: 0.02,
    });

    return (
      <div
        data-hud-preset="forensic-waveform"
        style={{
          position: "absolute",
          ...posStyle,
          opacity: (layer.opacity ?? 1.0) * envCard.opacity,
          transform: composeHudTransform(
            posStyle.transform,
            `translateY(${envCard.offsetPx.toFixed(2)}px)`,
            ovDx,
            ovDy,
            ovScale
          ),
          backgroundColor: "rgba(8, 14, 26, 0.94)",
          color: TEXT_PRIMARY,
          padding: "14px 18px",
          borderRadius: 11,
          border: "1px solid rgba(52, 211, 153, 0.52)",
          borderLeft: "5px solid #34D399",
          fontFamily: FORENSIC_TYPOGRAPHY.fontSans,
          boxShadow: "0 18px 44px rgba(0,0,0,0.72)",
          width: 460,
          pointerEvents: "none",
          zIndex: 1218,
          ...FORENSIC_TYPOGRAPHY.numericStyle,
        }}
      >
        <Pattern11CornerTick accentColor="#34D399" />
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            marginBottom: 6,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span
              style={{
                width: 9,
                height: 9,
                borderRadius: "50%",
                backgroundColor: ACCENT_ROSE_BORDER,
                opacity: recBlink,
                boxShadow: "0 0 10px rgba(244, 63, 94, 0.9)",
                display: "inline-block",
              }}
            />
            <span
              style={{
                backgroundColor: "rgba(16, 185, 129, 0.20)",
                border: "1px solid rgba(52, 211, 153, 0.68)",
                color: "#34D399",
                fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
                fontSize: 12,
                fontWeight: 800,
                letterSpacing: "0.12em",
                padding: "2px 8px",
                borderRadius: 4,
                textTransform: "uppercase",
              }}
            >
              {effectiveBadge || "VOICEPRINT AUDIO LOG"}
            </span>
          </div>
          <span
            style={{
              fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
              fontSize: 12.5,
              fontWeight: 800,
              color: "#6EE7B7",
              letterSpacing: "0.06em",
            }}
          >
            TC {liveTc}
          </span>
        </div>

        <div
          style={{
            fontSize: fittedWfTitlePx,
            fontWeight: 800,
            letterSpacing: "0.02em",
            lineHeight: 1.2,
            textTransform: "uppercase",
            marginBottom: effectiveSubtext ? 3 : 8,
            opacity: envHeadline.opacity,
          }}
        >
          {effectiveText}
        </div>
        {effectiveSubtext ? (
          <div
            style={{
              fontSize: 13.5,
              fontWeight: 600,
              color: TEXT_SUB,
              marginBottom: 8,
              opacity: envSub.opacity,
            }}
          >
            {effectiveSubtext}
          </div>
        ) : null}

        {/* 48-Bin Real Audio Envelope Spectrum */}
        <div
          style={{
            position: "relative",
            width: "100%",
            height: 64,
            borderRadius: 7,
            backgroundColor: "#050A14",
            border: "1px solid rgba(52, 211, 153, 0.30)",
            padding: "4px 6px",
            boxSizing: "border-box",
          }}
        >
          <svg
            width="100%"
            height="100%"
            viewBox="0 0 412 54"
            style={{ display: "block" }}
          >
            <line
              x1={0}
              y1={27}
              x2={412}
              y2={27}
              stroke="rgba(148, 163, 184, 0.24)"
              strokeWidth={1}
            />
            {rawBins.map((ampRaw, idx) => {
              const step = 412 / numBars;
              const bw = Math.max(3.2, step * 0.66);
              const bx = idx * step + (step - bw) * 0.5;
              const dist = Math.abs(idx - activeIdx);
              const liveBoost =
                dist < 2.6
                  ? 1.0 + 0.22 * (1 - dist / 2.6) * Math.abs(Math.sin(frame * 0.65 + idx))
                  : 1.0;
              const amp = Math.max(0.08, Math.min(1.0, ampRaw * liveBoost));
              const halfH = Math.max(2.5, amp * 24);
              const isPlayed = idx <= activeIdx + 0.4;
              const isHead = dist < 1.3;
              const fillCol = isHead
                ? "#FDE047"
                : isPlayed
                  ? "#34D399"
                  : "rgba(148, 163, 184, 0.34)";
              return (
                <rect
                  key={`wb-${idx}`}
                  x={bx}
                  y={27 - halfH}
                  width={bw}
                  height={halfH * 2}
                  rx={1.5}
                  fill={fillCol}
                />
              );
            })}
            <line
              x1={playProgress * 412}
              y1={2}
              x2={playProgress * 412}
              y2={52}
              stroke="#FDE047"
              strokeWidth={1.8}
              opacity={0.92}
            />
          </svg>
        </div>
      </div>
    );
  }

  if (isActStamp) {
    const actNum = Math.max(1, Math.min(9, Math.round(layer.actNumber ?? 1)));
    const targetProgress = Math.max(
      0.12,
      Math.min(1.0, layer.actProgress ?? actNum / 4)
    );
    const barEnd = Math.max(4, Math.min(26, durationInFrames - 2));
    const barScale = interpolate(frame, [2, barEnd], [0, targetProgress], {
      easing: FORENSIC_ENTER_EASE,
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });
    const fittedTitlePx = fitChyronText({
      text: effectiveText.toUpperCase(),
      maxWidthPx: 590,
      baseFontSize: layer.fontSize || 27,
      minFontSize: 18,
      fontWeight: 800,
      letterSpacingEm: 0.03,
    });
    return (
      <div
        data-hud-preset="act-chapter-stamp"
        style={{
          position: "absolute",
          ...posStyle,
          opacity: (layer.opacity ?? 1.0) * envCard.opacity,
          transform: composeHudTransform(
            posStyle.transform,
            `translateX(${(-envCard.offsetPx).toFixed(2)}px)`,
            ovDx,
            ovDy,
            ovScale
          ),
          backgroundColor: PILL_BG_DARK,
          color: TEXT_PRIMARY,
          padding: "16px 24px 14px 24px",
          borderRadius: 10,
          border: "1px solid rgba(56, 189, 248, 0.46)",
          borderLeft: `5px solid ${ACCENT_CYAN}`,
          fontFamily: FORENSIC_TYPOGRAPHY.fontSans,
          boxShadow: "0 16px 38px rgba(0,0,0,0.64)",
          minWidth: 360,
          maxWidth: 640,
          pointerEvents: "none",
          zIndex: 1215,
          ...FORENSIC_TYPOGRAPHY.numericStyle,
        }}
      >
        <Pattern11CornerTick accentColor={ACCENT_CYAN} />
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 14,
            marginBottom: 7,
          }}
        >
          <span
            style={{
              backgroundColor: "rgba(14, 165, 233, 0.22)",
              border: "1px solid rgba(56, 189, 248, 0.68)",
              color: ACCENT_CYAN,
              fontSize: 13,
              fontWeight: 800,
              letterSpacing: "0.14em",
              padding: "3px 9px",
              borderRadius: 4,
              textTransform: "uppercase",
            }}
          >
            {effectiveBadge || `ACT 0${actNum}`}
          </span>
          {effectiveSubtext ? (
            <span
              style={{
                fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
                fontSize: 14,
                fontWeight: 700,
                color: TEXT_SUB,
                letterSpacing: "0.08em",
                textTransform: "uppercase",
                opacity: envSub.opacity,
              }}
            >
              {effectiveSubtext}
            </span>
          ) : null}
        </div>
        <div
          style={{
            fontSize: fittedTitlePx,
            fontWeight: 800,
            letterSpacing: "0.03em",
            lineHeight: 1.2,
            marginBottom: 11,
            textTransform: "uppercase",
            opacity: envHeadline.opacity,
            transform: `translateY(${envHeadline.offsetPx.toFixed(2)}px)`,
          }}
        >
          {effectiveText}
        </div>
        <div
          style={{
            width: "100%",
            height: 3,
            backgroundColor: "rgba(148, 163, 184, 0.24)",
            borderRadius: 2,
            overflow: "hidden",
          }}
        >
          <div
            style={{
              width: "100%",
              height: "100%",
              background: `linear-gradient(90deg, ${ACCENT_CYAN} 0%, ${ACCENT_ROSE_BORDER} 100%)`,
              transform: `scaleX(${barScale.toFixed(4)})`,
              transformOrigin: "left center",
            }}
          />
        </div>
      </div>
    );
  }

  if (isEvidenceChain) {
    const fullText = effectiveText || "";
    const revealFrames = Math.min(
      24,
      Math.max(6, Math.floor(durationInFrames * 0.35))
    );
    const charCount = Math.max(
      1,
      Math.round(
        interpolate(
          frame,
          [0, Math.max(1, revealFrames)],
          [1, Math.max(1, fullText.length)],
          {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }
        )
      )
    );
    const typedText = fullText.slice(0, charCount);
    const pulseDot = 0.55 + 0.45 * Math.sin(frame * 0.35);
    const fittedChainPx = fitChyronText({
      text: fullText,
      maxWidthPx: 572,
      baseFontSize: layer.fontSize || 25,
      minFontSize: 17,
      fontWeight: 800,
      isMono: true,
      letterSpacingEm: 0.015,
    });

    return (
      <div
        data-hud-preset="evidence-chain-badge"
        style={{
          position: "absolute",
          ...posStyle,
          opacity: (layer.opacity ?? 1.0) * envCard.opacity,
          transform: composeHudTransform(
            posStyle.transform,
            `translateY(${envCard.offsetPx.toFixed(2)}px)`,
            ovDx,
            ovDy,
            ovScale
          ),
          backgroundColor: PILL_BG_DARK,
          color: TEXT_PRIMARY,
          padding: "16px 22px",
          borderRadius: 10,
          border: "1px solid rgba(225, 29, 72, 0.52)",
          borderLeft: `5px solid ${ACCENT_ROSE_BORDER}`,
          fontFamily: FORENSIC_TYPOGRAPHY.fontSans,
          boxShadow: "0 16px 40px rgba(0,0,0,0.66)",
          maxWidth: 620,
          pointerEvents: "none",
          zIndex: 1218,
          ...FORENSIC_TYPOGRAPHY.numericStyle,
        }}
      >
        <Pattern11CornerTick accentColor={ACCENT_ROSE_AA} />
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 9,
            marginBottom: 7,
          }}
        >
          <span
            style={{
              width: 8,
              height: 8,
              borderRadius: "50%",
              backgroundColor: ACCENT_ROSE_BORDER,
              opacity: pulseDot,
              boxShadow: "0 0 10px rgba(225, 29, 72, 0.85)",
              display: "inline-block",
              flexShrink: 0,
            }}
          />
          <span
            style={{
              fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
              fontSize: 13.5,
              fontWeight: 800,
              letterSpacing: "0.12em",
              color: ACCENT_ROSE_AA,
              textTransform: "uppercase",
            }}
          >
            {effectiveBadge || "CHAIN OF CUSTODY"}
          </span>
          {effectiveSubtext ? (
            <span
              style={{
                fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
                fontSize: 13.5,
                fontWeight: 700,
                color: ACCENT_CYAN,
                letterSpacing: "0.06em",
                textTransform: "uppercase",
              }}
            >
              · {effectiveSubtext}
            </span>
          ) : null}
        </div>
        <div
          style={{
            fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
            fontSize: fittedChainPx,
            fontWeight: 800,
            letterSpacing: "0.015em",
            lineHeight: 1.24,
            marginBottom: layer.lines && layer.lines.length > 0 ? 8 : 0,
            opacity: envHeadline.opacity,
            transform: `translateY(${envHeadline.offsetPx.toFixed(2)}px)`,
          }}
        >
          {typedText}
          {frame < revealFrames ? (
            <span style={{ color: ACCENT_CYAN, marginLeft: 2 }}>▍</span>
          ) : null}
        </div>
        {layer.lines && layer.lines.length > 0 ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            {layer.lines.map((ln, idx) => {
              const lineEnv = computeStaggeredEnvelope(
                frame,
                durationInFrames,
                FORENSIC_LINE_STAGGER_FRAMES * (2 + idx),
                8
              );
              return (
                <div
                  key={idx}
                  style={{
                    fontSize: 17.5,
                    fontWeight: 500,
                    color: TEXT_SECONDARY,
                    lineHeight: 1.3,
                    paddingLeft: 10,
                    borderLeft: "2px solid rgba(56, 189, 248, 0.50)",
                    opacity: lineEnv.opacity,
                    transform: `translateY(${lineEnv.offsetPx.toFixed(2)}px)`,
                  }}
                >
                  {ln}
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    );
  }

  if (isWitnessChyron) {
    const chyronPos: React.CSSProperties =
      layer.position === "bottom-left"
        ? { bottom: 56, left: FORENSIC_TYPOGRAPHY.safeMarginXPx }
        : posStyle;
    const fittedWitnessNamePx = fitChyronText({
      text: effectiveText,
      maxWidthPx: 512,
      baseFontSize: layer.fontSize || 28,
      minFontSize: 19,
      fontWeight: 800,
      letterSpacingEm: 0.015,
    });
    const fittedWitnessRolePx = effectiveSubtext
      ? fitChyronText({
          text: effectiveSubtext,
          maxWidthPx: 512,
          baseFontSize: 16,
          minFontSize: 13,
          fontWeight: 600,
          letterSpacingEm: 0.01,
        })
      : 16;

    return (
      <div
        data-hud-preset="witness-chyron"
        style={{
          position: "absolute",
          ...chyronPos,
          opacity: (layer.opacity ?? 1.0) * envCard.opacity,
          transform: composeHudTransform(
            chyronPos.transform,
            `translateX(${(-envCard.offsetPx).toFixed(2)}px)`,
            ovDx,
            ovDy,
            ovScale
          ),
          backgroundColor: PILL_BG_DARK,
          color: TEXT_PRIMARY,
          padding: "12px 22px",
          borderRadius: 9,
          border: "1px solid rgba(56, 189, 248, 0.46)",
          borderLeft: `5px solid ${ACCENT_CYAN}`,
          fontFamily: FORENSIC_TYPOGRAPHY.fontSans,
          boxShadow: "0 12px 32px rgba(0,0,0,0.62)",
          maxWidth: 560,
          pointerEvents: "none",
          zIndex: 1212,
          ...FORENSIC_TYPOGRAPHY.numericStyle,
        }}
      >
        <Pattern11CornerTick accentColor={ACCENT_CYAN} />
        <div
          style={{
            fontSize: 12,
            fontWeight: 800,
            letterSpacing: "0.14em",
            color: ACCENT_CYAN,
            textTransform: "uppercase",
            marginBottom: 3,
          }}
        >
          {effectiveBadge || "WITNESS TESTIMONY"}
        </div>
        <div
          style={{
            fontSize: fittedWitnessNamePx,
            fontWeight: 800,
            letterSpacing: "0.015em",
            lineHeight: 1.18,
            opacity: envHeadline.opacity,
            transform: `translateY(${envHeadline.offsetPx.toFixed(2)}px)`,
          }}
        >
          {effectiveText}
        </div>
        {effectiveSubtext ? (
          <div
            style={{
              fontSize: fittedWitnessRolePx,
              fontWeight: 600,
              color: TEXT_SUB,
              marginTop: 3,
              opacity: envSub.opacity,
              transform: `translateY(${envSub.offsetPx.toFixed(2)}px)`,
            }}
          >
            {effectiveSubtext}
          </div>
        ) : null}
      </div>
    );
  }

  if (isHud) {
    const fittedHudTitlePx = fitChyronText({
      text: effectiveText,
      maxWidthPx: 568,
      baseFontSize: layer.fontSize || 28,
      minFontSize: 18,
      fontWeight: 800,
      letterSpacingEm: 0.01,
    });

    return (
      <div
        data-hud-preset="forensic-hud"
        style={{
          position: "absolute",
          ...posStyle,
          opacity: (layer.opacity ?? 1.0) * envCard.opacity,
          transform: composeHudTransform(
            posStyle.transform,
            `translateY(${envCard.offsetPx.toFixed(2)}px)`,
            ovDx,
            ovDy,
            ovScale
          ),
          backgroundColor: PILL_BG_DARK,
          color: TEXT_PRIMARY,
          padding: "18px 24px",
          borderRadius: 12,
          border: "1px solid rgba(56, 189, 248, 0.42)",
          borderLeft: `6px solid ${ACCENT_ROSE_BORDER}`,
          fontFamily: FORENSIC_TYPOGRAPHY.fontSans,
          boxShadow: "0 16px 40px rgba(0,0,0,0.66)",
          maxWidth: 620,
          pointerEvents: "none",
          zIndex: 1210,
          ...FORENSIC_TYPOGRAPHY.numericStyle,
        }}
      >
        <Pattern11CornerTick accentColor={ACCENT_CYAN} />
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: FORENSIC_TYPOGRAPHY.gapHeaderPx,
            marginBottom: 8,
          }}
        >
          <span
            style={{
              backgroundColor: ACCENT_ROSE_BADGE_BG,
              color: "#FFFFFF",
              fontSize: 14,
              fontWeight: 800,
              letterSpacing: "0.12em",
              padding: "3px 9px",
              borderRadius: 4,
              textTransform: "uppercase",
            }}
          >
            {effectiveBadge || "FORENSIC ANALYSIS"}
          </span>
          {effectiveSubtext ? (
            <span
              style={{
                fontSize: 16,
                fontWeight: 600,
                color: ACCENT_CYAN,
                letterSpacing: "0.05em",
                textTransform: "uppercase",
              }}
            >
              {effectiveSubtext}
            </span>
          ) : null}
        </div>
        <div
          style={{
            fontSize: fittedHudTitlePx,
            fontWeight: 800,
            letterSpacing: "0.01em",
            lineHeight: 1.22,
            marginBottom: layer.lines && layer.lines.length > 0 ? 10 : 0,
            opacity: envHeadline.opacity,
            transform: `translateY(${envHeadline.offsetPx.toFixed(2)}px)`,
          }}
        >
          {effectiveText}
        </div>
        {layer.lines && layer.lines.length > 0 ? (
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: FORENSIC_TYPOGRAPHY.gapLinesPx,
            }}
          >
            {layer.lines.map((ln, idx) => {
              const lineEnv = computeStaggeredEnvelope(
                frame,
                durationInFrames,
                FORENSIC_LINE_STAGGER_FRAMES * (2 + idx),
                8
              );
              return (
                <div
                  key={idx}
                  style={{
                    fontSize: 19,
                    fontWeight: 500,
                    color: TEXT_SECONDARY,
                    lineHeight: 1.32,
                    paddingLeft: 10,
                    borderLeft: "2px solid rgba(148, 163, 184, 0.50)",
                    opacity: lineEnv.opacity,
                    transform: `translateY(${lineEnv.offsetPx.toFixed(2)}px)`,
                  }}
                >
                  {ln}
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    );
  }

  const baseMaxWidth = isChapter ? 760 : 620;
  const fittedDefaultPx = fitChyronText({
    text: effectiveText,
    maxWidthPx: baseMaxWidth - 48,
    baseFontSize: layer.fontSize || 34,
    minFontSize: isWatermark ? 14 : 18,
    fontWeight: 700,
    letterSpacingEm: isWatermark ? 0.12 : 0.02,
  });
  const resolvedPillBg = isWatermark
    ? layer.backgroundColor
    : ensureWcagPillBg(layer.backgroundColor, 0.92);

  return (
    <div
      data-hud-preset={layer.stylePreset}
      style={{
        position: "absolute",
        ...posStyle,
        opacity:
          (layer.opacity ?? 1.0) * (isWatermark ? 1.0 : envCard.opacity),
        transform: composeHudTransform(
          posStyle.transform,
          isWatermark ? "" : `translateY(${envCard.offsetPx.toFixed(2)}px)`,
          ovDx,
          ovDy,
          ovScale
        ),
        backgroundColor: resolvedPillBg,
        color: layer.color || TEXT_PRIMARY,
        padding: isWatermark
          ? "8px 18px"
          : isChapter
            ? "16px 28px"
            : "14px 24px",
        borderRadius: isWatermark ? 6 : 10,
        borderLeft:
          layer.stylePreset === "forensic-lower-third"
            ? `5px solid ${ACCENT_ROSE_BORDER}`
            : isQuoteCallout
              ? `5px solid ${ACCENT_CYAN}`
              : isChapter
                ? `5px solid ${ACCENT_AMBER_BORDER}`
                : undefined,
        fontFamily: FORENSIC_TYPOGRAPHY.fontSans,
        boxShadow: isWatermark ? "none" : "0 10px 30px rgba(0,0,0,0.56)",
        maxWidth: isWatermark ? undefined : baseMaxWidth,
        pointerEvents: "none",
        zIndex: isQuoteCallout ? 1218 : 1200,
        ...FORENSIC_TYPOGRAPHY.numericStyle,
      }}
    >
      {effectiveBadge ? (
        <div
          style={{
            fontSize: 13,
            fontWeight: 800,
            letterSpacing: "0.14em",
            color: isChapter
              ? ACCENT_AMBER
              : isQuoteCallout
                ? ACCENT_CYAN
                : ACCENT_ROSE_AA,
            textTransform: "uppercase",
            marginBottom: 4,
          }}
        >
          {effectiveBadge}
        </div>
      ) : null}
      <div
        style={{
          fontSize: fittedDefaultPx,
          fontWeight: 700,
          letterSpacing: isWatermark ? "0.12em" : "0.02em",
          lineHeight: 1.2,
          opacity: isWatermark ? 1.0 : envHeadline.opacity,
          transform: isWatermark
            ? undefined
            : `translateY(${envHeadline.offsetPx.toFixed(2)}px)`,
        }}
      >
        {effectiveText}
      </div>
      {effectiveSubtext ? (
        <div
          style={{
            fontSize: Math.max(14, Math.round(fittedDefaultPx * 0.62)),
            fontWeight: 500,
            color: TEXT_SUB,
            marginTop: 4,
            opacity: isWatermark ? 1.0 : envSub.opacity,
            transform: isWatermark
              ? undefined
              : `translateY(${envSub.offsetPx.toFixed(2)}px)`,
          }}
        >
          {effectiveSubtext}
        </div>
      ) : null}
    </div>
  );
});
TextOverlayItem.displayName = "TextOverlayItem";

/**
 * Isolated leaf component: shifts a cached 256x256 neutral-midpoint (mean=128)
 * grain tile on GPU without re-rendering the 200+ <Series.Sequence> composition tree.
 */
const FilmGrainLayer = React.memo<{ intensity: number }>(({ intensity }) => {
  const frame = useCurrentFrame();
  const noiseTileUri = useMemo(() => getStaticNoiseTileDataUri(), []);
  if (intensity <= 0) {
    return null;
  }
  const shiftX = (frame * 73) % 256;
  const shiftY = (frame * 137) % 256;
  return (
    <div
      data-forensic-grain="tile-256"
      style={{
        ...FULL_LAYER_BOX,
        pointerEvents: "none",
        mixBlendMode: "overlay",
        opacity: intensity,
        backgroundImage: `url("${noiseTileUri}")`,
        backgroundRepeat: "repeat",
        backgroundSize: "256px 256px",
        backgroundPosition: `${shiftX}px ${shiftY}px`,
        zIndex: 1400,
      }}
    />
  );
});
FilmGrainLayer.displayName = "FilmGrainLayer";

/**
 * Isolated leaf component: fades to black strictly in the final 45 frames (1.5s).
 */
const OutroCurtainLayer = React.memo<{ totalFrames: number }>(
  ({ totalFrames }) => {
    const frame = useCurrentFrame();
    if (totalFrames <= 90 || frame < totalFrames - 45) {
      return null;
    }
    const curtainOpacity = interpolate(
      frame,
      [totalFrames - 45, totalFrames - 1],
      [0, 1],
      { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
    );
    return (
      <div
        style={{
          ...FULL_LAYER_BOX,
          pointerEvents: "none",
          backgroundColor: "#000000",
          opacity: curtainOpacity,
          zIndex: 1500,
        }}
      />
    );
  }
);
OutroCurtainLayer.displayName = "OutroCurtainLayer";

const stripInternalEpPrefix = (raw: string): string =>
  String(raw || "")
    .replace(/^(?:cold_open_)?s\d{1,2}[-_.]?e\d{1,2}[-_.]?/i, "")
    .replace(/\bS\d{1,2}[-·._]?E\d{1,2}\b/gi, "")
    .trim();

/**
 * Isolated leaf component: mounted ONLY when `globalEffects.showDebugHud === true`.
 */
const DebugHudLayer = React.memo<{
  durationSec: number;
  fps: number;
  part1DurationSec: number;
  audioSrc?: string;
  overlays: OverlaySlot[];
  chronoRankById: Map<string, number>;
  activeVocalWindows: VocalIsolationSegment[];
}>(
  ({
    durationSec,
    fps,
    part1DurationSec,
    audioSrc,
    overlays,
    chronoRankById,
    activeVocalWindows,
  }) => {
    const frame = useCurrentFrame();
    const currentSec = frame / fps;
    const activeOverlay = overlays
      .filter(
        (o) =>
          o.enabled !== false && currentSec >= o.startSec && currentSec < o.endSec
      )
      .sort(
        (a, b) =>
          computeOverlayVisualZIndex(b, chronoRankById.get(b.id) ?? 0) -
          computeOverlayVisualZIndex(a, chronoRankById.get(a.id) ?? 0)
      )[0];
    const activeVocalSeg = activeVocalWindows.find(
      (s) => currentSec >= s.startSec && currentSec < s.endSec
    );

    return (
      <div
        style={{
          position: "absolute",
          top: 24,
          left: 24,
          backgroundColor: PILL_BG_DARK,
          color: TEXT_PRIMARY,
          padding: "12px 18px",
          borderRadius: 10,
          fontFamily: FORENSIC_TYPOGRAPHY.fontMono,
          fontSize: 20,
          border: "1px solid rgba(148, 163, 184, 0.38)",
          zIndex: 1600,
          ...FORENSIC_TYPOGRAPHY.numericStyle,
        }}
      >
        <div>
          <strong>FORENSIC TIMELINE INSPECTOR</strong>
        </div>
        <div>
          Time: {currentSec.toFixed(2)}s / {durationSec.toFixed(1)}s (Frame{" "}
          {frame})
        </div>
        <div>
          Active Video:{" "}
          {activeOverlay
            ? `Tầng ${activeOverlay.trackIndex ?? 2} Overlay #${activeOverlay.slot} [${activeOverlay.type}] - ${stripInternalEpPrefix(activeOverlay.label)}`
            : currentSec < part1DurationSec
              ? "Tầng 1 Original Episode (Witness Lip-Sync Window)"
              : "Tầng 1 Static Skyscraper Tail"}
        </div>
        <div>
          Active Audio:{" "}
          {audioSrc
            ? `Mastered UVR5+Suno Stem (${stripInternalEpPrefix(audioSrc.split("/").pop() || "")})`
            : activeVocalSeg
              ? `AI VOCAL ONLY [${activeVocalSeg.startSec}s-${activeVocalSeg.endSec}s] (Music Removed - ${activeVocalSeg.modelUsed})`
              : "Original Episode Audio"}
        </div>
      </div>
    );
  }
);
DebugHudLayer.displayName = "DebugHudLayer";

const ALPHA_CAPABLE_IMAGE_EXT_RE = /\.(?:png|webp|gif|svg|avif)(?:$|[?#])/i;

const isEnvV1CullingDisabled = (): boolean => {
  try {
    return (
      typeof process !== "undefined" &&
      Boolean(process.env) &&
      process.env.FORENSIC_DISABLE_V1_CULLING === "1"
    );
  } catch {
    return false;
  }
};

/**
 * Safety Lock #A1: Precomputes an exact integer-frame mask (`Uint8Array(part1Frames)`)
 * marking frames `0 <= frame < part1Frames` where `Track V1` is 100.000% guaranteed
 * full-frame opaquely occluded (`0.0px` RGB difference) by an enabled Tầng 2/3/4 overlay,
 * with strict 2-frame pre/post mount guardbands around every witness gap and transition.
 */
const buildTrackV1GuaranteedOccludedMask = (
  part1Frames: number,
  totalFrames: number,
  fps: number,
  overlayGroups: readonly (readonly OverlaySlot[])[],
  overrideMap: Map<string, TimelineOverride>
): Uint8Array => {
  if (part1Frames <= 4) {
    return new Uint8Array(Math.max(0, part1Frames));
  }

  const rawOpaque = new Uint8Array(part1Frames);
  const forceKeepMounted = new Uint8Array(part1Frames);
  const kbEase = Easing.inOut(Easing.sin);

  for (const group of overlayGroups) {
    for (const item of group) {
      if (item.enabled === false) continue;
      const startFrame = secToFrames(item.startSec, fps);
      const endFrame = Math.min(totalFrames, secToFrames(item.endSec, fps));
      const durFrames = endFrame - startFrame;
      if (durFrames <= 0 || startFrame >= part1Frames) continue;

      const overlayOverride = lookupTimelineOverride(
        overrideMap,
        "overlay",
        item.id,
        item.slot
      );
      if (overlayOverride?.enabled === false) continue;

      const rawTransF =
        item.transitionFrames > 0 && durFrames > item.transitionFrames
          ? Math.ceil(item.transitionFrames)
          : 0;
      const preset = item.transitionPreset ?? "none";
      const rawActDur = Math.min(
        Math.max(1, durFrames - 1),
        Math.max(2, item.transitionDurationFrames || 6)
      );
      const actDissolveF =
        preset === "act-optical-dissolve" && durFrames > rawActDur
          ? Math.ceil(rawActDur)
          : 0;
      const entryFadeFrames = Math.max(rawTransF, actDissolveF);

      // Keep Track V1 mounted across all Stage-1 cross-dissolves & Act optical dissolves (+2f guardband)
      if (entryFadeFrames > 0) {
        const keepStart = Math.max(0, startFrame - 2);
        const keepEnd = Math.min(
          part1Frames,
          startFrame + entryFadeFrames + 2
        );
        for (let f = keepStart; f < keepEnd; f++) {
          forceKeepMounted[f] = 1;
        }
      }

      const rawSrc = (item.src || "").trim();
      if (!rawSrc) continue;
      if (item.type === "IMAGE" && ALPHA_CAPABLE_IMAGE_EXT_RE.test(rawSrc)) {
        continue;
      }

      const ovOpacity = (overlayOverride as { opacity?: unknown } | undefined)
        ?.opacity;
      const effectiveOpacity =
        typeof ovOpacity === "number" ? ovOpacity : (item.opacity ?? 1.0);
      if (effectiveOpacity < 0.999) continue;
      if (Math.abs(item.rotationDeg ?? 0) > 1e-4) continue;

      const safeDurF = Math.max(1, durFrames);
      const srcLower = rawSrc.toLowerCase();
      const isPortrait =
        srcLower.includes("/nan_nhan/") || srcLower.includes("/hung_thu/");
      const originStr =
        item.focalOrigin || (isPortrait ? "center 28%" : "center center");
      const [oxFrac, oyFrac] = parseFocalOriginFractions(originStr);

      const ovDx = overlayOverride?.offsetX ?? 0;
      const ovDy = overlayOverride?.offsetY ?? 0;
      const ovScale = overlayOverride?.scale ?? 1.0;

      const docHighlights = item.documentHighlights ?? [];
      const rawHasDocHighlights =
        item.type === "IMAGE" && docHighlights.length > 0 && !isPortrait;
      const reticleOverride = lookupTimelineOverride(
        overrideMap,
        "reticle",
        item.id,
        item.slot
      );
      const highlightOverride =
        lookupTimelineOverride(
          overrideMap,
          "highlight",
          item.id,
          item.slot
        ) ?? reticleOverride;
      const hasDocHighlights =
        rawHasDocHighlights && highlightOverride?.enabled !== false;

      const pInt = Math.max(0, Math.min(0.65, item.parallaxIntensity ?? 0.32));
      const hasDepthParallax =
        item.type === "IMAGE" &&
        Boolean(item.depthMapSrc) &&
        pInt > 0.02 &&
        !rawHasDocHighlights &&
        !hasDocHighlights;

      const hasCustomPanX =
        item.panXStart !== undefined || item.panXEnd !== undefined;
      const hasCustomPanY =
        item.panYStart !== undefined || item.panYEnd !== undefined;
      const hasExplicitZoom =
        item.zoomStart !== undefined || item.zoomEnd !== undefined;

      const opaqueFrom = Math.max(0, startFrame + entryFadeFrames);
      const opaqueTo = Math.min(part1Frames, endFrame);

      // Fast path when flat non-blurred IMAGE/VIDEO has zero pan and scale >= 1.0
      if (
        !hasDepthParallax &&
        !hasCustomPanX &&
        !hasCustomPanY &&
        item.kenBurns !== "pan-left" &&
        item.kenBurns !== "pan-right" &&
        Math.abs(ovDx) <= 1e-4 &&
        Math.abs(ovDy) <= 1e-4 &&
        (item.scale ?? 1.0) * ovScale >= 1.0 &&
        (item.zoomStart ?? 1.0) >= 1.0 &&
        (item.zoomEnd ?? 1.0) >= 1.0
      ) {
        for (let f = opaqueFrom; f < opaqueTo; f++) {
          rawOpaque[f] = 1;
        }
        continue;
      }

      const shutterDurF =
        preset === "evidence-flashbulb"
          ? Math.min(
              Math.max(1, safeDurF - 1),
              Math.max(2, item.transitionDurationFrames || 4)
            )
          : preset === "crime-shutter"
            ? Math.min(
                Math.max(1, safeDurF - 1),
                Math.max(2, item.transitionDurationFrames || 3)
              )
            : 0;

      for (let f = opaqueFrom; f < opaqueTo; f++) {
        if (rawOpaque[f] === 1) continue;
        const localFrame = f - startFrame;

        let shutterScale = 1.0;
        if (preset === "evidence-flashbulb") {
          shutterScale = interpolate(localFrame, [0, shutterDurF], [1.026, 1.0], {
            easing: Easing.out(Easing.cubic),
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
        } else if (preset === "crime-shutter") {
          shutterScale = interpolate(localFrame, [0, shutterDurF], [1.016, 1.0], {
            easing: Easing.out(Easing.cubic),
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
        }

        let kbScale = 1.0;
        let kbTranslateX = 0;
        let kbTranslateY = 0;
        if (item.kenBurns === "pan-left") {
          kbScale = 1.06;
          kbTranslateX = interpolate(localFrame, [0, safeDurF], [25, -25], {
            easing: kbEase,
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
        } else if (item.kenBurns === "pan-right") {
          kbScale = 1.06;
          kbTranslateX = interpolate(localFrame, [0, safeDurF], [-25, 25], {
            easing: kbEase,
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
        } else if (item.kenBurns === "zoom-in") {
          const zs = item.zoomStart ?? 1.0;
          const ze = item.zoomEnd ?? 1.08;
          kbScale = interpolatePerceptualScale(
            localFrame,
            safeDurF,
            zs,
            ze,
            kbEase
          );
        } else if (item.kenBurns === "zoom-out") {
          const zs = item.zoomStart ?? 1.08;
          const ze = item.zoomEnd ?? 1.0;
          kbScale = interpolatePerceptualScale(
            localFrame,
            safeDurF,
            zs,
            ze,
            kbEase
          );
        }

        if (hasExplicitZoom) {
          const zs =
            item.zoomStart ?? (item.kenBurns === "zoom-out" ? 1.08 : 1.0);
          const ze =
            item.zoomEnd ?? (item.kenBurns === "zoom-in" ? 1.08 : zs);
          kbScale = interpolatePerceptualScale(
            localFrame,
            safeDurF,
            zs,
            ze,
            kbEase
          );
        }
        if (hasCustomPanX) {
          kbTranslateX = interpolate(
            localFrame,
            [0, safeDurF],
            [item.panXStart ?? 0, item.panXEnd ?? 0],
            { easing: kbEase, extrapolateLeft: "clamp", extrapolateRight: "clamp" }
          );
        }
        if (hasCustomPanY) {
          kbTranslateY = interpolate(
            localFrame,
            [0, safeDurF],
            [item.panYStart ?? 0, item.panYEnd ?? 0],
            { easing: kbEase, extrapolateLeft: "clamp", extrapolateRight: "clamp" }
          );
        }

        const rawTx = kbTranslateX + ovDx;
        const rawTy = kbTranslateY + ovDy;
        const baseTargetScale =
          (item.scale ?? 1.0) * kbScale * shutterScale * ovScale;

        if (hasDepthParallax) {
          const gentleDriftX =
            Math.abs(rawTx) < 0.25 && Math.abs(rawTy) < 0.25
              ? interpolate(localFrame, [0, safeDurF], [-9 * pInt, 9 * pInt], {
                  easing: kbEase,
                  extrapolateLeft: "clamp",
                  extrapolateRight: "clamp",
                })
              : 0;
          const dofBlur =
            item.enableMicroDof && !isPortrait
              ? interpolate(
                  localFrame,
                  [0, Math.min(24, safeDurF)],
                  [1.3, 0.35],
                  { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
                )
              : 0;
          const bgPanFactor = 1.0 - 0.85 * pInt;
          const bgScaleTarget =
            (1.0 +
              (baseTargetScale - 1.0) * Math.max(0.55, 1.0 - 0.65 * pInt)) *
            (dofBlur > 0.03 ? 1.015 : 1.0);
          const { minEdgeMarginPx } = computeOverscanMetrics(
            rawTx * bgPanFactor - gentleDriftX * 0.6,
            rawTy * bgPanFactor,
            bgScaleTarget,
            oxFrac,
            oyFrac
          );
          const reqMarginPx =
            dofBlur > 0.03 ? Math.ceil(4.0 * dofBlur) + 1.0 : 0.0;
          if (minEdgeMarginPx >= reqMarginPx) {
            rawOpaque[f] = 1;
          }
        } else {
          const { minEdgeMarginPx } = computeOverscanMetrics(
            rawTx,
            rawTy,
            baseTargetScale,
            oxFrac,
            oyFrac
          );
          if (minEdgeMarginPx >= 0.0) {
            rawOpaque[f] = 1;
          }
        }
      }
    }
  }

  // Enforce strict 2-frame guardband on BOTH ends (`[f-2 .. f+2]` all opaque and not in transition)
  const guaranteedOccluded = new Uint8Array(part1Frames);
  for (let f = 2; f < part1Frames - 2; f++) {
    if (
      forceKeepMounted[f] === 0 &&
      rawOpaque[f - 2] === 1 &&
      rawOpaque[f - 1] === 1 &&
      rawOpaque[f] === 1 &&
      rawOpaque[f + 1] === 1 &&
      rawOpaque[f + 2] === 1
    ) {
      guaranteedOccluded[f] = 1;
    }
  }
  return guaranteedOccluded;
};

/**
 * Isolated leaf component for Track V1 so `useCurrentFrame()` never triggers
 * re-renders across the 200+ `<Series.Sequence>` overlay nodes.
 */
const TrackV1MainLayer = React.memo<{
  mainTrack: ForensicTimelineProps["mainTrack"];
  mainVideoResolved: string;
  mainTrimBeforeFrames: number;
  computeMainTrackVolume: (localFrame: number) => number;
  occludedMask: Uint8Array;
  allowV1Culling: boolean;
}>(
  ({
    mainTrack,
    mainVideoResolved,
    mainTrimBeforeFrames,
    computeMainTrackVolume,
    occludedMask,
    allowV1Culling,
  }) => {
    const localFrame = useCurrentFrame();
    const isTrackV1GuaranteedOccluded =
      allowV1Culling &&
      localFrame >= 0 &&
      localFrame < occludedMask.length &&
      occludedMask[localFrame] === 1;

    if (isTrackV1GuaranteedOccluded) {
      return (
        <div
          data-track-v1-culled="true"
          style={{ ...FULL_LAYER_BOX, backgroundColor: "#000000" }}
        />
      );
    }

    const v1Scale = mainTrack.scale ?? 1.0;
    const rawV1TransY = mainTrack.transY ?? 0;
    const clampedV1TransY =
      v1Scale > 1.05
        ? (() => {
            const maxSafeTy = Math.max(
              0,
              (v1Scale - 1.0) / (2.0 * v1Scale) - 0.002
            );
            return Math.max(-maxSafeTy, Math.min(maxSafeTy, rawV1TransY));
          })()
        : rawV1TransY;

    return (
      <OffthreadVideo
        showInTimeline={false}
        src={mainVideoResolved}
        startFrom={mainTrimBeforeFrames}
        muted={Boolean(mainTrack.audioSrc)}
        volume={mainTrack.audioSrc ? 0 : computeMainTrackVolume}
        playbackRate={mainTrack.playbackRate ?? 1.0}
        style={{
          width: "100%",
          height: "100%",
          objectFit: v1Scale > 1.05 ? "contain" : "cover",
          transform: `scale(${v1Scale}) translate(${
            (mainTrack.transX ?? 0) * 100
          }%, ${clampedV1TransY * 100}%) rotate(${
            mainTrack.rotationDeg ?? 0.0
          }deg)`,
        }}
      />
    );
  }
);
TrackV1MainLayer.displayName = "TrackV1MainLayer";

export const ForensicDocumentaryComposition: React.FC<
  ForensicTimelineProps
> = ({
  compositionId,
  durationSec,
  mainTrack,
  vocalIsolationSegments,
  overlays,
  textLayers,
  overrides,
  globalEffects,
  skipInternalAudio,
  disableV1Culling,
}) => {
  useForensicFontsReady();
  const { fps } = useVideoConfig();

  const totalFrames = secToFrames(durationSec, fps);
  const part1Frames = Math.min(
    totalFrames,
    secToFrames(mainTrack.part1DurationSec, fps)
  );
  const part2Frames = Math.max(0, totalFrames - part1Frames);
  const mainTrimBeforeFrames = secToFrames(mainTrack.trimBeforeSec || 0, fps);

  const mainVideoResolved = useMemo(
    () => resolveMediaUrl(mainTrack.videoSrc),
    [mainTrack.videoSrc]
  );
  const tailImageResolved = useMemo(
    () => resolveMediaUrl(mainTrack.tailImageSrc),
    [mainTrack.tailImageSrc]
  );

  const activeVocalWindows = useMemo(
    () =>
      (vocalIsolationSegments || []).filter(
        (s) => s.enabled !== false && s.endSec > s.startSec && Boolean(s.vocalAudioSrc)
      ),
    [vocalIsolationSegments]
  );

  // Per-frame volume callback for Track V1: smoothly mutes original copyrighted music ONLY inside specified vocalIsolationSegments!
  const computeMainTrackVolume = useCallback(
    (localFrame: number): number => {
      const baseVol = mainTrack.volume ?? 1.0;
      if (activeVocalWindows.length === 0) {
        return baseVol;
      }
      const fadeF = 2; // ~66ms click-free crossfade at 30fps
      for (const seg of activeVocalWindows) {
        const sF = secToFrames(seg.startSec, fps);
        const eF = secToFrames(seg.endSec, fps);
        if (localFrame >= sF && localFrame < eF) {
          const duckTarget = baseVol * (seg.originalDuckLevel ?? 0.0);
          if (eF - sF > fadeF * 2) {
            if (localFrame < sF + fadeF) {
              return interpolate(
                localFrame,
                [sF, sF + fadeF],
                [baseVol, duckTarget],
                { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
              );
            }
            if (localFrame >= eF - fadeF) {
              return interpolate(
                localFrame,
                [eF - fadeF, eF],
                [duckTarget, baseVol],
                { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
              );
            }
          }
          return duckTarget;
        }
      }
      return baseVol;
    },
    [activeVocalWindows, fps, mainTrack.volume]
  );

  const safeGlobalBrightness = Math.max(1.0, globalEffects?.brightness ?? 1.0);
  const filterStr = `brightness(${safeGlobalBrightness}) contrast(${
    globalEffects?.contrast ?? 1.0
  }) saturate(${globalEffects?.saturation ?? 1.0})`;

  const globalTransform = `scale(${globalEffects?.globalZoom ?? 1.0}) rotate(${
    globalEffects?.globalTiltDeg ?? 0.0
  }deg)`;

  const overrideMap = useMemo(() => {
    const map = new Map<string, TimelineOverride>();
    for (const ov of overrides || []) {
      if (!ov || !ov.targetType || !ov.targetId) continue;
      map.set(`${ov.targetType}:${ov.targetId}`, ov);
    }
    return map;
  }, [overrides]);

  const chronoRankById = useMemo(() => {
    const enabledSorted = (overlays || [])
      .filter((o) => o.enabled !== false)
      .slice()
      .sort(
        (a, b) =>
          a.startSec - b.startSec || (a.slot ?? 0) - (b.slot ?? 0)
      );
    const map = new Map<string, number>();
    enabledSorted.forEach((o, idx) => {
      map.set(o.id, idx);
    });
    return map;
  }, [overlays]);

  const enabledTextLayers = useMemo(() => {
    return (textLayers || [])
      .filter((layer) => {
        if (layer.enabled === false) return false;
        const ov = lookupTimelineOverride(overrideMap, "text", layer.id);
        return ov?.enabled !== false;
      })
      .slice()
      .sort((a, b) => a.startSec - b.startSec);
  }, [textLayers, overrideMap]);

  const { coldOpenVideoOverlays, casePhotoOverlays, brollVideoOverlays } =
    useMemo(() => {
      const sortTrack = (arr: OverlaySlot[]) =>
        arr
          .slice()
          .sort(
            (a, b) =>
              secToFrames(a.startSec, fps) - secToFrames(b.startSec, fps) ||
              (a.slot ?? 0) - (b.slot ?? 0)
          );

      const g2: OverlaySlot[] = [];
      const g3: OverlaySlot[] = [];
      const g4: OverlaySlot[] = [];

      for (const item of overlays || []) {
        if (item.enabled === false) continue;
        const ov = lookupTimelineOverride(
          overrideMap,
          "overlay",
          item.id,
          item.slot
        );
        if (ov?.enabled === false) continue;
        const ti = item.trackIndex ?? 2;
        if (ti === 3) {
          g3.push(item);
        } else if (ti >= 4) {
          g4.push(item);
        } else {
          g2.push(item);
        }
      }

      return {
        coldOpenVideoOverlays: sortTrack(g2),
        casePhotoOverlays: sortTrack(g3),
        brollVideoOverlays: sortTrack(g4),
      };
    }, [overlays, fps, overrideMap]);

  const overlayTrackRows = useMemo(
    () => [
      {
        trackGroup: 4,
        label: "Tầng 4 — B-Roll Minh Họa (02:30–End)",
        items: brollVideoOverlays,
      },
      {
        trackGroup: 3,
        label: "Tầng 3 — Ảnh Thật Vụ Án (100% Photos)",
        items: casePhotoOverlays,
      },
      {
        trackGroup: 2,
        label: "Tầng 2 — Video Vụ Án Mở Đầu (00:00–02:30)",
        items: coldOpenVideoOverlays,
      },
    ],
    [brollVideoOverlays, casePhotoOverlays, coldOpenVideoOverlays]
  );

  const grainIntensity = globalEffects?.filmGrainIntensity ?? 0.024;
  const vignetteIntensity = globalEffects?.vignetteIntensity ?? 0;

  const isRenderingEnv = getRemotionEnvironment().isRendering;
  const shouldSkipInternalAudio =
    isRenderingEnv && Boolean(skipInternalAudio);
  const allowV1Culling =
    isRenderingEnv &&
    !Boolean(disableV1Culling) &&
    !isEnvV1CullingDisabled() &&
    (Boolean(mainTrack.audioSrc) || shouldSkipInternalAudio);

  const trackV1OccludedMask = useMemo(() => {
    if (!allowV1Culling) {
      return new Uint8Array(0);
    }
    return buildTrackV1GuaranteedOccludedMask(
      part1Frames,
      totalFrames,
      fps,
      [brollVideoOverlays, casePhotoOverlays, coldOpenVideoOverlays],
      overrideMap
    );
  }, [
    allowV1Culling,
    part1Frames,
    totalFrames,
    fps,
    brollVideoOverlays,
    casePhotoOverlays,
    coldOpenVideoOverlays,
    overrideMap,
  ]);

  return (
    <div
      style={{
        ...FULL_LAYER_BOX,
        backgroundColor: "#000000",
        overflow: "hidden",
      }}
    >
      <div
        style={{
          ...FULL_LAYER_BOX,
          filter: filterStr,
          transform: globalTransform,
          transformOrigin: "center center",
        }}
      >
        {/* 1. TOP CAPCUT ROW: Text / HUD — Thẻ Thông Tin (Packed <Series> single horizontal row) */}
        {enabledTextLayers.length > 0 && (
          <Series name="Text / HUD — Thẻ Thông Tin">
            {(() => {
              let cursorF = 0;
              return enabledTextLayers.map((layer) => {
                const startFrame = secToFrames(layer.startSec, fps);
                const endFrame = Math.min(
                  totalFrames,
                  secToFrames(layer.endSec, fps)
                );
                const durFrames = endFrame - startFrame;
                if (durFrames <= 0 || startFrame >= totalFrames) {
                  return null;
                }
                const offsetFrames = startFrame - cursorF;
                cursorF = startFrame + durFrames;
                const textOverride = lookupTimelineOverride(
                  overrideMap,
                  "text",
                  layer.id
                );
                return (
                  <Series.Sequence
                    key={layer.id}
                    name={`[${layer.badge || "TEXT"}] ${layer.text}`}
                    offset={offsetFrames}
                    durationInFrames={durFrames}
                    layout="none"
                  >
                    <TextOverlayItem
                      layer={layer}
                      durationInFrames={durFrames}
                      override={textOverride}
                    />
                  </Series.Sequence>
                );
              });
            })()}
          </Series>
        )}

        {/* 2..4. CAPCUT V4 OVERLAY TRACKS (Mounted Top-to-Bottom: Tầng 4 -> Tầng 3 -> Tầng 2) */}
        {overlayTrackRows.map(({ trackGroup, label, items: groupItems }) => {
          if (groupItems.length === 0) {
            return null;
          }
          let cursorF = 0;
          return (
            <Series key={`tang-series-${trackGroup}`} name={label}>
              {groupItems.map((item) => {
                const startFrame = secToFrames(item.startSec, fps);
                const endFrame = Math.min(
                  totalFrames,
                  secToFrames(item.endSec, fps)
                );
                const durFrames = endFrame - startFrame;
                if (durFrames <= 0 || startFrame >= totalFrames) {
                  return null;
                }
                const offsetFrames = startFrame - cursorF;
                cursorF = startFrame + durFrames;
                const chronoRank = chronoRankById.get(item.id) ?? 0;
                const visualZIndex = computeOverlayVisualZIndex(
                  item,
                  chronoRank
                );
                const overlayOverride = lookupTimelineOverride(
                  overrideMap,
                  "overlay",
                  item.id,
                  item.slot
                );
                const reticleOverride = lookupTimelineOverride(
                  overrideMap,
                  "reticle",
                  item.id,
                  item.slot
                );
                const highlightOverride =
                  lookupTimelineOverride(
                    overrideMap,
                    "highlight",
                    item.id,
                    item.slot
                  ) ?? reticleOverride;
                return (
                  <Series.Sequence
                    key={item.id}
                    name={`#${String(item.slot).padStart(3, "0")} [${item.type}] ${item.label || item.sourceMethod}`}
                    offset={offsetFrames}
                    durationInFrames={durFrames}
                    premountFor={15}
                    style={{ zIndex: visualZIndex, pointerEvents: "none" }}
                  >
                    <OverlayClipItem
                      item={item}
                      durationInFrames={durFrames}
                      visualZIndex={visualZIndex}
                      overlayOverride={overlayOverride}
                      reticleOverride={reticleOverride}
                      highlightOverride={highlightOverride}
                    />
                  </Series.Sequence>
                );
              })}
            </Series>
          );
        })}

        {/* 5. BOTTOM CAPCUT ROW: Tầng 1 — Video Gốc & Nhân Chứng (Track V1 + Coupled Audio) */}
        <Series name="Tầng 1 — Video Gốc & Nhân Chứng (Track V1)">
          {part1Frames > 0 && (
            <Series.Sequence
              name={`Track V1 — Video Gốc & Nhân Chứng (${compositionId})`}
              offset={0}
              durationInFrames={part1Frames}
              layout="none"
            >
              <div style={{ ...FULL_LAYER_BOX, zIndex: 10 }}>
                <TrackV1MainLayer
                  mainTrack={mainTrack}
                  mainVideoResolved={mainVideoResolved}
                  mainTrimBeforeFrames={mainTrimBeforeFrames}
                  computeMainTrackVolume={computeMainTrackVolume}
                  occludedMask={trackV1OccludedMask}
                  allowV1Culling={allowV1Culling}
                />
              </div>
            </Series.Sequence>
          )}
          {part2Frames > 0 && (
            <Series.Sequence
              name="Track V1 — Static Tail (Part 2)"
              offset={0}
              durationInFrames={part2Frames}
              layout="none"
            >
              <div style={{ ...FULL_LAYER_BOX, zIndex: 10 }}>
                <Img
                  showInTimeline={false}
                  src={tailImageResolved}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                  }}
                />
              </div>
            </Series.Sequence>
          )}
        </Series>

        {/* Coupled Mastered Audio Stem (Hidden from separate Studio timeline rows just like CapCut V4's 0-audio-track coupled V1) */}
        {!shouldSkipInternalAudio && mainTrack.audioSrc && (
          <Sequence
            name="Coupled Mastered Audio Stem"
            from={0}
            durationInFrames={totalFrames}
            layout="none"
            showInTimeline={false}
          >
            <Audio
              showInTimeline={false}
              src={resolveMediaUrl(mainTrack.audioSrc)}
              volume={(f) => {
                const baseV = mainTrack.volume ?? 1.0;
                const tailFadeFrames = Math.min(
                  4,
                  Math.floor(totalFrames * 0.02)
                );
                if (tailFadeFrames > 0 && f >= totalFrames - tailFadeFrames) {
                  const t =
                    (f - (totalFrames - tailFadeFrames)) / tailFadeFrames;
                  return baseV * Math.max(0, 1 - t);
                }
                return baseV;
              }}
            />
          </Sequence>
        )}

        {/* Selective Segment AI Vocal Isolation (Hidden from separate timeline rows) */}
        {!shouldSkipInternalAudio &&
          activeVocalWindows.map((seg) => {
            const sF = secToFrames(seg.startSec, fps);
            const eF = Math.min(totalFrames, secToFrames(seg.endSec, fps));
            const durF = eF - sF;
            if (durF <= 0 || sF >= totalFrames) {
              return null;
            }
            const vocalUrl = resolveMediaUrl(seg.vocalAudioSrc);
            const bgmUrl = seg.bgmAudioSrc
              ? resolveMediaUrl(seg.bgmAudioSrc)
              : "";
            const targetVol = seg.volume ?? 1.0;
            const fadeF = 2;

            return (
              <Sequence
                key={seg.id}
                name={`AI Vocal Isolated [${seg.startSec.toFixed(1)}s-${seg.endSec.toFixed(1)}s]`}
                from={sF}
                durationInFrames={durF}
                layout="none"
                showInTimeline={false}
              >
                <Audio
                  showInTimeline={false}
                  src={vocalUrl}
                  volume={(localF) => {
                    if (durF <= fadeF * 2) return targetVol;
                    if (localF < fadeF) {
                      return interpolate(localF, [0, fadeF], [0, targetVol], {
                        extrapolateLeft: "clamp",
                        extrapolateRight: "clamp",
                      });
                    }
                    if (localF >= durF - fadeF) {
                      return interpolate(
                        localF,
                        [durF - fadeF, durF],
                        [targetVol, 0],
                        { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
                      );
                    }
                    return targetVol;
                  }}
                />
                {bgmUrl ? (
                  <Audio
                    showInTimeline={false}
                    src={bgmUrl}
                    volume={seg.bgmVolume ?? 0.15}
                  />
                ) : null}
              </Sequence>
            );
          })}

        {/* Continuous Tail Audio Segments (Hidden from separate timeline rows) */}
        {(mainTrack.tailAudioSegments || []).map((seg) => {
          const fromF = secToFrames(seg.startSec, fps);
          const durF = secToFrames(seg.durationSec, fps);
          const trimF = secToFrames(seg.trimBeforeSec || 0, fps);
          if (durF <= 0 || fromF >= totalFrames) {
            return null;
          }
          const audioUrl = resolveMediaUrl(seg.audioSrc);
          return (
            <Sequence
              key={seg.id}
              name={`Audio Tail - ${seg.id}`}
              from={fromF}
              durationInFrames={Math.min(durF, totalFrames - fromF)}
              layout="none"
              showInTimeline={false}
            >
              <Audio
                showInTimeline={false}
                src={audioUrl}
                startFrom={trimF}
                volume={seg.volume ?? 1.0}
              />
            </Sequence>
          );
        })}

        {/* Brightness-Neutral 35mm Unifying Film Grain (256x256 GPU tile shift, mean=128 -> brightness == 1.0) */}
        {grainIntensity > 0 && <FilmGrainLayer intensity={grainIntensity} />}

        {/* Optional Vignette Effect (default 0.0) */}
        {vignetteIntensity > 0 && (
          <div
            style={{
              ...FULL_LAYER_BOX,
              pointerEvents: "none",
              background: `radial-gradient(circle, rgba(0,0,0,0) 55%, rgba(0,0,0,${vignetteIntensity}) 100%)`,
              zIndex: 1410,
            }}
          />
        )}

        {/* Cinematic Outro Fade-to-Black Curtain (final 1.5s, isolated leaf) */}
        <OutroCurtainLayer totalFrames={totalFrames} />
      </div>

      {/* Optional Debug Inspector HUD (mounted ONLY when showDebugHud === true) */}
      {globalEffects?.showDebugHud && (
        <DebugHudLayer
          durationSec={durationSec}
          fps={fps}
          part1DurationSec={mainTrack.part1DurationSec}
          audioSrc={mainTrack.audioSrc}
          overlays={overlays}
          chronoRankById={chronoRankById}
          activeVocalWindows={activeVocalWindows}
        />
      )}
    </div>
  );
};
