import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";

async function testSelectiveVocalIsolation() {
  const transport = new StdioClientTransport({
    command: "C:\\Program Files\\nodejs\\node.exe",
    args: ["mcp_server.mjs"],
    env: {
      ...process.env,
      PATH: "C:\\Program Files\\nodejs;" + (process.env.PATH || ""),
    },
  });

  const client = new Client({
    name: "antigravity-vocal-verifier",
    version: "2.0.0",
  });
  await client.connect(transport);

  // Restart daemons so api_server picks up new /vocal-isolation routes
  await client.callTool({
    name: "remotion_studio_control",
    arguments: { action: "stop" },
  });
  const startRes = await client.callTool(
    {
      name: "remotion_studio_control",
      arguments: { action: "start" },
    },
    undefined,
    { timeout: 120000 }
  );
  console.log("[1/5] Restarted Studio & API:", startRes.content[0].text);

  // Isolate vocals ONLY on [4.0s -> 12.0s] via MCP tool (GPU RTX 2060 DirectML + Kim_Vocal_2.onnx)
  const sepRes = await client.callTool(
    {
      name: "remotion_isolate_vocals_in_segments",
      arguments: {
        compositionId: "ForensicFiles-Ep1-Full21m",
        segments: [
          {
            startSec: 4.0,
            endSec: 12.0,
            label: "Tách nhạc mở đầu giữ lời thuyết minh (4s-12s)",
          },
        ],
        denoise: true,
      },
    },
    undefined,
    { timeout: 180000 }
  );
  console.log("[2/5] Selective AI Vocal Isolation Result:", sepRes.content[0].text);

  // Render Debug-HUD still at 6.0s confirming AI VOCAL ONLY active
  const still6 = await client.callTool(
    {
      name: "remotion_render_still_preview",
      arguments: {
        compositionId: "ForensicFiles-Ep1-Full21m",
        timeSec: 6.0,
        outputFilename: "verify_vocal_hud_6s.jpg",
        showDebugHud: true,
      },
    },
    undefined,
    { timeout: 180000 }
  );
  console.log("[3/5] Still Preview at 6.0s:", still6.content[0].text);

  // Render 5-second MP4 crossing boundary 2.0s -> 7.0s (2s-4s original audio -> 4s-7s music-removed vocal-only!)
  const vidRes = await client.callTool(
    {
      name: "remotion_render_video",
      arguments: {
        compositionId: "ForensicFiles-Ep1-Full21m",
        startSec: 2.0,
        endSec: 7.0,
        outputFilename: "verify_selective_vocal_2s_to_7s.mp4",
      },
    },
    undefined,
    { timeout: 240000 }
  );
  console.log("[4/5] Rendered Boundary Transition Video (2s..7s):", vidRes.content[0].text);

  // Restore clean default timeline so user starts fresh with no unintended edits
  const cleanRes = await client.callTool({
    name: "remotion_remove_vocal_isolation_segment",
    arguments: {
      compositionId: "ForensicFiles-Ep1-Full21m",
      segmentIdOrAll: "all",
    },
  });
  console.log("[5/5] Restored Clean Default Timeline:", cleanRes.content[0].text);

  await client.close();
}

testSelectiveVocalIsolation().catch((err) => {
  console.error("Vocal Isolation E2E failed:", err);
  process.exit(1);
});
