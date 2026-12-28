"use strict";
/* Zoom compensation: Chrome remembers per-site zoom for 127.0.0.1.
   If the page was zoomed far out earlier (devicePixelRatio << 1 on a
   normal laptop display), everything renders tiny. Scale back up so
   the console is readable; at normal zoom (dpr >= 0.9) do nothing.
   Pressing Ctrl+0 in the browser also resets zoom permanently. */
function compensateZoom() {
  const dpr = window.devicePixelRatio || 1;
  const scale = dpr < 0.9 ? Math.min(1 / dpr, 3.2) : 1;
  document.documentElement.style.zoom = scale === 1 ? "" : String(scale);
  document.documentElement.style.setProperty("--zs", String(scale));
  document.documentElement.classList.toggle("zoom-compensated", scale > 1);
}
compensateZoom();
window.addEventListener("resize", compensateZoom);
const $ = (id) => document.getElementById(id);
const feed = $("feed"), feedEmpty = $("feedEmpty");
let streaming = false;

function ensureStream(running) {
  if (running && !streaming) {
    feed.src = "/stream.mjpg?t=" + Date.now();
    feed.style.display = "block";
    feedEmpty.style.display = "none";
    streaming = true;
  } else if (!running && streaming) {
    feed.removeAttribute("src");
    feed.style.display = "none";
    feedEmpty.style.display = "block";
    streaming = false;
  }
}

const STATE_TEXT = {
  NORMAL: "Monitoring — no fire or smoke detected",
  WARNING: "Possible fire/smoke — confirming over consecutive frames",
  ALARM: "FIRE / SMOKE CONFIRMED — alarm active, evidence being logged",
};

async function pollStatus() {
  try {
    const s = await (await fetch("/api/status")).json();
    $("connDot").className = "dot dot-ok";
    $("connText").textContent = "Console connected";
    const banner = $("stateBanner");
    banner.className = "banner banner-" + s.state.toLowerCase();
    $("stateTitle").textContent = s.running ? s.state : "STANDBY";
    $("stateDetail").textContent = s.error
      ? s.error
      : s.running ? STATE_TEXT[s.state]
      : "Press Start Monitoring to begin detection";
    $("weightsLabel").textContent = "model: " + (s.weights || "—");
    $("sourceLabel").textContent = "source: " + s.source;
    $("feedBadge").textContent = s.running ? "LIVE" : "STANDBY";
    $("startBtn").disabled = s.running;
    $("stopBtn").disabled = !s.running;
    $("statFps").textContent = s.fps.toFixed(1);
    $("statMs").textContent = Math.round(s.inference_ms) + " ms";
    $("statFrames").textContent = s.processed;
    $("statSkipped").textContent = s.skipped;
    $("statFire").textContent = s.fire_detections;
    $("statSmoke").textContent = s.smoke_detections;
    $("fireBar").style.width = Math.min(100, s.streak_fire * 10) + "%";
    $("smokeBar").style.width = Math.min(100, s.streak_smoke * 10) + "%";
    $("fireStreak").textContent = s.streak_fire + "/10";
    $("smokeStreak").textContent = s.streak_smoke + "/10";
    const list = $("detectionList");
    if (!s.detections.length) {
      list.innerHTML = '<li class="muted">No detections in current frame</li>';
    } else {
      list.innerHTML = s.detections.map((d) => {
        const tag = d.signal === "fire" ? "tag-fire"
          : d.signal === "smoke" ? "tag-smoke" : "tag-raw";
        const label = (d.signal || d.label || "?").toUpperCase();
        return `<li><span><span class="det-tag ${tag}">${label}</span> ${d.label}</span><strong>${(d.confidence * 100).toFixed(0)}%</strong></li>`;
      }).join("");
    }
    ensureStream(s.running);
    const badge = $("alarmBadge");
    badge.textContent = s.acknowledged ? "ACKNOWLEDGED"
      : s.silenced ? "SILENCED" : s.alarm_sounding ? "SOUNDING" : "ARMED";
    $("silenceInfo").textContent = s.silenced
      ? (s.silence_remaining > 0
          ? `Alarm silenced — resumes in ${Math.ceil(s.silence_remaining)}s if still ALARM`
          : "Alarm silenced until all-clear or Reset")
      : s.acknowledged ? "Alarm acknowledged by operator" : "";
    if (document.activeElement !== $("soundToggle"))
      $("soundToggle").checked = !!s.sound_enabled;
    if (document.activeElement !== $("notifToggle"))
      $("notifToggle").checked = !!s.notification_enabled;
    if (s.state === "ALARM" && s.silenced)
      $("stateDetail").textContent = STATE_TEXT.ALARM + " · SILENCED";
  } catch (e) {
    $("connDot").className = "dot dot-bad";
    $("connText").textContent = "Console disconnected";
  }
}

/* Sidebar tabs switch real views: monitor / events / evidence.
   Hash routing so #evidence etc. deep-link and refresh keep the tab. */
const VIEWS = ["monitor", "events", "evidence"];
function showView(name) {
  if (!VIEWS.includes(name)) name = "monitor";
  for (const v of VIEWS)
    $("view-" + v).classList.toggle("active", v === name);
  document.querySelectorAll(".nav-item[data-view]").forEach((a) =>
    a.classList.toggle("active", a.dataset.view === name));
}
document.querySelectorAll(".nav-item[data-view]").forEach((a) =>
  a.addEventListener("click", (e) => {
    e.preventDefault();
    history.replaceState(null, "", "#" + a.dataset.view);
    showView(a.dataset.view);
    pollEvents();
  }));
window.addEventListener("hashchange", () =>
  showView(location.hash.slice(1)));
showView(location.hash.slice(1));

function openLightbox(src, caption) {
  $("lightboxImg").src = src;
  $("lightboxCap").textContent = caption;
  $("lightbox").hidden = false;
}
function closeLightbox() { $("lightbox").hidden = true; $("lightboxImg").removeAttribute("src"); }
$("lightboxClose").addEventListener("click", closeLightbox);
$("lightbox").addEventListener("click", (e) => {
  if (e.target === $("lightbox")) closeLightbox();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeLightbox();
});
document.addEventListener("click", (e) => {
  const fig = e.target.closest("figure[data-evidence]");
  if (fig) openLightbox(fig.dataset.evidence, fig.dataset.caption || "");
});

function eventRow(e, full) {
  const time = (e.timestamp || "").replace("T", " ").slice(0, 19);
  const conf = e.confidence != null ? Number(e.confidence).toFixed(2) : "";
  const base = `<td>${e.id}</td><td>${time}</td>
    <td><span class="state-pill pill-${e.state}">${e.previous_state || ""} \u2192 ${e.state}</span></td>
    <td>${e.signal || ""}</td><td>${conf}</td>`;
  if (!full) return `<tr>${base}<td>${e.action || ""}</td></tr>`;
  const shot = e.evidence
    ? `<button class="shot-link" data-shot="/evidence/${encodeURIComponent(e.evidence)}" data-caption="#${e.id} ${e.state} ${e.signal || ""} ${conf}">View</button>`
    : '<span class="muted">\u2014</span>';
  return `<tr>${base}<td>${e.streak ?? ""}</td><td>${e.action || ""}</td><td>${shot}</td></tr>`;
}
document.addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-shot]");
  if (btn) openLightbox(btn.dataset.shot, btn.dataset.caption || "");
});

async function pollEvents() {
  try {
    const { events } = await (await fetch("/api/events?limit=100")).json();
    $("eventRows").innerHTML = events.length
      ? events.slice(0, 25).map((e) => eventRow(e, false)).join("")
      : '<tr><td colspan="6" class="muted">No events logged yet</td></tr>';
    $("eventRowsFull").innerHTML = events.length
      ? events.map((e) => eventRow(e, true)).join("")
      : '<tr><td colspan="8" class="muted">No events logged yet</td></tr>';
    $("eventCount").textContent = events.length + " events";
    const shots = events.filter((e) => e.evidence);
    const fig = (e) => {
      const src = "/evidence/" + encodeURIComponent(e.evidence);
      const cap = `#${e.id} ${e.state} ${e.signal || ""}` +
        (e.confidence != null ? " " + Number(e.confidence).toFixed(2) : "");
      const when = (e.timestamp || "").replace("T", " ").slice(0, 19);
      return `<figure data-evidence="${src}" data-caption="${cap} \u00b7 ${when}" title="Click to enlarge"><img src="${src}" alt="Evidence ${e.state}" loading="lazy"><figcaption title="${cap}">${cap}<span>${when}</span></figcaption></figure>`;
    };
    $("evidenceGrid").innerHTML = shots.length
      ? shots.slice(0, 8).map(fig).join("")
      : '<p class="muted">Snapshots appear here on WARNING / ALARM</p>';
    $("evidenceGallery").innerHTML = shots.length
      ? shots.map(fig).join("")
      : '<p class="muted">No evidence snapshots yet \u2014 they appear here live on WARNING / ALARM</p>';
    $("evidenceCount").textContent = shots.length + " snapshots";
  } catch (e) { /* status poll reports connectivity */ }
}

$("sourceSelect").addEventListener("change", (e) => {
  $("sourcePath").hidden = e.target.value !== "file";
});
$("startBtn").addEventListener("click", async () => {
  const source = $("sourceSelect").value === "file"
    ? $("sourcePath").value.trim() : "webcam";
  const r = await fetch("/api/start", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source }),
  });
  const data = await r.json();
  if (!data.ok) alert(data.message || "Could not start");
  pollStatus();
});
$("stopBtn").addEventListener("click", async () => {
  await fetch("/api/stop", { method: "POST", body: "{}" });
  pollStatus();
});

pollStatus(); pollEvents();
setInterval(pollStatus, 500);
setInterval(pollEvents, 3000);

async function alarmPost(path, payload) {
  await fetch(path, { method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {}) });
  pollStatus();
}
$("silenceBtn").addEventListener("click", () => alarmPost("/api/alarm/silence", {}));
$("silence1Btn").addEventListener("click", () => alarmPost("/api/alarm/silence", { seconds: 60 }));
$("silence5Btn").addEventListener("click", () => alarmPost("/api/alarm/silence", { seconds: 300 }));
$("ackBtn").addEventListener("click", () => alarmPost("/api/alarm/ack", {}));
$("resetBtn").addEventListener("click", () => alarmPost("/api/alarm/reset", {}));
$("testBtn").addEventListener("click", () => alarmPost("/api/alarm/test", {}));
$("soundToggle").addEventListener("change", (e) =>
  alarmPost("/api/settings", { sound_enabled: e.target.checked }));
$("notifToggle").addEventListener("change", (e) =>
  alarmPost("/api/settings", { notification_enabled: e.target.checked }));
document.addEventListener("keydown", (e) => {
  if ((e.key === "m" || e.key === "M") &&
      !["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName))
    alarmPost("/api/alarm/silence", {});
});
