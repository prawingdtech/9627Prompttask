const API = "";

const state = {
  ddl: "",
  filename: "",
  datasetId: null,
  datasetName: "",
  tables: [],
  activeTable: null,
  talkDatasetId: null,
};

// --- Tab navigation ---
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "talk") loadDatasets();
  });
});

// --- Range sliders ---
document.getElementById("temperature").addEventListener("input", (e) => {
  document.getElementById("temperature-value").textContent = e.target.value;
});
document.getElementById("null-probability").addEventListener("input", (e) => {
  document.getElementById("null-value").textContent = e.target.value;
});

// --- File upload ---
const uploadZone = document.getElementById("upload-zone");
const fileInput = document.getElementById("ddl-file");

document.getElementById("browse-btn").addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", (e) => handleFile(e.target.files[0]));

uploadZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  uploadZone.classList.add("dragover");
});
uploadZone.addEventListener("dragleave", () => uploadZone.classList.remove("dragover"));
uploadZone.addEventListener("drop", (e) => {
  e.preventDefault();
  uploadZone.classList.remove("dragover");
  if (e.dataTransfer.files[0]) handleFile(e.dataTransfer.files[0]);
});
uploadZone.addEventListener("click", (e) => {
  if (e.target.id !== "browse-btn") fileInput.click();
});

async function handleFile(file) {
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  showStatus("generate-status", "Uploading and parsing schema...", "loading");
  try {
    const res = await fetch(`${API}/api/schema/upload`, { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Upload failed");
    state.ddl = data.ddl;
    state.filename = data.filename;
    document.getElementById("ddl-content").value = data.ddl;
    document.getElementById("dataset-name").value = file.name.replace(/\.[^.]+$/, "");
    document.getElementById("file-info").classList.remove("hidden");
    document.getElementById("file-info").innerHTML =
      `<strong>${data.filename}</strong> — ${data.table_count} tables: ${data.tables.join(", ")}`;
    clearStatus("generate-status");
  } catch (err) {
    showStatus("generate-status", err.message, "error");
  }
}

// --- Sample schemas ---
async function loadSamples() {
  const res = await fetch(`${API}/api/schemas/samples`);
  const samples = await res.json();
  const sel = document.getElementById("sample-select");
  samples.forEach((s) => {
    const opt = document.createElement("option");
    opt.value = s.name;
    opt.textContent = s.name;
    sel.appendChild(opt);
  });
}

document.getElementById("sample-select").addEventListener("change", async (e) => {
  if (!e.target.value) return;
  const res = await fetch(`${API}/api/schemas/samples/${e.target.value}`);
  const data = await res.json();
  state.ddl = data.content;
  state.filename = data.name;
  document.getElementById("ddl-content").value = data.content;
  document.getElementById("dataset-name").value = data.name.replace(/\.[^.]+$/, "");
  document.getElementById("file-info").classList.remove("hidden");
  document.getElementById("file-info").innerHTML = `<strong>${data.name}</strong> — loaded from samples`;
});

// --- Generate ---
document.getElementById("generate-btn").addEventListener("click", generateData);

async function generateData() {
  const ddl = document.getElementById("ddl-content").value.trim() || state.ddl;
  if (!ddl) {
    showStatus("generate-status", "Please upload or select a DDL schema first.", "error");
    return;
  }

  const config = {
    rows_per_table: parseInt(document.getElementById("rows-per-table").value) || 1000,
    temperature: parseFloat(document.getElementById("temperature").value),
    null_probability: parseFloat(document.getElementById("null-probability").value),
  };
  const seedVal = document.getElementById("seed").value;
  if (seedVal) config.seed = parseInt(seedVal);

  const body = {
    ddl,
    name: document.getElementById("dataset-name").value || "Untitled Dataset",
    instructions: document.getElementById("instructions").value || null,
    config,
  };

  const btn = document.getElementById("generate-btn");
  btn.disabled = true;
  showStatus("generate-status", "Generating data... this may take a moment.", "loading");

  try {
    const res = await fetch(`${API}/api/datasets/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Generation failed");

    state.datasetId = data.metadata.id;
    state.datasetName = data.metadata.name;
    state.tables = data.metadata.table_names;
    state.activeTable = state.tables[0];

    showResults(data);
    showStatus("generate-status", `Generated ${state.tables.length} tables successfully!`, "success");
  } catch (err) {
    showStatus("generate-status", err.message, "error");
  } finally {
    btn.disabled = false;
  }
}

function showResults(dataset) {
  document.getElementById("results-section").classList.remove("hidden");
  document.getElementById("results-meta").textContent =
    `${dataset.metadata.name} · ID: ${dataset.metadata.id.slice(0, 8)}... · ` +
    state.tables.map((t) => `${t} (${dataset.metadata.row_counts[t]})`).join(", ");

  const tabs = document.getElementById("table-tabs");
  tabs.innerHTML = "";
  state.tables.forEach((name) => {
    const btn = document.createElement("button");
    btn.className = `table-tab${name === state.activeTable ? " active" : ""}`;
    btn.textContent = name;
    btn.addEventListener("click", () => {
      state.activeTable = name;
      document.querySelectorAll(".table-tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderTablePreview(name, dataset.tables[name]);
    });
    tabs.appendChild(btn);
  });

  renderTablePreview(state.activeTable, dataset.tables[state.activeTable]);
}

function renderTablePreview(tableName, tableData) {
  const container = document.getElementById("table-preview");
  if (!tableData || !tableData.rows.length) {
    container.innerHTML = "<p class='muted' style='padding:1rem'>No data</p>";
    return;
  }

  const preview = tableData.rows.slice(0, 20);
  const cols = tableData.columns;

  let html = "<table><thead><tr>";
  cols.forEach((c) => (html += `<th>${c}</th>`));
  html += "</tr></thead><tbody>";
  preview.forEach((row) => {
    html += "<tr>";
    cols.forEach((c) => {
      const val = row[c];
      html += `<td title="${escapeHtml(String(val ?? ""))}">${escapeHtml(formatCell(val))}</td>`;
    });
    html += "</tr>";
  });
  html += "</tbody></table>";
  if (tableData.rows.length > 20) {
    html += `<p class="muted" style="padding:0.75rem">Showing 20 of ${tableData.rows.length} rows</p>`;
  }
  container.innerHTML = html;
}

// --- Modify table ---
document.getElementById("modify-btn").addEventListener("click", modifyTable);

async function modifyTable() {
  const prompt = document.getElementById("modify-prompt").value.trim();
  if (!prompt || !state.datasetId || !state.activeTable) return;

  showStatus("modify-status", "Applying changes...", "loading");
  try {
    const res = await fetch(`${API}/api/datasets/${state.datasetId}/modify`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ feedback: prompt, table_name: state.activeTable }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Modification failed");

    renderTablePreview(state.activeTable, data.tables[state.activeTable]);
    document.getElementById("modify-prompt").value = "";
    showStatus("modify-status", `Changes applied to ${state.activeTable}.`, "success");
  } catch (err) {
    showStatus("modify-status", err.message, "error");
  }
}

// --- Export ---
document.getElementById("export-zip-btn").addEventListener("click", () => {
  if (state.datasetId) window.location.href = `${API}/api/datasets/${state.datasetId}/export/zip`;
});

// --- Talk to your data ---
async function loadDatasets() {
  const res = await fetch(`${API}/api/datasets`);
  const datasets = await res.json();
  const list = document.getElementById("dataset-list");

  if (!datasets.length) {
    list.innerHTML = "<p class='muted'>No datasets yet. Generate data first.</p>";
    return;
  }

  list.innerHTML = "";
  datasets.forEach((ds) => {
    const item = document.createElement("div");
    item.className = `dataset-item${ds.id === state.talkDatasetId ? " active" : ""}`;
    item.innerHTML = `<strong>${ds.name}</strong><small>${ds.table_names.length} tables · ${Object.values(ds.row_counts).reduce((a, b) => a + b, 0)} total rows</small>`;
    item.addEventListener("click", () => selectTalkDataset(ds));
    list.appendChild(item);
  });
}

function selectTalkDataset(ds) {
  state.talkDatasetId = ds.id;
  document.getElementById("chat-dataset-name").textContent = ds.name;
  document.getElementById("chat-input").disabled = false;
  document.getElementById("chat-send").disabled = false;
  document.getElementById("chat-messages").innerHTML =
    `<div class="chat-bubble assistant">You're now exploring <strong>${ds.name}</strong>.\n\nTry: "List tables", "How many rows in ${ds.table_names[0]}", or "Show me ${ds.table_names[0]}"</div>`;
  loadDatasets();
}

document.getElementById("chat-send").addEventListener("click", sendChat);
document.getElementById("chat-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendChat();
});

async function sendChat() {
  const input = document.getElementById("chat-input");
  const message = input.value.trim();
  if (!message || !state.talkDatasetId) return;

  appendChat("user", message);
  input.value = "";

  try {
    const res = await fetch(`${API}/api/datasets/${state.talkDatasetId}/talk`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Error");

    appendChat("assistant", data.answer);

    if (data.type === "sample" && data.data?.rows) {
      appendSampleTable(data.data);
    }
  } catch (err) {
    appendChat("assistant", `Error: ${err.message}`);
  }
}

function appendChat(role, text) {
  const div = document.createElement("div");
  div.className = `chat-bubble ${role}`;
  div.textContent = text;
  const container = document.getElementById("chat-messages");
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

function appendSampleTable(data) {
  const wrap = document.createElement("div");
  wrap.className = "chat-bubble assistant chat-table";
  let html = "<table><thead><tr>";
  data.columns.forEach((c) => (html += `<th>${c}</th>`));
  html += "</tr></thead><tbody>";
  data.rows.forEach((row) => {
    html += "<tr>";
    data.columns.forEach((c) => (html += `<td>${escapeHtml(formatCell(row[c]))}</td>`));
    html += "</tr>";
  });
  html += "</tbody></table>";
  wrap.innerHTML = html;
  document.getElementById("chat-messages").appendChild(wrap);
}

// --- Helpers ---
function showStatus(id, msg, type) {
  const el = document.getElementById(id);
  el.className = `status-msg ${type}`;
  el.textContent = msg;
  el.classList.remove("hidden");
}

function clearStatus(id) {
  document.getElementById(id).classList.add("hidden");
}

function formatCell(val) {
  if (val === null || val === undefined) return "NULL";
  if (typeof val === "boolean") return val ? "true" : "false";
  return String(val);
}

function escapeHtml(str) {
  return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

loadSamples();
