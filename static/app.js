const logEl = document.getElementById("log");

function logLine(text, cls) {
  const div = document.createElement("div");
  div.className = "line " + (cls || "info");
  div.textContent = text;
  logEl.appendChild(div);
  logEl.scrollTop = logEl.scrollHeight;
}

function eventToLine(event) {
  switch (event.type) {
    case "info":
      logLine(event.message, "info");
      break;
    case "error":
      logLine("ERROR: " + event.message, "error");
      break;
    case "item_start":
      logLine(`[${event.index}/${event.total}] ${event.label} - starting...`, "status");
      break;
    case "item_status":
      logLine(`  ${event.key}: ${event.status}` + (event.url ? ` -> ${event.url}` : ""), "status");
      break;
    case "item_failed":
      logLine(`  ${event.key}: FAILED - ${event.error}`, "error");
      break;
    case "summary":
      logLine(`DONE - generated: ${event.generated || 0}, failed: ${event.failed || 0}`, "summary");
      break;
    default:
      logLine(JSON.stringify(event), "info");
  }
}

function runJob(url, payload, button, onDone) {
  button.disabled = true;
  const originalText = button.textContent;
  button.textContent = "Running...";
  logLine(`--- starting: ${url} ---`, "status");

  const isFormData = payload instanceof FormData;
  fetch(url, {
    method: "POST",
    headers: isFormData ? {} : { "Content-Type": "application/json" },
    body: isFormData ? payload : JSON.stringify(payload),
  })
    .then((r) => r.json())
    .then((data) => {
      if (data.error) {
        logLine("ERROR: " + data.error, "error");
        button.disabled = false;
        button.textContent = originalText;
        return;
      }
      const source = new EventSource(`/api/stream/${data.job_id}`);
      source.onmessage = (e) => eventToLine(JSON.parse(e.data));
      source.addEventListener("done", () => {
        source.close();
        button.disabled = false;
        button.textContent = originalText;
        if (onDone) onDone();
      });
      source.onerror = () => {
        source.close();
        button.disabled = false;
        button.textContent = originalText;
      };
    })
    .catch((err) => {
      logLine("ERROR: " + err, "error");
      button.disabled = false;
      button.textContent = originalText;
    });
}

// --- tabs ---
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.tab).classList.add("active");
  });
});

function linesFrom(textareaId) {
  return document.getElementById(textareaId).value.split("\n").map((s) => s.trim()).filter(Boolean);
}

// --- Post to Post ---
document.getElementById("ptp-run").addEventListener("click", (e) => {
  const fd = new FormData();
  fd.append("links", document.getElementById("ptp-links").value);
  fd.append("prompt", document.getElementById("ptp-prompt").value.trim());
  fd.append("cities", document.getElementById("ptp-cities").value);
  fd.append("slugs", document.getElementById("ptp-slugs").value);
  fd.append("call_number", document.getElementById("ptp-call").value.trim());
  fd.append("whatsapp_number", document.getElementById("ptp-whatsapp").value.trim());
  runJob("/api/run/post-to-post", fd, e.target);
});

// --- AI Generated ---
document.getElementById("ai-run").addEventListener("click", (e) => {
  runJob("/api/run/ai-generated", {
    topic: document.getElementById("ai-topic").value.trim(),
    count: parseInt(document.getElementById("ai-count").value, 10) || 5,
    words: parseInt(document.getElementById("ai-words").value, 10) || 600,
    call_number: document.getElementById("ai-call").value.trim(),
    whatsapp_number: document.getElementById("ai-whatsapp").value.trim(),
  }, e.target);
});

// --- Find & Replace ---
const frFieldsEl = document.getElementById("fr-fields");

function addField(search, values) {
  const row = document.createElement("div");
  row.className = "field-row";
  row.innerHTML = `
    <input type="text" class="search" placeholder="Search text (e.g. Lahore)" value="${search || ""}">
    <textarea class="values" rows="2" placeholder="Ek line mein ek value, post-order mein">${values || ""}</textarea>
    <button type="button" class="remove">x</button>
  `;
  row.querySelector(".remove").addEventListener("click", () => row.remove());
  frFieldsEl.appendChild(row);
}

document.getElementById("fr-add-field").addEventListener("click", () => addField());
addField(); // start with one empty field row

document.getElementById("fr-run").addEventListener("click", (e) => {
  const fields = Array.from(frFieldsEl.querySelectorAll(".field-row")).map((row) => ({
    search: row.querySelector(".search").value.trim(),
    values: row.querySelector(".values").value.split("\n").map((s) => s.trim()),
  })).filter((f) => f.search);

  runJob("/api/run/find-replace", {
    links: linesFrom("fr-links"),
    fields,
    slugs: linesFrom("fr-slugs"),
    call_number: document.getElementById("fr-call").value.trim(),
    whatsapp_number: document.getElementById("fr-whatsapp").value.trim(),
  }, e.target);
});
