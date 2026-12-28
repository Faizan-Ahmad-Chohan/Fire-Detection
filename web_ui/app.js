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

async function pollEvents() {
  try {
    const { events } = await (await fetch("/api/events")).json();
    const rows = $("eventRows");
    if (!events.length) {
      rows.innerHTML = '<tr><td colspan="6" class="muted">No events logged yet</td></tr>';
    } else {
      rows.innerHTML = events.map((e) => `<tr>
        <td>${e.id}</td>
        <td>${(e.timestamp || "").replace("T", " ").slice(0, 19)}</td>
        <td><span class="state-pill pill-${e.state}">${e.previous_state || ""} → ${e.state}</span></td>
        <td>${e.signal || ""}</td>
        <td>${e.confidence != null ? Number(e.confidence).toFixed(2) : ""}</td>
        <td>${e.action || ""}</td></tr>`).join("");
    }
    const shots = events.filter((e) => e.evidence).slice(0, 8);
    $("evidenceGrid").innerHTML = shots.length
      ? shots.map((e) => `<figure><img src="/evidence/${encodeURIComponent(e.evidence)}" alt="Evidence ${e.state}"><figcaption title="#${e.id} ${e.state} ${e.signal}">#${e.id} ${e.state} ${e.signal}</figcaption></figure>`).join("")
      : '<p class="muted">Snapshots appear here on WARNING / ALARM</p>';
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
