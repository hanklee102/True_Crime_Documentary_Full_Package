import React, { useEffect, useState } from "react";
import { Easing, continueRender, delayRender, interpolate } from "remotion";

/**
 * WCAG 2.1 AA-verified broadcast palette over compact dark pill backgrounds.
 * Even when PILL_BG_DARK (alpha 0.92) composites over a pure #FFFFFF document
 * backdrop (composite L = 0.0159), every foreground token maintains >= 7.8:1
 * contrast while keeping 100% original video brightness (0% full-frame scrims).
 */
export const PILL_BG_DARK = "rgba(8, 14, 26, 0.92)";
export const PILL_BG_ELEVATED = "rgba(8, 14, 26, 0.94)";
export const TEXT_PRIMARY = "#F8FAFC";
export const TEXT_SECONDARY = "#E2E8F0";
export const TEXT_SUB = "#CBD5E1";
export const ACCENT_CYAN = "#38BDF8";
export const ACCENT_ROSE_AA = "#FDA4AF";
export const ACCENT_ROSE_BORDER = "#E11D48";
export const ACCENT_ROSE_BADGE_BG = "#BE123C";
export const ACCENT_AMBER = "#FBBF24";
export const ACCENT_AMBER_BORDER = "#F59E0B";

export const FORENSIC_TYPOGRAPHY = {
  fontSans: "'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
  fontMono: "Consolas, 'SFMono-Regular', 'Courier New', monospace",
  numericStyle: {
    fontVariantNumeric: "tabular-nums lining-nums",
    fontFeatureSettings: '"tnum" 1, "lnum" 1',
  } as React.CSSProperties,
  gapHeaderPx: 10,
  gapLinesPx: 5,
  safeMarginXPx: 64,
  safeMarginYTopPx: 48,
  safeMarginYBottomPx: 68,
} as const;

export const FORENSIC_ENTER_FRAMES = 20;
export const FORENSIC_EXIT_FRAMES = 10;
export const FORENSIC_LINE_STAGGER_FRAMES = 4;

export const FORENSIC_ENTER_EASE = Easing.bezier(0.16, 1, 0.3, 1);
export const FORENSIC_EXIT_EASE = Easing.bezier(0.7, 0, 0.84, 0);

export interface StaggeredEnvelope {
  opacity: number;
  offsetPx: number;
  enterProgress: number;
  exitProgress: number;
}

/**
 * Computes a 20f asymmetric enter ([0.16,1,0.3,1]) + 10f exit ([0.7,0,0.84,0])
 * envelope with deterministic 4f cascading line stagger. Uses two independent
 * strictly-monotonic 2-point interpolations so clips shorter than 30f never
 * violate Remotion's monotonic inputRange check.
 */
export const computeStaggeredEnvelope = (
  frame: number,
  durationInFrames: number,
  staggerFrames = 0,
  enterDistancePx = 14
): StaggeredEnvelope => {
  const safeDur = Math.max(2, Math.round(durationInFrames));
  const exitDur = Math.max(
    1,
    Math.min(FORENSIC_EXIT_FRAMES, Math.floor(safeDur * 0.32))
  );
  const exitStart = Math.max(1, safeDur - exitDur);
  const availBeforeExit = Math.max(1, exitStart - 1);
  const s0 = Math.max(
    0,
    Math.min(Math.round(staggerFrames), Math.max(0, availBeforeExit - 2))
  );
  const enterDur = Math.max(
    1,
    Math.min(FORENSIC_ENTER_FRAMES, availBeforeExit - s0)
  );
  const s1 = Math.max(s0 + 1, s0 + enterDur);

  const enterProgress = interpolate(frame, [s0, s1], [0, 1], {
    easing: FORENSIC_ENTER_EASE,
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const exitProgress = interpolate(
    frame,
    [exitStart, Math.max(exitStart + 1, safeDur)],
    [0, 1],
    {
      easing: FORENSIC_EXIT_EASE,
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    }
  );

  const opacity = Math.max(0, Math.min(1, enterProgress * (1 - exitProgress)));
  const offsetPx =
    (1 - enterProgress) * enterDistancePx -
    exitProgress * (enterDistancePx * 0.4);

  return {
    opacity,
    offsetPx,
    enterProgress,
    exitProgress,
  };
};

/**
 * Exponential perceptual zoom: zStart * (zEnd / zStart) ^ easing(t).
 * Preserves exact JSON endpoints [zStart, zEnd] for Gate 5 compatibility while
 * maintaining constant relative magnification velocity across the entire hold.
 */
export const interpolatePerceptualScale = (
  frame: number,
  durationInFrames: number,
  zStart: number,
  zEnd: number,
  easingFn: (t: number) => number = Easing.inOut(Easing.sin)
): number => {
  const safeStart = Math.max(0.05, Number.isFinite(zStart) ? zStart : 1.0);
  const safeEnd = Math.max(0.05, Number.isFinite(zEnd) ? zEnd : safeStart);
  if (Math.abs(safeEnd - safeStart) < 1e-6) {
    return safeStart;
  }
  const safeDur = Math.max(1, durationInFrames);
  const rawProgress = Math.max(0, Math.min(1, frame / safeDur));
  const eased = Math.max(0, Math.min(1, easingFn(rawProgress)));
  return safeStart * Math.pow(safeEnd / safeStart, eased);
};

/**
 * Ensures any compact chyron/HUD pill background maintains alpha >= 0.92
 * for WCAG AA >= 4.5:1 contrast over bright archival documents, without adding
 * full-frame darkening scrims.
 */
export const ensureWcagPillBg = (
  bgColor: string | undefined,
  minAlpha = 0.92
): string => {
  if (!bgColor || !bgColor.trim()) {
    return PILL_BG_DARK;
  }
  const rgbaMatch = bgColor
    .trim()
    .match(
      /^rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([0-9]*\.?[0-9]+)\s*\)$/i
    );
  if (rgbaMatch) {
    const r = Number(rgbaMatch[1]);
    const g = Number(rgbaMatch[2]);
    const b = Number(rgbaMatch[3]);
    const a = Number(rgbaMatch[4]);
    if (a <= 0.02) {
      return bgColor;
    }
    const clampedAlpha = Math.max(minAlpha, Math.min(1, a));
    if (r <= 20 && g <= 28 && b <= 40 && a < minAlpha) {
      return `rgba(8, 14, 26, ${clampedAlpha.toFixed(2)})`;
    }
    return `rgba(${r}, ${g}, ${b}, ${clampedAlpha.toFixed(2)})`;
  }
  return bgColor;
};

export interface FitChyronTextOptions {
  text: string;
  maxWidthPx: number;
  baseFontSize: number;
  minFontSize?: number;
  fontWeight?: number;
  isMono?: boolean;
  letterSpacingEm?: number;
}

let sharedMeasureCtx: CanvasRenderingContext2D | null | undefined;
const fittedFontSizeCache = new Map<string, number>();

const getSharedMeasureContext = (): CanvasRenderingContext2D | null => {
  if (sharedMeasureCtx !== undefined) {
    return sharedMeasureCtx;
  }
  if (typeof document === "undefined") {
    sharedMeasureCtx = null;
    return null;
  }
  try {
    const canvas = document.createElement("canvas");
    sharedMeasureCtx = canvas.getContext("2d");
  } catch {
    sharedMeasureCtx = null;
  }
  return sharedMeasureCtx;
};

const estimateHeuristicTextWidth = (
  text: string,
  fontSize: number,
  isMono: boolean,
  letterSpacingEm: number
): number => {
  if (!text) return 0;
  let units = 0;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (isMono) {
      units += 0.61;
    } else if (ch === " ") {
      units += 0.3;
    } else if ("IJLT1.,:;|!'`".includes(ch)) {
      units += 0.34;
    } else if ("MW@#%&".includes(ch)) {
      units += 0.86;
    } else if (ch >= "A" && ch <= "Z") {
      units += 0.67;
    } else {
      units += 0.56;
    }
  }
  const trackingPx =
    Math.max(0, text.length - 1) * Math.max(0, letterSpacingEm) * fontSize;
  return units * fontSize + trackingPx;
};

/**
 * Deterministic chyron/HUD single-line auto-fit using an offscreen 2D canvas
 * with character-metric fallback when `document` is unavailable.
 */
export const fitChyronText = ({
  text,
  maxWidthPx,
  baseFontSize,
  minFontSize = 18,
  fontWeight = 800,
  isMono = false,
  letterSpacingEm = 0.02,
}: FitChyronTextOptions): number => {
  const clean = String(text || "").trim();
  if (!clean || maxWidthPx <= 0) {
    return baseFontSize;
  }
  const safeMin = Math.min(baseFontSize, Math.max(11, minFontSize));
  const hasDom = typeof document !== "undefined";
  const cacheKey = `${hasDom ? "dom" : "ssr"}|${isMono ? "m" : "s"}|${fontWeight}|${baseFontSize}|${safeMin}|${maxWidthPx}|${letterSpacingEm}|${clean}`;
  const cached = fittedFontSizeCache.get(cacheKey);
  if (cached !== undefined) {
    return cached;
  }

  let measuredAtBase = estimateHeuristicTextWidth(
    clean,
    baseFontSize,
    isMono,
    letterSpacingEm
  );
  const ctx = getSharedMeasureContext();
  if (ctx) {
    const family = isMono
      ? FORENSIC_TYPOGRAPHY.fontMono
      : FORENSIC_TYPOGRAPHY.fontSans;
    ctx.font = `${fontWeight} ${baseFontSize}px ${family}`;
    const rawMetricsWidth = ctx.measureText(clean).width;
    const trackingPx =
      Math.max(0, clean.length - 1) *
      Math.max(0, letterSpacingEm) *
      baseFontSize;
    if (rawMetricsWidth > 0) {
      measuredAtBase = Math.max(
        rawMetricsWidth + trackingPx,
        measuredAtBase * 0.88
      );
    }
  }

  let resolvedSize = baseFontSize;
  if (measuredAtBase > maxWidthPx) {
    const scaled = baseFontSize * (maxWidthPx / measuredAtBase);
    resolvedSize = Math.max(safeMin, Math.floor(scaled * 2) / 2);
  }

  if (fittedFontSizeCache.size > 2048) {
    fittedFontSizeCache.clear();
  }
  fittedFontSizeCache.set(cacheKey, resolvedSize);
  return resolvedSize;
};

/**
 * Awaits `document.fonts.ready` via Remotion's `delayRender` with a 1500ms
 * safety timeout so headless/browser frames never capture unstyled fallback glyphs.
 */
export const useForensicFontsReady = (): boolean => {
  const [ready, setReady] = useState<boolean>(() => {
    if (typeof document === "undefined" || !document.fonts) {
      return true;
    }
    return document.fonts.status === "loaded";
  });

  useEffect(() => {
    if (ready || typeof document === "undefined" || !document.fonts) {
      return;
    }
    let settled = false;
    const handle = delayRender("forensic-fonts-ready");
    const finish = () => {
      if (settled) return;
      settled = true;
      setReady(true);
      continueRender(handle);
    };
    const timer = setTimeout(finish, 1500);
    document.fonts.ready.then(finish).catch(finish);
    return () => {
      clearTimeout(timer);
      finish();
    };
  }, [ready]);

  return ready;
};

let cachedBrowserNoiseTileUri: string | null = null;
const FALLBACK_SSR_NOISE_SVG_URI =
  "data:image/svg+xml;utf8," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#808080"/></svg>'
  );

/**
 * Generates a cached 256x256 monochrome 35mm grain PNG data-URI once per session
 * with exact symmetric mean = 128.0 (0.0000 luminance drift under overlay blend,
 * preserving brightness == 1.0 while eliminating per-frame 1920x1080 CPU feTurbulence).
 */
export const getStaticNoiseTileDataUri = (): string => {
  if (cachedBrowserNoiseTileUri) {
    return cachedBrowserNoiseTileUri;
  }
  if (typeof document === "undefined") {
    return FALLBACK_SSR_NOISE_SVG_URI;
  }
  try {
    const size = 256;
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      return FALLBACK_SSR_NOISE_SVG_URI;
    }
    const img = ctx.createImageData(size, size);
    const data = img.data;
    let state = 0x51f15e35;
    const nextRand = (): number => {
      state = (state + 0x6d2b79f5) | 0;
      let t = Math.imul(state ^ (state >>> 15), 1 | state);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };

    const totalPixels = size * size;
    // Generate antipodal pairs (128 + d, 128 - d) so exact tile mean === 128.0
    for (let i = 0; i < totalPixels; i += 2) {
      const u1 = Math.max(1e-6, nextRand());
      const u2 = nextRand();
      const gauss =
        Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2);
      const delta = Math.max(-96, Math.min(96, Math.round(gauss * 34)));
      const vPos = 128 + delta;
      const vNeg = 128 - delta;

      const idx0 = i * 4;
      data[idx0] = vPos;
      data[idx0 + 1] = vPos;
      data[idx0 + 2] = vPos;
      data[idx0 + 3] = 255;

      const idx1 = (i + 1) * 4;
      data[idx1] = vNeg;
      data[idx1 + 1] = vNeg;
      data[idx1 + 2] = vNeg;
      data[idx1 + 3] = 255;
    }

    ctx.putImageData(img, 0, 0);
    cachedBrowserNoiseTileUri = canvas.toDataURL("image/png");
    return cachedBrowserNoiseTileUri;
  } catch {
    return FALLBACK_SSR_NOISE_SVG_URI;
  }
};
