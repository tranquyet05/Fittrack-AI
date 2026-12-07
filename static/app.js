const $ = (id) => document.getElementById(id),
  token = document.querySelector('meta[name="csrf-token"]').content;
const gestureControls = $("gestureControls");
const gestureEnabled = $("gestureEnabled");
const gestureHint = $("gestureHint");
let stream = null,
  blob = null,
  image = null,
  points = [],
  vision = null;
let activePage = "analysis",
  cameraRequest = 0;
let gestureTimer,
  gestureController,
  capturePending = false,
  gestureMatches = 0;
let aiReady = null;
let noticeTimer;
const say = (text, type = "success") => {
  clearTimeout(noticeTimer);
  $("notice").className = type === "error" ? "is-error" : type === "busy" ? "is-busy" : "";
  $("notice").textContent = text;
  if (type === "success") noticeTimer = setTimeout(() => ($("notice").textContent = ""), 6000);
};
async function api(url, body, method = body ? "POST" : "GET", signal = AbortSignal.timeout(65000)) {
  const options = {
    method,
    headers: { "X-CSRF-Token": token },
    signal,
  };
  if (body instanceof FormData) options.body = body;
  else if (body) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    throw Error(
      error.name === "TimeoutError"
        ? "The request timed out. Refresh the data and try again."
        : "Could not connect to FitTrack. Check that the server is running.",
    );
  }
  const data = await response.json().catch(() => null);
  if (response.status === 401) window.location.assign("/login");
  if (!response.ok || !data)
    throw Error(data?.error || "FitTrack could not complete the request. Try again.");
  return data;
}
async function busy(button, fn) {
  if (button.disabled) return;
  const originalLabel = button.innerHTML;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  button.textContent = "Working…";
  say("Working on your request…", "busy");
  let completed = false;
  try {
    completed = (await fn()) === true;
  } catch (error) {
    say(error.message, "error");
  } finally {
    button.disabled = completed;
    button.removeAttribute("aria-busy");
    button.innerHTML = completed ? "Saved" : originalLabel;
  }
}

function setStatus(node, message = "", state = "info") {
  node.textContent = message;
  node.dataset.state = state;
  node.hidden = !message;
}

function askToDelete(title, description) {
  const dialog = $("deleteDialog");
  $("deleteTitle").textContent = title;
  $("deleteDescription").textContent = description;
  dialog.returnValue = "";
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "delete"), { once: true });
    dialog.showModal();
  });
}
function stop() {
  cameraRequest++;
  clearTimeout(gestureTimer);
  gestureController?.abort();
  gestureController = undefined;
  gestureMatches = 0;
  capturePending = false;
  stream?.getTracks().forEach((track) => track.stop());
  stream = null;
  $("video").srcObject = null;
  $("video").hidden = $("capture").hidden = true;
  if (gestureControls) gestureControls.hidden = true;
  $("captureState").textContent = image ? "Photo selected" : "Ready";
  $("empty").hidden = Boolean(image);
  $("canvas").hidden = !image;
}
const pageLabels = {
  analysis: "Body Analysis", history: "Analysis history", workout: "Workouts",
  meal: "Meal plans", chat: "AI Coach", account: "Account Profile",
};
function showPage(id, focusHeading = false) {
  activePage = id;
  if (id !== "analysis") stop();
  document.querySelectorAll(".page").forEach((page) => (page.hidden = page.id !== id));
  document.querySelectorAll("[data-page]").forEach((button) => {
    const selected = button.dataset.page === id;
    button.classList.toggle("active", selected);
    if (selected) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  $("currentPage").textContent = pageLabels[id];
  document.title = `${pageLabels[id]} · FitTrack AI`;
  if (focusHeading) {
    const heading = $(id).querySelector("h1");
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
  if (id === "history") loadHistory().catch(() => {});
  if (id === "meal" || id === "workout") {
    loadPlans(id).catch(() => {});
  }
}

function pageFromHash() {
  const id = location.hash.slice(1);
  if (Object.hasOwn(pageLabels, id)) return id;
  return id === "workspace" ? activePage : "analysis";
}
window.addEventListener("hashchange", () => {
  const id = pageFromHash();
  if (id !== activePage) showPage(id, true);
});
document.addEventListener("click", (event) => {
  const control = event.target.closest("[data-page], [data-open]");
  if (!control) return;
  const id = control.dataset.page || control.dataset.open;
  if (!Object.hasOwn(pageLabels, id)) return;
  if (location.hash !== `#${id}`) history.pushState(null, "", `#${id}`);
  showPage(id, true);
  const target = control.dataset.jump && $(control.dataset.jump);
  if (target) {
    target.tabIndex = -1;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "start" });
  }
});
window.addEventListener("pagehide", stop);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stop();
});
$("camera").onclick = () =>
  busy($("camera"), async () => {
    stop();
    const requestId = cameraRequest;
    if (!navigator.mediaDevices?.getUserMedia)
      throw Error("The camera requires localhost or HTTPS. Upload a photo instead.");
    let camera;
    try {
      camera = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user" },
        audio: false,
      });
    } catch {
      if (requestId !== cameraRequest) return;
      throw Error("Could not open the camera. Allow camera access or upload a photo.");
    }
    if (requestId !== cameraRequest || activePage !== "analysis" || document.hidden) {
      camera.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = camera;
    $("video").srcObject = stream;
    $("video").hidden = $("capture").hidden = false;
    $("empty").hidden = $("canvas").hidden = true;
    if (gestureControls) {
      gestureControls.hidden = false;
      updateGestureCapture();
      say("Keep your whole body in frame. Hold up a V sign or select Take photo.");
    } else {
      say("Keep your whole body in frame, then select Take photo.");
    }
  });
$("stop").onclick = () => {
  stop();
  say("Camera closed.");
};
$("uploadButton").onclick = () => $("upload").click();
document.querySelectorAll("[data-prompt]").forEach(
  (b) =>
    (b.onclick = () => {
      $("question").value = b.dataset.prompt;
      $("question").focus();
    }),
);
for (const event of ["dragenter", "dragover"])
  $("dropzone").addEventListener(event, (e) => {
    e.preventDefault();
    $("dropzone").classList.add("drag-over");
  });
for (const event of ["dragleave", "drop"])
  $("dropzone").addEventListener(event, (e) => {
    e.preventDefault();
    $("dropzone").classList.remove("drag-over");
  });
$("dropzone").addEventListener("drop", (e) => {
  const file = e.dataTransfer.files[0];
  if (file) selectImage(file);
});
function updateSteps(stage) {
  ["stepImage", "stepMeasure", "stepResult"].forEach((id, i) => {
    const x = $(id);
    x.classList.toggle("current", i === stage);
    x.classList.toggle("done", i < stage);
  });
}
async function refreshOverview() {
  const data = await api("/api/history?page_size=1");
  $("overviewCount").textContent = data.pagination.total.toLocaleString("en-US");
  const last = data.records[0]?.payload;
  for (const [id, value] of [
    ["overviewWeight", last ? weightText(last) : "No data yet"],
    ["overviewBmi", last ? bmiText(last) : "No data yet"],
  ]) {
    $(id).textContent = value;
    $(id).classList.toggle("no-data", !last);
  }
}
function draw() {
  if (!image) return;
  const c = $("canvas"),
    ctx = c.getContext("2d");
  c.width = image.width;
  c.height = image.height;
  ctx.drawImage(image, 0, 0);
  ctx.lineWidth = Math.max(2, c.width / 350);
  if (vision) {
    const scaled = ([x, y]) => [(x * c.width) / vision.width, (y * c.height) / vision.height];
    ctx.strokeStyle = "#b7ed77";
    for (const [a, b] of [
      [11, 12],
      [11, 23],
      [12, 24],
      [23, 24],
      [23, 25],
      [24, 26],
      [25, 27],
      [26, 28],
    ]) {
      ctx.beginPath();
      ctx.moveTo(...scaled(vision.landmarks[a]));
      ctx.lineTo(...scaled(vision.landmarks[b]));
      ctx.stroke();
    }
    ctx.fillStyle = "#b7ed77";
    vision.landmarks.forEach((p) => {
      ctx.beginPath();
      ctx.arc(...scaled(p), 4, 0, Math.PI * 2);
      ctx.fill();
    });
  }
  points.forEach((p, i) => {
    ctx.fillStyle = "#fb8a36";
    ctx.beginPath();
    ctx.arc(...p, 7, 0, Math.PI * 2);
    ctx.fill();
    ctx.font = `${Math.max(18, c.width / 35)}px sans-serif`;
    ctx.fillText(i + 1, p[0] + 10, p[1]);
  });
}
function selectImage(file) {
  return busy($("analyze"), async () => {
    stop();
    if (!["image/jpeg", "image/png"].includes(file.type))
      throw Error("Select a JPEG or PNG photo.");
    if (!file.size || file.size > 8 * 1024 * 1024)
      throw Error("Select a nonempty photo up to 8 MB.");
    let decoded;
    try {
      decoded = await createImageBitmap(file, { imageOrientation: "from-image" });
    } catch {
      throw Error("Could not read the JPEG or PNG. Your previous photo is still selected.");
    }
    const scale = Math.min(1, 1600 / Math.max(decoded.width, decoded.height));
    if (
      decoded.width * decoded.height > 24_000_000 ||
      Math.min(decoded.width, decoded.height) * scale < 160
    ) {
      decoded.close();
      throw Error(
        "Use an image up to 24 megapixels and at least 160 pixels on each side after resizing.",
      );
    }
    if (scale < 1) {
      const original = decoded;
      try {
        decoded = await createImageBitmap(original, {
          resizeWidth: Math.round(original.width * scale),
          resizeHeight: Math.round(original.height * scale),
        });
      } finally {
        original.close();
      }
    }
    image?.close();
    image = decoded;
    blob = file;
    vision = null;
    points = [];
    $("result").hidden = true;
    setStatus($("analysisStatus"));
    $("coachImageReview").hidden = true;
    $("canvas").hidden = false;
    $("empty").hidden = true;
    $("captureState").textContent = "Photo selected";
    updateSteps(1);
    draw();
    say("Photo ready. Enter your measurements and select a height source.");
  });
}
$("upload").onchange = () => {
  const file = $("upload").files[0];
  $("upload").value = "";
  if (file) selectImage(file);
};
const gesturePrompt = "Face your palm toward the camera and hold your index and middle fingers in a V.";

function updateGestureCapture() {
  if (!gestureEnabled || !gestureHint) return;
  clearTimeout(gestureTimer);
  gestureController?.abort();
  gestureController = undefined;
  gestureMatches = 0;
  if (!stream || !gestureEnabled.checked) {
    gestureHint.textContent = "Select Take photo to capture the image.";
    return;
  }
  gestureHint.textContent = gesturePrompt;
  gestureController = new AbortController();
  const signal = gestureController.signal;
  const frame = document.createElement("canvas");
  const video = $("video");

  async function inspectFrame() {
    if (signal.aborted || capturePending) return;
    try {
      if (video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA && video.videoWidth) {
        const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
        frame.width = Math.max(1, Math.round(video.videoWidth * scale));
        frame.height = Math.max(1, Math.round(video.videoHeight * scale));
        frame.getContext("2d").drawImage(video, 0, 0, frame.width, frame.height);
        const snapshot = await new Promise((resolve) => frame.toBlob(resolve, "image/jpeg", 0.7));
        if (signal.aborted || capturePending) return;
        if (!snapshot) throw Error("The camera has not returned a frame yet.");
        const body = new FormData();
        body.append("frame", snapshot, "camera.jpg");
        const { detected } = await api(
          "/api/camera/gesture",
          body,
          "POST",
          AbortSignal.any([signal, AbortSignal.timeout(5000)]),
        );
        if (signal.aborted || capturePending) return;
        gestureMatches = detected ? gestureMatches + 1 : 0;
        gestureHint.textContent = detected
          ? "V sign detected. Hold it a little longer…"
          : gesturePrompt;
        if (gestureMatches >= 2) {
          capturePhoto();
          return;
        }
      }
    } catch {
      if (signal.aborted || capturePending) return;
      gestureEnabled.checked = false;
      gestureHint.textContent = "Gesture detection paused. Take the photo manually or turn detection back on.";
      return;
    }
    gestureTimer = setTimeout(inspectFrame, 650);
  }

  gestureTimer = setTimeout(inspectFrame, 350);
}

gestureEnabled?.addEventListener("change", updateGestureCapture);

function capturePhoto() {
  const video = $("video");
  if (capturePending) return;
  if (
    video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA ||
    !video.videoWidth ||
    !video.videoHeight
  )
    return say("The camera is starting. Try again shortly.", "error");
  if ($("analyze").disabled) return say("Wait for the current request to finish.", "error");
  capturePending = true;
  clearTimeout(gestureTimer);
  gestureController?.abort();
  const frame = document.createElement("canvas");
  frame.width = video.videoWidth;
  frame.height = video.videoHeight;
  frame.getContext("2d").drawImage(video, 0, 0);
  const requestId = cameraRequest;
  frame.toBlob(
    (file) => {
      if (requestId !== cameraRequest) return;
      capturePending = false;
      if (file) selectImage(file);
      else {
        say("Could not take a photo. Try again or upload one.", "error");
        updateGestureCapture();
      }
    },
    "image/jpeg",
    0.92,
  );
}
$("capture").onclick = capturePhoto;
$("heightMode").onchange = () => {
  $("manual").hidden = $("heightMode").value !== "manual";
  $("reference").hidden = $("heightMode").value !== "reference";
  $("calibrationTools").hidden = $("heightMode").value !== "reference";
};
$("canvas").onclick = (e) => {
  if ($("heightMode").value !== "reference" || !image) return;
  if (points.length === 4) return say("All four points are marked. Reset them if you need to make changes.");
  const r = e.target.getBoundingClientRect();
  points.push([
    ((e.clientX - r.left) * image.width) / r.width,
    ((e.clientY - r.top) * image.height) / r.height,
  ]);
  draw();
  say(`Marked ${points.length} of 4 points.`);
};
$("resetPoints").onclick = () => {
  points = [];
  draw();
  say("Mark the top and bottom of the reference, the top of your head, and the floor contact point.");
};
const waistUnknown = $("waistUnknown");
let analysisModels = {};
function showAnalysisModel() {
  const status = analysisModels[waistUnknown?.checked ? "unknown" : "measured"];
  setStatus($("modelError"), status?.ready === false ? status.error : "", "error");
}
function updateWaistInput() {
  const unknown = Boolean(waistUnknown?.checked);
  $("waist").disabled = unknown;
  const hint = $("waistUnknownHint");
  if (hint) hint.hidden = !unknown;
  showAnalysisModel();
}
waistUnknown?.addEventListener("change", updateWaistInput);
updateWaistInput();

function analysisForm(photo) {
  if (!photo) throw Error("Take or upload a photo first.");
  const f = new FormData();
  f.append("image", photo, "capture.jpg");
  if (waistUnknown?.checked) {
    f.append("waist_mode", "unknown");
  } else {
    if (!$("waist").value || !$("waist").validity.valid)
      throw Error("Enter a waist measurement of 40–180 cm or select the unknown option.");
    f.append("waist_cm", $("waist").value);
  }
  if ($("heightMode").value === "manual" && (!$("height").value || !$("height").validity.valid))
    throw Error("Enter a measured height of 120–230 cm.");
  if ($("heightMode").value === "reference") {
    if (!$("referenceHeight").value || !$("referenceHeight").validity.valid)
      throw Error("Enter a reference object height of 10–250 cm.");
    if (points.length !== 4) throw Error("Mark all four reference points on the photo.");
  }
  f.append("height_cm", $("height").value);
  f.append("height_mode", $("heightMode").value);
  f.append("reference_cm", $("referenceHeight").value);
  f.append("point_space", "normalized");
  f.append("points", JSON.stringify(points.map(([x, y]) => [x / image.width, y / image.height])));
  return f;
}

$("analyze").onclick = () =>
  busy($("analyze"), async () => {
    const status = $("analysisStatus");
    const photo = blob;
    const reviewEnabled = aiReady === true;
    setStatus(status, "Analyzing your photo…", "loading");
    try {
      const f = analysisForm(photo);
      const data = await api("/api/analyze", f);
      vision = data.vision;
      draw();
      renderResult(data.result);
      setStatus(status);
      say("Estimates are ready. Review them before saving.");
      if (reviewEnabled) await reviewPhotoWithCoach(photo);
    } catch (error) {
      setStatus(status, error.message, "error");
      throw error;
    }
  });

async function reviewPhotoWithCoach(photo) {
  const notes = $("coachImageNotes");
  $("coachImageReview").hidden = false;
  notes.replaceChildren(el("p", "AI Coach is reviewing the photo…", "fine"));
  const body = new FormData();
  body.append("image", photo, "capture.jpg");
  body.append("consent", "1");
  try {
    const data = await api("/api/analyze/coach", body);
    const compliment = data.compliment ? el("p", data.compliment, "coach-compliment") : null;
    const list = el("ul");
    data.notes.forEach((note) => list.append(el("li", note)));
    notes.replaceChildren(list);
    if (compliment) notes.prepend(compliment);
  } catch (error) {
    notes.replaceChildren(el("p", error.message, "fine"));
  }
}
function el(tag, text, cls) {
  const x = document.createElement(tag);
  if (text !== undefined) x.textContent = text;
  if (cls) x.className = cls;
  return x;
}
function weightText(result) {
  return result.weight_range_kg
    ? `${Math.floor(result.weight_range_kg[0])}–${Math.ceil(result.weight_range_kg[1])} kg`
    : `${result.weight_kg} kg`;
}
function bmiText(result) {
  if (!result.bmi_range) return `${result.bmi} kg/m²`;
  const [low, high] = result.bmi_range;
  const format = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
  return `${format.format(Math.floor(low * 10) / 10)}–${format.format(Math.ceil(high * 10) / 10)} kg/m²`;
}
function resultCard(r) {
  const box = el("div"),
    heading = el("div", undefined, "result-heading");
  heading.append(
    el("h2", "Your body metrics"),
    el("span", r.demo ? "Demo" : "Estimated results", "result-status"),
  );
  box.append(heading);
  const metrics = el("div", undefined, "metrics");
  for (const [label, value] of [
    [r.weight_range_kg ? "Demo weight range" : "Estimated weight", weightText(r)],
    ["Height", `${r.height_cm} cm`],
    [r.bmi_range ? "Demo BMI range" : "Estimated BMI", bmiText(r)],
  ]) {
    const x = el("div", label, "metric");
    x.append(el("strong", value));
    metrics.append(x);
  }
  const oldHeightSources = {
    "Ước lượng từ ảnh có vật mốc": "Estimated from a reference object in the photo",
    "Chiều cao nhập thủ công": "Manually entered height",
  };
  const meta = el("div", undefined, "result-meta");
  for (const text of [
    oldHeightSources[r.height_source] || r.height_source,
    `Model: ${r.model_version}`,
    r.waist_cm == null ? "No waist measurement" : `Waist ${r.waist_cm} cm`,
    `Processed in ${(r.elapsed_ms / 1000).toFixed(2)} seconds`,
  ])
    meta.append(el("span", text));
  box.append(
    metrics,
    meta,
    el("p", `${new Date(r.created_at).toLocaleString("en-US")} · ID: ${r.id}`, "result-id"),
    el(
      "p",
      r.demo
        ? "This demo model uses synthetic data and has not been validated against real measurements."
        : "Estimates depend on photo quality, measurements, and the model.",
      "fine",
    ),
  );
  if (r.weight_range_kg) {
    box.append(
      el(
        "p",
        "This range is based on errors in synthetic data. Enter a measured waist for additional input.",
        "fine",
      ),
    );
  } else if (r.waist_source === "unknown") {
    box.append(
      el("p", "Weight is estimated from height and pose features in the photo.", "fine"),
    );
  }
  const landmarkNote = {
    partial_feet: "Some foot landmarks are unclear. The estimate uses the available landmarks.",
    ankles: "The estimate uses ankle landmarks because the feet were unclear. This can increase error.",
  }[r.landmark_source];
  if (landmarkNote) box.append(el("p", landmarkNote, "fine"));
  return box;
}
function renderResult(r) {
  $("result").replaceChildren(resultCard(r));
  const b = el("button", "Save result", "primary");
  const status = el("p", undefined, "inline-status");
  status.setAttribute("role", "status");
  setStatus(status);
  b.onclick = () =>
    busy(b, async () => {
      setStatus(status, "Saving result…", "loading");
      try {
        const s = await api("/api/save", { id: r.id });
        refreshOverview().catch(() => {});
        setStatus(status, "Saved to your analysis history.", "success");
        say("Saved: " + s.id);
        return true;
      } catch (error) {
        setStatus(status, error.message, "error");
        throw error;
      }
    });
  const open = el("button", "View history", "secondary");
  open.dataset.open = "history";
  const actions = el("div", undefined, "actions result-actions");
  actions.append(b, open);
  $("result").append(actions, status);
  $("result").hidden = false;
  updateSteps(2);
  $("captureState").textContent = "Complete";
  if (activePage === "analysis") {
    $("result").focus({ preventScroll: true });
    $("result").scrollIntoView({ block: "start" });
  }
}
function emptyState(title, description) {
  const box = el("div", undefined, "empty-state");
  box.append(el("h3", title), el("p", description));
  return box;
}
function renderPagination(container, paging, loadPage) {
  const hadFocus = container.contains(document.activeElement);
  container.hidden = paging.pages <= 1;
  container.replaceChildren();
  if (container.hidden) return;
  const previous = el("button", "Previous page", "secondary");
  const next = el("button", "Next page", "secondary");
  previous.type = next.type = "button";
  const summary = el("span", `Page ${paging.page} of ${paging.pages} · ${paging.total} items`);
  summary.setAttribute("role", "status");
  for (const [button, target] of [[previous, paging.page - 1], [next, paging.page + 1]]) {
    button.disabled = target < 1 || target > paging.pages;
    button.onclick = () => {
      previous.disabled = next.disabled = true;
      loadPage(target).catch((error) => {
        say(error.message, "error");
        if (container.contains(button)) {
          previous.disabled = paging.page <= 1;
          next.disabled = paging.page >= paging.pages;
        }
      });
    };
  }
  container.append(previous, summary, next);
  if (hadFocus) (next.disabled ? previous : next).focus({ preventScroll: true });
}

let historyRequest = 0;
let historyPage = 1;
let historyFilters = {};
async function loadHistory(page = historyPage, filters = historyFilters) {
  const requestId = ++historyRequest;
  const query = new URLSearchParams({ ...filters, page });
  const records = $("records");
  const status = $("historyStatus");
  setStatus(status, "Loading analysis history…", "loading");
  records.setAttribute("aria-busy", "true");
  try {
    const data = await api("/api/history?" + query);
    if (requestId !== historyRequest) return;
    historyPage = data.pagination.page;
    historyFilters = filters;
    records.replaceChildren();
    if (!data.records.length) {
      const filtered = Object.values(filters).some(Boolean);
      records.append(emptyState(
        filtered ? "No matching results" : "No results yet",
        filtered ? "Change or clear the filters." : "Run a body analysis and save the result to see it here.",
      ));
    }
    for (const row of data.records) {
      const card = el("article", undefined, "card");
      const remove = el("button", "Delete result", "secondary");
      remove.onclick = async () => {
        if (!(await askToDelete("Delete this result?", "This permanently removes the saved analysis."))) return;
        busy(remove, async () => {
          await api("/api/history/" + row.id, null, "DELETE");
          card.remove();
          say("Result deleted.");
          await Promise.allSettled([loadHistory(), refreshOverview()]);
        });
      };
      card.append(resultCard(row.payload), remove);
      records.append(card);
    }
    renderPagination($("historyPagination"), data.pagination, loadHistory);
    setStatus(status);
  } catch (error) {
    if (requestId === historyRequest) setStatus(status, error.message, "error");
    throw error;
  } finally {
    if (requestId === historyRequest) records.removeAttribute("aria-busy");
  }
}
$("historyFilters").onsubmit = (event) => {
  event.preventDefault();
  busy($("filter"), async () => {
    await loadHistory(1, { q: $("search").value, start: $("start").value, end: $("end").value });
    say("Search results updated.");
  });
};
$("clearFilters").onclick = () => {
  $("historyFilters").reset();
  loadHistory(1, {}).catch(() => {});
};

$("profileForm").onsubmit = (event) => {
  event.preventDefault();
  const form = event.target;
  busy(event.submitter, async () => {
    const status = $("profileStatus");
    const submitted = Object.fromEntries(new FormData(form));
    setStatus(status, "Saving training profile…", "loading");
    try {
      const { profile } = await api("/api/profile", submitted);
      for (const [key, value] of Object.entries(profile)) {
        const field = form.elements.namedItem(key);
        if (field.value === submitted[key]) field.value = value;
      }
      setStatus(status, "Training profile saved.", "success");
      say("Training profile saved.");
    } catch (error) {
      setStatus(status, error.message, "error");
      throw error;
    }
  });
};

const accountPhoto = $("accountPhoto");
const removeAvatar = $("removeAvatar");
accountPhoto.onchange = () => {
  if (accountPhoto.files.length) removeAvatar.checked = false;
};
removeAvatar.onchange = () => {
  if (removeAvatar.checked) accountPhoto.value = "";
};
$("accountForm").onsubmit = (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  busy(form.querySelector("button[type=submit]"), async () => {
    const message = $("accountError");
    message.hidden = true;
    const file = accountPhoto.files[0];
    const data = new FormData(form);
    try {
      if (file && file.size > 2 * 1024 * 1024) throw Error("Profile photos must be 2 MB or smaller.");
      if (
        file &&
        !/\.(jpe?g|png)$/i.test(file.name) &&
        !["image/jpeg", "image/png"].includes(file.type)
      ) {
        throw Error("Select a JPEG or PNG profile photo.");
      }
      data.set("avatar_action", file ? "replace" : removeAvatar.checked ? "remove" : "keep");
      if (file) data.set("avatar", file);
      const { identity } = await api("/api/account", data);
      $("accountName").value = identity.full_name;
      accountPhoto.value = "";
      removeAvatar.checked = false;
      $("removeAvatarRow").hidden = !identity.avatar_url;
      document.querySelectorAll("[data-account-name]").forEach((node) => {
        node.textContent = identity.full_name || identity.username;
      });
      document.querySelectorAll("[data-account-avatar]").forEach((node) => {
        if (identity.avatar_url) {
          const photo = el("img");
          photo.src = `${identity.avatar_url}?v=${Date.now()}`;
          photo.alt = "";
          node.replaceChildren(photo);
        } else {
          const namespace = "http://www.w3.org/2000/svg";
          const icon = document.createElementNS(namespace, "svg");
          const use = document.createElementNS(namespace, "use");
          use.setAttribute("href", "#i-user");
          icon.setAttribute("aria-hidden", "true");
          icon.append(use);
          node.replaceChildren(icon);
        }
      });
      say("Account profile saved.");
    } catch (error) {
      message.textContent = error.message;
      message.hidden = false;
      throw error;
    }
  });
};
$("chatForm").onsubmit = (event) => {
  event.preventDefault();
  busy(event.submitter, async () => {
    const question = $("question").value.trim();
    if (!question) throw Error("Enter a question.");
    await askCoach(question);
    if ($("question").value.trim() === question) $("question").value = "";
  });
};
$("progressButton")?.addEventListener("click", (event) => {
  busy(event.currentTarget, () => askCoach("Summarize my progress", "progress"));
});

let coachTurns = [];
let chatRevision = 0;
function clearCoachContext() {
  coachTurns = [];
  chatRevision++;
  setStatus($("chatRequestStatus"));
}
$("resetChat").addEventListener("click", () => {
  clearCoachContext();
  $("question").value = "";
  $("messages").replaceChildren();
  document.querySelector(".chat-welcome").hidden = false;
  $("question").focus();
  say("New conversation started.");
});

async function askCoach(message, intent) {
  const revision = chatRevision;
  const status = $("chatRequestStatus");
  setStatus(status, intent ? "Summarizing your progress…" : "Waiting for AI Coach…", "loading");
  let data;
  try {
    data = await api("/api/assistant", {
      message,
      intent,
      include_profile: !intent,
      include_progress: intent === "progress",
      include_body_result: !intent,
      conversation: !intent ? coachTurns : undefined,
    });
  } catch (error) {
    if (revision !== chatRevision) return;
    setStatus(status, error.message, "error");
    throw error;
  }
  if (revision !== chatRevision) return;
  setStatus(status);
  if (data.source === "ai") {
    coachTurns = [...coachTurns.slice(-3), {
      question: Array.from(message.trim()).slice(0, 1600).join(""),
      reply: Array.from(data.reply.trim()).slice(0, 1600).join(""),
    }];
  }
  const labels = { progress: "On-device summary", safety: "Safety guidance", ai: "AI Coach" };
  const reply = el("div", undefined, "chat-bubble");
  reply.append(
    el("strong", labels[data.source] || "AI Coach"),
    el("div", data.reply, "coach-reply"),
  );
  document.querySelector(".chat-welcome").hidden = true;
  $("messages").append(el("div", message, "chat-bubble user"), reply);
  say("Reply received.");
}

function profileSummary(profile) {
  const box = el("div", undefined, "profile-summary");
  const details = [
    profile.goal,
    profile.experience,
    `${profile.sessions} sessions per week`,
    `${profile.minutes} minutes per session`,
    profile.equipment,
    profile.diet && "Preferences: " + profile.diet,
    profile.avoid && "Avoid: " + profile.avoid,
  ];
  for (const text of details.filter(Boolean)) box.append(el("span", text));
  return box;
}

function planEditor(plan, savedId) {
  const box = $(plan.kind + "Draft");
  const card = el("article", undefined, "card plan-editor");
  const source = plan.source === "sample" ? "Sample plan" : "AI suggestion";
  card.append(
    el("h2", savedId ? "Edit saved plan" : "Edit draft"),
    el("p", source + " · Profile when created", "fine"),
    profileSummary(plan.profile),
  );
  if (plan.coach) card.append(coachExplanation(plan.coach, Boolean(savedId)));
  const form = el("form");
  const days = el("div", undefined, "plan-days");
  const editors = plan.days.map((day) => {
    const panel = el("div", undefined, "plan-day");
    const label = el("label");
    let minutes;
    label.append(el("span", "Day " + day.day));
    if (plan.kind === "workout") {
      minutes = el("input");
      Object.assign(minutes, { type: "number", min: 0, max: 180, step: 1, required: true, value: day.minutes });
      minutes.setAttribute("aria-label", "Duration for day " + day.day + " (minutes)");
      label.append(minutes, el("small", "minutes"));
    }
    const area = el("textarea");
    area.required = true;
    area.value = day.items.join("\n");
    area.setAttribute("aria-label", "Plan for day " + day.day);
    panel.append(label);
    if (plan.kind === "workout" && day.intensity) {
      panel.append(el("p", "Suggested intensity: " + intensityLabel(day.intensity), "fine"));
    }
    panel.append(area);
    days.append(panel);
    return { minutes, area };
  });
  const save = el("button", savedId ? "Save changes" : "Save to my plans", "primary");
  const cancel = el("button", "Cancel editing", "secondary");
  cancel.type = "button";
  cancel.onclick = () => box.replaceChildren();
  const status = el("p", undefined, "inline-status");
  status.setAttribute("role", "status");
  setStatus(status);
  form.onsubmit = (event) => {
    event.preventDefault();
    busy(save, async () => {
      const data = {
        kind: plan.kind,
        draft_id: plan.draft_id,
        days: editors.map(({ minutes, area }, index) => ({
          day: index + 1,
          minutes: minutes?.valueAsNumber ?? 0,
          ...(plan.days[index].intensity && {
            intensity:
              minutes.valueAsNumber === 0
                ? "rest"
                : plan.days[index].intensity === "rest"
                  ? "light"
                  : plan.days[index].intensity,
          }),
          items: area.value
            .split("\n")
            .map((item) => item.trim())
            .filter(Boolean),
        })),
      };
      setStatus(status, "Saving plan…", "loading");
      try {
        await api(savedId ? "/api/plans/" + savedId : "/api/plans", data, savedId ? "PATCH" : "POST");
      } catch (error) {
        setStatus(status, error.message, "error");
        throw error;
      }
      if (card.parentNode === box) box.replaceChildren();
      say(savedId ? "Plan updated." : "Plan saved.");
      await loadPlans(plan.kind, savedId ? undefined : 1).catch(() => {});
    });
  };
  const actions = el("div", undefined, "actions plan-save");
  actions.append(save, cancel);
  form.append(days, status, actions);
  card.append(form);
  box.replaceChildren(card);
  box.hidden = false;
}
const planRequests = new Set();
async function createPlan(kind, useAI) {
  if (planRequests.has(kind)) throw Error("A draft is being generated. Please wait.");
  const status = $(kind).querySelector(".plan-availability");
  setStatus(status, useAI ? "Generating a seven-day plan…" : "Preparing a sample plan…", "loading");
  planRequests.add(kind);
  try {
    const body = useAI
      ? {
          kind,
          message: "Create a seven-day plan.",
          include_profile: true,
          include_feedback: true,
        }
      : { kind };
    planEditor(await api(useAI ? "/api/assistant" : "/api/sample", body));
    setStatus(status);
    say(useAI ? "AI plan is ready." : "Sample plan opened. You can edit each day.");
  } catch (error) {
    setStatus(status, error.message, "error");
    throw error;
  } finally {
    planRequests.delete(kind);
  }
}
document.querySelectorAll("[data-sample], [data-ai]").forEach((button) => {
  button.onclick = () =>
    busy(button, () =>
      createPlan(button.dataset.sample || button.dataset.ai, Boolean(button.dataset.ai)),
    );
});

function intensityLabel(intensity) {
  return { rest: "Rest", light: "Light", moderate: "Moderate" }[intensity] || "";
}

function coachExplanation(coach, saved) {
  const box = el("div", undefined, "coach-explanation");
  box.append(
    el("h3", saved ? "Original rationale" : "Why this plan"),
    el("p", coach.reason),
    el("h3", "How to adjust"),
    el("p", coach.adjustment),
  );
  return box;
}

function feedbackEditor(row) {
  const form = el("form", undefined, "coach-feedback");
  const stored = new Map((row.feedback || []).map((entry) => [entry.day, entry]));
  const day = el("select");
  const rating = el("select");
  const note = el("textarea");
  day.setAttribute("aria-label", "Feedback day");
  rating.setAttribute("aria-label", "Feedback rating");
  note.setAttribute("aria-label", "Feedback notes");
  note.maxLength = 500;
  note.placeholder = "Optional notes, stored on this device";
  const options = [
    ["", "Select a rating"],
    ["easy", "Easy"],
    ["right", "About right"],
    ["hard", "Hard"],
  ];
  for (let index = 0; index <= 7; index++) {
    const option = el("option", index ? `Day ${index}` : "Entire plan");
    option.value = index;
    day.append(option);
  }
  for (const [value, label] of options) {
    const option = el("option", label);
    option.value = value;
    rating.append(option);
  }
  rating.required = true;
  const save = el("button", "Save feedback", "secondary");
  function showFeedback() {
    const feedback = stored.get(Number(day.value));
    rating.value = feedback?.rating || "";
    note.value = feedback?.note || "";
  }
  day.onchange = showFeedback;
  form.onsubmit = (event) => {
    event.preventDefault();
    busy(save, async () => {
      const feedback = await api("/api/plans/" + row.id + "/feedback", {
        day: Number(day.value),
        rating: rating.value,
        note: note.value,
      });
      stored.set(feedback.day, feedback);
      say("Feedback saved. AI Coach will use this rating for the next plan.");
    });
  };
  form.append(el("h3", "Plan feedback"), day, rating, note, save);
  return form;
}

const planViews = { workout: { page: 1, request: 0 }, meal: { page: 1, request: 0 } };
async function loadPlans(kind, page = planViews[kind].page) {
  const view = planViews[kind];
  const requestId = ++view.request;
  const query = new URLSearchParams({ kind, page });
  const status = $(kind + "ListStatus");
  setStatus(status, "Loading saved plans…", "loading");
  let data;
  try {
    data = await api("/api/plans?" + query);
  } catch (error) {
    if (requestId === view.request) setStatus(status, error.message, "error");
    throw error;
  }
  if (requestId !== view.request) return;
  const { plans, pagination } = data;
  setStatus(status);
  view.page = pagination.page;
  const list = $(kind + "Saved");
  list.replaceChildren(el("h2", "Saved plans"));
  if (!plans.length) {
    list.append(emptyState("No plans yet", "Choose a sample or generate your first plan."));
  }
  for (const row of plans) {
    const plan = row.payload;
    const box = el("details", undefined, "card saved-plan");
    const summary = el("summary");
    const title = el("div");
    title.append(
      el("strong", plan.kind === "workout" ? "Seven-day workout plan" : "Seven-day meal plan"),
      el(
        "div",
        (plan.source === "sample" ? "Sample plan" : "AI suggestion") +
          " · " +
          new Date(row.created_at).toLocaleString("en-US"),
        "plan-summary-meta",
      ),
    );
    summary.append(title);
    const content = el("div", undefined, "plan-content");
    const actions = el("div", undefined, "actions");
    const edit = el("button", "Edit", "secondary");
    edit.onclick = () => {
      planEditor(plan, row.id);
      $(plan.kind + "Draft").scrollIntoView({ block: "start" });
    };
    const remove = el("button", "Delete plan", "secondary");
    remove.onclick = async () => {
      if (!(await askToDelete("Delete this plan?", "This permanently removes the plan and its feedback."))) return;
      busy(remove, async () => {
        await api("/api/plans/" + row.id, null, "DELETE");
        box.remove();
        say("Plan deleted.");
        await loadPlans(kind).catch(() => {});
      });
    };
    actions.append(edit, remove);
    content.append(actions, profileSummary(plan.profile));
    if (plan.coach) content.append(coachExplanation(plan.coach, true));
    for (const day of plan.days) {
      const entry = el("div", undefined, "saved-day");
      const details =
        plan.kind === "workout" ? ` · ${day.minutes ? day.minutes + " minutes" : "Rest"}` : "";
      const intensity = day.minutes && day.intensity ? " · " + intensityLabel(day.intensity) : "";
      entry.append(
        el("h3", `Day ${day.day}${details}${intensity}`),
        el("p", day.items.join("\n")),
      );
      content.append(entry);
    }
    content.append(feedbackEditor(row));
    box.append(summary, content);
    list.append(box);
  }
  renderPagination($(kind + "Pagination"), pagination, (target) => loadPlans(kind, target));
}
showPage(pageFromHash());
refreshOverview().catch((error) => say(error.message, "error"));

function showAiSettings(data) {
  aiReady = data.ai_ready;
  const source = data.ai_key_source;
  $("aiKeyStatus").textContent = source === "session"
    ? "Your Gemini test key is active for this session."
    : aiReady ? "AI Coach is using the local app configuration." : "No AI key is configured.";
  $("removeAiKey").hidden = source !== "session";
  $("coachImageHint").hidden = !aiReady;
  $("coachImageAvailability").textContent = aiReady
    ? ""
    : "Configure AI Coach to get online photo feedback.";
  $("aiStatus").textContent = aiReady
    ? ""
    : "AI Coach is unavailable. Sample workout and meal plans are available.";
  document.querySelectorAll(".plan-availability").forEach((node) => {
    setStatus(node, aiReady ? "" : "AI Coach is unavailable. Choose a sample plan or configure a key.");
  });
}

$("aiKeyForm").onsubmit = (event) => {
  event.preventDefault();
  busy(event.submitter, async () => {
    const input = $("geminiKey");
    const key = input.value.trim();
    if (!key) throw Error("Enter your Gemini test key.");
    input.value = "";
    showAiSettings(await api("/api/settings/ai", { api_key: key }));
    clearCoachContext();
    say("Gemini test key verified and ready to use.");
  });
};
$("removeAiKey").onclick = () => busy($("removeAiKey"), async () => {
  showAiSettings(await api("/api/settings/ai", null, "DELETE"));
  clearCoachContext();
  say("Gemini test key removed.");
});

api("/api/status")
  .then((data) => {
    analysisModels = data.analysis_models || {};
    showAnalysisModel();
    showAiSettings(data);
  })
  .catch((error) => {
    say(error.message, "error");
  });
