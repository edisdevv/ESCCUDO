(() => {
  "use strict";

  const state = { mode: "file", file: null, textFile: null, phishFile: null, scan: null, selected: new Set(), filter: "all", page: 0 };
  const $ = (id) => document.getElementById(id);
  const API_BASE = String(window.ESCCUDO_API_BASE || "").replace(/\/+$/, "");
  const apiUrl = (path) => API_BASE + path;
  const el = {
    tabs: Array.from(document.querySelectorAll(".tab")),
    panelFile: $("panel-file"), panelText: $("panel-text"), panelPhishing: $("panel-phishing"), dropzone: $("dropzone"),
    fileInput: $("fileInput"), fileInfo: $("fileInfo"), textInput: $("textInput"), charCount: $("charCount"),
    dropzoneText: $("dropzoneText"), fileInputText: $("fileInputText"), fileInfoText: $("fileInfoText"), textWriteWrap: $("textWriteWrap"),
    dropzonePhish: $("dropzonePhish"), fileInputPhish: $("fileInputPhish"), fileInfoPhish: $("fileInfoPhish"), textInputPhish: $("textInputPhish"),
    scanBtn: $("scanBtn"), scanBtnLabel: $("scanBtnLabel"), status: $("status"), results: $("results"), stats: $("stats"),
    noticeBanner: $("noticeBanner"), emptyMsg: $("emptyMsg"), resultsBody: $("resultsBody"),
    previewWrap: $("previewWrap"), previewHint: $("previewHint"), textPreview: $("textPreview"), previewLegend: $("previewLegend"),
    findingsList: $("findingsList"), selectAll: $("selectAll"), selectNone: $("selectNone"),
    styleSelect: $("styleSelect"), downloadBtn: $("downloadBtn"), maxmb: $("maxmb"), maxmb2: $("maxmb2"), selCount: $("selCount"),
    filterChips: Array.from(document.querySelectorAll(".filter-chip")),
    optionInputs: Array.from(document.querySelectorAll("[data-opt]")),
    optsAll: $("optsAll"), optsNone: $("optsNone"),
    censorOptions: $("censorOptions"), step2Title: $("step2Title"), step2Sub: $("step2Sub"),
    phishResults: $("phishResults"), phishVerdict: $("phishVerdict"), phishIndicators: $("phishIndicators"),
    phishTips: $("phishTips"), phishUrlsWrap: $("phishUrlsWrap"), phishUrls: $("phishUrls"),
    phishFileRisk: $("phishFileRisk"), phishFileRiskBody: $("phishFileRiskBody"),
    phishExtracted: $("phishExtracted"), phishExtractedText: $("phishExtractedText"),
  };

  const SEVERITY = { alta: { label: "Alta", cls: "sev-alta" }, media: { label: "Media", cls: "sev-media" }, baja: { label: "Baja", cls: "sev-baja" } };
  const esc = (v) => String(v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const setStatus = (msg, kind = "") => { el.status.textContent = msg || ""; el.status.className = "status" + (kind ? " " + kind : ""); };

  function getOptions() { const o = {}; el.optionInputs.forEach((i) => { o[i.dataset.opt] = !!i.checked; }); return o; }
  function setAllOptions(v) { el.optionInputs.forEach((i) => { i.checked = v; }); }

  function resetTextMode() {
    // Limpia la imagen del modo texto y deja el textarea utilizable de nuevo
    if (el.fileInputText) el.fileInputText.value = "";
    state.textFile = null;
    if (el.fileInfoText) { el.fileInfoText.classList.add("hidden"); el.fileInfoText.innerHTML = ""; }
    if (el.textWriteWrap) el.textWriteWrap.classList.remove("hidden");
    if (el.textInput) { el.textInput.disabled = false; el.textInput.placeholder = "O pega aqui un mensaje o conversacion...\n\nEj: Hola, soy Juan Perez. Mi RUT es 12.345.678-5, clave: hola123, escribeme a juan@example.com"; }
    if (el.dropzoneText) el.dropzoneText.classList.remove("hidden");
  }

  function syncModeUI() {
    const m = state.mode;
    el.panelFile.classList.toggle("hidden", m !== "file");
    el.panelText.classList.toggle("hidden", m !== "text");
    if (el.panelPhishing) el.panelPhishing.classList.toggle("hidden", m !== "phishing");
    if (el.censorOptions) el.censorOptions.classList.toggle("hidden", m === "phishing");
    if (el.step2Title) el.step2Title.textContent = m === "phishing" ? "Sube la captura o pega el correo" : "2. Sube o pega el contenido";
    if (el.step2Sub) el.step2Sub.textContent = m === "phishing" ? "Captura del correo, PDF o texto del mensaje para analizar si es estafa." : "Imagen, PDF o texto de una conversacion.";
    if (el.scanBtnLabel) el.scanBtnLabel.textContent = m === "phishing" ? "Analizar seguridad" : "Revisar contenido";
    el.results.classList.add("hidden");
    if (el.phishResults) el.phishResults.classList.add("hidden");
    setStatus("");
  }
  el.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const prevMode = state.mode;
      state.mode = tab.dataset.mode;
      if (prevMode !== "text" || state.mode !== "text") resetTextMode();
      el.tabs.forEach((t) => { const active = t === tab; t.classList.toggle("active", active); t.setAttribute("aria-selected", active ? "true" : "false"); });
      syncModeUI();
    });
  });
  const showFile = (file) => {
    state.file = file || null;
    if (!file) { el.fileInfo.classList.add("hidden"); el.fileInfo.innerHTML = ""; return; }
    const size = file.size > 1048576 ? (file.size / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(file.size / 1024)) + " KB";
    const kind = (file.type || "").startsWith("image/") ? "Imagen" : "Documento";
    el.fileInfo.innerHTML = '<div class="file-meta"><span class="file-badge">' + esc(kind) + '</span><span class="file-name">' + esc(file.name) + '</span></div><div class="file-right"><span class="muted">' + size + '</span><button type="button" class="file-remove" id="fileRemove" aria-label="Quitar archivo">X</button></div>';
    el.fileInfo.classList.remove("hidden");
    const rm = $("fileRemove"); if (rm) rm.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); el.fileInput.value = ""; showFile(null); });
  };

  el.fileInput.addEventListener("change", (e) => showFile(e.target.files[0]));
  ["dragover", "dragenter"].forEach((evt) => el.dropzone.addEventListener(evt, (e) => { e.preventDefault(); el.dropzone.classList.add("drag"); }));
  ["dragleave", "dragend"].forEach((evt) => el.dropzone.addEventListener(evt, () => el.dropzone.classList.remove("drag")));
  el.dropzone.addEventListener("drop", (e) => { e.preventDefault(); el.dropzone.classList.remove("drag"); if (e.dataTransfer.files && e.dataTransfer.files[0]) { el.fileInput.files = e.dataTransfer.files; showFile(e.dataTransfer.files[0]); } });

  const showPhishFile = (file) => {
    state.phishFile = file || null;
    if (!file) { el.fileInfoPhish.classList.add("hidden"); el.fileInfoPhish.innerHTML = ""; return; }
    const size = file.size > 1048576 ? (file.size / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(file.size / 1024)) + " KB";
    const kind = (file.type || "").startsWith("image/") ? "Imagen" : "Documento";
    el.fileInfoPhish.innerHTML = '<div class="file-meta"><span class="file-badge">' + esc(kind) + '</span><span class="file-name">' + esc(file.name) + '</span></div><div class="file-right"><span class="muted">' + size + '</span><button type="button" class="file-remove" id="fileRemovePhish" aria-label="Quitar archivo">X</button></div>';
    el.fileInfoPhish.classList.remove("hidden");
    const rm = $("fileRemovePhish"); if (rm) rm.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); el.fileInputPhish.value = ""; showPhishFile(null); });
  };
  if (el.fileInputPhish) {
    el.fileInputPhish.addEventListener("change", (e) => showPhishFile(e.target.files[0]));
    ["dragover","dragenter"].forEach((evt) => el.dropzonePhish.addEventListener(evt, (e) => { e.preventDefault(); el.dropzonePhish.classList.add("drag"); }));
    ["dragleave","dragend"].forEach((evt) => el.dropzonePhish.addEventListener(evt, () => el.dropzonePhish.classList.remove("drag")));
    el.dropzonePhish.addEventListener("drop", (e) => { e.preventDefault(); el.dropzonePhish.classList.remove("drag"); if (e.dataTransfer.files && e.dataTransfer.files[0]) { el.fileInputPhish.files = e.dataTransfer.files; showPhishFile(e.dataTransfer.files[0]); } });
  }

  const showTextFile = (file) => {
    state.textFile = file || null;
    if (!file) {
      el.fileInfoText.classList.add("hidden");
      el.fileInfoText.innerHTML = "";
      el.dropzoneText.classList.remove("hidden");
      el.textWriteWrap.classList.remove("hidden");
      el.textInput.disabled = false;
      el.textInput.placeholder = "O pega aqui un mensaje o conversacion...\n\nEj: Hola, soy Juan Perez. Mi RUT es 12.345.678-5, clave: hola123, escribeme a juan@example.com";
      return;
    }
    // Imagen elegida: ocultar la escritura (modo texto = imagen O texto)
    el.textInput.value = "";
    el.charCount.textContent = "0";
    el.textInput.disabled = true;
    el.textWriteWrap.classList.add("hidden");
    el.dropzoneText.classList.add("hidden");
    const size = file.size > 1048576 ? (file.size / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(file.size / 1024)) + " KB";
    el.fileInfoText.innerHTML = '<div class="file-meta"><span class="file-badge">Imagen</span><span class="file-name">' + esc(file.name) + '</span></div><div class="file-right"><span class="muted">' + size + '</span><button type="button" class="file-remove" id="fileRemoveText" aria-label="Quitar imagen">X</button></div>';
    el.fileInfoText.classList.remove("hidden");
    const rm = $("fileRemoveText"); if (rm) rm.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); el.fileInputText.value = ""; showTextFile(null); });
  };
  if (el.fileInputText) {
    el.fileInputText.addEventListener("change", (e) => showTextFile(e.target.files[0]));
    ["dragover","dragenter"].forEach((evt) => el.dropzoneText.addEventListener(evt, (e) => { e.preventDefault(); el.dropzoneText.classList.add("drag"); }));
    ["dragleave","dragend"].forEach((evt) => el.dropzoneText.addEventListener(evt, () => el.dropzoneText.classList.remove("drag")));
    el.dropzoneText.addEventListener("drop", (e) => { e.preventDefault(); el.dropzoneText.classList.remove("drag"); if (e.dataTransfer.files && e.dataTransfer.files[0]) { el.fileInputText.files = e.dataTransfer.files; showTextFile(e.dataTransfer.files[0]); } });
  }

  el.textInput.addEventListener("input", () => {
    el.charCount.textContent = String(el.textInput.value.length);
    // Si el usuario escribe, quitar la imagen: en modo texto se usa imagen O texto
    if (state.textFile && el.textInput.value.trim()) {
      el.fileInputText.value = "";
      showTextFile(null);
    }
  });
  if (el.optsAll) el.optsAll.addEventListener("click", () => setAllOptions(true));
  if (el.optsNone) el.optsNone.addEventListener("click", () => setAllOptions(false));

  el.scanBtn.addEventListener("click", async () => {
    if (state.mode === "phishing") { await runPhishing(); return; }
    const opts = getOptions();
    if (!Object.values(opts).some(Boolean)) { setStatus("Elige al menos un tipo de dato para revisar.", "err"); return; }
    const body = new FormData();
    body.append("options", JSON.stringify(opts));
    if (state.mode === "file") {
      if (!state.file) { setStatus("Elige una imagen o PDF primero.", "err"); return; }
      body.append("file", state.file);
    } else {
      const text = el.textInput.value;
      // Modo texto: imagen O texto (nunca ambos a la vez)
      if (state.textFile) {
        body.append("file", state.textFile);
      } else if (text.trim()) {
        body.append("text", text);
      } else {
        setStatus("Sube una foto del chat o pega un texto para escanear.", "err");
        return;
      }
    }
    el.scanBtn.disabled = true;
    setStatus("Escaneando... esto puede tardar unos segundos.", "busy");
    try {
      const res = await fetch(apiUrl("/api/scan"), { method: "POST", body });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Error al escanear.");
      state.scan = data; state.filter = "all"; state.page = 0; state.selected = new Set((data.findings || []).map(function(f){ return f.id; })); renderResults(); setStatus("");
      el.results.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) { setStatus(err.message || "Error al escanear.", "err"); }
    finally { el.scanBtn.disabled = false; }
  });

  async function runPhishing() {
    const body = new FormData();
    const txt = (el.textInputPhish && el.textInputPhish.value || "").trim();
    if (state.phishFile) body.append("file", state.phishFile);
    if (txt) body.append("text", txt);
    if (!state.phishFile && !txt) { setStatus("Sube una captura/PDF o pega el texto del correo.", "err"); return; }
    el.scanBtn.disabled = true;
    setStatus("Analizando seguridad...", "busy");
    try {
      const res = await fetch(apiUrl("/api/phishing"), { method: "POST", body });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Error al analizar.");
      renderPhishing(data);
      setStatus("");
      el.phishResults.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) { setStatus(err.message || "Error al analizar.", "err"); }
    finally { el.scanBtn.disabled = false; }
  }

  function sevBadge(sev) {
    const m = { alta: ["sev-alta","Alta"], media:["sev-media","Media"], baja:["sev-baja","Baja"], info:["sev-info","Info"] };
    const x = m[sev] || m.info; return '<span class="sev ' + x[0] + '">' + x[1] + '</span>';
  }

  function renderPhishing(data) {
    const p = data.phishing || {};
    const level = p.verdict_level || "safe";
    const cls = level === "danger" ? "verdict-danger" : (level === "warn" ? "verdict-warn" : "verdict-safe");
    const summary = level === "danger" ? "Este mensaje tiene varias senales de estafa. No interactues con el."
      : (level === "warn" ? "Se encontraron senales sospechosas. Verifica antes de hacer clic o responder."
      : "No se detectaron senales fuertes de phishing, pero igual conviene verificar.");
    el.phishVerdict.innerHTML = '<div class="verdict-top"><span class="verdict-badge ' + cls + '">' + esc(p.verdict || "Sin resultado") + '</span><span class="verdict-score">Puntaje de riesgo: <strong>' + Number(p.score||0) + '/100</strong></span></div><p class="verdict-summary">' + summary + '</p>';

    const inds = p.indicators || [];
    el.phishIndicators.innerHTML = inds.length ? inds.map(function(i) { return '<li class="indicator"><div class="indicator-top">' + sevBadge(i.severity) + '<span class="indicator-title">' + esc(i.title) + '</span></div><p class="indicator-detail">' + esc(i.detail) + '</p></li>'; }).join("") : '<li class="indicator"><p class="indicator-detail">No se detectaron indicadores sospechosos en el texto analizado.</p></li>';
    const tips = p.tips || [];
    el.phishTips.innerHTML = tips.map(function(t) { return '<li class="tip-item">' + esc(t) + '</li>'; }).join("");
    const urls = p.urls || [];
    if (urls.length) { el.phishUrlsWrap.classList.remove("hidden"); el.phishUrls.innerHTML = urls.map(function(u) { return '<li class="url-item">' + esc(u) + '</li>'; }).join(""); }
    else { el.phishUrlsWrap.classList.add("hidden"); el.phishUrls.innerHTML = ""; }

    const fr = data.file_risk;
    if (fr) {
      el.phishFileRisk.classList.remove("hidden");
      const fcls = fr.verdict_level === "danger" ? "verdict-danger" : (fr.verdict_level === "warn" ? "verdict-warn" : "verdict-safe");
      const finds = (fr.indicators||[]).map(function(i) { return '<li class="indicator"><div class="indicator-top">' + sevBadge(i.severity) + '<span class="indicator-title">' + esc(i.title) + '</span></div><p class="indicator-detail">' + esc(i.detail) + '</p></li>'; }).join("") || '<li class="indicator"><p class="indicator-detail">No se detectaron indicadores de riesgo en la estructura del archivo.</p></li>';
      const ftips = (fr.tips||[]).map(function(t){ return '<li class="tip-item">' + esc(t) + '</li>'; }).join("");
      el.phishFileRiskBody.innerHTML = '<div class="risk-verdict"><span class="verdict-badge ' + fcls + '">' + esc(fr.verdict) + '</span> <span class="verdict-score">Puntaje: <strong>' + Number(fr.score||0) + '/100</strong></span><div class="muted" style="margin-top:8px;">Archivo: ' + esc(fr.filename||"") + ' (' + Number(fr.size||0) + ' bytes)</div></div><ul class="indicator-list" style="padding:0;">' + finds + '</ul><ul class="tips-list" style="padding:0;margin-top:10px;">' + ftips + '</ul>';
    } else {
      el.phishFileRisk.classList.add("hidden"); el.phishFileRiskBody.innerHTML = "";
    }
    const extracted = p.extracted_text || "";
    if (extracted.trim()) { el.phishExtracted.classList.remove("hidden"); el.phishExtractedText.textContent = extracted; }
    else { el.phishExtracted.classList.add("hidden"); el.phishExtractedText.textContent = ""; }
    el.phishResults.classList.remove("hidden");
    el.results.classList.add("hidden");
  }

  function groupBy(arr, key) { const m = new Map(); for (const it of arr) { const k = it[key] || "other"; if (!m.has(k)) m.set(k, []); m.get(k).push(it); } return m; }
  function catOrder(key) { const o = { "Datos personales":"0","Financiero":"1","Contacto":"2","Tecnico":"3","Seguridad":"4","Contenido inapropiado":"5" }; return o[key] || "9"; }

  function renderResults() {
    const data = state.scan; if (!data) return;
    el.results.classList.remove("hidden");
    const byType = data.summary.by_type || {}; const entries = Object.entries(byType);
    el.stats.innerHTML = entries.length ? entries.map(function(kv){ return '<span class="stat"><strong>' + kv[1] + '</strong> ' + esc(kv[0]) + '</span>'; }).join("") : '<span class="stat"><strong>0</strong> hallazgos</span>';
    const notices = (data.notices || []).filter(Boolean);
    if (notices.length) { el.noticeBanner.textContent = notices.join(" "); el.noticeBanner.classList.remove("hidden"); }
    else { el.noticeBanner.classList.add("hidden"); el.noticeBanner.textContent = ""; }
    const selCount = data.findings.filter(function(f){ return state.selected.has(f.id); }).length;
    el.selCount.textContent = selCount + " seleccionados";
    const total = data.findings.length;
    const sens = data.findings.filter(function(f){ return (f.category||"") === "sensitive"; }).length;
    const inap = data.findings.filter(function(f){ return (f.category||"") === "moderation"; }).length;
    const counts = { all: total, sensitive: sens, moderation: inap };
    el.filterChips.forEach(function(chip){ const k = chip.dataset.filter; const n = counts[k] != null ? counts[k] : 0; const base = chip.textContent.replace(/\s*\(\d+\)\s*$/, ""); chip.textContent = base + " (" + n + ")"; chip.classList.toggle("active", state.filter === k); });
    if (total === 0) { el.emptyMsg.classList.remove("hidden"); el.resultsBody.classList.add("hidden"); return; }
    el.emptyMsg.classList.add("hidden"); el.resultsBody.classList.remove("hidden");
    el.previewWrap.innerHTML = "";
    if (data.kind === "image" || data.kind === "pdf") {
      const pages = data.pages || [];
      const total = pages.length;
      const idx = Math.min(Math.max(state.page, 0), Math.max(total - 1, 0));
      state.page = idx;
      const page = pages[idx] || { width: 1, height: 1 };

      if (total > 1) {
        const nav = document.createElement("div");
        nav.className = "page-nav";
        const prev = document.createElement("button");
        prev.type = "button"; prev.className = "page-btn"; prev.textContent = "Anterior";
        prev.disabled = idx <= 0;
        prev.addEventListener("click", function(){ state.page = idx - 1; renderResults(); });
        const label = document.createElement("span");
        label.className = "page-label";
        label.textContent = "Pagina " + (idx + 1) + " de " + total;
        const next = document.createElement("button");
        next.type = "button"; next.className = "page-btn"; next.textContent = "Siguiente";
        next.disabled = idx >= total - 1;
        next.addEventListener("click", function(){ state.page = idx + 1; renderResults(); });
        nav.appendChild(prev); nav.appendChild(label); nav.appendChild(next);
        el.previewWrap.appendChild(nav);
      }

      const wrap = document.createElement("div"); wrap.className = "page-wrap";
      const img = document.createElement("img"); img.className = "preview-img";
      img.src = apiUrl("/api/doc/" + encodeURIComponent(data.document_id) + "/page/" + idx); img.alt = "Documento cargado";
      wrap.appendChild(img);
      (data.findings || []).filter(function(f){ return f.page === idx && f.bbox; }).forEach(function(f){
        const b = f.bbox;
        const box = document.createElement("button");
        box.type = "button";
        const isMod = f.category === "moderation";
        const sevCls = f.severity === "media" ? "sev-media" : (f.severity === "baja" ? "sev-baja" : "");
        box.className = "rbox " + (isMod ? "mod " : "") + sevCls + (state.selected.has(f.id) ? "" : " off");
        box.style.left = ((b.x / page.width) * 100) + "%";
        box.style.top = ((b.y / page.height) * 100) + "%";
        box.style.width = ((b.w / page.width) * 100) + "%";
        box.style.height = ((b.h / page.height) * 100) + "%";
        box.title = (f.label || "Hallazgo") + ": " + (f.value || "");
        box.dataset.fid = f.id;
        box.setAttribute("aria-label", box.title);
        box.addEventListener("click", function(){ if (state.selected.has(f.id)) state.selected.delete(f.id); else state.selected.add(f.id); renderResults(); });
        wrap.appendChild(box);
      });
      el.previewWrap.appendChild(wrap);
      el.previewHint.textContent = total > 1
        ? "Recuadros de color = datos detectados (toca para activar/desactivar). Cambia de pagina con los botones."
        : "Recuadros de color = datos detectados (toca para activar/desactivar).";
      el.previewLegend.classList.remove("hidden");
    } else {
      el.previewWrap.innerHTML = '<div class="text-preview">' + esc((data.text || "").slice(0, 1200)) + ((data.text && data.text.length > 1200) ? "\n..." : "") + "</div>";
      el.previewHint.textContent = "Vista previa del texto analizado.";
      el.previewLegend.classList.add("hidden");
    }
    const filtered = data.findings.filter(function(f){
      if (state.filter === "sensitive") return (f.category||"") === "sensitive";
      if (state.filter === "moderation") return (f.category||"") === "moderation";
      return true;
    });
    el.findingsList.innerHTML = "";
    if (filtered.length === 0) {
      el.findingsList.innerHTML = '<li class="findings-empty">No hay hallazgos en este filtro.</li>';
    } else {
    const groups = Array.from(groupBy(filtered, "category").entries()).sort(function(a,b){ return catOrder(a[0]).localeCompare(catOrder(b[0])); });
    for (const g of groups) {
      const cat = g[0]; const items = g[1];
      const wrap = document.createElement("div"); wrap.className = "cat-group";
      const catLabel = cat === "moderation" ? "Contenido inapropiado" : (cat === "sensitive" ? "Datos sensibles" : cat);
      wrap.innerHTML = '<div class="cat-head"><span>' + esc(catLabel) + '</span><span class="cat-count">' + items.length + '</span></div>';
      for (const f of items) {
        const sev = SEVERITY[f.severity] || SEVERITY.baja; const checked = state.selected.has(f.id) ? "checked" : "";
        const row = document.createElement("label"); row.className = "finding" + (state.selected.has(f.id) ? "" : " off");
        const val = (f.value || "").toString();
        const shown = val.length > 140 ? val.slice(0,140) + "..." : val;
        row.innerHTML = '<div class="finding-main"><input type="checkbox" data-fid="' + esc(f.id) + '" ' + checked + ' />' +
          '<div class="finding-body"><div class="finding-top"><span class="badge ' + (f.category==="moderation" ? "cat-mod" : "cat-sens") + '">' + esc(f.label || "Hallazgo") + '</span><span class="sev-pill ' + sev.cls + '">' + sev.label + '</span></div>' +
          '<div class="value" title="' + esc(val) + '">' + (shown ? esc(shown) : '<span class="muted">(sin texto detectado)</span>') + '</div>' +
          '<p class="reason">' + esc(f.reason || "") + '</p></div></div>';
        wrap.appendChild(row);
      }
      el.findingsList.appendChild(wrap);
    }
    }
    el.findingsList.querySelectorAll("input[data-fid]").forEach(function(cb){
      cb.addEventListener("change", function(e){ const id = e.target.dataset.fid; if (e.target.checked) state.selected.add(id); else state.selected.delete(id); updateCount(); });
    });
    updateCount();
  }

  function updateCount() { const n = state.selected.size; el.downloadBtn.disabled = n === 0; el.selCount.textContent = n + " seleccionados"; }
  el.filterChips.forEach(function(chip){ chip.addEventListener("click", function(){ state.filter = chip.dataset.filter; renderResults(); }); });
  el.selectAll.addEventListener("click", function(){ if (!state.scan) return; state.selected = new Set(state.scan.findings.map(function(f){ return f.id; })); renderResults(); });
  el.selectNone.addEventListener("click", function(){ state.selected.clear(); renderResults(); });

  el.downloadBtn.addEventListener("click", async function() {
    if (!state.scan || state.selected.size === 0) return;
    const fd = new FormData();
    fd.append("document_id", state.scan.document_id);
    fd.append("finding_ids", Array.from(state.selected).join(","));
    fd.append("style", el.styleSelect.value);
    el.downloadBtn.disabled = true; setStatus("Generando archivo censurado...", "busy");
    try {
      const res = await fetch(apiUrl("/api/redact"), { method: "POST", body: fd });
      if (!res.ok) { let msg = "Error al generar el archivo."; try { const j = await res.json(); msg = j.detail || msg; } catch (_) {} throw new Error(msg); }
      const blob = await res.blob(); const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      const cd = res.headers.get("Content-Disposition") || ""; const m = cd.match(/filename="([^"]+)"/);
      a.href = url; a.download = m ? m[1] : "censurado"; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
      setStatus("Archivo censurado descargado.", "ok");
    } catch (err) { setStatus(err.message || "Error al generar el archivo.", "err"); }
    finally { updateCount(); }
  });

  fetch(apiUrl("/api/health")).then(function(r){ return r.json(); }).then(function(h){
    if (h && h.max_mb) { el.maxmb.textContent = h.max_mb; if (el.maxmb2) el.maxmb2.textContent = h.max_mb; }
    var aiOpt = document.querySelector('[data-opt="ai_scan"]');
    if (h && aiOpt) {
      var aiLabel = aiOpt.closest('.opt');
      var aiText = aiLabel ? aiLabel.querySelector('.opt-label') : null;
      if (h.ai_enabled === false) {
        aiOpt.checked = false;
        if (aiText) aiText.textContent = 'Escaneo con IA (no disponible)';
        if (aiLabel) aiLabel.title = 'La IA no esta disponible en este momento.';
      } else if (h.ai_provider === 'local') {
        if (aiText) aiText.textContent = 'Escaneo con IA local';
        if (aiLabel) aiLabel.title = 'IA local incluida (' + (h.ai_model || 'modelo local') + '). No requiere configuracion.';
      } else if (h.ai_provider === 'deepai') {
        if (aiText) aiText.textContent = 'Escaneo con IA (nube)';
        if (aiLabel) aiLabel.title = 'Usando DeepAI en la nube.';
      }
    }
  }).catch(function(){});
  if (API_BASE) {
    const localLabel = $("localLabel");
    if (localLabel) localLabel.textContent = "Servidor privado";
    const heroLead = $("heroLead");
    if (heroLead) heroLead.textContent = "Escanea imagenes, PDFs o conversaciones y oculta datos personales y contenido inapropiado. El procesamiento ocurre en el servidor de ESCCUDO, sin servicios de IA de terceros.";
  }
  syncModeUI();
})();
