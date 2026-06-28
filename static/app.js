const form = document.getElementById("search-form");
const wordInput = document.getElementById("word-input");
const submitBtn = document.getElementById("submit-btn");
const statusEl = document.getElementById("status");
const resultEl = document.getElementById("result");
const tooltip = document.getElementById("tooltip");
const libraryCountEl = document.getElementById("library-count");
const letterTabsEl = document.getElementById("letter-tabs");
const libraryListEl = document.getElementById("library-list");

let currentLetter = "all";
let activeWord = "";
let highlightWord = "";
let libraryPollTimer = null;

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/** 将英文单词包装为可悬浮显示中文释义的 span */
function tip(word, cn, en = "") {
  if (!word) return "";
  const cnAttr = esc(cn || "暂无释义");
  const enAttr = esc(en || "");
  return `<span class="word-tip" data-cn="${cnAttr}" data-en="${enAttr}">${esc(word)}</span>`;
}

function setStatus(msg, type = "") {
  statusEl.textContent = msg;
  statusEl.className = "status" + (type ? ` ${type}` : "");
}

function bindTooltips(container) {
  container.querySelectorAll(".word-tip").forEach((el) => {
    el.addEventListener("mouseenter", showTooltip);
    el.addEventListener("mousemove", moveTooltip);
    el.addEventListener("mouseleave", hideTooltip);
  });
}

function showTooltip(e) {
  const el = e.currentTarget;
  const cn = el.dataset.cn || "";
  const en = el.dataset.en || "";
  tooltip.innerHTML = esc(cn) + (en ? `<div class="tip-en">${esc(en)}</div>` : "");
  tooltip.hidden = false;
  moveTooltip(e);
}

function moveTooltip(e) {
  tooltip.style.left = `${e.clientX}px`;
  tooltip.style.top = `${e.clientY}px`;
}

function hideTooltip() {
  tooltip.hidden = true;
}

function renderWordCard(item, type = "ielts") {
  const wordKey = String(item.word || "").toLowerCase();
  const hl = highlightWord && wordKey === highlightWord ? " highlight-match" : "";
  const badge =
    type === "similar"
      ? `<span class="badge badge-similar">${esc(item.similarity_type || "形近")}</span>`
      : `<span class="badge badge-ielts">IELTS</span>`;

  const extra =
    type === "similar"
      ? `
        <p><strong>相似点：</strong>${esc(item.similarity_detail)}</p>
        <p><strong>区别：</strong>${esc(item.difference)}</p>
        <p><strong>防混淆：</strong>${esc(item.confusion_tip)}</p>`
      : `
        <p><strong>构词：</strong>${esc(item.root_connection)}</p>
        <p><strong>雅思：</strong>${esc(item.ielts_relevance)}</p>`;

  const colls = (item.collocations || []).length
    ? `<div class="collocation-list">搭配：${(item.collocations || []).map((c) => tip(c, item.meaning_cn)).join(", ")}</div>`
    : "";

  const syns = (item.synonyms || []).length
    ? `<div class="tag-row">${(item.synonyms || []).map((s) => `<span class="mini-tag">${tip(s, "近义词")}</span>`).join("")}</div>`
    : "";

  return `
    <div class="word-card${hl}" data-word-key="${esc(wordKey)}">
      <div class="word-card-header">
        ${tip(item.word, item.meaning_cn, item.meaning_en)}
        <span class="word-card-title">${esc(item.phonetic || "")}</span>
        <span class="pos">${esc(item.part_of_speech || "")}</span>
        ${badge}
      </div>
      <div class="word-card-body">
        <p>${esc(item.meaning_cn)}</p>
        ${extra}
        <p><strong>例句：</strong>${esc(item.example_sentence)}</p>
        <p><strong>翻译：</strong>${esc(item.example_translation)}</p>
        ${colls}${syns}
      </div>
    </div>`;
}

function render(data, options = {}) {
  if (options.highlight) highlightWord = String(options.highlight).toLowerCase();
  const roots = data.roots || [];
  const similar = data.similar_words || [];
  const mainKey = String(data.input_word || "").toLowerCase();
  const mainHl = highlightWord && mainKey === highlightWord ? " highlight-match" : "";

  let rootsHtml = "";
  for (const root of roots) {
    const prefixes = (root.prefixes || [])
      .map((p) => `<span class="ps-item">${tip(p.form, p.meaning_cn)} = ${esc(p.meaning_cn)}</span>`)
      .join("");
    const suffixes = (root.suffixes || [])
      .map((s) => `<span class="ps-item">${tip(s.form, s.meaning_cn)} = ${esc(s.meaning_cn)}</span>`)
      .join("");

    const ieltsCards = (root.ielts_words || []).map((w) => renderWordCard(w, "ielts")).join("");

    rootsHtml += `
      <div class="card root-block">
        <h2><span class="badge badge-root">词根</span> ${tip(root.root, root.root_meaning_cn, root.root_meaning_en)}</h2>
        <div class="meta-grid">
          <div class="meta-item"><strong>来源：</strong>${esc(root.origin_language)}</div>
          <div class="meta-item"><strong>本义：</strong>${esc(root.root_meaning_cn)} (${esc(root.root_meaning_en)})</div>
          <div class="meta-item"><strong>构词：</strong>${esc(root.in_input_word)}</div>
        </div>
        ${prefixes ? `<div class="prefix-suffix">${prefixes}</div>` : ""}
        ${suffixes ? `<div class="prefix-suffix">${suffixes}</div>` : ""}
        <h2 style="margin-top:1rem;font-size:1rem;"><span class="badge badge-ielts">雅思词汇</span> 含此词根 (${(root.ielts_words || []).length})</h2>
        <div class="grid-2">${ieltsCards}</div>
      </div>`;
  }

  const similarHtml = similar.length
    ? `
      <div class="card" id="section-similar">
        <h2><span class="badge badge-similar">形近词</span> 易混词分析 (${similar.length})</h2>
        <div class="grid-2">${similar.map((w) => renderWordCard(w, "similar")).join("")}</div>
      </div>`
    : "";

  const family = (data.word_family || []).map((w) => tip(w, data.core_meaning_cn)).join(" · ");

  resultEl.innerHTML = `
    <div class="card${mainHl}" data-word-key="${esc(mainKey)}" id="section-main">
      <span class="badge badge-main">主词</span>
      <div class="hero-word">${tip(data.input_word, data.core_meaning_cn, data.core_meaning_en)}</div>
      <div class="meta-grid">
        <div class="meta-item"><strong>音标：</strong>${esc(data.phonetic)}</div>
        <div class="meta-item"><strong>词性：</strong>${esc(data.part_of_speech)}</div>
        <div class="meta-item"><strong>释义：</strong>${esc(data.core_meaning_cn)}</div>
      </div>
      ${family ? `<p style="margin-top:0.75rem;color:var(--muted);font-size:0.9rem;"><strong>词族：</strong>${family}</p>` : ""}
      <p style="margin-top:0.75rem;color:var(--muted);font-size:0.9rem;"><strong>词源：</strong>${esc(data.etymology_summary)}</p>
    </div>
    ${similarHtml}
    ${rootsHtml}
    <div class="card">
      <h2>记忆技巧</h2>
      <p style="color:var(--muted);">${esc(data.memory_tips)}</p>
    </div>
    <div class="card">
      <h2>常见易错点</h2>
      <p style="color:var(--muted);">${esc(data.common_mistakes)}</p>
    </div>`;

  resultEl.classList.remove("hidden");
  bindTooltips(resultEl);
  scrollToHighlight();
}

function scrollToHighlight() {
  if (!highlightWord) return;
  requestAnimationFrame(() => {
    const el = resultEl.querySelector(`[data-word-key="${CSS.escape(highlightWord)}"]`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  });
}

async function searchInLibrary(word) {
  const resp = await fetch(`/api/search?word=${encodeURIComponent(word)}&_=${Date.now()}`);
  if (!resp.ok) return null;
  return resp.json();
}

async function submitWord(word, force = false) {
  if (!force) {
    setStatus("正在检索单词库…", "loading");
    try {
      const hit = await searchInLibrary(word);
      if (hit && hit.found) {
        await loadSaved(hit.owner_word, {
          highlight: word,
          statusMsg: hit.message,
          fromCache: true,
        });
        return;
      }
    } catch {
      /* 检索失败则继续分析 */
    }
  }
  await analyze(word, force);
}

async function analyze(word, force = false) {
  setStatus("并行分析词根与形近词中，约 15–25 秒…", "loading");
  submitBtn.disabled = true;
  resultEl.classList.add("hidden");
  activeWord = word.toLowerCase();
  highlightWord = word.toLowerCase();

  try {
    const resp = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ word, force }),
    });
    const json = await resp.json();
    if (!resp.ok) throw new Error(json.error || "分析失败");

    if (json.from_cache && json.search) {
      render(json.data, { highlight: word });
      setStatus(json.search.message || `已跳转至「${json.data.input_word}」`);
    } else {
      render(json.data, { highlight: word });
      setStatus(`分析完成，已收录「${json.data.input_word}」`);
    }

    if (json.library) {
      libraryCountEl.textContent = json.library.total ?? 0;
      activeWord = (json.search?.owner_word || json.data.input_word || word).toLowerCase();
    }
    await loadLibrary(currentLetter);
  } catch (err) {
    setStatus(err.message, "error");
  } finally {
    submitBtn.disabled = false;
  }
}

function readBootstrap() {
  const el = document.getElementById("library-bootstrap");
  if (!el) return null;
  try {
    return JSON.parse(el.textContent);
  } catch {
    return null;
  }
}

function applyLibraryData(json) {
  if (!json) return;
  libraryCountEl.textContent = json.total ?? 0;
  renderLetterTabs(json.letters || []);
  const letter = json.letter || currentLetter;
  if (letter === "all" && json.groups) {
    renderLibraryList(Object.values(json.groups).flat(), json.groups);
  } else if (json.words) {
    renderLibraryList(json.words, null);
  } else if (json.groups) {
    renderLibraryList(Object.values(json.groups).flat(), json.groups);
  }
}

function showLibraryError(msg) {
  libraryListEl.innerHTML = `<p class="library-empty library-error">${esc(msg)}<br><small>请关闭旧窗口，重新运行 start_web.bat</small></p>`;
}

function renderLetterTabs(letters) {
  letterTabsEl.innerHTML = letters
    .map((item) => {
      const disabled = item.letter !== "all" && item.count === 0;
      const active = item.letter === currentLetter ? " active" : "";
      const countBadge =
        item.letter !== "all" && item.count > 0
          ? `<span class="tab-count">${item.count > 99 ? "99+" : item.count}</span>`
          : "";
      const label = item.letter === "all" ? "全部" : item.letter.toUpperCase();
      return `<button type="button" class="letter-tab${active}" data-letter="${esc(item.letter)}"${disabled ? " disabled" : ""}>${label}${countBadge}</button>`;
    })
    .join("");

  letterTabsEl.querySelectorAll(".letter-tab:not([disabled])").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentLetter = btn.dataset.letter;
      loadLibrary(currentLetter);
    });
  });
}

function renderLibraryList(words, groups) {
  if (!words.length && (!groups || !Object.keys(groups).length)) {
    libraryListEl.innerHTML = `<p class="library-empty">暂无记录，查询后会自动收录</p>`;
    return;
  }

  if (currentLetter === "all" && groups) {
    libraryListEl.innerHTML = Object.entries(groups)
      .map(([letter, items]) => {
        const title = letter === "#" ? "#" : letter.toUpperCase();
        const rows = items
          .map(
            (w) => `
          <button type="button" class="library-item${w.word === activeWord ? " active" : ""}" data-word="${esc(w.word)}">
            <div class="library-item-word">${esc(w.display_word || w.word)}</div>
            <div class="library-item-meaning">${esc(w.meaning_cn || "")}</div>
          </button>`
          )
          .join("");
        return `<div class="letter-group-title">${title}</div>${rows}`;
      })
      .join("");
  } else {
    libraryListEl.innerHTML = words
      .map(
        (w) => `
      <button type="button" class="library-item${w.word === activeWord ? " active" : ""}" data-word="${esc(w.word)}">
        <div class="library-item-word">${esc(w.display_word || w.word)}</div>
        <div class="library-item-meaning">${esc(w.meaning_cn || "")}</div>
      </button>`
      )
      .join("");
  }

  libraryListEl.querySelectorAll(".library-item").forEach((btn) => {
    btn.addEventListener("click", () => loadSaved(btn.dataset.word));
  });
}

async function loadLibrary(letter = currentLetter) {
  currentLetter = letter;
  try {
    const resp = await fetch(`/api/library?letter=${encodeURIComponent(letter)}&_=${Date.now()}`);
    if (!resp.ok) {
      if (resp.status === 404) {
        showLibraryError("单词库接口不可用（404），当前是旧版服务");
        return;
      }
      throw new Error(`HTTP ${resp.status}`);
    }
    const json = await resp.json();
    json.letter = letter;
    applyLibraryData(json);
  } catch (err) {
    console.error("单词库加载失败:", err);
    const boot = readBootstrap();
    if (boot) {
      boot.letter = letter;
      applyLibraryData(boot);
    } else {
      showLibraryError(`单词库加载失败：${err.message}`);
    }
  }
}

function startLibraryPoll() {
  if (libraryPollTimer) clearInterval(libraryPollTimer);
  libraryPollTimer = setInterval(() => loadLibrary(currentLetter), 3000);
}

async function loadSaved(word, options = {}) {
  const hl = options.highlight || word;
  highlightWord = String(hl).toLowerCase();
  setStatus(options.statusMsg || `加载 ${word}…`, "loading");
  activeWord = word.toLowerCase();
  try {
    const resp = await fetch(`/api/load?word=${encodeURIComponent(word)}`);
    const json = await resp.json();
    if (!resp.ok) throw new Error(json.error || "加载失败");
    wordInput.value = options.highlight || json.input_word || word;
    render(json, { highlight: hl });
    setStatus(options.statusMsg || `已加载：${json.input_word || word}`);
    loadLibrary(currentLetter);
  } catch (err) {
    setStatus(err.message, "error");
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const word = wordInput.value.trim();
  if (!word) {
    setStatus("请输入单词", "error");
    return;
  }
  submitWord(word);
});

const boot = readBootstrap();
if (boot) {
  boot.letter = "all";
  applyLibraryData(boot);
}
loadLibrary("all");
startLibraryPoll();
