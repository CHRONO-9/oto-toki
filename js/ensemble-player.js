// Shared Flute Quartet Practice Studio (Continuous Horizontal Scroll + Piecewise Bar Playhead + Click-to-Seek)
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
    let durationSec = song.wideScore && song.wideScore.timings.length
      ? song.wideScore.timings[song.wideScore.timings.length - 1][1]
      : Math.round((song.measures * song.beats * 60) / song.tempo);
    let rafId = null;

    let viewMode = song.wideScore ? 'scroll' : 'system';
    let curSys = 1;
    let curPage = 1;
    let autoTurn = true;
    let cachedSvgW = 0;
    let cachedVpW = 0;
    let lastScrollUiMs = 0;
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
            <button type="button" class="ep-pg-btn" id="ep-prev-pg">◀ 前の小節</button>
            <span class="ep-pg-info" id="ep-pg-info">1 / ${song.measures} 小節</span>
            <button type="button" class="ep-pg-btn" id="ep-next-pg">次の小節 ▶</button>
            ${song.wideScore ? `
              <button type="button" class="ep-opt-btn active" id="ep-auto-btn" title="再生に合わせて自動で横スクロール">自動追従 ON</button>
              <button type="button" class="ep-opt-btn" id="ep-mode-btn" title="連続スクロール表示と段ごとの表示を切り替え">段表示に切替</button>
            ` : ''}
          </div>
          <div class="ep-downloads">
            <a class="ep-dl ep-dl-pdf" href="${esc(song.pdf)}" target="_blank" rel="noopener">総譜 PDF</a>
            ${song.altPdf ? `<a class="ep-dl ep-dl-pdf" href="${esc(song.altPdf)}" target="_blank" rel="noopener">C管代替(Fl.3/4) PDF</a>` : ''}
            <a class="ep-dl ep-dl-xml" href="${esc(song.xml)}" download>MusicXML</a>
            <a class="ep-dl ep-dl-mp3" href="${esc(song.mixAudio)}" download>MP3</a>
          </div>
        </div>
        <div class="ep-score-stage" id="ep-score-stage"></div>
      </section>

      <section class="ep-notes-grid" aria-label="アレンジの音楽理論的根拠">
        <div class="ep-note-box">
          <h3>アレンジの音楽理論的根拠（${esc(song.keys)}）</h3>
          <div class="ep-note-text">${song.arrangementTheoryHtml || `<p>${esc(song.arrangementNote)}</p>`}</div>
          <p style="margin-top:12px;"><a href="course-arrange.html" style="color:#0f766e;font-weight:700;text-decoration:none;">▶ このアレンジの音楽理論を基礎から学び、自分で編曲できるようになるロードマップ（全9回） →</a></p>
        </div>
      </section>
    `;

    function unlockAudioSync() {
      if (navigator.audioSession) {
        try { navigator.audioSession.type = 'playback'; } catch (e) {}
      }
      if (!audioCtx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        audioCtx = new AC();
      }
      try {
        const silent = audioCtx.createBuffer(1, 1, audioCtx.sampleRate || 44100);
        const node = audioCtx.createBufferSource();
        node.buffer = silent;
        node.connect(audioCtx.destination);
        node.start(0);
      } catch (e) {}
      if (audioCtx.state === 'suspended') {
        return audioCtx.resume().catch(() => {});
      }
      return Promise.resolve();
    }

    async function loadStems() {
      await unlockAudioSync();
      if (buffers) return buffers;
      const statusEl = document.getElementById('ep-status');
      statusEl.textContent = '音源を読み込み中...';
      try {
        buffers = await Promise.all(song.stems.map(async (st) => {
          const res = await fetch(st.url + '?v=20261228g');
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const arr = await res.arrayBuffer();
          return await new Promise((resolve, reject) => {
            const p = audioCtx.decodeAudioData(arr, resolve, reject);
            if (p && typeof p.then === 'function') p.then(resolve, reject);
          });
        }));
        durationSec = buffers[0].duration;
        return buffers;
      } catch (err) {
        statusEl.textContent = `音源の読み込みに失敗しました (${err.message || err})`;
        throw err;
      }
    }

    async function fetchSvgDoc(url) {
      if (svgCache[url]) return svgCache[url];
      const txt = await (await fetch(url + '?v=20261230a')).text();
      const doc = new DOMParser().parseFromString(txt, 'image/svg+xml');
      const svgEl = doc.documentElement;
      svgCache[url] = svgEl;
      return svgEl;
    }

    function posToBarState(posSec) {
      const ws = song.wideScore;
      if (ws && ws.timings && ws.timings.length) {
        const ts = ws.timings;
        for (let i = 0; i < ts.length; i++) {
          if (posSec < ts[i][1] || i === ts.length - 1) {
            const dur = Math.max(0.001, ts[i][1] - ts[i][0]);
            const frac = Math.max(0, Math.min(1, (posSec - ts[i][0]) / dur));
            return { barIdx: i, frac, barFloat: i + frac };
          }
        }
      }
      const secPerBar = (song.beats * 60) / song.tempo;
      const bf = Math.max(0, posSec / secPerBar);
      const bi = Math.min(song.measures - 1, Math.floor(bf));
      return { barIdx: bi, frac: bf - bi, barFloat: bf };
    }

    function barToSec(barIdx, frac) {
      const ws = song.wideScore;
      if (ws && ws.timings && ws.timings[barIdx]) {
        const t = ws.timings[barIdx];
        return t[0] + frac * (t[1] - t[0]);
      }
      const secPerBar = (song.beats * 60) / song.tempo;
      return (barIdx + frac) * secPerBar;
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

        clone.addEventListener('click', async (ev) => {
          const rect = clone.getBoundingClientRect();
          const clickSvgX = ((ev.clientX - rect.left) / rect.width) * sys.vb[2];
          const xs = sys.barXs;
          let targetBar = sys.startBar - 1;
          let targetFrac = 0;
          for (let i = 0; i < xs.length - 1; i++) {
            if (clickSvgX <= xs[i + 1] || i === xs.length - 2) {
              targetFrac = Math.max(0, Math.min(1, (clickSvgX - xs[i]) / Math.max(1, xs[i + 1] - xs[i])));
              targetBar = (sys.startBar - 1) + i;
              break;
            }
          }
          const targetSec = barToSec(targetBar, targetFrac);
          const unlockP = unlockAudioSync();
          await unlockP;
          await loadStems();
          if (isPlaying) await startFromOffset(targetSec);
          else { startOffset = targetSec; tickUI(true); }
        });
      }
      return clone;
    }

    function buildWideScrollSvg(baseSvg, ws) {
      const clone = baseSvg.cloneNode(true);
      clone.setAttribute('viewBox', ws.vb.join(' '));
      clone.removeAttribute('width');
      clone.removeAttribute('height');
      clone.setAttribute('class', 'ep-wide-svg');

      const ns = 'http://www.w3.org/2000/svg';
      const hl = document.createElementNS(ns, 'rect');
      hl.setAttribute('id', 'ep-scroll-hl');
      hl.setAttribute('x', String(ws.barXs[0]));
      hl.setAttribute('y', String(ws.staffY[0] - 18));
      hl.setAttribute('width', String(Math.max(1, ws.barXs[1] - ws.barXs[0])));
      hl.setAttribute('height', String(ws.staffY[1] - ws.staffY[0] + 36));
      hl.setAttribute('fill', '#b45309');
      hl.setAttribute('fill-opacity', '0.10');
      clone.appendChild(hl);

      const line = document.createElementNS(ns, 'line');
      line.setAttribute('id', 'ep-playhead');
      line.setAttribute('x1', String(ws.barXs[0]));
      line.setAttribute('x2', String(ws.barXs[0]));
      line.setAttribute('y1', String(ws.staffY[0] - 24));
      line.setAttribute('y2', String(ws.staffY[1] + 24));
      line.setAttribute('stroke', '#b45309');
      line.setAttribute('stroke-width', '5');
      line.setAttribute('stroke-opacity', '0.85');
      line.setAttribute('stroke-linecap', 'round');
      clone.appendChild(line);

      clone.addEventListener('click', async (ev) => {
        const rect = clone.getBoundingClientRect();
        const clickSvgX = ws.vb[0] + ((ev.clientX - rect.left) / rect.width) * ws.vb[2];
        const xs = ws.barXs;
        let targetBar = 0;
        let targetFrac = 0;
        for (let i = 0; i < xs.length - 1; i++) {
          if (clickSvgX <= xs[i + 1] || i === xs.length - 2) {
            targetFrac = Math.max(0, Math.min(1, (clickSvgX - xs[i]) / Math.max(1, xs[i + 1] - xs[i])));
            targetBar = i;
            break;
          }
        }
        const targetSec = barToSec(targetBar, targetFrac);
        const unlockP = unlockAudioSync();
        await unlockP;
        await loadStems();
        if (isPlaying) await startFromOffset(targetSec);
        else { startOffset = targetSec; tickUI(true); }
      });

      return clone;
    }

    async function renderScoreView() {
      const stage = document.getElementById('ep-score-stage');
      const info = document.getElementById('ep-pg-info');
      const prevBtn = document.getElementById('ep-prev-pg');
      const nextBtn = document.getElementById('ep-next-pg');
      const modeBtn = document.getElementById('ep-mode-btn');

      if (modeBtn) {
        modeBtn.textContent = viewMode === 'scroll' ? '段表示に切替' : 'スクロール表示に切替';
        modeBtn.classList.toggle('active', viewMode === 'scroll');
      }

      if (viewMode === 'scroll' && song.wideScore) {
        const ws = song.wideScore;
        prevBtn.textContent = '◀ 前の小節';
        nextBtn.textContent = '次の小節 ▶';
        const st = posToBarState(currentPosition());
        info.textContent = `${st.barIdx + 1} / ${song.measures} 小節`;
        prevBtn.disabled = st.barIdx <= 0;
        nextBtn.disabled = st.barIdx >= song.measures - 1;

        const baseSvg = await fetchSvgDoc(ws.svg);
        const wrap = document.createElement('div');
        wrap.className = 'ep-scroll-wrap';
        wrap.innerHTML = `<div class="ep-sys-label"><span>▶ 連続横スクロール譜面（全${song.measures}小節）</span><span>楽譜クリックで任意の位置から再生・左右スクロール可</span></div>`;

        const vp = document.createElement('div');
        vp.className = 'ep-scroll-viewport';
        vp.id = 'ep-scroll-viewport';
        vp.appendChild(buildWideScrollSvg(baseSvg, ws));
        wrap.appendChild(vp);

        stage.innerHTML = '';
        stage.appendChild(wrap);
        const svgEl = vp.querySelector('svg');
        cachedSvgW = svgEl ? svgEl.getBoundingClientRect().width : 0;
        cachedVpW = vp.clientWidth;
        updatePlayhead(st, true);
      } else if (viewMode === 'system') {
        prevBtn.textContent = '◀ 前の段';
        nextBtn.textContent = '次の段 ▶';
        const sys = song.systems[curSys - 1];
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

        updatePlayhead(posToBarState(currentPosition()), true);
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

    function updatePlayhead(barState, snapScroll) {
      if (viewMode === 'scroll' && song.wideScore) {
        const ws = song.wideScore;
        const ph = document.getElementById('ep-playhead');
        const hl = document.getElementById('ep-scroll-hl');
        const vp = document.getElementById('ep-scroll-viewport');
        if (!ph || !vp) return;

        const bi = Math.min(ws.barXs.length - 2, Math.max(0, barState.barIdx));
        const x0 = ws.barXs[bi];
        const x1 = ws.barXs[bi + 1];
        const curX = x0 + barState.frac * (x1 - x0);
        ph.setAttribute('x1', curX.toFixed(1));
        ph.setAttribute('x2', curX.toFixed(1));

        if (hl) {
          hl.setAttribute('x', x0.toFixed(1));
          hl.setAttribute('width', Math.max(1, x1 - x0).toFixed(1));
        }

        if (autoTurn || snapScroll) {
          if (cachedSvgW <= 0 || cachedVpW <= 0) {
            const svgEl = vp.querySelector('svg');
            cachedSvgW = svgEl ? svgEl.getBoundingClientRect().width : 0;
            cachedVpW = vp.clientWidth;
          }
          if (cachedSvgW > 0 && cachedVpW > 0) {
            const curPx = ((curX - ws.vb[0]) / ws.vb[2]) * cachedSvgW;
            const maxScroll = Math.max(0, cachedSvgW - cachedVpW);
            const targetLeft = Math.max(0, Math.min(maxScroll, curPx - cachedVpW * 0.32));
            if (snapScroll || Math.abs(targetLeft - vp.scrollLeft) > 220) {
              vp.scrollLeft = targetLeft;
            } else {
              const nowMs = performance.now();
              if (nowMs - lastScrollUiMs >= 30) {
                lastScrollUiMs = nowMs;
                const nextLeft = vp.scrollLeft + (targetLeft - vp.scrollLeft) * 0.22;
                if (Math.abs(nextLeft - vp.scrollLeft) >= 0.5) {
                  vp.scrollLeft = nextLeft;
                }
              }
            }
          }
        }
      } else if (viewMode === 'system') {
        const sys = song.systems[curSys - 1];
        const ph = document.getElementById('ep-playhead');
        if (!sys || !ph) return;
        const x = calcPlayheadX(sys, barState.barFloat);
        ph.setAttribute('x1', x.toFixed(1));
        ph.setAttribute('x2', x.toFixed(1));
      }
    }

    function tickUI(snapScroll) {
      const pos = currentPosition();
      const ratio = durationSec > 0 ? Math.min(1, pos / durationSec) : 0;
      document.getElementById('ep-seek').value = Math.round(ratio * 1000);
      document.getElementById('ep-time').textContent = `${fmtTime(pos / speed)} / ${fmtTime(durationSec / speed)}`;

      const barState = posToBarState(pos);
      const bar = Math.min(song.measures, Math.max(1, barState.barIdx + 1));
      let secInfo = song.sections[0];
      for (const s of song.sections) {
        if (bar >= s.start) secInfo = s;
      }
      const bpm = Math.round(song.tempo * speed);
      document.getElementById('ep-status').textContent =
        `${bar}/${song.measures}小節 ｜ ${secInfo.label} ｜ ${secInfo.key} ｜ ♪=${bpm}`;

      if (viewMode === 'scroll') {
        const info = document.getElementById('ep-pg-info');
        const prevBtn = document.getElementById('ep-prev-pg');
        const nextBtn = document.getElementById('ep-next-pg');
        if (info) info.textContent = `${bar} / ${song.measures} 小節`;
        if (prevBtn) prevBtn.disabled = bar <= 1;
        if (nextBtn) nextBtn.disabled = bar >= song.measures;
      } else if (autoTurn && isPlaying && viewMode === 'system') {
        const sIdx = song.systems.findIndex((s) => bar >= s.startBar && bar <= s.endBar);
        if (sIdx >= 0 && sIdx + 1 !== curSys) {
          curSys = sIdx + 1;
          window.addEventListener('resize', () => {
      const vp = document.getElementById('ep-scroll-viewport');
      if (vp) {
        const svgEl = vp.querySelector('svg');
        cachedSvgW = svgEl ? svgEl.getBoundingClientRect().width : 0;
        cachedVpW = vp.clientWidth;
      }
    });

    renderScoreView();
        }
      }
      updatePlayhead(barState, !!snapScroll);

      if (isPlaying) rafId = requestAnimationFrame(() => tickUI(false));
    }

    function updatePlayBtn() {
      const b = document.getElementById('ep-play-btn');
      b.textContent = isPlaying ? '❚❚ 一時停止' : '▶ 再生';
      b.classList.toggle('playing', isPlaying);
    }

    async function startFromOffset(offsetSec) {
      stopSourcesOnly();
      if (!buffers) return;
      await unlockAudioSync();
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
      tickUI(true);
    }

    function stopPlayback() {
      isPlaying = false;
      startOffset = 0;
      stopSourcesOnly();
      updatePlayBtn();
      tickUI(true);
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
        tickUI(false);
      } else {
        const unlockP = unlockAudioSync();
        await unlockP;
        await loadStems();
        await startFromOffset(startOffset);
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
        tickUI(false);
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
      const unlockP = unlockAudioSync();
      await unlockP;
      await loadStems();
      const target = ratio * durationSec;
      if (isPlaying) await startFromOffset(target);
      else { startOffset = target; tickUI(true); }
    });

    document.getElementById('ep-prev-pg').addEventListener('click', async () => {
      if (viewMode === 'scroll') {
        const st = posToBarState(currentPosition());
        const targetBar = Math.max(0, st.barIdx - 1);
        const targetSec = barToSec(targetBar, 0);
        if (isPlaying) {
          await unlockAudioSync();
          await startFromOffset(targetSec);
        } else { startOffset = targetSec; tickUI(true); }
      } else if (curSys > 1) {
        curSys--;
        window.addEventListener('resize', () => {
      const vp = document.getElementById('ep-scroll-viewport');
      if (vp) {
        const svgEl = vp.querySelector('svg');
        cachedSvgW = svgEl ? svgEl.getBoundingClientRect().width : 0;
        cachedVpW = vp.clientWidth;
      }
    });

    renderScoreView();
      }
    });

    document.getElementById('ep-next-pg').addEventListener('click', async () => {
      if (viewMode === 'scroll') {
        const st = posToBarState(currentPosition());
        const targetBar = Math.min(song.measures - 1, st.barIdx + 1);
        const targetSec = barToSec(targetBar, 0);
        if (isPlaying) {
          await unlockAudioSync();
          await startFromOffset(targetSec);
        } else { startOffset = targetSec; tickUI(true); }
      } else if (curSys < song.systems.length) {
        curSys++;
        window.addEventListener('resize', () => {
      const vp = document.getElementById('ep-scroll-viewport');
      if (vp) {
        const svgEl = vp.querySelector('svg');
        cachedSvgW = svgEl ? svgEl.getBoundingClientRect().width : 0;
        cachedVpW = vp.clientWidth;
      }
    });

    renderScoreView();
      }
    });

    const autoBtn = document.getElementById('ep-auto-btn');
    if (autoBtn) {
      autoBtn.addEventListener('click', () => {
        autoTurn = !autoTurn;
        autoBtn.textContent = autoTurn ? '自動追従 ON' : '自動追従 OFF';
        autoBtn.classList.toggle('active', autoTurn);
        if (autoTurn) tickUI(true);
      });
    }

    const modeBtn = document.getElementById('ep-mode-btn');
    if (modeBtn) {
      modeBtn.addEventListener('click', () => {
        viewMode = viewMode === 'scroll' ? 'system' : 'scroll';
        if (viewMode === 'system') {
          const st = posToBarState(currentPosition());
          const bar = st.barIdx + 1;
          const sIdx = song.systems.findIndex((s) => bar >= s.startBar && bar <= s.endBar);
          if (sIdx >= 0) curSys = sIdx + 1;
        }
        window.addEventListener('resize', () => {
      const vp = document.getElementById('ep-scroll-viewport');
      if (vp) {
        const svgEl = vp.querySelector('svg');
        cachedSvgW = svgEl ? svgEl.getBoundingClientRect().width : 0;
        cachedVpW = vp.clientWidth;
      }
    });

    renderScoreView();
      });
    }

    window.addEventListener('resize', () => {
      const vp = document.getElementById('ep-scroll-viewport');
      if (vp) {
        const svgEl = vp.querySelector('svg');
        cachedSvgW = svgEl ? svgEl.getBoundingClientRect().width : 0;
        cachedVpW = vp.clientWidth;
      }
    });

    renderScoreView();
  };
})();
