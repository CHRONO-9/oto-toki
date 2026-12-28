// Shared Flute Quartet Practice Studio (Exact Piecewise Bar Playhead + Click-to-Seek)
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

    let viewMode = 'system';
    let curSys = 1;
    let curPage = 1;
    let autoTurn = true;
    const svgCache = {};

    const shortNames = ['Fl.1', 'Fl.2', 'Alto', 'Bass'];
    const root = document.getElementById('ensemble-app');
    root.innerHTML = `
      <section class="ep-deck" aria-label="練習プレイヤー">
        <div class="ep-row-top">
          <div class="ep-transport">
            <button type="button" class="ep-play-btn" id="ep-play-btn">▶ 再生</button>
            <button type="button" class="ep-stop-btn" id="ep-stop-btn">■ 停止</button>
            <span class="ep-live" id="ep-status">1/${song.measures}小節 ｜ ${esc(song.sections[0].label)} ｜ ${esc(song.sections[0].key)} ｜ ♪=${song.tempo}</span>
          </div>
          <div class="ep-speed-group" role="group" aria-label="テンポ調整">
            <span class="ep-label">テンポ</span>
            ${[0.6, 0.75, 0.9, 1.0, 1.15].map((spd) => `
              <button type="button" class="ep-spd-btn ${spd === 1.0 ? 'active' : ''}" data-spd="${spd}">${spd}x</button>
            `).join('')}
          </div>
        </div>

        <div class="ep-seek-row">
          <input type="range" min="0" max="1000" value="0" class="ep-seek" id="ep-seek" aria-label="再生位置">
          <span class="ep-time" id="ep-time">0:00 / ${fmtTime(durationSec)}</span>
        </div>

        <div class="ep-row-mixer">
          <div class="ep-parts-strip">
            ${song.stems.map((st, idx) => `
              <div class="ep-chip" id="ep-part-${idx}">
                <button type="button" class="ep-chip-toggle" id="ep-mute-${idx}">
                  <span>${shortNames[idx]}</span>
                  <span class="ep-chip-state" id="ep-state-${idx}">ON</span>
                </button>
                <button type="button" class="ep-solo-btn" data-idx="${idx}" title="このパートのみ聴く">Solo</button>
              </div>
            `).join('')}
          </div>
          <div class="ep-presets">
            <span class="ep-label">練習:</span>
            <button type="button" class="ep-pre-btn" data-pre="all">全ON</button>
            <button type="button" class="ep-pre-btn" data-pre="0">Fl.1抜</button>
            <button type="button" class="ep-pre-btn" data-pre="1">Fl.2抜</button>
            <button type="button" class="ep-pre-btn" data-pre="2">Alto抜</button>
            <button type="button" class="ep-pre-btn" data-pre="3">Bass抜</button>
          </div>
        </div>
      </section>

      <section class="ep-score-card" aria-label="楽譜ビューアー">
        <div class="ep-score-bar">
          <div class="ep-score-nav">
            <button type="button" class="ep-pg-btn" id="ep-prev-pg">◀ 前</button>
            <span class="ep-pg-info" id="ep-pg-info">1 / ${song.systems.length} 段</span>
            <button type="button" class="ep-pg-btn" id="ep-next-pg">次 ▶</button>
          </div>
          <div class="ep-score-opts">
            <button type="button" class="ep-opt-btn active" data-mode="system">1段ずつ流す</button>
            <button type="button" class="ep-opt-btn" data-mode="page">1ページずつ</button>
            <button type="button" class="ep-opt-btn" data-mode="all">全ページ</button>
            <button type="button" class="ep-opt-btn active" id="ep-autoturn-btn">自動追従 ON</button>
          </div>
          <div class="ep-downloads">
            <a class="ep-dl ep-dl-pdf" href="${esc(song.pdf)}" target="_blank" rel="noopener">総譜 PDF</a>
            <a class="ep-dl ep-dl-xml" href="${esc(song.xml)}" download>MusicXML</a>
            <a class="ep-dl ep-dl-mp3" href="${esc(song.mixAudio)}" download>MP3</a>
          </div>
        </div>
        <div class="ep-score-stage" id="ep-score-stage"></div>
      </section>

      <section class="ep-notes-grid" aria-label="アレンジ解説と練習ヒント">
        <div class="ep-note-box">
          <h3>アレンジの構成・聴きどころ（${esc(song.keys)}）</h3>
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
      document.getElementById('ep-status').textContent = '音源を読み込み中...';
      buffers = await Promise.all(song.stems.map(async (st) => {
        const res = await fetch(st.url + '?v=20261228f');
        const arr = await res.arrayBuffer();
        return await audioCtx.decodeAudioData(arr);
      }));
      durationSec = buffers[0].duration;
      return buffers;
    }

    async function fetchSvgDoc(url) {
      if (svgCache[url]) return svgCache[url];
      const txt = await (await fetch(url + '?v=20261228f')).text();
      const doc = new DOMParser().parseFromString(txt, 'image/svg+xml');
      const svgEl = doc.documentElement;
      svgCache[url] = svgEl;
      return svgEl;
    }

    function calcPlayheadX(sys, barFloat) {
      const xs = sys.barXs;
      const nBars = xs.length - 1;
      const localFloat = Math.max(0, Math.min(nBars, barFloat - (sys.startBar - 1)));
      const bIdx = Math.min(nBars - 1, Math.floor(localFloat));
      const frac = localFloat - bIdx;
      return xs[bIdx] + frac * (xs[bIdx + 1] - xs[bIdx]);
    }

    function buildCroppedSvg(baseSvg, sys, withPlayhead) {
      const clone = baseSvg.cloneNode(true);
      clone.setAttribute('viewBox', sys.vb.join(' '));
      clone.removeAttribute('width');
      clone.removeAttribute('height');
      clone.setAttribute('class', 'ep-sys-svg');
      if (withPlayhead) {
        const ns = 'http://www.w3.org/2000/svg';
        const line = document.createElementNS(ns, 'line');
        line.setAttribute('id', 'ep-playhead');
        const initX = sys.barXs[0];
        line.setAttribute('x1', String(initX));
        line.setAttribute('x2', String(initX));
        line.setAttribute('y1', String(sys.vb[1] + 24));
        line.setAttribute('y2', String(sys.vb[1] + sys.vb[3] - 24));
        line.setAttribute('stroke', '#0f766e');
        line.setAttribute('stroke-width', '7');
        line.setAttribute('stroke-opacity', '0.55');
        line.setAttribute('stroke-linecap', 'round');
        clone.appendChild(line);

        // Click anywhere on current system to jump playback to that exact measure/beat!
        clone.addEventListener('click', async (ev) => {
          const rect = clone.getBoundingClientRect();
          const clickSvgX = ((ev.clientX - rect.left) / rect.width) * sys.vb[2];
          const xs = sys.barXs;
          let targetBarFloat = sys.startBar - 1;
          for (let i = 0; i < xs.length - 1; i++) {
            if (clickSvgX <= xs[i + 1] || i === xs.length - 2) {
              const f = Math.max(0, Math.min(1, (clickSvgX - xs[i]) / Math.max(1, xs[i + 1] - xs[i])));
              targetBarFloat = (sys.startBar - 1) + i + f;
              break;
            }
          }
          const secPerBar = (song.beats * 60) / song.tempo;
          const targetSec = targetBarFloat * secPerBar;
          await loadStems();
          if (isPlaying) startFromOffset(targetSec);
          else { startOffset = targetSec; tickUI(); }
        });
      }
      return clone;
    }

    async function renderScoreView() {
      const stage = document.getElementById('ep-score-stage');
      const info = document.getElementById('ep-pg-info');
      const prevBtn = document.getElementById('ep-prev-pg');
      const nextBtn = document.getElementById('ep-next-pg');

      if (viewMode === 'system') {
        const sys = song.systems[curSys - 1];
        const nextSys = song.systems[curSys] || null;
        info.textContent = `${curSys} / ${song.systems.length} 段（${sys.startBar}〜${sys.endBar}小節）`;
        prevBtn.disabled = curSys <= 1;
        nextBtn.disabled = curSys >= song.systems.length;

        const baseSvg = await fetchSvgDoc(sys.img);
        const curWrap = document.createElement('div');
        curWrap.className = 'ep-sys-wrap is-current';
        curWrap.innerHTML = `<div class="ep-sys-label"><span>▶ 演奏中の段：${sys.startBar}〜${sys.endBar}小節</span><span>楽譜クリックで任意の位置から再生</span></div>`;
        curWrap.appendChild(buildCroppedSvg(baseSvg, sys, true));

        stage.innerHTML = '';
        stage.appendChild(curWrap);

        const secPerBar = (song.beats * 60) / song.tempo;
        updatePlayhead(currentPosition() / secPerBar);

        if (nextSys) {
          const nextBase = await fetchSvgDoc(nextSys.img);
          const nextWrap = document.createElement('div');
          nextWrap.className = 'ep-sys-wrap is-next';
          nextWrap.innerHTML = `<div class="ep-sys-label"><span>次の段（先読み）：${nextSys.startBar}〜${nextSys.endBar}小節</span></div>`;
          nextWrap.appendChild(buildCroppedSvg(nextBase, nextSys, false));
          stage.appendChild(nextWrap);
        }
      } else if (viewMode === 'page') {
        const p = song.pages[curPage - 1];
        info.textContent = `${curPage} / ${song.pages.length} ページ`;
        prevBtn.disabled = curPage <= 1;
        nextBtn.disabled = curPage >= song.pages.length;
        stage.innerHTML = `
          <div class="ep-page-wrap">
            <img src="${esc(p.img)}" alt="${esc(song.title)} ${curPage}ページ" class="ep-page-img">
          </div>
        `;
      } else {
        info.textContent = `全 ${song.pages.length} ページ`;
        prevBtn.disabled = true;
        nextBtn.disabled = true;
        stage.innerHTML = song.pages.map((p, i) => `
          <div class="ep-page-wrap">
            <div class="ep-page-caption">Page ${i + 1} / ${song.pages.length}（${p.startBar}〜${p.endBar}小節）</div>
            <img src="${esc(p.img)}" alt="${esc(song.title)} ${i + 1}ページ" class="ep-page-img">
          </div>
        `).join('');
      }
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

    function updatePlayhead(barFloat) {
      if (viewMode !== 'system') return;
      const sys = song.systems[curSys - 1];
      const ph = document.getElementById('ep-playhead');
      if (!sys || !ph) return;
      const x = calcPlayheadX(sys, barFloat);
      ph.setAttribute('x1', x.toFixed(1));
      ph.setAttribute('x2', x.toFixed(1));
    }

    function tickUI() {
      const pos = currentPosition();
      const ratio = durationSec > 0 ? Math.min(1, pos / durationSec) : 0;
      document.getElementById('ep-seek').value = Math.round(ratio * 1000);
      document.getElementById('ep-time').textContent = `${fmtTime(pos / speed)} / ${fmtTime(durationSec / speed)}`;

      const secPerBar = (song.beats * 60) / song.tempo;
      const barFloat = pos / secPerBar;
      const bar = Math.min(song.measures, Math.max(1, Math.floor(barFloat) + 1));
      let secInfo = song.sections[0];
      for (const s of song.sections) {
        if (bar >= s.start) secInfo = s;
      }
      const bpm = Math.round(song.tempo * speed);
      document.getElementById('ep-status').textContent =
        `${bar}/${song.measures}小節 ｜ ${secInfo.label} ｜ ${secInfo.key} ｜ ♪=${bpm}`;

      if (autoTurn && isPlaying) {
        if (viewMode === 'system') {
          const sIdx = song.systems.findIndex((s) => bar >= s.startBar && bar <= s.endBar);
          if (sIdx >= 0 && sIdx + 1 !== curSys) {
            curSys = sIdx + 1;
            renderScoreView();
          }
        } else if (viewMode === 'page') {
          const pIdx = song.pages.findIndex((p) => bar >= p.startBar && bar <= p.endBar);
          if (pIdx >= 0 && pIdx + 1 !== curPage) {
            curPage = pIdx + 1;
            renderScoreView();
          }
        }
      }
      updatePlayhead(barFloat);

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
        const st = document.getElementById(`ep-state-${idx}`);
        box.classList.toggle('is-muted', m);
        st.textContent = m ? 'MUTE' : 'ON';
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
      if (viewMode === 'system' && curSys > 1) { curSys--; renderScoreView(); }
      else if (viewMode === 'page' && curPage > 1) { curPage--; renderScoreView(); }
    });
    document.getElementById('ep-next-pg').addEventListener('click', () => {
      if (viewMode === 'system' && curSys < song.systems.length) { curSys++; renderScoreView(); }
      else if (viewMode === 'page' && curPage < song.pages.length) { curPage++; renderScoreView(); }
    });

    document.querySelectorAll('.ep-opt-btn[data-mode]').forEach((btn) => {
      btn.addEventListener('click', () => {
        viewMode = btn.dataset.mode;
        document.querySelectorAll('.ep-opt-btn[data-mode]').forEach((b) => b.classList.toggle('active', b.dataset.mode === viewMode));
        renderScoreView();
      });
    });

    document.getElementById('ep-autoturn-btn').addEventListener('click', (e) => {
      autoTurn = !autoTurn;
      e.target.classList.toggle('active', autoTurn);
      e.target.textContent = autoTurn ? '自動追従 ON' : '自動追従 OFF';
    });

    renderScoreView();
  };
})();
