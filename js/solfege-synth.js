/**
 * オトトキ — Web Audio Formant Solfege Singing Synthesizer
 */
(function () {
  let noiseBuf = null;

  const VOWEL_FORMANTS = {
    a: [{ f: 780, q: 7, g: 1.0 }, { f: 1280, q: 9, g: 0.65 }, { f: 2650, q: 11, g: 0.25 }],
    e: [{ f: 500, q: 7, g: 0.95 }, { f: 1900, q: 9, g: 0.7 }, { f: 2550, q: 11, g: 0.28 }],
    i: [{ f: 310, q: 7, g: 0.95 }, { f: 2350, q: 10, g: 0.65 }, { f: 3050, q: 11, g: 0.25 }],
    o: [{ f: 470, q: 7, g: 1.05 }, { f: 880, q: 9, g: 0.65 }, { f: 2500, q: 11, g: 0.22 }]
  };

  const SYL_PHONEMES = {
    do:  { c: 'd', v: 'o' },
    di:  { c: 'd', v: 'i' },
    re:  { c: 'r', v: 'e' },
    ri:  { c: 'r', v: 'i' },
    ra:  { c: 'r', v: 'a' },
    mi:  { c: 'm', v: 'i' },
    me:  { c: 'm', v: 'e' },
    fa:  { c: 'f', v: 'a' },
    fi:  { c: 'f', v: 'i' },
    sol: { c: 's', v: 'o' },
    si:  { c: 's', v: 'i' },
    se:  { c: 's', v: 'e' },
    la:  { c: 'l', v: 'a' },
    li:  { c: 'l', v: 'i' },
    le:  { c: 'l', v: 'e' },
    ti:  { c: 't', v: 'i' },
    te:  { c: 't', v: 'e' }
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

  function playConsonant(ctx, cons, startAt, durSec, gainScale) {
    if (!noiseBuf || !cons) return;
    const specs = {
      s: { f: 5600, q: 2.2, d: 0.065, g: 0.14, type: 'bandpass' },
      f: { f: 2600, q: 1.5, d: 0.052, g: 0.12, type: 'bandpass' },
      t: { f: 3800, q: 1.2, d: 0.032, g: 0.18, type: 'highpass' },
      d: { f: 1800, q: 2.0, d: 0.026, g: 0.14, type: 'bandpass' },
      r: { f: 1000, q: 2.5, d: 0.024, g: 0.10, type: 'bandpass' }
    };
    const sp = specs[cons];
    if (!sp) return;
    const d = Math.min(sp.d, durSec * 0.35);
    const src = ctx.createBufferSource();
    src.buffer = noiseBuf;
    const flt = ctx.createBiquadFilter();
    flt.type = sp.type;
    flt.frequency.setValueAtTime(sp.f, startAt);
    flt.Q.setValueAtTime(sp.q, startAt);
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.0001, startAt);
    g.gain.linearRampToValueAtTime(sp.g * gainScale, startAt + Math.min(0.008, d * 0.3));
    g.gain.exponentialRampToValueAtTime(0.0001, startAt + d);
    src.connect(flt);
    flt.connect(g);
    g.connect(ctx.destination);
    src.start(startAt);
    src.stop(startAt + d + 0.01);
  }

  window.OtotokiSolfegeSynth = {
    playVoice: function (freq, durSec, solfText, gainVal) {
      const ctx = getCtx();
      if (!ctx) return;
      const startAt = ctx.currentTime;
      const d = durSec || 0.65;
      const gv = gainVal || 0.24;
      const key = (solfText || 'do').split('/')[0].toLowerCase().trim();
      const ph = SYL_PHONEMES[key] || { c: '', v: 'o' };
      const formants = VOWEL_FORMANTS[ph.v] || VOWEL_FORMANTS.o;

      playConsonant(ctx, ph.c, startAt, d, 1.0);
      const vowelStart = startAt + (ph.c === 's' || ph.c === 'f' ? Math.min(0.045, d * 0.2) : 0.0);

      const osc = ctx.createOscillator();
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(freq, startAt);

      if (ph.c === 'r' || ph.c === 'l' || ph.c === 'd') {
        osc.frequency.setValueAtTime(freq * 0.975, startAt);
        osc.frequency.exponentialRampToValueAtTime(freq, startAt + Math.min(0.04, d * 0.25));
      }

      if (d > 0.28) {
        const lfo = ctx.createOscillator();
        const lfoGain = ctx.createGain();
        lfo.frequency.setValueAtTime(5.2, startAt);
        lfoGain.gain.setValueAtTime(0.0001, startAt);
        lfoGain.gain.linearRampToValueAtTime(freq * 0.0085, startAt + Math.min(0.22, d * 0.55));
        lfo.connect(lfoGain);
        lfoGain.connect(osc.frequency);
        lfo.start(startAt);
        lfo.stop(startAt + d + 0.03);
      }

      const env = ctx.createGain();
      const atk = (ph.c === 'm' || ph.c === 'l') ? Math.min(0.055, d * 0.25) : Math.min(0.025, d * 0.15);
      const rel = Math.min(0.085, d * 0.28);
      env.gain.setValueAtTime(0.0001, vowelStart);
      env.gain.linearRampToValueAtTime(gv, vowelStart + atk);
      env.gain.setValueAtTime(gv * 0.88, Math.max(vowelStart + atk, startAt + d - rel));
      env.gain.exponentialRampToValueAtTime(0.0001, startAt + d);

      const mix = ctx.createGain();
      mix.gain.setValueAtTime(1.0, startAt);
      const lp = ctx.createBiquadFilter();
      lp.type = 'lowpass';
      lp.frequency.setValueAtTime(3600, startAt);

      formants.forEach(fm => {
        const bp = ctx.createBiquadFilter();
        bp.type = 'bandpass';
        bp.frequency.setValueAtTime(fm.f, vowelStart);
        bp.Q.setValueAtTime(fm.q, vowelStart);
        const fg = ctx.createGain();
        fg.gain.setValueAtTime(fm.g * 2.2, vowelStart);
        if (ph.c === 'm' || ph.c === 'l') {
          bp.frequency.setValueAtTime(Math.max(250, fm.f * 0.65), startAt);
          bp.frequency.linearRampToValueAtTime(fm.f, startAt + Math.min(0.05, d * 0.25));
        }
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
  };
})();
