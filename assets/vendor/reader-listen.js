/* Read this note aloud with the offline voice.
 *
 * A Listen pill sits at the foot of the reader page. It opens a small player
 * dock and reads the note currently on that page - the H1 section the reader is
 * showing - sentence by sentence. The sentence being spoken is highlighted in
 * the note itself with the CSS Custom Highlight API, so the document is never
 * rewritten and its typography is untouched.
 *
 * Speech itself is the local Kitten voice behind /api/speech; this file owns the
 * sentence model, the player, the highlight and the saved position.
 */
(function () {
  'use strict';

  // "-Loaded" so no element id can shadow the flag through named window access.
  if (window.cnlReaderListenLoaded) return;
  window.cnlReaderListenLoaded = true;

  const pill = document.getElementById('cnlListenPill');
  const dock = document.getElementById('cnlListenDock');
  if (!pill || !dock) return;

  const sectionEl = document.getElementById('cnlListenSection');
  const countEl = document.getElementById('cnlListenCount');
  const playBtn = document.getElementById('cnlListenPlay');
  const backBtn = document.getElementById('cnlListenBack');
  const fwdBtn = document.getElementById('cnlListenFwd');
  const rateEl = document.getElementById('cnlListenRate');
  const voiceEl = document.getElementById('cnlListenVoice');
  const closeBtn = document.getElementById('cnlListenClose');
  const statusEl = document.getElementById('cnlListenStatus');
  const downloadBtn = document.getElementById('cnlListenDownload');
  const barFill = document.getElementById('cnlListenBarFill');

  const audio = document.getElementById('cnlListenAudio') || new Audio();
  audio.preload = 'auto';

  const POS_KEY = 'cnlListenPositions';
  const PREF_KEY = 'cnlListenPrefs';
  const HIGHLIGHT = 'cnl-read-aloud';
  const MAX_SENTENCE = 320;
  const WORDS_SKIP = 30;
  // Synthesis runs slower than playback, so the next few sentences are asked
  // for while the current one is still being spoken.
  const PREFETCH = 3;

  let state = null;
  let voice = null;
  let voiceTimer = null;
  let prefs = readPrefs();

  function $(id) { return document.getElementById(id); }

  function readPrefs() {
    try {
      const saved = JSON.parse(localStorage.getItem(PREF_KEY) || '{}');
      return {
        rate: Number(saved.rate) || 1,
        speaker: saved.speaker == null ? 1 : Number(saved.speaker),
      };
    } catch (err) {
      return { rate: 1, speaker: 1 };
    }
  }

  function savePrefs() {
    try { localStorage.setItem(PREF_KEY, JSON.stringify(prefs)); } catch (err) { /* quota */ }
  }

  // ---- positions ------------------------------------------------------------

  function positions() {
    try { return JSON.parse(localStorage.getItem(POS_KEY) || '{}') || {}; } catch (err) { return {}; }
  }

  function docKey() {
    const name = (document.getElementById('filename') || {}).textContent || '';
    const crumb = (document.getElementById('breadcrumb') || {}).textContent || '';
    return (crumb + '|' + name).trim();
  }

  function readPosition() {
    const saved = positions()[docKey()];
    return saved && typeof saved.text === 'string' ? saved : null;
  }

  function savePosition(text) {
    try {
      const all = positions();
      all[docKey()] = { text: String(text || '').slice(0, 80), at: Date.now() };
      const keys = Object.keys(all);
      if (keys.length > 60) {
        keys.sort((a, b) => (all[b].at || 0) - (all[a].at || 0));
        keys.slice(60).forEach((key) => delete all[key]);
      }
      localStorage.setItem(POS_KEY, JSON.stringify(all));
    } catch (err) { /* storage unavailable */ }
  }

  // ---- the sentence model ---------------------------------------------------

  function textMapOf(block) {
    const nodes = [];
    let text = '';
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const parent = node.parentElement;
        if (!parent) return NodeFilter.FILTER_REJECT;
        if (parent.closest('script,style,noscript')) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      },
    });
    while (walker.nextNode()) {
      const node = walker.currentNode;
      const value = node.nodeValue || '';
      nodes.push({ node, start: text.length, end: text.length + value.length });
      text += value;
    }
    return { nodes, text };
  }

  function locate(map, offset) {
    let low = 0;
    let high = map.nodes.length - 1;
    while (low <= high) {
      const mid = (low + high) >> 1;
      const entry = map.nodes[mid];
      if (offset < entry.start) high = mid - 1;
      else if (offset > entry.end) low = mid + 1;
      else {
        return {
          node: entry.node,
          offset: Math.max(0, Math.min(entry.node.nodeValue.length, offset - entry.start)),
        };
      }
    }
    return null;
  }

  function rangeOf(map, start, end) {
    const from = locate(map, start);
    const to = locate(map, end);
    if (!from || !to) return null;
    try {
      const range = document.createRange();
      range.setStart(from.node, from.offset);
      range.setEnd(to.node, to.offset);
      return range;
    } catch (err) {
      return null;
    }
  }

  const ABBREVIATIONS = /(?:^|[\s(“"'])(?:mr|mrs|ms|dr|prof|sr|jr|st|vs|etc|e\.g|i\.e|fig|no|vol)\.$/i;

  function isAbbreviation(text, point) {
    if (text[point] !== '.') return false;
    if (point > 0 && point + 1 < text.length && /\d/.test(text[point - 1]) && /\d/.test(text[point + 1])) {
      return true;
    }
    let start = point;
    while (start > 0 && /[A-Za-z]/.test(text[start - 1])) start--;
    const word = text.slice(start, point);
    return word.length === 1 || ABBREVIATIONS.test(text.slice(Math.max(0, start - 4), point + 1));
  }

  function trimBounds(text, start, end) {
    while (start < end && /\s/.test(text[start])) start++;
    while (end > start && /\s/.test(text[end - 1])) end--;
    return [start, end];
  }

  function capBounds(text, start, end) {
    const out = [];
    let at = start;
    while (end - at > MAX_SENTENCE) {
      let cut = text.lastIndexOf(' ', at + MAX_SENTENCE);
      if (cut <= at + 40) cut = at + MAX_SENTENCE;
      out.push([at, cut]);
      at = cut;
      while (at < end && /\s/.test(text[at])) at++;
    }
    if (end > at) out.push([at, end]);
    return out;
  }

  function sentenceBounds(text) {
    const bounds = [];
    const push = (start, end) => {
      const [from, to] = trimBounds(text, start, end);
      if (to <= from) return;
      capBounds(text, from, to).forEach((pair) => bounds.push(pair));
    };

    let start = 0;
    let at = 0;
    while (at < text.length) {
      const char = text[at];
      if (char === '.' || char === '!' || char === '?') {
        let after = at + 1;
        while (after < text.length && '"\'”’)]'.includes(text[after])) after++;
        const spaced = after >= text.length || /\s/.test(text[after]);
        if (spaced && !isAbbreviation(text, at)) {
          push(start, after);
          start = after;
        }
        at = after;
        continue;
      }
      at++;
    }
    push(start, text.length);
    return bounds;
  }

  function collectSentences() {
    const root = document.querySelector('#paper .doc-root');
    if (!root) return [];
    const blocks = Array.from(root.querySelectorAll('.doc-p'));
    const sentences = [];
    let heading = '';

    for (const block of blocks) {
      if (block.closest('.cnl-section-hidden')) continue;
      // offsetParent, not getClientRects(): the first rect read of a block in a
      // note that has just been rendered comes back empty, even though the block
      // is laid out. The rects fill in on the very next read, but by then the
      // note would already be truncated to whatever had settled.
      if (!block.offsetParent) continue;

      const map = textMapOf(block);
      if (!map.text.trim()) continue;

      if (block.classList.contains('h1')) heading = map.text.trim().replace(/\s+/g, ' ');

      for (const [start, end] of sentenceBounds(map.text)) {
        const text = map.text.slice(start, end).replace(/\s+/g, ' ').trim();
        if (!text) continue;
        const range = rangeOf(map, start, end);
        if (!range) continue;
        sentences.push({ text, range, heading });
      }
    }
    return sentences;
  }

  function firstVisibleIndex(sentences) {
    const top = 96;
    for (let i = 0; i < sentences.length; i++) {
      const rects = sentences[i].range.getClientRects();
      if (rects.length && rects[0].bottom > top + 8) return i;
    }
    return 0;
  }

  function wordCount(text) {
    return (text.match(/[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*/g) || []).length;
  }

  // ---- highlight and following ---------------------------------------------

  function highlight(range) {
    if (!window.CSS || !CSS.highlights || typeof Highlight === 'undefined') return;
    try { CSS.highlights.set(HIGHLIGHT, new Highlight(range)); } catch (err) { /* unsupported range */ }
  }

  function clearHighlight() {
    if (window.CSS && CSS.highlights) CSS.highlights.delete(HIGHLIGHT);
  }

  function follow(range) {
    if (!state || Date.now() < state.holdUntil) return;
    const rects = range.getClientRects();
    if (!rects.length) return;
    const rect = rects[0];
    if (rect.top < 96 || rect.bottom > window.innerHeight - 130) {
      window.scrollBy({ top: rect.top - 140, behavior: 'smooth' });
    }
  }

  document.addEventListener('wheel', () => {
    if (state) state.holdUntil = Date.now() + 8000;
  }, { passive: true });
  document.addEventListener('touchmove', () => {
    if (state) state.holdUntil = Date.now() + 8000;
  }, { passive: true });
  document.addEventListener('pointerdown', () => {
    if (state) state.holdUntil = Date.now() + 8000;
  }, { passive: true });

  // ---- speech requests ------------------------------------------------------

  async function fetchJson(url, options) {
    const response = await fetch(url, options);
    let body = null;
    try { body = await response.json(); } catch (err) { body = null; }
    if (!response.ok) {
      throw new Error((body && body.error) || 'The offline voice did not answer.');
    }
    return body;
  }

  function clipFor(index, generation) {
    const s = state;
    if (!s) return Promise.reject(new Error('Listening stopped.'));
    const sentence = s.sentences[index];
    if (!sentence) return Promise.reject(new Error('That was the end of the note.'));
    const key = s.rate + '|' + s.speaker + '|' + sentence.text;
    if (s.clips.has(key)) return s.clips.get(key);
    const promise = fetchJson('/api/speech', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        op: 'speak',
        text: sentence.text,
        rate: s.rate,
        speaker: s.speaker,
      }),
    }).then((clip) => {
      if (!state || state !== s || state.generation !== generation) return clip;
      return clip;
    }).catch((err) => {
      s.clips.delete(key);
      throw err;
    });
    s.clips.set(key, promise);
    return promise;
  }

  async function playIndex(index) {
    const s = state;
    if (!s) return;
    if (index >= s.sentences.length) {
      stopPlayback('End of note.');
      return;
    }
    if (index < 0) index = 0;

    s.index = index;
    s.playing = true;
    const sentence = s.sentences[index];
    updateDock();
    highlight(sentence.range);
    follow(sentence.range);
    savePosition(sentence.text);
    setStatus('Preparing speech…');

    const generation = s.generation;
    let clip;
    try {
      clip = await clipFor(index, generation);
    } catch (err) {
      if (state === s && s.generation === generation) {
        s.playing = false;
        setStatus(err.message || 'That sentence could not be spoken.');
        updateDock();
      }
      return;
    }
    if (!state || state !== s || s.generation !== generation || !s.playing || s.index !== index) return;

    audio.src = clip.url;
    try {
      await audio.play();
    } catch (err) {
      if (state === s && s.generation === generation) {
        s.playing = false;
        setStatus('Press play to hear this note.');
        updateDock();
      }
      return;
    }
    if (state === s && s.generation === generation) {
      setStatus('');
      for (let ahead = 1; ahead <= PREFETCH; ahead++) {
        clipFor(index + ahead, generation).catch(() => {});
      }
    }
  }

  audio.addEventListener('ended', () => {
    if (state && state.playing) playIndex(state.index + 1);
  });

  function pausePlayback() {
    if (!state) return;
    state.playing = false;
    audio.pause();
    updateDock();
  }

  function resumePlayback() {
    const s = state;
    if (!s) return;
    if (audio.src && audio.paused && audio.currentTime > 0 && !audio.ended) {
      s.playing = true;
      updateDock();
      audio.play().catch(() => {
        s.playing = false;
        setStatus('Press play to hear this note.');
        updateDock();
      });
      return;
    }
    playIndex(s.index);
  }

  function stopPlayback(message) {
    if (!state) return;
    state.generation++;
    state.playing = false;
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    clearHighlight();
    setStatus(message || '');
    updateDock();
  }

  function skipWords(delta) {
    const s = state;
    if (!s) return;
    s.generation++;
    let index = s.index;
    if (delta > 0) {
      let covered = 0;
      index++;
      while (index < s.sentences.length - 1 && covered < delta) {
        covered += wordCount(s.sentences[index].text);
        if (covered < delta) index++;
      }
    } else {
      let covered = 0;
      index--;
      while (index > 0 && covered < -delta) {
        covered += wordCount(s.sentences[index].text);
        if (covered < -delta) index--;
      }
      index = Math.max(0, index);
    }
    playIndex(index);
  }

  // ---- dock -----------------------------------------------------------------

  function setStatus(text) {
    statusEl.textContent = text || '';
    statusEl.hidden = !text;
  }

  function updateDock() {
    if (!state) return;
    const total = state.sentences.length;
    sectionEl.textContent = state.sentences[state.index]?.heading || '';
    countEl.textContent = total ? (state.index + 1) + ' / ' + total : '';
    playBtn.textContent = state.playing ? '❚❚' : '▶';
    playBtn.setAttribute('aria-label', state.playing ? 'Pause narration' : 'Play narration');
    backBtn.disabled = state.index <= 0;
    fwdBtn.disabled = state.index >= total - 1;
    const percent = total ? Math.round(((state.index + 1) / total) * 100) : 0;
    barFill.style.width = percent + '%';
    rateEl.value = String(state.rate);
    voiceEl.value = String(state.speaker);
  }

  function renderVoice() {
    const info = voice || { installed: false, downloading: false, progress: 0, error: '', speakers: [] };
    downloadBtn.hidden = !!(info.installed || info.downloading);
    playBtn.disabled = !info.installed && !info.downloading;
    backBtn.disabled = true;
    fwdBtn.disabled = true;
    if (info.downloading) {
      setStatus('Downloading the offline voice… ' + (info.progress || 0) + '%');
    } else if (!info.installed) {
      setStatus(info.error || 'Download the offline voice once to listen.');
    } else if (!state || !state.playing) {
      setStatus('');
    }
    if (info.speakers && info.speakers.length && voiceEl.options.length !== info.speakers.length) {
      voiceEl.innerHTML = '';
      info.speakers.forEach((speaker) => {
        const option = document.createElement('option');
        option.value = String(speaker.id);
        option.textContent = speaker.label;
        voiceEl.appendChild(option);
      });
      voiceEl.value = String(prefs.speaker);
    }
  }

  async function refreshVoice() {
    try {
      voice = await fetchJson('/api/speech/status');
    } catch (err) {
      voice = { installed: false, downloading: false, progress: 0, error: err.message, speakers: [] };
    }
    renderVoice();
    return voice;
  }

  function watchVoice() {
    clearTimeout(voiceTimer);
    const check = async () => {
      if (!state) return;
      const before = voice && voice.installed;
      await refreshVoice();
      if (!state) return;
      if (voice.downloading) {
        voiceTimer = setTimeout(check, 1200);
        return;
      }
      if (voice.installed && !before) {
        setStatus('');
        startSentences();
      }
    };
    voiceTimer = setTimeout(check, 500);
  }

  async function downloadVoice() {
    downloadBtn.disabled = true;
    try {
      voice = await fetchJson('/api/speech', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ op: 'download' }),
      });
    } catch (err) {
      voice = { installed: false, downloading: false, progress: 0, error: err.message, speakers: [] };
    }
    downloadBtn.disabled = false;
    renderVoice();
    if (voice.downloading) watchVoice();
  }

  // ---- starting and stopping ------------------------------------------------

  function openDock() {
    document.body.classList.add('cnl-listening');
    dock.hidden = false;
  }

  function closeDock() {
    document.body.classList.remove('cnl-listening');
    dock.hidden = true;
  }

  function startSentences() {
    if (!state) return;
    state.sentences = collectSentences();
    state.clips = new Map();
    state.generation++;
    state.holdUntil = 0;

    if (!state.sentences.length) {
      setStatus('There is no text on this page to read.');
      playBtn.disabled = true;
      return;
    }

    const saved = readPosition();
    let start = -1;
    if (saved) {
      start = state.sentences.findIndex((s) => s.text.startsWith(saved.text.slice(0, 40)));
    }
    state.index = start >= 0 ? start : firstVisibleIndex(state.sentences);
    playIndex(state.index);
  }

  async function openListen() {
    if (state) {
      openDock();
      if (!state.playing) resumePlayback();
      return;
    }

    openDock();
    state = {
      sentences: [],
      index: 0,
      playing: false,
      rate: prefs.rate,
      speaker: prefs.speaker,
      generation: 1,
      holdUntil: 0,
      clips: new Map(),
    };
    rateEl.value = String(prefs.rate);
    setStatus('');

    await refreshVoice();
    if (!state) return;
    voiceEl.value = String(prefs.speaker);
    if (!voice.installed) {
      renderVoice();
      return;
    }
    startSentences();
  }

  function closeListen() {
    if (!state) return;
    state.generation++;
    state.playing = false;
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    clearHighlight();
    state = null;
    clearTimeout(voiceTimer);
    setStatus('');
    closeDock();
  }

  // Keyboard: Escape closes the player, space toggles play while it is open.
  document.addEventListener('keydown', (event) => {
    if (!state) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      closeListen();
      return;
    }
    const tag = (event.target && event.target.tagName) || '';
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(tag)) return;
    if (event.code === 'Space') {
      event.preventDefault();
      if (state.playing) pausePlayback();
      else resumePlayback();
    }
  });

  // A new note, a new section or leaving the reader ends the reading.
  const paper = document.getElementById('paper');
  if (paper) {
    let currentRoot = paper.querySelector('.doc-root');
    const observer = new MutationObserver(() => {
      const root = paper.querySelector('.doc-root');
      if (root === currentRoot) return;
      currentRoot = root;
      if (state) closeListen();
    });
    observer.observe(paper, { childList: true, subtree: false });
  }

  new MutationObserver(() => {
    if (state && !document.body.classList.contains('view-reader')) closeListen();
    if (state && document.body.classList.contains('cnl-pdf-open')) closeListen();
  }).observe(document.body, { attributes: true, attributeFilter: ['class'] });

  const toc = document.getElementById('toc');
  if (toc) toc.addEventListener('click', () => { if (state) closeListen(); });

  // ---- wiring ---------------------------------------------------------------
  pill.addEventListener('click', openListen);
  closeBtn.addEventListener('click', closeListen);
  downloadBtn.addEventListener('click', downloadVoice);
  playBtn.addEventListener('click', () => {
    if (!state) return;
    if (state.playing) pausePlayback();
    else resumePlayback();
  });
  backBtn.addEventListener('click', () => skipWords(-WORDS_SKIP));
  fwdBtn.addEventListener('click', () => skipWords(WORDS_SKIP));

  function applyVoiceSettings() {
    if (!state) return;
    state.generation++;
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    if (state.playing) playIndex(state.index);
  }

  rateEl.addEventListener('change', () => {
    if (!state) return;
    state.rate = Number(rateEl.value) || 1;
    prefs.rate = state.rate;
    savePrefs();
    applyVoiceSettings();
  });
  voiceEl.addEventListener('change', () => {
    if (!state) return;
    state.speaker = Number(voiceEl.value);
    prefs.speaker = state.speaker;
    savePrefs();
    applyVoiceSettings();
  });
})();
