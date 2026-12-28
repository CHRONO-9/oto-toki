/**
 * オトトキ — Solfege Singing Synthesizer (Yoko DiffSinger Corpus Sampler + Formant Fallback)
 */
(function () {
  let noiseBuf = null;
  const bufferCache = {};
  const loadingPromises = {};

  // Curated long, clean syllable clips from existing Yoko DiffSinger MP3 tracks
  const CORPUS_CLIPS = {
    do:  { song: '007_umi_matsubara', start: 13.125, dur: 1.15, midi: 65 },
    re:  { song: '007_umi_matsubara', start: 2.500,  dur: 0.58, midi: 67 },
    mi:  { song: '007_umi_matsubara', start: 33.750, dur: 1.15, midi: 69 },
    fa:  { song: '007_umi_matsubara', start: 5.000,  dur: 0.58, midi: 70 },
    sol: { song: '007_umi_matsubara', start: 20.625, dur: 1.15, midi: 72 },
    la:  { song: '007_umi_matsubara', start: 35.625, dur: 1.15, midi: 74 },
    ti:  { song: '007_umi_matsubara', start: 10.000, dur: 0.58, midi: 64 },
    me:  { song: '049_kono_michi',    start: 8.684,  dur: 1.10, midi: 71 },
    le:  { song: '049_kono_michi',    start: 7.105,  dur: 0.72, midi: 64 },
    te:  { song: '049_kono_michi',    start: 6.316,  dur: 0.72, midi: 66 },
    ra:  { song: '049_kono_michi',    start: 11.053, dur: 0.72, midi: 69 },
    fi:  { song: '105_santa_lucia',   start: 20.625, dur: 0.30, midi: 66 },
    se:  { song: '105_santa_lucia',   start: 9.688,  dur: 0.30, midi: 66 }
  };

  function getCtx() {
    const ctx = window.getSharedAudioCtx ? window.getSharedAudioCtx() : null;
    if (!ctx) return null;
    if (!noiseBuf) {
      const len = ctx.sampleRate * 0.25;
      noiseBuf = ctx.createBuffer(1, len, ctx.sampleRate);
      const data = noiseBuf.getChannelData(0);
      for (let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;
    }
    return ctx;
  }

  function loadSongBuffer(songId) {
    if (bufferCache[songId]) return Promise.resolve(bufferCache[songId]);
    if (loadingPromises[songId]) return loadingPromises[songId];
    const ctx = getCtx();
    if (!ctx) return Promise.resolve(null);
    loadingPromises[songId] = fetch(`audio/solfege/${songId}.mp3`)
      .then(res => res.ok ? res.arrayBuffer() : null)
      .then(ab => ab ? ctx.decodeAudioData(ab) : null)
      .then(buf => {
        if (buf) bufferCache[songId] = buf;
        return buf;
      })
      .catch(() => null);
    return loadingPromises[songId];
  }

  function preloadCoreCorpus() {
    ['007_umi_matsubara', '049_kono_michi', '105_santa_lucia'].forEach(loadSongBuffer);
  }

  function playCorpusClip(ctx, buf, clip, freq, durSec, gainVal) {
    const targetMidi = 69 + 12 * Math.log2(freq / 440);
    const rate = Math.pow(2, (targetMidi - clip.midi) / 12);
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.playbackRate.setValueAtTime(rate, ctx.currentTime);

    const maxPlay = Math.min(durSec || 0.7, clip.dur / rate);
    const now = ctx.currentTime;
    const g = ctx.createGain();
    const peak = Math.min(0.95, (gainVal || 0.24) * 3.0);
    const fadeOut = Math.min(0.08, maxPlay * 0.25);

    g.gain.setValueAtTime(0.001, now);
    g.gain.linearRampToValueAtTime(peak, now + 0.015);
    g.gain.setValueAtTime(peak, Math.max(now + 0.02, now + maxPlay - fadeOut));
    g.gain.exponentialRampToValueAtTime(0.0001, now + maxPlay);

    src.connect(g);
    g.connect(ctx.destination);
    src.start(now, clip.start, clip.dur);
    src.stop(now + maxPlay + 0.02);
  }

  // --- Formant Fallback (when offline/file:// or unclipped syllable) ---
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
    preload: preloadCoreCorpus,
    playVoice: function (freq, durSec, solfText, gainVal) {
      const ctx = getCtx();
      if (!ctx) return;
      const key = (solfText || 'do').split('/')[0].toLowerCase().trim();
      const clip = CORPUS_CLIPS[key];
      if (clip) {
        const cached = bufferCache[clip.song];
        if (cached) {
          playCorpusClip(ctx, cached, clip, freq, durSec, gainVal);
          return;
        }
        // Trigger background load for subsequent notes; use fallback for immediate note
        loadSongBuffer(clip.song);
      }
      playFormantFallback(ctx, freq, durSec, key, gainVal);
    },
    playSongExcerpt: function (songId, startSec, durSec) {
      const ctx = getCtx();
      if (!ctx) return Promise.resolve(false);
      return loadSongBuffer(songId).then(buf => {
        if (!buf) return false;
        const now = ctx.currentTime;
        const src = ctx.createBufferSource();
        src.buffer = buf;
        const g = ctx.createGain();
        const d = Math.max(0.4, durSec || 2.0);
        g.gain.setValueAtTime(0.001, now);
        g.gain.linearRampToValueAtTime(0.85, now + 0.02);
        g.gain.setValueAtTime(0.85, Math.max(now + 0.03, now + d - 0.08));
        g.gain.exponentialRampToValueAtTime(0.0001, now + d);
        src.connect(g);
        g.connect(ctx.destination);
        src.start(now, Math.max(0, startSec || 0), d + 0.05);
        src.stop(now + d + 0.06);
        return true;
      });
    }
  };
})();
