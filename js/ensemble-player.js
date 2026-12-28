// Shared Flute Quartet Practice Player + SVG Score Viewer (with auto page-turn)
(function () {
  const esc = (s) => String(s || '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  function fmtTime(sec) {
    const s = Math.max(0, Math.floor(sec));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }

  window.initEnsemblePage = function (songId) {
    const song = (window.OTOTOKI_ENSEMBLES || []).find((x) => x.id === songId);
    if (!song) return;

    let audioCtx = null;
    let buffers = null;
    let sources = [];
    let gains = [];
    const muted = [false, false, false, false];
    let speed = 1.0;
    let isPlaying = false;
    let startCtxTime = 0;
    let startOffset = 0;
    let durationSec = Math.round((song.measures * song.beats * 60) / song.tempo);
    let rafId = null;

    let curPage = 1;
    let showAllPages = false;
    let autoTurn = true;

    const root = document.getElementById('ensemble-app');
    root.innerHTML = `
      <section class="ep-card" aria-label="練習プレイヤー">
        <div class="ep-header">
          <div>
            <div class="ep-badges">
              <span class="ep-badge">${esc(song.instrumentation)}</span>
              <span class="ep-badge">調性: ${esc(song.keys)}</span>
              <span class="ep-badge">${esc(song.time)}拍子 / ♪=${song.tempo}</span>
              <span class="ep-badge">${song.measures}小節（${esc(song.durationLabel)}）</span>
            </div>
            <div class="ep-live" id="ep-status">待機中 — 1/${song.measures}小節目 ｜ ${esc(song.sections[0].label)} ｜ ${esc(song.sections[0].key)} ｜ ♪=${song.tempo}</div>
          </div>
          <div class="ep-downloads">
            <a class="ep-dl ep-dl-pdf" href="${esc(song.pdf)}" target="_blank" rel="noopener">総譜 PDF</a>
            <a class="ep-dl ep-dl-xml" href="${esc(song.xml)}" download>MusicXML</a>
            <a class="ep-dl ep-dl-mp3" href="${esc(song.mixAudio)}" download>完成音源 MP3</a>
          </div>
        </div>

        <div class="ep-transport-row">
          <div class="ep-main-btns">
            <button type="button" class="ep-play-btn" id="ep-play-btn">▶ 再生</button>
            <button type="button" class="ep-stop-btn" id="ep-stop-btn">■ 停止</button>
          </div>
          <div class="ep-speed-group" role="group" aria-label="テンポ調整">
            <span class="ep-label">テンポ:</span>
            ${[0.6, 0.75, 0.9, 1.0, 1.15].map((spd) => `
              <button type="button" class="ep-spd-btn ${spd === 1.0 ? 'active' : ''}" data-spd="${spd}">${spd}x</button>
            `).join('')}
          </div>
        </div>

        <div class="ep-seek-row">
          <input type="range" min="0" max="1000" value="0" class="ep-seek" id="ep-seek" aria-label="再生位置">
          <span class="ep-time" id="ep-time">0:00 / ${fmtTime(durationSec)}</span>
        </div>

        <div class="ep-parts-grid">
          ${song.stems.map((st, idx) => `
            <div class="ep-part" id="ep-part-${idx}">
              <div class="ep-part-name">${esc(st.label)}</div>
              <div class="ep-part-actions">
                <button type="button" class="ep-part-btn is-on" id="ep-mute-${idx}">鳴らす (ON)</button>
                <button type="button" class="ep-solo-btn" data-idx="${idx}">Solo</button>
              </div>
            </div>
          `).join('')}
        </div>

        <div class="ep-presets">
          <span class="ep-label">一人練習プリセット:</span>
          <button type="button" class="ep-pre-btn" data-pre="all">全パート ON</button>
          <button type="button" class="ep-pre-btn" data-pre="0">Fl.1 を吹く（Fl.1 ミュート）</button>
          <button type="button" class="ep-pre-btn" data-pre="1">Fl.2 を吹く（Fl.2 ミュート）</button>
          <button type="button" class="ep-pre-btn" data-pre="2">Alto を吹く（Alto ミュート）</button>
          <button type="button" class="ep-pre-btn" data-pre="3">Bass を吹く（Bass ミュート）</button>
        </div>
      </section>

      <section class="ep-score-card" aria-label="楽譜ビューアー">
        <div class="ep-score-bar">
          <div class="ep-score-nav">
            <button type="button" class="ep-pg-btn" id="ep-prev-pg">◀ 前のページ</button>
            <span class="ep-pg-info" id="ep-pg-info">1 / ${song.pages.length} ページ</span>
            <button type="button" class="ep-pg-btn" id="ep-next-pg">次のページ ▶</button>
          </div>
          <div class="ep-score-opts">
            <button type="button" class="ep-opt-btn active" id="ep-autoturn-btn">自動譜めくり ON</button>
            <button type="button" class="ep-opt-btn" id="ep-allpages-btn">全ページ一覧</button>
          </div>
        </div>
        <div class="ep-score-stage" id="ep-score-stage"></div>
      </section>

      <section class="ep-notes-grid" aria-label="アレンジ解説と練習ヒント">
        <div class="ep-note-box">
          <h3>アレンジの構成・聴きどころ</h3>
          <p>${esc(song.arrangementNote)}</p>
        </div>
        <div class="ep-note-box">
          <h3>パート練習のヒント</h3>
          <p>${esc(song.practiceTip)}</p>
        </div>
      </section>
    `;

    function ensureCtx() {
      if (!audioCtx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        audioCtx = new AC();
      }
      if (audioCtx.state === 'suspended') audioCtx.resume();
    }

    async function loadStems() {
      ensureCtx();
      if (buffers) return buffers;
      document.getElementById('ep-status').textContent = '実音フルート音源を読み込み中...';
      buffers = await Promise.all(song.stems.map(async (st) => {
        const res = await fetch(st.url + '?v=20261228c');
        const arr = await res.arrayBuffer();
        return await audioCtx.decodeAudioData(arr);
      }));
      durationSec = buffers[0].duration;
      return buffers;
    }

    function stopSourcesOnly() {
      sources.forEach((s) => { try { s.stop(); } catch (e) {} });
      sources = [];
      gains = [];
      if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    }

    function currentPosition() {
      if (!isPlaying || !audioCtx) return startOffset;
      return Math.min(durationSec, startOffset + (audioCtx.currentTime - startCtxTime) * speed);
    }

    function renderScorePages() {
      const stage = document.getElementById('ep-score-stage');
      if (showAllPages) {
        stage.innerHTML = song.pages.map((p, i) => `
          <div class="ep-page-wrap">
            <div class="ep-page-caption">Page ${i + 1} / ${song.pages.length}（${p.startBar}〜${p.endBar}小節）</div>
            <img src="${esc(p.img)}" alt="${esc(song.title)} ${i + 1}ページ" class="ep-page-img">
          </div>
        `).join('');
      } else {
        const p = song.pages[curPage - 1];
        stage.innerHTML = `
          <div class="ep-page-wrap">
            <img src="${esc(p.img)}" alt="${esc(song.title)} ${curPage}ページ" class="ep-page-img">
          </div>
        `;
      }
      document.getElementById('ep-pg-info').textContent = `${curPage} / ${song.pages.length} ページ`;
      document.getElementById('ep-prev-pg').disabled = showAllPages || curPage <= 1;
      document.getElementById('ep-next-pg').disabled = showAllPages || curPage >= song.pages.length;
    }

    function tickUI() {
      const pos = currentPosition();
      const ratio = durationSec > 0 ? Math.min(1, pos / durationSec) : 0;
      document.getElementById('ep-seek').value = Math.round(ratio * 1000);
      document.getElementById('ep-time').textContent = `${fmtTime(pos / speed)} / ${fmtTime(durationSec / speed)}`;

      const secPerBar = (song.beats * 60) / song.tempo;
      const bar = Math.min(song.measures, Math.max(1, Math.floor(pos / secPerBar) + 1));
      let secInfo = song.sections[0];
      for (const s of song.sections) {
        if (bar >= s.start) secInfo = s;
      }
      const bpm = Math.round(song.tempo * speed);
      document.getElementById('ep-status').textContent =
        `${isPlaying ? '再生中' : '一時停止'} — ${bar}/${song.measures}小節目 ｜ ${secInfo.label} ｜ ${secInfo.key} ｜ ♪=${bpm}`;

      if (autoTurn && !showAllPages && isPlaying) {
        const pageIdx = song.pages.findIndex((p) => bar >= p.startBar && bar <= p.endBar);
        if (pageIdx >= 0 && pageIdx + 1 !== curPage) {
          curPage = pageIdx + 1;
          renderScorePages();
        }
      }

      if (isPlaying) rafId = requestAnimationFrame(tickUI);
    }

    function updatePlayBtn() {
      const b = document.getElementById('ep-play-btn');
      b.textContent = isPlaying ? '❚❚ 一時停止' : '▶ 再生';
      b.classList.toggle('playing', isPlaying);
    }

    function startFromOffset(offsetSec) {
      stopSourcesOnly();
      if (!buffers) return;
      ensureCtx();
      durationSec = buffers[0].duration;
      const clamped = Math.max(0, Math.min(offsetSec, Math.max(0, durationSec - 0.05)));
      startOffset = clamped;
      startCtxTime = audioCtx.currentTime;

      sources = buffers.map((buf, idx) => {
        const src = audioCtx.createBufferSource();
        src.buffer = buf;
        src.playbackRate.value = speed;
        const g = audioCtx.createGain();
        g.gain.value = muted[idx] ? 0 : 1;
        src.connect(g);
        g.connect(audioCtx.destination);
        src.start(0, clamped);
        gains.push(g);
        return src;
      });

      sources[0].onended = () => {
        if (isPlaying && currentPosition() >= durationSec - 0.25) stopPlayback();
      };

      isPlaying = true;
      updatePlayBtn();
      tickUI();
    }

    function stopPlayback() {
      isPlaying = false;
      startOffset = 0;
      stopSourcesOnly();
      updatePlayBtn();
      tickUI();
    }

    function syncMuteUI() {
      muted.forEach((m, idx) => {
        const box = document.getElementById(`ep-part-${idx}`);
        const btn = document.getElementById(`ep-mute-${idx}`);
        box.classList.toggle('is-muted', m);
        btn.classList.toggle('is-on', !m);
        btn.classList.toggle('is-muted', m);
        btn.textContent = m ? 'ミュート中' : '鳴らす (ON)';
        if (gains[idx] && audioCtx) {
          gains[idx].gain.setValueAtTime(m ? 0 : 1, audioCtx.currentTime);
        }
      });
    }

    document.getElementById('ep-play-btn').addEventListener('click', async () => {
      if (isPlaying) {
        startOffset = currentPosition();
        isPlaying = false;
        stopSourcesOnly();
        updatePlayBtn();
        tickUI();
      } else {
        await loadStems();
        startFromOffset(startOffset);
      }
    });

    document.getElementById('ep-stop-btn').addEventListener('click', stopPlayback);

    document.querySelectorAll('.ep-spd-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const spd = Number(btn.dataset.spd);
        if (isPlaying) {
          startOffset = currentPosition();
          startCtxTime = audioCtx.currentTime;
        }
        speed = spd;
        sources.forEach((s) => { try { s.playbackRate.value = spd; } catch (e) {} });
        document.querySelectorAll('.ep-spd-btn').forEach((b) => b.classList.toggle('active', Number(b.dataset.spd) === spd));
        tickUI();
      });
    });

    song.stems.forEach((_, idx) => {
      document.getElementById(`ep-mute-${idx}`).addEventListener('click', () => {
        muted[idx] = !muted[idx];
        syncMuteUI();
      });
    });

    document.querySelectorAll('.ep-solo-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.idx);
        const already = !muted[idx] && muted.filter((m, i) => i !== idx && m).length === muted.length - 1;
        for (let i = 0; i < muted.length; i++) muted[i] = already ? false : (i !== idx);
        syncMuteUI();
      });
    });

    document.querySelectorAll('.ep-pre-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const pre = btn.dataset.pre;
        for (let i = 0; i < muted.length; i++) {
          muted[i] = pre === 'all' ? false : (i === Number(pre));
        }
        syncMuteUI();
      });
    });

    document.getElementById('ep-seek').addEventListener('input', async (e) => {
      const ratio = Number(e.target.value) / 1000;
      await loadStems();
      const target = ratio * durationSec;
      if (isPlaying) startFromOffset(target);
      else { startOffset = target; tickUI(); }
    });

    document.getElementById('ep-prev-pg').addEventListener('click', () => {
      if (curPage > 1) { curPage--; renderScorePages(); }
    });
    document.getElementById('ep-next-pg').addEventListener('click', () => {
      if (curPage < song.pages.length) { curPage++; renderScorePages(); }
    });
    document.getElementById('ep-autoturn-btn').addEventListener('click', (e) => {
      autoTurn = !autoTurn;
      e.target.classList.toggle('active', autoTurn);
      e.target.textContent = autoTurn ? '自動譜めくり ON' : '自動譜めくり OFF';
    });
    document.getElementById('ep-allpages-btn').addEventListener('click', (e) => {
      showAllPages = !showAllPages;
      e.target.classList.toggle('active', showAllPages);
      e.target.textContent = showAllPages ? '1ページずつ表示' : '全ページ一覧';
      renderScorePages();
    });

    renderScorePages();
  };
})();
