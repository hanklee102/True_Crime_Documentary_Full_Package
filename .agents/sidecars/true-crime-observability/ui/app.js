/**
 * True Crime Production Observability SPA Controller (app.js)
 * Modern Vanilla ES6 Reactive Client — 0 External Frameworks
 */

const state = {
  episodes: [],
  currentEpisodeId: "",
  auditData: null,
  assetData: null,
  paulaZahnData: null,
  activeTab: "tab-gates",
  activeAssetFilter: "all",
};

// -----------------------------------------------------------------------------
// Toast Notifications
// -----------------------------------------------------------------------------
function showToast(message, duration = 3000) {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.innerText = message;
  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = "0";
    setTimeout(() => toast.remove(), 200);
  }, duration);
}

// -----------------------------------------------------------------------------
// Tab Switching
// -----------------------------------------------------------------------------
function initTabs() {
  const tabButtons = document.querySelectorAll(".tab-btn");
  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-tab");
      state.activeTab = targetId;

      tabButtons.forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");

      document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.classList.remove("active");
      });
      const targetPanel = document.getElementById(targetId);
      if (targetPanel) targetPanel.classList.add("active");

      if (targetId === "tab-paula-zahn" && !state.paulaZahnData) {
        fetchPaulaZahnLedger();
      }
    });
  });
}

// -----------------------------------------------------------------------------
// Episode Selection & Loading
// -----------------------------------------------------------------------------
async function fetchEpisodes() {
  try {
    const res = await fetch("/api/episodes");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.episodes = data.episodes || [];

    const select = document.getElementById("episode-select");
    select.innerHTML = "";

    if (state.episodes.length === 0) {
      select.innerHTML = '<option value="">No episodes available</option>';
      return;
    }

    state.episodes.forEach((ep) => {
      const opt = document.createElement("option");
      opt.value = ep.episode_id;
      const statusSymbol = ep.final_verdict === "PASS" ? "✓" : (ep.final_verdict === "FAIL" ? "✗" : "○");
      opt.innerText = `${statusSymbol} ${ep.episode_id} (${ep.final_verdict})`;
      select.appendChild(opt);
    });

    // Check URL search param e.g. ?episode=S14E01
    const urlParams = new URLSearchParams(window.location.search);
    const paramEp = urlParams.get("episode");
    const defaultEp = (paramEp && state.episodes.find(e => e.episode_id.toUpperCase() === paramEp.toUpperCase()))
      ? paramEp.toUpperCase()
      : (state.episodes.find(e => e.episode_id === "S14E01")?.episode_id || state.episodes[0].episode_id);

    select.value = defaultEp;
    state.currentEpisodeId = defaultEp;
    loadEpisodeData(defaultEp);

    select.addEventListener("change", (e) => {
      state.currentEpisodeId = e.target.value;
      loadEpisodeData(state.currentEpisodeId);
    });
  } catch (err) {
    console.error("Failed to fetch episodes:", err);
    showToast("Error connecting to sidecar daemon: " + err.message);
  }
}

async function loadEpisodeData(epId) {
  await Promise.all([
    fetchEpisodeAudit(epId),
    fetchEpisodeAssets(epId),
  ]);
}

// -----------------------------------------------------------------------------
// Component A: 8-Gate Audit Verification
// -----------------------------------------------------------------------------
async function fetchEpisodeAudit(epId) {
  try {
    const res = await fetch(`/api/audit/${epId}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.auditData = data;
    renderAuditTab(data);
  } catch (err) {
    console.error("Failed to fetch audit:", err);
  }
}

function renderAuditTab(audit) {
  // Update Global Header Badge
  const badge = document.getElementById("global-status-badge");
  const verdictText = document.getElementById("global-verdict-text");
  const isPass = audit.final_verdict === "PASS";

  badge.className = `status-badge ${isPass ? "pass" : "fail"}`;
  verdictText.innerText = audit.final_verdict;

  // Update Summary Banner
  const banner = document.getElementById("audit-summary-banner");
  banner.className = `summary-banner ${isPass ? "pass" : "fail"}`;
  document.getElementById("summary-banner-title").innerText = `${audit.episode_id} Adversarial Audit: ${audit.final_verdict}`;
  document.getElementById("summary-banner-subtitle").innerText =
    `Draft: ${audit.draft_name || "N/A"} • Binary Veto: ${audit.binary_veto_exercised ? "TRUE (RELEASE BLOCKED)" : "FALSE"}`;
  document.getElementById("summary-timestamp").innerText = (audit.audit_timestamp || "").slice(0, 19).replace("T", " ");

  // Render 8 Gate Cards
  const container = document.getElementById("gates-container");
  container.innerHTML = "";

  (audit.gates || []).forEach((gate) => {
    const card = document.createElement("div");
    const stClass = gate.status.toLowerCase();
    card.className = `gate-card ${stClass}`;

    let metricsRows = "";
    for (const [k, v] of Object.entries(gate.metrics || {})) {
      if (typeof v === "object" && v !== null) continue;
      metricsRows += `
        <tr>
          <td class="metric-key">${k}</td>
          <td class="metric-val">${v}</td>
        </tr>
      `;
    }

    let violationsHtml = "";
    if (gate.violations && gate.violations.length > 0) {
      violationsHtml = `
        <div class="violations-list">
          <strong>Violations Detected:</strong>
          <ul style="padding-left: 16px; margin-top: 4px;">
            ${gate.violations.map(v => `<li>${v}</li>`).join("")}
          </ul>
        </div>
      `;
    }

    let remedActionHtml = "";
    if (gate.status === "FAIL" || gate.status === "WARN") {
      remedActionHtml = `
        <div class="remediation-box">
          <button class="remed-btn" onclick="triggerRemediation('${audit.episode_id}', '${gate.key}', '${gate.remediation?.subagent || ""}')">
            ⚡ Trigger Auto-Remediation (${gate.remediation?.subagent || "Agent"})
          </button>
        </div>
      `;
    }

    card.innerHTML = `
      <div class="gate-header">
        <div class="gate-id-title">
          <span class="gate-num">Gate ${gate.gate_id}</span>
          <span class="gate-title">${gate.name}</span>
        </div>
        <span class="status-badge ${stClass}">${gate.status}</span>
      </div>
      <div class="gate-desc">${gate.description}</div>
      ${metricsRows ? `<table class="gate-metrics-table"><tbody>${metricsRows}</tbody></table>` : ""}
      ${violationsHtml}
      ${remedActionHtml}
    `;

    container.appendChild(card);
  });

  // Render Remediation Tickets
  const ticketsContainer = document.getElementById("tickets-container");
  const tickets = audit.remediation_tickets || [];

  if (tickets.length === 0) {
    ticketsContainer.innerHTML = `
      <div style="color: var(--success-text); display: flex; align-items: center; gap: 8px; font-size: 13px;">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>
        Zero active tickets. Episode passes all 8 Quantitative Production Gates.
      </div>
    `;
  } else {
    ticketsContainer.innerHTML = tickets.map((t) => `
      <div class="ticket-item">
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <strong style="color: var(--danger-text); font-size: 13px;">${t.gate_failed}</strong>
          <span class="status-badge fail" style="font-size: 10px;">${t.target_subagent || "Subagent"}</span>
        </div>
        <div style="font-size: 12px; color: var(--foreground);">${t.violation_details}</div>
        <div class="ticket-cmd-row">
          <code>${t.command}</code>
          <button class="copy-mini-btn" onclick="copyToClipboard('${t.command}', this)">Copy</button>
        </div>
      </div>
    `).join("");
  }
}

async function triggerRemediation(episodeId, gate, subagent) {
  try {
    const res = await fetch("/api/remediate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ episode_id: episodeId, gate: gate, subagent: subagent }),
    });
    const result = await res.json();
    if (result.command) {
      navigator.clipboard.writeText(result.command);
      showToast(`Remediation dispatched! Copied command to clipboard.`);
    } else {
      showToast("Remediation triggered.");
    }
  } catch (err) {
    console.error("Remediation error:", err);
    showToast("Failed to dispatch remediation: " + err.message);
  }
}

function copyToClipboard(text, btnElement) {
  navigator.clipboard.writeText(text);
  if (btnElement) {
    const orig = btnElement.innerText;
    btnElement.innerText = "Copied!";
    setTimeout(() => { btnElement.innerText = orig; }, 1500);
  }
  showToast("Command copied to clipboard!");
}

// -----------------------------------------------------------------------------
// Component B: Multi-Category Case Asset Browser
// -----------------------------------------------------------------------------
async function fetchEpisodeAssets(epId) {
  try {
    const res = await fetch(`/api/assets/${epId}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.assetData = data;
    renderAssetTab(data);
  } catch (err) {
    console.error("Failed to fetch assets:", err);
  }
}

function renderAssetTab(data) {
  // Update Counts in Filter Chips
  const cats = data.categories || {};
  let totalCount = 0;
  for (const [catName, catData] of Object.entries(cats)) {
    const countEl = document.getElementById(`count-${catName}`);
    if (countEl) countEl.innerText = catData.count || 0;
    totalCount += (catData.count || 0);
  }
  const countAll = document.getElementById("count-all");
  if (countAll) countAll.innerText = totalCount;

  // Init Filter Buttons
  const filterChips = document.querySelectorAll("#asset-filter-bar .filter-chip");
  filterChips.forEach((chip) => {
    chip.onclick = () => {
      filterChips.forEach(c => c.classList.remove("active"));
      chip.classList.add("active");
      state.activeAssetFilter = chip.getAttribute("data-filter");
      renderAssetGrid();
    };
  });

  renderAssetGrid();
}

function renderAssetGrid() {
  const data = state.assetData;
  if (!data) return;

  const container = document.getElementById("asset-grid-container");
  const videoSection = document.getElementById("video-player-section");
  const thumbSection = document.getElementById("thumb-inspector-section");
  container.innerHTML = "";

  const filter = state.activeAssetFilter;

  // Toggle Video Player Section visibility
  if (filter === "cold_open") {
    videoSection.style.display = "block";
    thumbSection.style.display = "none";
    // Load first cold open clip if not already playing
    if (data.cold_open_clips && data.cold_open_clips.length > 0) {
      loadVideoClip(data.cold_open_clips[0]);
    }
  } else if (filter === "thumbnail") {
    videoSection.style.display = "none";
    thumbSection.style.display = "block";
    renderThumbnailInspector(data.thumbnail_inspection);
  } else {
    videoSection.style.display = "none";
    thumbSection.style.display = "none";
  }

  // Gather items to display
  let itemsToDisplay = [];
  const cats = data.categories || {};

  if (filter === "all") {
    for (const [catName, catData] of Object.entries(cats)) {
      itemsToDisplay.push(...(catData.items || []).map(i => ({ ...i, category: catName })));
    }
  } else if (cats[filter]) {
    itemsToDisplay = (cats[filter].items || []).map(i => ({ ...i, category: filter }));
  }

  itemsToDisplay.forEach((item) => {
    const card = document.createElement("div");
    card.className = "asset-card";

    const isVideo = item.extension === ".mp4";
    const thumbUrl = `/media/thumb?path=${encodeURIComponent(item.relative_path)}&w=320&h=180`;

    let badgeText = "";
    if (item.face_count !== null && item.face_count !== undefined) {
      badgeText = item.face_count > 0 ? `Face: ${item.face_count}` : `No Face`;
    } else if (item.forensic_discipline) {
      badgeText = item.forensic_discipline.split(" ")[0];
    } else if (item.duration_sec) {
      badgeText = `${item.duration_sec}s`;
    }

    card.innerHTML = `
      <div class="asset-thumb-container">
        <img class="asset-thumb" src="${thumbUrl}" alt="${item.name}" loading="lazy">
        ${badgeText ? `<span class="asset-badge">${badgeText}</span>` : ""}
      </div>
      <div class="asset-info">
        <div class="asset-name" title="${item.name}">${item.name}</div>
        <div class="asset-meta-row">
          <span>${item.width ? `${item.width}x${item.height}` : `${item.size_mb} MB`}</span>
          <span>${item.category || ""}</span>
        </div>
      </div>
    `;

    // Click handler: Lightbox for image, Video Player for video
    card.addEventListener("click", () => {
      if (isVideo) {
        videoSection.style.display = "block";
        loadVideoClip(item);
        videoSection.scrollIntoView({ behavior: "smooth" });
      } else {
        openLightbox(`/media/stream?path=${encodeURIComponent(item.relative_path)}`);
      }
    });

    container.appendChild(card);
  });
}

function loadVideoClip(clipItem) {
  const video = document.getElementById("cold-open-video");
  const filenameEl = document.getElementById("video-filename");
  const durationEl = document.getElementById("video-duration");

  const streamUrl = `/media/stream?path=${encodeURIComponent(clipItem.relative_path)}`;
  video.src = streamUrl;
  filenameEl.innerText = clipItem.name;
  durationEl.innerText = clipItem.duration_sec ? `Duration: ${clipItem.duration_sec}s` : "";
}

function renderThumbnailInspector(thumbData) {
  if (!thumbData || !thumbData.present) {
    document.getElementById("thumb-preview-img").alt = "Thumbnail not generated yet.";
    document.getElementById("thumbnail-layers-container").innerHTML =
      "<p style='color: var(--muted-foreground); font-size: 12px;'>1280x720 3-Badge thumbnail not found in thanh_pham_kiem_dinh/.</p>";
    return;
  }

  const imgEl = document.getElementById("thumb-preview-img");
  imgEl.src = `/media/stream?path=${encodeURIComponent(thumbData.relative_path)}`;

  const layersContainer = document.getElementById("thumbnail-layers-container");
  layersContainer.innerHTML = (thumbData.layers || []).map((layer) => `
    <div class="layer-item">
      <input type="checkbox" id="layer-${layer.layer_id}" checked onchange="showToast('${layer.name} inspection toggled')">
      <div class="layer-text">
        <strong>${layer.name}</strong>
        <span>${layer.description}</span>
      </div>
    </div>
  `).join("");
}

// -----------------------------------------------------------------------------
// Component C: Paula Zahn Virgin Pool & Cooldown Ledger
// -----------------------------------------------------------------------------
async function fetchPaulaZahnLedger() {
  try {
    const res = await fetch("/api/paula_zahn/ledger");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.paulaZahnData = data;
    renderPaulaZahnTab(data);
  } catch (err) {
    console.error("Failed to fetch Paula Zahn ledger:", err);
  }
}

function renderPaulaZahnTab(data) {
  document.getElementById("kpi-total-pool").innerText = data.total_pool_size || 40;
  document.getElementById("kpi-virgin-pool").innerText = data.virgin_pool_count || 0;
  document.getElementById("kpi-locked-pairs").innerText = data.locked_unordered_pairs_count || 0;
  document.getElementById("kpi-active-cooldowns").innerText = data.active_cooldown_count || 0;

  const tbody = document.getElementById("paula-zahn-tbody");
  tbody.innerHTML = "";

  (data.catalog || []).forEach((ep) => {
    const tr = document.createElement("tr");

    const poolBadge = ep.is_virgin
      ? '<span class="virgin-pill">VIRGIN (0x)</span>'
      : `<span style="font-size: 11px; color: var(--muted-foreground);">${ep.usage_count}x used</span>`;

    const isReady = ep.remaining_cooldown_rounds === 0;
    const cooldownBadge = isReady
      ? '<span class="cooldown-pill ready">READY</span>'
      : `<span class="cooldown-pill cooldown">COOLDOWN (${ep.remaining_cooldown_rounds})</span>`;

    const lufsText = ep.integrated_lufs !== null && ep.integrated_lufs !== undefined
      ? `${ep.integrated_lufs} LUFS`
      : "Pending QC";

    tr.innerHTML = `
      <td><strong>${ep.episode_code}</strong></td>
      <td>${ep.title || "—"}</td>
      <td>${ep.resolution || "1280x720"}</td>
      <td>${ep.duration_sec ? `${Math.round(ep.duration_sec / 60)} min` : "—"}</td>
      <td>${ep.usage_count}</td>
      <td>${poolBadge}</td>
      <td>${cooldownBadge}</td>
      <td>
        <span style="font-size: 11px; font-family: var(--font-mono); color: var(--accent);">${lufsText}</span>
        ${ep.whisper_clean ? ' • <span style="color: var(--success-text); font-size: 11px;">Purge: OK</span>' : ""}
      </td>
    `;
    tbody.appendChild(tr);
  });
}

// -----------------------------------------------------------------------------
// Lightbox Modal
// -----------------------------------------------------------------------------
function openLightbox(imgSrc) {
  const modal = document.getElementById("lightbox-modal");
  const img = document.getElementById("lightbox-img");
  img.src = imgSrc;
  modal.classList.add("open");
}

function closeLightbox(e) {
  if (!e || e.target.id === "lightbox-modal" || e.target.className === "modal-close-btn") {
    const modal = document.getElementById("lightbox-modal");
    modal.classList.remove("open");
  }
}

// -----------------------------------------------------------------------------
// Initial Boot
// -----------------------------------------------------------------------------
document.addEventListener("DOMContentLoaded", () => {
  initTabs();
  fetchEpisodes();
});
