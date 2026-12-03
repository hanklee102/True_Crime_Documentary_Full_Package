import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";

async function runVerification() {
  const transport = new StdioClientTransport({
    command: "C:\\Program Files\\nodejs\\node.exe",
    args: ["mcp_server.mjs"],
    env: {
      ...process.env,
      PATH: "C:\\Program Files\\nodejs;" + (process.env.PATH || ""),
    },
  });

  const client = new Client({
    name: "antigravity-e2e-verifier",
    version: "2.0.0",
  });
  await client.connect(transport);

  // 1. Verify MCP Tool Discovery
  const toolsList = await client.listTools();
  console.log(
    `[1/6] MCP Tools Discovered (${toolsList.tools.length}):`,
    toolsList.tools.map((t) => t.name)
  );

  // 2. Start Live Remotion Studio (port 3000) & REST API + Media Streamer (port 3123) via MCP
  const startRes = await client.callTool(
    {
      name: "remotion_studio_control",
      arguments: { action: "start" },
    },
    undefined,
    { timeout: 120000 }
  );
  console.log("[2/6] Studio & API Start:", startRes.content[0].text);

  // 3. Verify HTTP 206 Byte-Range Media Streamer
  const rangeResp = await fetch(
    "http://127.0.0.1:3123/media/downloads/Medical%20Detectives%20-Forensic%20Files-%20-%20Season%2011-%20Episode%2027%20-%20Killer%20Impression.mp4",
    { headers: { Range: "bytes=0-1023" } }
  );
  console.log(
    "[3/6] HTTP 206 Media Streamer:",
    "status=",
    rangeResp.status,
    "content-range=",
    rangeResp.headers.get("content-range")
  );

  // 4. Render 1080p Still Preview at 18.0s (Active Video Overlay Slot #3) via MCP
  const still18 = await client.callTool(
    {
      name: "remotion_render_still_preview",
      arguments: {
        compositionId: "ForensicFiles-Ep1-Full21m",
        timeSec: 18.0,
        outputFilename: "verify_ep1_18s_overlay.jpg",
        showDebugHud: true,
      },
    },
    undefined,
    { timeout: 180000 }
  );
  console.log("[4/6] MCP Still Render (18s):", still18.content[0].text);

  // 5. Test REST HTTP API Health
  const healthResp = await fetch("http://127.0.0.1:3123/api/health");
  const healthJson = await healthResp.json();
  console.log(
    "[5/6] REST API /api/health:",
    healthResp.status,
    "studioRunning=",
    healthJson.studioRunning,
    "restApiRunning=",
    healthJson.restApiRunning,
    "compositions=",
    healthJson.compositions.length
  );

  // 6. Render 3-second 1080p H.264/AAC MP4 segment (14.5s -> 17.5s, crossing V1->V2 cut at 15.8s) via REST HTTP API
  const vidResp = await fetch("http://127.0.0.1:3123/api/render/video", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      compositionId: "ForensicFiles-Ep1-Full21m",
      startSec: 14.5,
      endSec: 17.5,
      outputFilename: "verify_ep1_14p5s_to_17p5s.mp4",
    }),
  });
  const vidJson = await vidResp.json();
  console.log(
    "[6/6] REST API Video Render (14.5s..17.5s):",
    JSON.stringify(vidJson, null, 2)
  );

  await client.close();
}

runVerification().catch((err) => {
  console.error("E2E Verification failed:", err);
  process.exit(1);
});
