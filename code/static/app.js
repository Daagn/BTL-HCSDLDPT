(() => {
  "use strict";

  const state = {
    mode: "upload",
    birds: [],
    selectedFile: null,
    selectedFileUrl: null,
    selectedBird: null,
    lastResponse: null,
    activeFeatureGroup: "ALL",
    statsLoaded: false,
    historyLoaded: false,
  };

  // Single audio controller: chỉ phát 1 tệp âm thanh tại một thời điểm
  let activeAudio = null;
  let activeResetFn = null;

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function normVi(str) {
    return (str || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/Đ/g, "D")
      .toLowerCase();
  }

  function cleanViName(filename) {
    let s = (filename || "").replace(/^.*[\\/]/, "");
    s = s.replace(/\.[^.]+$/, "");
    s = s.replace(/^\d+_/, "");
    s = s.replace(/\s*\([^)]*\)\s*/g, "");
    return s.trim() || filename;
  }

  function fmtTime(sec) {
    if (!Number.isFinite(sec) || sec < 0) return "0:00";
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m}:${s < 10 ? "0" : ""}${s}`;
  }

  function stopActiveAudio() {
    if (activeAudio) {
      activeAudio.pause();
      activeAudio = null;
    }
    if (activeResetFn) {
      activeResetFn();
      activeResetFn = null;
    }
  }

  // ==================== Navbar Tabs & Settings ====================
  $$(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      $$(".nav-tab").forEach((b) => b.classList.toggle("active", b === btn));
      $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
      if (target === "history") loadHistory();
      if (target === "stats") loadStats();
    });
  });

  const btnSettings = $("#btnSettings");
  const popSettings = $("#settingsPopover");
  btnSettings.addEventListener("click", (e) => {
    e.stopPropagation();
    popSettings.classList.toggle("hidden");
  });
  document.addEventListener("click", (e) => {
    if (!popSettings.contains(e.target) && e.target !== btnSettings) {
      popSettings.classList.add("hidden");
    }
  });
  $("#optTopK").addEventListener("input", (e) => {
    $("#optTopKVal").textContent = e.target.value;
  });

  // ==================== Query Deck Audio Player ====================
  let deckAudio = null;
  const deckPlayBtn = $("#deckPlayBtn");
  const deckIcPlay = deckPlayBtn.querySelector(".ic-play");
  const deckIcPause = deckPlayBtn.querySelector(".ic-pause");
  const deckWave = $("#deckWave");
  const deckTrack = $("#deckTrack");
  const deckFill = $("#deckFill");
  const deckCur = $("#deckCur");
  const deckDur = $("#deckDur");
  const deckTitle = $("#deckTitle");

  function resetDeckUI() {
    deckIcPlay.classList.remove("hidden");
    deckIcPause.classList.add("hidden");
    deckWave.classList.remove("playing");
  }

  function loadDeckAudio(url, title) {
    stopActiveAudio();
    if (deckAudio) {
      deckAudio.pause();
      deckAudio = null;
    }
    deckFill.style.width = "0%";
    deckCur.textContent = "0:00";
    deckDur.textContent = "0:00";
    resetDeckUI();

    if (!url) {
      deckTitle.textContent = "Chưa chọn âm thanh";
      deckPlayBtn.disabled = true;
      $("#btnSearch").disabled = true;
      return;
    }

    deckTitle.textContent = title || "Âm thanh truy vấn";
    deckPlayBtn.disabled = false;
    $("#btnSearch").disabled = false;

    const audio = new Audio(url);
    audio.preload = "metadata";
    audio.addEventListener("loadedmetadata", () => {
      deckDur.textContent = fmtTime(audio.duration);
    });
    audio.addEventListener("timeupdate", () => {
      if (audio.duration > 0) {
        deckFill.style.width = `${(audio.currentTime / audio.duration) * 100}%`;
        deckCur.textContent = fmtTime(audio.currentTime);
      }
    });
    audio.addEventListener("ended", () => {
      resetDeckUI();
      deckFill.style.width = "0%";
      deckCur.textContent = "0:00";
      if (activeAudio === audio) {
        activeAudio = null;
        activeResetFn = null;
      }
    });
    deckAudio = audio;
  }

  deckPlayBtn.addEventListener("click", () => {
    if (!deckAudio) return;
    if (!deckAudio.paused) {
      deckAudio.pause();
      resetDeckUI();
      activeAudio = null;
      activeResetFn = null;
      return;
    }
    stopActiveAudio();
    deckAudio.play().catch(() => {});
    deckIcPlay.classList.add("hidden");
    deckIcPause.classList.remove("hidden");
    deckWave.classList.add("playing");
    activeAudio = deckAudio;
    activeResetFn = resetDeckUI;
  });

  deckTrack.addEventListener("click", (e) => {
    if (!deckAudio || !deckAudio.duration) return;
    const rect = deckTrack.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    deckAudio.currentTime = ratio * deckAudio.duration;
  });

  // ==================== Mode Switch (Tải tệp / Mẫu có sẵn) ====================
  $$(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const m = btn.dataset.mode;
      state.mode = m;
      $$(".mode-btn").forEach((b) => b.classList.toggle("active", b === btn));
      $("#panelUpload").classList.toggle("hidden", m !== "upload");
      $("#panelSample").classList.toggle("hidden", m !== "sample");

      if (m === "upload") {
        if (state.selectedFileUrl) {
          loadDeckAudio(state.selectedFileUrl, cleanViName(state.selectedFile.name));
        } else {
          loadDeckAudio(null, "");
        }
      } else {
        if (state.selectedBird) {
          loadDeckAudio(`/api/audio/${state.selectedBird.recording_id}`, state.selectedBird.name);
        } else {
          loadDeckAudio(null, "");
        }
      }
    });
  });

  // ==================== File Upload Dropzone ====================
  const dropZone = $("#dropZone");
  const fileInput = $("#fileInput");
  const fileChip = $("#fileChip");
  const fileChipName = $("#fileChipName");

  function setUploadedFile(file) {
    if (!file) return;
    if (state.selectedFileUrl) URL.revokeObjectURL(state.selectedFileUrl);
    state.selectedFile = file;
    state.selectedFileUrl = URL.createObjectURL(file);
    fileChipName.textContent = cleanViName(file.name);
    fileChip.classList.remove("hidden");
    loadDeckAudio(state.selectedFileUrl, cleanViName(file.name));
    $("#searchError").classList.add("hidden");
  }

  dropZone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", (e) => {
    if (e.target.files && e.target.files[0]) setUploadedFile(e.target.files[0]);
  });
  dropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropZone.classList.add("dragover");
  });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    if (e.dataTransfer.files && e.dataTransfer.files[0]) setUploadedFile(e.dataTransfer.files[0]);
  });
  $("#btnClearFile").addEventListener("click", () => {
    if (state.selectedFileUrl) URL.revokeObjectURL(state.selectedFileUrl);
    state.selectedFile = null;
    state.selectedFileUrl = null;
    fileInput.value = "";
    fileChip.classList.add("hidden");
    loadDeckAudio(null, "");
  });

  // ==================== Sample Bird Picker (500 loài tiếng Việt) ====================
  const birdListEl = $("#birdList");
  const birdFilterEl = $("#birdFilter");

  function renderBirdList(filterText = "") {
    const q = normVi(filterText.trim());
    const filtered = q
      ? state.birds.filter((b) => normVi(b.label).includes(q) || normVi(b.group).includes(q))
      : state.birds;

    if (!filtered.length) {
      birdListEl.innerHTML = `<div class="empty-inline">Không tìm thấy loài chim phù hợp.</div>`;
      return;
    }

    const frag = document.createDocumentFragment();
    filtered.slice(0, 120).forEach((b) => {
      const div = document.createElement("div");
      div.className = "bird-opt" + (state.selectedBird && state.selectedBird.recording_id === b.recording_id ? " selected" : "");
      div.innerHTML = `
        <span class="bird-opt-name">${b.label}</span>
        <span class="bird-opt-meta">
          <span class="bird-opt-grp">${b.group}</span>
          <span>${b.duration}s</span>
        </span>
      `;
      div.addEventListener("click", () => {
        state.selectedBird = b;
        $$(".bird-opt").forEach((el) => el.classList.remove("selected"));
        div.classList.add("selected");
        loadDeckAudio(`/api/audio/${b.recording_id}`, b.name);
        $("#searchError").classList.add("hidden");
      });
      frag.appendChild(div);
    });
    birdListEl.innerHTML = "";
    birdListEl.appendChild(frag);
  }

  birdFilterEl.addEventListener("input", (e) => renderBirdList(e.target.value));

  async function loadBirds() {
    const res = await fetch("/api/birds");
    const data = await res.json();
    state.birds = data.birds || [];
    if (state.birds.length) {
      state.selectedBird = state.birds[0];
    }
    renderBirdList();
  }

  // ==================== Reusable Inline Mini Audio Player ====================
  function createMiniPlayer(url) {
    const wrap = document.createElement("div");
    wrap.className = "mini-player";
    wrap.innerHTML = `
      <button class="mini-play" aria-label="Phát">
        <svg class="ic-play" width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>
        <svg class="ic-pause hidden" width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>
      </button>
      <div class="mini-track"><div class="mini-fill"></div></div>
      <span class="mini-time">0:00</span>
    `;

    const btn = wrap.querySelector(".mini-play");
    const icPlay = btn.querySelector(".ic-play");
    const icPause = btn.querySelector(".ic-pause");
    const track = wrap.querySelector(".mini-track");
    const fill = wrap.querySelector(".mini-fill");
    const timeEl = wrap.querySelector(".mini-time");
    let audio = null;

    function resetUI() {
      btn.classList.remove("playing");
      icPlay.classList.remove("hidden");
      icPause.classList.add("hidden");
    }

    function ensureAudio() {
      if (audio) return audio;
      audio = new Audio(url);
      audio.preload = "metadata";
      audio.addEventListener("loadedmetadata", () => {
        if (audio.currentTime === 0) timeEl.textContent = fmtTime(audio.duration);
      });
      audio.addEventListener("timeupdate", () => {
        if (audio.duration > 0) {
          fill.style.width = `${(audio.currentTime / audio.duration) * 100}%`;
          timeEl.textContent = fmtTime(audio.currentTime);
        }
      });
      audio.addEventListener("ended", () => {
        resetUI();
        fill.style.width = "0%";
        if (activeAudio === audio) {
          activeAudio = null;
          activeResetFn = null;
        }
      });
      return audio;
    }

    btn.addEventListener("click", () => {
      const a = ensureAudio();
      if (!a.paused) {
        a.pause();
        resetUI();
        activeAudio = null;
        activeResetFn = null;
        return;
      }
      stopActiveAudio();
      a.play().catch(() => {});
      btn.classList.add("playing");
      icPlay.classList.add("hidden");
      icPause.classList.remove("hidden");
      activeAudio = a;
      activeResetFn = resetUI;
    });

    track.addEventListener("click", (e) => {
      const a = ensureAudio();
      if (!a.duration) return;
      const rect = track.getBoundingClientRect();
      const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
      a.currentTime = ratio * a.duration;
    });

    return wrap;
  }

  // ==================== Search Action ====================
  const btnSearch = $("#btnSearch");
  btnSearch.addEventListener("click", async () => {
    const errEl = $("#searchError");
    errEl.classList.add("hidden");

    const fd = new FormData();
    fd.append("metric", $("#optMetric").value);
    fd.append("top_k", $("#optTopK").value);
    fd.append("save_to_db", $("#optSave").checked ? "true" : "false");

    if (state.mode === "upload") {
      if (!state.selectedFile) return;
      fd.append("file", state.selectedFile);
    } else {
      if (!state.selectedBird) return;
      fd.append("recording_id", String(state.selectedBird.recording_id));
      fd.append("exclude_self", $("#optExcludeSelf").checked ? "true" : "false");
    }

    btnSearch.disabled = true;
    btnSearch.querySelector(".btn-text").textContent = "Đang tìm...";
    btnSearch.querySelector(".spinner").classList.remove("hidden");

    try {
      const res = await fetch("/api/search", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Tìm kiếm thất bại");
      state.lastResponse = data;
      state.historyLoaded = false;
      state.statsLoaded = false;
      renderSearchResults(data);
      renderFeaturesTab(data);
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    } finally {
      btnSearch.disabled = false;
      btnSearch.querySelector(".btn-text").textContent = "Tìm kiếm";
      btnSearch.querySelector(".spinner").classList.add("hidden");
    }
  });

  function renderSearchResults(data) {
    stopActiveAudio();
    $("#resultsWrap").classList.remove("hidden");

    const warnEl = $("#warningBanner");
    if (data.warnings && data.warnings.length) {
      warnEl.textContent = data.warnings.join(" ");
      warnEl.classList.remove("hidden");
    } else {
      warnEl.classList.add("hidden");
    }

    $("#kpiFmt").textContent = `${data.meta.format} · ${data.meta.sr_khz} kHz`;
    $("#kpiDur").textContent = `${data.meta.duration} s`;
    $("#kpiExt").textContent = `${data.meta.extract_ms} ms`;
    $("#kpiSrch").textContent = `${data.meta.search_ms} ms`;
    $("#resultsTitle").textContent = `Top-${data.hits.length} tương đồng`;

    const list = $("#hitsList");
    list.innerHTML = "";
    const circum = 2 * Math.PI * 21;

    data.hits.forEach((h, idx) => {
      const card = document.createElement("div");
      card.className = "hit-card" + (h.rank === 1 ? " top1" : "");
      card.style.animationDelay = `${idx * 55}ms`;

      const pct = Math.max(0, Math.min(100, h.similarity));
      const offset = circum * (1 - pct / 100);

      card.innerHTML = `
        <div class="hit-main">
          <div class="rank-medal">#${h.rank}</div>
          <div style="min-width:0">
            <div class="hit-title">${h.name}</div>
            <div class="hit-tags">
              <span class="tag tag-g1">ZCR ${Math.round(h.pct_g1)}%</span>
              <span class="tag tag-g2">Phổ ${Math.round(h.pct_g2)}%</span>
              <span class="tag tag-g3">MFCC ${Math.round(h.pct_g3)}%</span>
            </div>
          </div>
        </div>
        <div class="match-meter">
          <div class="ring-wrap">
            <svg class="ring-svg" viewBox="0 0 52 52">
              <circle class="ring-bg" cx="26" cy="26" r="21"></circle>
              <circle class="ring-fg" cx="26" cy="26" r="21"
                stroke-dasharray="${circum.toFixed(2)}"
                stroke-dashoffset="${offset.toFixed(2)}"></circle>
            </svg>
            <span class="ring-pct">${pct.toFixed(0)}%</span>
          </div>
          <div class="match-d">
            <span class="match-d-lbl">Khoảng cách</span>
            <span class="match-d-val">${h.distance.toFixed(4)}</span>
          </div>
        </div>
        <div class="player-slot"></div>
        <div>
          <button class="btn-spec" title="So sánh phổ Spectrogram">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M2 12h2l3-7 4 14 4-10 3 5h4"/>
            </svg>
            Phổ
          </button>
        </div>
      `;

      card.querySelector(".player-slot").appendChild(createMiniPlayer(h.audio_url));
      card.querySelector(".btn-spec").addEventListener("click", () => {
        openSpectrogramModal(data.query_token, data.query_name, h);
      });
      list.appendChild(card);
    });
  }

  // ==================== Spectrogram Modal ====================
  function openSpectrogramModal(queryToken, queryName, hit) {
    const modal = $("#specModal");
    $("#specModalTitle").textContent = `${queryName}  ↔  #${hit.rank} ${hit.name}`;

    const qImg = $("#specQueryImg");
    const hImg = $("#specHitImg");
    const qLoad = $("#specQueryLoader");
    const hLoad = $("#specHitLoader");

    qImg.classList.add("hidden");
    hImg.classList.add("hidden");
    qLoad.classList.remove("hidden");
    hLoad.classList.remove("hidden");

    qImg.onload = () => { qLoad.classList.add("hidden"); qImg.classList.remove("hidden"); };
    hImg.onload = () => { hLoad.classList.add("hidden"); hImg.classList.remove("hidden"); };

    qImg.src = `/api/spectrogram/query/${queryToken}?t=${Date.now()}`;
    hImg.src = `/api/spectrogram/hit/${hit.recording_id}?rank=${hit.rank}&t=${Date.now()}`;

    modal.classList.remove("hidden");
  }

  $$("[data-close]").forEach((el) => {
    el.addEventListener("click", () => {
      $(`#${el.dataset.close}`).classList.add("hidden");
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      $("#specModal").classList.add("hidden");
      $("#imgModal").classList.add("hidden");
    }
  });

  // ==================== Tab 2: Features ====================
  function renderFeaturesTab(data) {
    $("#featEmpty").classList.add("hidden");
    $("#featContent").classList.remove("hidden");

    const barsEl = $("#groupBars");
    barsEl.innerHTML = data.hits
      .map(
        (h) => `
        <div class="gbar-row">
          <div class="gbar-label">#${h.rank} ${h.name}</div>
          <div class="gbar-track">
            <div class="gbar-seg gbar-g1" style="width:${h.pct_g1}%">${h.pct_g1 >= 10 ? Math.round(h.pct_g1) + "%" : ""}</div>
            <div class="gbar-seg gbar-g2" style="width:${h.pct_g2}%">${h.pct_g2 >= 10 ? Math.round(h.pct_g2) + "%" : ""}</div>
            <div class="gbar-seg gbar-g3" style="width:${h.pct_g3}%">${h.pct_g3 >= 10 ? Math.round(h.pct_g3) + "%" : ""}</div>
          </div>
        </div>`
      )
      .join("");

    renderFeatureTable();
  }

  function renderFeatureTable() {
    if (!state.lastResponse) return;
    const grp = state.activeFeatureGroup;
    const rows = state.lastResponse.intermediate.filter((r) => grp === "ALL" || r.group === grp);
    $("#featTableBody").innerHTML = rows
      .map(
        (r) => `
        <tr>
          <td>${r.dim}</td>
          <td><strong>${r.name}</strong></td>
          <td>${r.group}</td>
          <td class="num">${r.raw}</td>
          <td class="num">${r.median}</td>
          <td class="num">${r.iqr}</td>
          <td class="num"><strong>${r.z}</strong></td>
          <td class="center"><span class="badge-used ${r.used ? "badge-yes" : "badge-no"}">${r.used ? "Có" : "Loại"}</span></td>
        </tr>`
      )
      .join("");
  }

  $$("#featFilters .pill-filter").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeFeatureGroup = btn.dataset.grp;
      $$("#featFilters .pill-filter").forEach((b) => b.classList.toggle("active", b === btn));
      renderFeatureTable();
    });
  });

  // ==================== Tab 3: History ====================
  async function loadHistory() {
    const res = await fetch("/api/history");
    const data = await res.json();
    const listEl = $("#historySessions");
    const sessions = data.sessions || [];
    if (!sessions.length) {
      listEl.innerHTML = `<div class="empty-inline">Chưa có lịch sử tìm kiếm.</div>`;
      return;
    }

    listEl.innerHTML = "";
    sessions.forEach((s, idx) => {
      const el = document.createElement("div");
      el.className = "session-item";
      el.innerHTML = `
        <div class="session-top">
          <span class="session-name">${s.query_name}</span>
          <span class="session-id">#${s.session_id}</span>
        </div>
        <div class="session-meta">
          <span>${s.metric}</span>
          <span>${s.duration_ms} ms</span>
          <span>${s.executed_at}</span>
        </div>
      `;
      el.addEventListener("click", () => {
        $$(".session-item").forEach((i) => i.classList.remove("active"));
        el.classList.add("active");
        loadHistoryDetail(s);
      });
      listEl.appendChild(el);
      if (idx === 0) el.click();
    });
    state.historyLoaded = true;
  }

  async function loadHistoryDetail(session) {
    $("#historyDetailTitle").textContent = `Phiên #${session.session_id} · ${session.query_name}`;
    const box = $("#historyDetail");
    box.innerHTML = `<div class="empty-inline">Đang tải...</div>`;
    const res = await fetch(`/api/history/${session.session_id}`);
    const data = await res.json();
    box.innerHTML = "";
    (data.hits || []).forEach((h) => {
      const row = document.createElement("div");
      row.className = "h-row";
      row.innerHTML = `
        <div class="h-rank">#${h.rank}</div>
        <div class="h-name">${h.name}</div>
        <div class="h-score">${h.similarity}%<span>d = ${h.distance.toFixed(4)}</span></div>
        <div class="h-player"></div>
      `;
      row.querySelector(".h-player").appendChild(createMiniPlayer(h.audio_url));
      box.appendChild(row);
    });
  }

  // ==================== Tab 4: Stats ====================
  function renderSimpleBars(container, items) {
    const max = Math.max(1, ...items.map((i) => i.count));
    container.innerHTML = items
      .map(
        (i) => `
        <div class="b-row">
          <span class="b-lbl">${i.label}</span>
          <div class="b-track"><div class="b-fill" style="width:${(i.count / max) * 100}%"></div></div>
          <span class="b-val">${i.count}</span>
        </div>`
      )
      .join("");
  }

  async function loadStats() {
    if (state.statsLoaded) return;
    const res = await fetch("/api/stats");
    const data = await res.json();
    $("#stSpecies").textContent = data.kpis.species;
    $("#stGroups").textContent = data.kpis.groups;
    $("#stVectors").textContent = data.kpis.vectors;
    $("#stSessions").textContent = data.kpis.sessions;

    renderSimpleBars($("#stTopGroups"), data.top_groups || []);
    renderSimpleBars($("#stFormats"), data.formats || []);

    const grid = $("#stChartsGrid");
    grid.innerHTML = "";
    (data.charts || []).forEach((c) => {
      const card = document.createElement("div");
      card.className = "chart-card";
      card.innerHTML = `<h4>${c.title}</h4><img src="${c.url}" alt="${c.title}" />`;
      card.addEventListener("click", () => {
        $("#imgModalTitle").textContent = c.title;
        $("#imgModalSrc").src = c.url;
        $("#imgModal").classList.remove("hidden");
      });
      grid.appendChild(card);
    });
    state.statsLoaded = true;
  }

  // Init
  loadBirds();
})();
