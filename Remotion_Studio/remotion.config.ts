import { Config } from "@remotion/cli/config";

const BASE_NVENC_STRIP_FLAGS = new Set<string>([
  "-preset",
  "-tune",
  "-profile:v",
  "-level:v",
  "-level",
  "-video_track_timescale",
  "-b_ref_mode",
]);

const CQ18_NVENC_STRIP_FLAGS = new Set<string>([
  ...BASE_NVENC_STRIP_FLAGS,
  "-b:v",
  "-rc",
  "-cq",
  "-crf",
  "-maxrate",
  "-bufsize",
  "-spatial-aq",
  "-spatial_aq",
]);

const stripFfmpegFlagsWithValues = (
  optionArgs: readonly unknown[],
  flagsToStrip: ReadonlySet<string>
): string[] => {
  const cleaned: string[] = [];
  let i = 0;
  while (i < optionArgs.length) {
    const token = String(optionArgs[i]);
    const eqIdx = token.indexOf("=");
    const flagKey = eqIdx > 0 ? token.slice(0, eqIdx) : token;
    if (flagsToStrip.has(flagKey)) {
      i += eqIdx > 0 ? 1 : 2;
      continue;
    }
    cleaned.push(token);
    i += 1;
  }
  return cleaned;
};

Config.setVideoImageFormat("jpeg");
Config.setJpegQuality(95);
Config.setOverwriteOutput(true);
Config.setPixelFormat("yuv420p");
Config.setCodec("h264");

Config.overrideFfmpegCommand(({ args }) => {
  if (
    !Array.isArray(args) ||
    args.length < 2 ||
    !args.some((arg) => String(arg) === "h264_nvenc")
  ) {
    return args;
  }

  const strArgs = args.map((arg) => String(arg));
  const useCq18 = process.env.FORENSIC_NVENC_CQ18 === "1";
  const flagsToStrip = useCq18
    ? CQ18_NVENC_STRIP_FLAGS
    : BASE_NVENC_STRIP_FLAGS;

  const outputPath = strArgs[strArgs.length - 1];
  const cleanedOptions = stripFfmpegFlagsWithValues(
    strArgs.slice(0, -1),
    flagsToStrip
  );

  // Lock High@L4.0 + timescale 15360 with NO -b_ref_mode middle so 2-hour marathon
  // FFmpeg `-f concat -c copy` splicing preserves 100% compatible H.264 SPS/PPS.
  const injectedNvencFlags: string[] = [
    "-preset",
    "p4",
    "-tune",
    "hq",
    "-profile:v",
    "high",
    "-level:v",
    "4.0",
    ...(useCq18
      ? [
          "-rc",
          "vbr",
          "-cq",
          "18",
          "-b:v",
          "0",
          "-maxrate",
          "15M",
          "-bufsize",
          "30M",
          "-spatial-aq",
          "1",
        ]
      : []),
    "-video_track_timescale",
    "15360",
  ];

  return [...cleanedOptions, ...injectedNvencFlags, outputPath];
});
