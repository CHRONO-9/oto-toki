/**
 * オトトキ — Solfege Singing Synthesizer
 * Uses dedicated studio-rendered Yoko DiffSinger 3-register sprite (audio/solfege/yoko_syllables.mp3)
 * with Web Audio formant synthesis fallback for offline/file:// environments.
 */
(function () {
  const bufferCache = {};
  const loadingPromises = {};
  const SPRITE_ID = 'yoko_syllables';

  function getCtx() {
    return window.getSharedAudioCtx ? window.getSharedAudioCtx() : null;
  }

  function loadAudioBuffer(fileKey) {
    if (bufferCache[fileKey]) return Promise.resolve(bufferCache[fileKey]);
    if (loadingPromises[fileKey]) return loadingPromises[fileKey];
    const ctx = getCtx();
    if (!ctx) return Promise.resolve(null);
    loadingPromises[fileKey] = fetch(`audio/solfege/${fileKey}.mp3`)
      .then(res => res.ok ? res.arrayBuffer() : null)
      .then(ab => ab ? ctx.decodeAudioData(ab) : null)
      .then(buf => {
        if (buf) bufferCache[fileKey] = buf;
        return buf;
      })
      .catch(() => null);
    return loadingPromises[fileKey];
  }

  function pickClosestSprite(sprites, targetMidi) {
    let best = sprites[0];
    let bestDist = Math.abs(targetMidi - best.midi);
    for (let i = 1; i < sprites.length; i++) {
      const d = Math.abs(targetMidi - sprites[i].midi);
      if (d < bestDist) {
        best = sprites[i];
        bestDist = d;
      }
    }
    return best;
  }

  function playSpriteClip(ctx, buf, clip, targetMidi, durSec, gainVal) {
    const rate = Math.pow(2, (targetMidi - clip.midi) / 12);
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.playbackRate.setValueAtTime(rate, ctx.currentTime);

    const maxPlay = Math.min(durSec || 0.85, (clip.dur - 0.02) / rate);
    const now = ctx.currentTime;
    const g = ctx.createGain();
    const peak = Math.min(0.96, (gainVal || 0.28) * 3.2);
    const fadeOut = Math.min(0.075, maxPlay * 0.22);

    g.gain.setValueAtTime(0.001, now);
    g.gain.linearRampToValueAtTime(peak, now + 0.004);
    g.gain.setValueAtTime(peak, Math.max(now + 0.01, now + maxPlay - fadeOut));
    g.gain.exponentialRampToValueAtTime(0.0001, now + maxPlay);

    src.connect(g);
    g.connect(ctx.destination);
    src.start(now, clip.start, clip.dur);
    src.stop(now + maxPlay + 0.02);
  }

  // --- Formant Fallback (when offline/file:// or still loading) ---
  const VOWEL_FORMANTS = {
    a: [{ f: 780, q: 7, g: 1.0 }, { f: 1280, q: 9, g: 0.65 }, { f: 2650, q: 11, g: 0.25 }],
    e: [{ f: 500, q: 7, g: 0.95 }, { f: 1900, q: 9, g: 0.7 }, { f: 2550, q: 11, g: 0.28 }],
    i: [{ f: 310, q: 7, g: 0.95 }, { f: 2350, q: 10, g: 0.65 }, { f: 3050, q: 11, g: 0.25 }],
    o: [{ f: 470, q: 7, g: 1.05 }, { f: 880, q: 9, g: 0.65 }, { f: 2500, q: 11, g: 0.22 }]
  };
  const SYL_PHONEMES = {
    do: { c: 'd', v: 'o' }, di: { c: 'd', v: 'i' }, re: { c: 'r', v: 'e' }, ri: { c: 'r', v: 'i' },
    ra: { c: 'r', v: 'a' }, mi: { c: 'm', v: 'i' }, me: { c: 'm', v: 'e' }, fa: { c: 'f', v: 'a' },
    fi: { c: 'f', v: 'i' }, sol: { c: 's', v: 'o' }, si: { c: 's', v: 'i' }, se: { c: 's', v: 'e' },
    la: { c: 'l', v: 'a' }, li: { c: 'l', v: 'i' }, le: { c: 'l', v: 'e' }, ti: { c: 't', v: 'i' }, te: { c: 't', v: 'e' }
  };

  function playFormantFallback(ctx, freq, durSec, key, gainVal) {
    const ph = SYL_PHONEMES[key] || { c: '', v: 'o' };
    const formants = VOWEL_FORMANTS[ph.v] || VOWEL_FORMANTS.o;
    const startAt = ctx.currentTime;
    const d = durSec || 0.65;
    const gv = gainVal || 0.22;

    const osc = ctx.createOscillator();
    osc.type = 'sawtooth';
    osc.frequency.setValueAtTime(freq, startAt);

    const env = ctx.createGain();
    env.gain.setValueAtTime(0.0001, startAt);
    env.gain.linearRampToValueAtTime(gv, startAt + 0.03);
    env.gain.setValueAtTime(gv * 0.85, Math.max(startAt + 0.03, startAt + d - 0.08));
    env.gain.exponentialRampToValueAtTime(0.0001, startAt + d);

    const mix = ctx.createGain();
    const lp = ctx.createBiquadFilter();
    lp.type = 'lowpass';
    lp.frequency.setValueAtTime(3600, startAt);

    formants.forEach(fm => {
      const bp = ctx.createBiquadFilter();
      bp.type = 'bandpass';
      bp.frequency.setValueAtTime(fm.f, startAt);
      bp.Q.setValueAtTime(fm.q, startAt);
      const fg = ctx.createGain();
      fg.gain.setValueAtTime(fm.g * 2.2, startAt);
      osc.connect(bp);
      bp.connect(fg);
      fg.connect(mix);
    });

    const sub = ctx.createOscillator();
    const subG = ctx.createGain();
    sub.type = 'sine';
    sub.frequency.setValueAtTime(freq, startAt);
    subG.gain.setValueAtTime(0.32, startAt);
    sub.connect(subG);
    subG.connect(mix);

    mix.connect(lp);
    lp.connect(env);
    env.connect(ctx.destination);
    osc.start(startAt);
    sub.start(startAt);
    osc.stop(startAt + d + 0.03);
    sub.stop(startAt + d + 0.03);
  }

  window.OtotokiSolfegeSynth = {
    preload: function () {
      loadAudioBuffer(SPRITE_ID);
    },
    playVoice: function (freq, durSec, solfText, gainVal) {
      const ctx = getCtx();
      if (!ctx) return;
      const key = (solfText || 'do').split('/')[0].toLowerCase().trim();
      const targetMidi = 69 + 12 * Math.log2(freq / 440);
      const spriteMap = window.YOKO_SYLLABLE_SPRITES;

      if (spriteMap && spriteMap[key]) {
        const cached = bufferCache[SPRITE_ID];
        if (cached) {
          const clip = pickClosestSprite(spriteMap[key], targetMidi);
          playSpriteClip(ctx, cached, clip, targetMidi, durSec, gainVal);
          return;
        }
        // Load sprite for immediate next playback
        loadAudioBuffer(SPRITE_ID).then(buf => {
          if (buf && !bufferCache._firstPlayed) {
            bufferCache._firstPlayed = true;
          }
        });
      }
      playFormantFallback(ctx, freq, durSec, key, gainVal);
    },
    playSongExcerpt: function (songId, startSec, durSec) {
      const ctx = getCtx();
      if (!ctx) return Promise.resolve(false);
      return loadAudioBuffer(songId).then(buf => {
        if (!buf) return false;
        const now = ctx.currentTime;
        const src = ctx.createBufferSource();
        src.buffer = buf;
        const g = ctx.createGain();
        const d = Math.max(0.4, durSec || 2.0);
        g.gain.setValueAtTime(0.001, now);
        g.gain.linearRampToValueAtTime(0.90, now + 0.015);
        g.gain.setValueAtTime(0.90, Math.max(now + 0.03, now + d - 0.08));
        g.gain.exponentialRampToValueAtTime(0.0001, now + d);
        src.connect(g);
        g.connect(ctx.destination);
        src.start(now, Math.max(0, startSec || 0), d + 0.05);
        src.stop(now + d + 0.06);
        return true;
      });
    }
  };

  function autoWarmup() {
    window.removeEventListener('pointerdown', autoWarmup);
    window.removeEventListener('keydown', autoWarmup);
    loadAudioBuffer(SPRITE_ID);
  }
  window.addEventListener('pointerdown', autoWarmup, { passive: true });
  window.addEventListener('keydown', autoWarmup, { passive: true });
})();
