(() => {
  "use strict";

  const state = {
    mode: "file",
    file: null,
    scan: null,
    selected: new Set(),
  };

  const $ = (id) => document.getElementById(id);
  const el = {
    tabs: Array.from(document.querySelectorAll(".tab")),
    panelFile: $("panel-file"),
    panelText: $("panel-text"),
    dropzone: $("dropzone"),
    fileInput: $("fileInput"),
    fileInfo: $("fileInfo"),
    textInput: $("textInput"),
    scanBtn: $("scanBtn"),
    status: $("status"),
    results: $("results"),
    stats: $("stats"),
    emptyMsg: $("emptyMsg"),
    resultsBody: $("resultsBody"),
    previewWrap: $("previewWrap"),
    textPreview: $("textPreview"),
    findingsList: $("findingsList"),
    selectAll: $("selectAll"),
    selectNone: $("selectNone"),
    styleSelect: $("styleSelect"),
    downloadBtn: $("downloadBtn"),
    maxmb: $("maxmb"),
  };

  const SEVERITY = {
    alta: { label: "Alta", cls: "sev-alta" },
    media: { label: "Media", cls: "sev-media" },
    baja: { label: "Baja", cls: "sev-baja" },
  };

  const esc = (value) =>
    String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const setStatus = (msg, kind = "") => {
    el.status.textContent = msg || "";
    el.status.className = "status" + (kind ? " " + kind : "");
  };

  // ---- Tabs ----
  el.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      state.mode = tab.dataset.mode;
      el.tabs.forEach((t) => t.classList.toggle("active", t === tab));
      el.panelFile.classList.toggle("hidden", state.mode !== "file");
      el.panelText.classList.toggle("hidden", state.mode !== "text");
    });
  });

  // ---- File handling ----
  const showFile = (file) => {
    state.file = file || null;
    if (!file) {
      el.fileInfo.classList.add("hidden");
      return;
    }
    const size = file.size > 1048576
      ? (file.size / 1048576).toFixed(1) + " MB"
      : Math.max(1, Math.round(file.size / 1024)) + " KB";
    el.fileInfo.innerHTML = `<span class="file-name">📄 ${esc(file.name)}</span><span class="muted">${size}</span>`;
    el.fileInfo.classList.remove("hidden");
  };

  el.fileInput.addEventListener("change", (e) => showFile(e.target.files[0]));

  ["dragover", "dragenter"].forEach((evt) =>
    el.dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      el.dropzone.classList.add("drag");
    })
  );
  ["dragleave", "dragend"].forEach((evt) =>
    el.dropzone.addEventListener(evt, () => el.dropzone.classList.remove("drag"))
  );
  el.dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    el.dropzone.classList.remove("drag");
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      el.fileInput.files = e.dataTransfer.files;
      showFile(e.dataTransfer.files[0]);
    }
  });

  // ---- Scan ----
  el.scanBtn.addEventListener("click", async () => {
    let body;
    if (state.mode === "file") {
      if (!state.file) {
        setStatus("Elige una imagen o PDF primero.", "err");
        return;
      }
      body = new FormData();
      body.append("file", state.file);
    } else {
      const text = el.textInput.value;
      if (!text.trim()) {
        setStatus("Pega un texto para escanear.", "err");
        return;
      }
      body = new FormData();
      body.append("text", text);
    }

    el.scanBtn.disabled = true;
    setStatus("Escaneando… (el OCR puede tardar unos segundos)", "busy");
    try {
      const res = await fetch("/api/scan", { method: "POST", body });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Error al escanear.");
      state.scan = data;
      renderResults();
      setStatus("");
    } catch (err) {
      setStatus(err.message || "Error al escanear.", "err");
    } finally {
      el.scanBtn.disabled = false;
    }
  });

  // ---- Rendering ----
  function renderResults() {
    const scan = state.scan;
    el.results.classList.remove("hidden");

    const byType = {};
    scan.findings.forEach((f) => {
      byType[f.type] = (byType[f.type] || 0) + 1;
    });
    const total = scan.findings.length;
    el.stats.innerHTML = total
      ? Object.entries(byType)
          .map(([type, count]) => `<span class="chip">${esc(labelFor(type))} · ${count}</span>`)
          .join("")
      : "";

    if (total === 0) {
      el.emptyMsg.classList.remove("hidden");
      el.resultsBody.classList.add("hidden");
      return;
    }
    el.emptyMsg.classList.add("hidden");
    el.resultsBody.classList.remove("hidden");

    state.selected = new Set(scan.findings.map((f) => f.id));

    renderPreview();
    renderFindings();
    updateSelectionUI();
  }

  function labelFor(type) {
    const map = {
      rut: "RUT",
      email: "Correo",
      phone: "Teléfono",
      card: "Tarjeta",
      ip: "IP",
      name: "Nombre",
      address: "Dirección",
    };
    return map[type] || type;
  }

  function renderPreview() {
    const scan = state.scan;
    el.previewWrap.innerHTML = "";
    if (scan.kind === "text") {
      el.previewWrap.classList.add("hidden");
      el.textPreview.classList.remove("hidden");
      return;
    }
    el.textPreview.classList.add("hidden");
    el.previewWrap.classList.remove("hidden");

    scan.pages.forEach((page) => {
      const wrap = document.createElement("div");
      wrap.className = "page-wrap";
      const img = document.createElement("img");
      img.loading = "lazy";
      img.src = `/api/doc/${scan.document_id}/page/${page.index}`;
      img.alt = `Página ${page.index + 1}`;
      wrap.appendChild(img);

      scan.findings
        .filter((f) => f.page === page.index && f.bbox)
        .forEach((f) => {
          const box = document.createElement("div");
          box.className = "rbox " + (SEVERITY[f.severity]?.cls || "sev-media");
          box.dataset.fid = f.id;
          box.title = `${f.label}: ${f.value}`;
          box.style.left = (f.bbox.x / page.width) * 100 + "%";
          box.style.top = (f.bbox.y / page.height) * 100 + "%";
          box.style.width = (f.bbox.w / page.width) * 100 + "%";
          box.style.height = (f.bbox.h / page.height) * 100 + "%";
          box.addEventListener("click", () => toggle(f.id));
          wrap.appendChild(box);
        });
      el.previewWrap.appendChild(wrap);
    });
  }

  function renderFindings() {
    const scan = state.scan;
    el.findingsList.innerHTML = "";
    scan.findings.forEach((f) => {
      const sev = SEVERITY[f.severity] || SEVERITY.media;
      const li = document.createElement("li");
      li.className = "finding";
      li.dataset.fid = f.id;
      li.innerHTML = `
        <label class="finding-main">
          <input type="checkbox" checked data-fid="${f.id}" />
          <span class="badge ${sev.cls}">${esc(f.label)}</span>
          <span class="value">${esc(f.value)}</span>
          <span class="sev-pill ${sev.cls}">${sev.label}</span>
        </label>
        <p class="reason">${esc(f.reason)}</p>`;
      li.querySelector("input").addEventListener("change", (e) => setSelected(f.id, e.target.checked));
      el.findingsList.appendChild(li);
    });
  }

  function toggle(fid) {
    setSelected(fid, !state.selected.has(fid));
  }

  function setSelected(fid, checked) {
    if (checked) state.selected.add(fid);
    else state.selected.delete(fid);
    const cb = el.findingsList.querySelector(`input[data-fid="${fid}"]`);
    if (cb) cb.checked = checked;
    updateSelectionUI();
  }

  function updateSelectionUI() {
    const scan = state.scan;
    if (!scan) return;
    const boxes = el.previewWrap.querySelectorAll(".rbox");
    boxes.forEach((box) => {
      box.classList.toggle("off", !state.selected.has(box.dataset.fid));
    });
    el.findingsList.querySelectorAll(".finding").forEach((li) => {
      li.classList.toggle("off", !state.selected.has(li.dataset.fid));
    });
    if (scan.kind === "text") renderTextPreview();
  }

  function renderTextPreview() {
    const scan = state.scan;
    const text = scan.text || "";
    const spans = scan.findings
      .filter((f) => state.selected.has(f.id) && f.start != null && f.end != null)
      .map((f) => ({ start: f.start, end: f.end, label: f.label }))
      .sort((a, b) => a.start - b.start);

    let html = "";
    let cursor = 0;
    spans.forEach((s) => {
      if (s.start < cursor) return;
      html += esc(text.slice(cursor, s.start));
      html += `<mark class="redact">[${esc(s.label.toUpperCase())}]</mark>`;
      cursor = s.end;
    });
    html += esc(text.slice(cursor));
    el.textPreview.innerHTML = html;
  }

  // ---- Selection bulk ----
  el.selectAll.addEventListener("click", () => {
    if (!state.scan) return;
    state.scan.findings.forEach((f) => state.selected.add(f.id));
    syncCheckboxes();
    updateSelectionUI();
  });
  el.selectNone.addEventListener("click", () => {
    state.selected.clear();
    syncCheckboxes();
    updateSelectionUI();
  });
  function syncCheckboxes() {
    el.findingsList.querySelectorAll("input[data-fid]").forEach((cb) => {
      cb.checked = state.selected.has(cb.dataset.fid);
    });
  }

  // ---- Download ----
  el.downloadBtn.addEventListener("click", async () => {
    if (!state.scan) return;
    const ids = Array.from(state.selected);
    if (ids.length === 0) {
      setStatus("Selecciona al menos un dato para censurar.", "err");
      return;
    }
    el.downloadBtn.disabled = true;
    setStatus("Generando documento censurado…", "busy");
    try {
      const body = new FormData();
      body.append("document_id", state.scan.document_id);
      body.append("finding_ids", ids.join(","));
      body.append("style", el.styleSelect.value);
      const res = await fetch("/api/redact", { method: "POST", body });
      if (!res.ok) {
        let msg = "No se pudo generar el documento.";
        try {
          msg = (await res.json()).detail || msg;
        } catch (_) {}
        throw new Error(msg);
      }
      const blob = await res.blob();
      const filename = parseFilename(res.headers.get("Content-Disposition")) || "censurado";
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setStatus("Documento censurado descargado.", "ok");
    } catch (err) {
      setStatus(err.message || "Error al generar.", "err");
    } finally {
      el.downloadBtn.disabled = false;
    }
  });

  function parseFilename(header) {
    if (!header) return null;
    const match = /filename="?([^";]+)"?/.exec(header);
    return match ? match[1] : null;
  }

  // ---- Health (límite de tamaño) ----
  fetch("/api/health")
    .then((r) => r.json())
    .then((h) => {
      if (h && h.max_mb) el.maxmb.textContent = h.max_mb;
    })
    .catch(() => {});
})();
