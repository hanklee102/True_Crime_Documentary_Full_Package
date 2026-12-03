import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  CalculateMetadataFunction,
  Composition,
  getRemotionEnvironment,
  getStaticFiles,
  staticFile,
} from "remotion";
import {
  ForensicDocumentaryComposition,
  MEDIA_SERVER_ORIGIN,
} from "./ForensicDocumentaryComposition";
import registeredTimelinesJson from "./registered_timelines.json";
import { ForensicTimelineProps, ForensicTimelineSchema } from "./schema";

const buildCalculateTimelineMetadata = (
  reloadRev: number
): CalculateMetadataFunction<ForensicTimelineProps> => {
  return async ({ props, defaultProps, abortSignal }) => {
    void reloadRev;
    let mergedProps: ForensicTimelineProps = { ...props };
    const env = getRemotionEnvironment();
    const hasExplicitInputOverlays =
      !env.isStudio && Array.isArray(props.overlays) && props.overlays.length > 0;

    if (props.timelineFile && !hasExplicitInputOverlays) {
      const cacheBust = `${Date.now()}_${reloadRev}`;
      const urlsToTry = [
        `${MEDIA_SERVER_ORIGIN}/api/timelines/${encodeURIComponent(props.compositionId)}?t=${cacheBust}`,
        `${staticFile(props.timelineFile)}?t=${cacheBust}`,
      ];
      for (const url of urlsToTry) {
        try {
          const res = await fetch(url, abortSignal ? { signal: abortSignal } : undefined);
          if (res.ok) {
            const diskTimeline =
              (await res.json()) as Partial<ForensicTimelineProps>;
            const studioEditedHud =
              props.globalEffects?.showDebugHud !==
              defaultProps?.globalEffects?.showDebugHud
                ? props.globalEffects?.showDebugHud
                : undefined;

            mergedProps = {
              ...props,
              ...diskTimeline,
              compositionId:
                diskTimeline.compositionId || props.compositionId,
              title: diskTimeline.title || props.title,
              timelineFile: diskTimeline.timelineFile || props.timelineFile,
              mainTrack: {
                ...(props.mainTrack || {}),
                ...(diskTimeline.mainTrack || {}),
              },
              vocalIsolationSegments:
                diskTimeline.vocalIsolationSegments ??
                props.vocalIsolationSegments ??
                [],
              overlays: diskTimeline.overlays ?? props.overlays ?? [],
              textLayers: diskTimeline.textLayers ?? props.textLayers ?? [],
              overrides: diskTimeline.overrides ?? props.overrides ?? [],
              globalEffects: {
                ...(props.globalEffects || {}),
                ...(diskTimeline.globalEffects || {}),
                ...(studioEditedHud !== undefined
                  ? { showDebugHud: studioEditedHud }
                  : {}),
              },
              durationSec: diskTimeline.durationSec || props.durationSec,
              fps: diskTimeline.fps || props.fps || 30,
              width: diskTimeline.width || props.width || 1920,
              height: diskTimeline.height || props.height || 1080,
              ...(props.skipInternalAudio !== undefined
                ? { skipInternalAudio: props.skipInternalAudio }
                : {}),
              ...(props.disableV1Culling !== undefined
                ? { disableV1Culling: props.disableV1Culling }
                : {}),
            };
            break;
          }
        } catch {
          // try next fallback URL
        }
      }
    }

    const fps = mergedProps.fps || 30;
    const durationInFrames = Math.max(
      1,
      Math.round((mergedProps.durationSec || 60) * fps)
    );

    return {
      fps,
      width: mergedProps.width || 1920,
      height: mergedProps.height || 1080,
      durationInFrames,
      props: mergedProps,
    };
  };
};

const defaultEp1Props: ForensicTimelineProps = {
  compositionId: "ForensicFiles-Ep1-Full21m",
  title: "Forensic Files - S11E27 Killer Impression (Full 21m Clean Edition)",
  fps: 30,
  width: 1920,
  height: 1080,
  durationSec: 1260,
  timelineFile: "timelines/ep1_full_21m.json",
  mainTrack: {
    videoSrc:
      "media/downloads/Medical Detectives -Forensic Files- - Season 11- Episode 27 - Killer Impression.mp4",
    trimBeforeSec: 5.383,
    part1DurationSec: 1260,
    volume: 1.0,
    playbackRate: 1.0,
    scale: 1.0,
    transX: 0,
    transY: 0,
    rotationDeg: 0.0,
    tailImageSrc: "media/templates/static_tail_skyscraper.jpg",
    tailAudioSegments: [],
  },
  vocalIsolationSegments: [],
  overlays: [],
  textLayers: [],
  overrides: [],
  globalEffects: {
    brightness: 1.0,
    contrast: 1.0,
    saturation: 1.0,
    vignetteIntensity: 0.0,
    filmGrainIntensity: 0.024,
    globalZoom: 1.0,
    globalTiltDeg: 0.0,
    showDebugHud: false,
  },
};

const defaultReplica360Props: ForensicTimelineProps = {
  ...defaultEp1Props,
  compositionId: "ForensicFiles-Replica-360s",
  title: "Forensic Files - @kibkipzz4112 2-Part Replica (360s / 6m)",
  durationSec: 360,
  timelineFile: "timelines/replica_360s.json",
  mainTrack: {
    ...defaultEp1Props.mainTrack,
    part1DurationSec: 270,
  },
};

const defaultFull2HoursProps: ForensicTimelineProps = {
  ...defaultEp1Props,
  compositionId: "ForensicFiles-Full-2Hours",
  title: "Forensic Files - @kibkipzz4112 Full 2-Hour Master Compilation (7210s)",
  durationSec: 7210,
  timelineFile: "timelines/full_2hours.json",
  mainTrack: {
    ...defaultEp1Props.mainTrack,
    part1DurationSec: 270,
  },
};

const defaultS14E05Props: ForensicTimelineProps = {
  ...defaultEp1Props,
  compositionId: "ForensicFiles-S14E05",
  title: "Forensic Files - S14E05 A Squire's Riches (Remastered 1080p)",
  durationSec: 1180.467,
  timelineFile: "timelines/s14e05.json",
  mainTrack: {
    videoSrc:
      "media/episodes/S14E05/video_xuat/Forensic_Files_S14E05_TrackV1_Synced.mp4",
    trimBeforeSec: 0.0,
    part1DurationSec: 1180.467,
    volume: 1.0,
    playbackRate: 1.0,
    scale: 1.0,
    transX: 0,
    transY: 0,
    rotationDeg: 0.0,
    tailImageSrc: "media/templates/static_tail_skyscraper.jpg",
    tailAudioSegments: [],
    audioSrc: "media/episodes/S14E05/audio/audio_mastered_isolated_vocals.wav",
  },
};

const EPISODE_FALLBACK_DURATIONS: Record<string, number> = {
  S13E01: 1226.3,
  S14E01: 1201.78,
  S14E05: 1180.467,
};

const createEpisodeDefaultProps = (
  episodeId: string,
  durationSec?: number,
  titleSuffix = "Remastered 1080p",
): ForensicTimelineProps => {
  const epUpper = episodeId.toUpperCase();
  const epLower = episodeId.toLowerCase();
  const resolvedDur = durationSec ?? EPISODE_FALLBACK_DURATIONS[epUpper] ?? 1200.0;
  const isSd43 = /^S(?:0[1-9]|1[0-2])E/i.test(epUpper);
  return {
    ...defaultEp1Props,
    compositionId: `ForensicFiles-${epUpper}`,
    title: `Forensic Files - ${epUpper} (${titleSuffix})`,
    durationSec: resolvedDur,
    timelineFile: `timelines/${epLower}.json`,
    mainTrack: {
      videoSrc: `media/episodes/${epUpper}/video_xuat/Forensic_Files_${epUpper}_TrackV1_Synced.mp4`,
      trimBeforeSec: 0.0,
      part1DurationSec: resolvedDur,
      volume: 1.0,
      playbackRate: 1.0,
      scale: isSd43 ? 1.3347458 : 1.0,
      transX: 0,
      transY: isSd43 ? -0.0960452 : 0,
      rotationDeg: 0.0,
      tailImageSrc: "media/templates/static_tail_skyscraper.jpg",
      tailAudioSegments: [],
      audioSrc: `media/episodes/${epUpper}/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav`,
    },
  };
};

const discoverActiveEpisodeIds = (): string[] => {
  const found = new Set<string>(
    Array.isArray(registeredTimelinesJson)
      ? registeredTimelinesJson.map((id) => String(id).toUpperCase())
      : []
  );
  try {
    for (const file of getStaticFiles()) {
      const normName = String(file.name || "").replace(/\\/g, "/").replace(/^\/+/, "");
      const m = normName.match(/^timelines\/s(\d+)e(\d+)\.json$/i);
      if (m) {
        const epId = `S${m[1].padStart(2, "0").toUpperCase()}E${m[2]
          .padStart(2, "0")
          .toUpperCase()}`;
        found.add(epId);
      }
    }
  } catch {
    // getStaticFiles returns [] in non-browser SSR contexts
  }
  if (found.size === 0) {
    found.add("S14E05");
  }
  return Array.from(found).sort();
};

export const RemotionRoot: React.FC = () => {
  const [staticRev, setStaticRev] = useState(0);

  useEffect(() => {
    const env = getRemotionEnvironment();
    if (!env.isStudio || typeof window === "undefined") {
      return;
    }
    const handleStaticChange = () => {
      setStaticRev((r) => r + 1);
    };
    window.addEventListener("remotion_staticFilesChanged", handleStaticChange);
    return () => {
      window.removeEventListener(
        "remotion_staticFilesChanged",
        handleStaticChange
      );
    };
  }, []);

  const episodeIds = useMemo(() => {
    void staticRev;
    return discoverActiveEpisodeIds();
  }, [staticRev]);

  const calculateTimelineMetadata = useCallback(
    buildCalculateTimelineMetadata(staticRev),
    [staticRev]
  );

  return (
    <>
      {episodeIds.map((epId) => {
        const fbDur = EPISODE_FALLBACK_DURATIONS[epId] ?? 1200.0;
        return (
          <Composition
            key={epId}
            id={`ForensicFiles-${epId}`}
            component={ForensicDocumentaryComposition}
            schema={ForensicTimelineSchema}
            fps={30}
            width={1920}
            height={1080}
            durationInFrames={Math.round(fbDur * 30)}
            defaultProps={
              epId === "S14E05"
                ? defaultS14E05Props
                : createEpisodeDefaultProps(epId, fbDur)
            }
            calculateMetadata={calculateTimelineMetadata}
          />
        );
      })}
      <Composition
        id="ForensicFiles-Ep1-Full21m"
        component={ForensicDocumentaryComposition}
        schema={ForensicTimelineSchema}
        fps={30}
        width={1920}
        height={1080}
        durationInFrames={1260 * 30}
        defaultProps={defaultEp1Props}
        calculateMetadata={calculateTimelineMetadata}
      />
      <Composition
        id="ForensicFiles-Replica-360s"
        component={ForensicDocumentaryComposition}
        schema={ForensicTimelineSchema}
        fps={30}
        width={1920}
        height={1080}
        durationInFrames={360 * 30}
        defaultProps={defaultReplica360Props}
        calculateMetadata={calculateTimelineMetadata}
      />
      <Composition
        id="ForensicFiles-Full-2Hours"
        component={ForensicDocumentaryComposition}
        schema={ForensicTimelineSchema}
        fps={30}
        width={1920}
        height={1080}
        durationInFrames={7210 * 30}
        defaultProps={defaultFull2HoursProps}
        calculateMetadata={calculateTimelineMetadata}
      />
    </>
  );
};
