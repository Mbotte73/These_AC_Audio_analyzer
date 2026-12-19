// Calcule avec js/dsp.js (code de l'analyseur, charge tel quel dans une
// machine virtuelle Node) les niveaux et tiers d'octave d'un WAV + TXT, en
// suivant exactement l'enchainement d'app.js. Sortie JSON sur stdout.
// Usage : node comparer_dsp_js.js chemin.wav chemin.txt
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const [wavPath, txtPath] = process.argv.slice(2);
const code = fs.readFileSync(path.join(__dirname, "..", "..", "js", "dsp.js"), "utf8");
const contexte = { console, Math, Float32Array, Float64Array, DataView, WeakMap, Map, Array, String, Number, parseInt, parseFloat, Error, entree: null, sortie: null };
vm.createContext(contexte);
const buf = fs.readFileSync(wavPath);
contexte.entree = { wav: buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength), txt: fs.readFileSync(txtPath, "utf8") };
vm.runInContext(code + `
;(function () {
  const w = lireWav(entree.wav);
  const cal = lireCalibration(entree.txt);
  const voies = [];
  for (let v = 0; v < w.nCh; v++) {
    const calibre = cal[v] !== null && cal[v] !== undefined;
    const pref = calibre ? PREF : 1.0;
    const gain = calibre ? PREF * Math.pow(10, cal[v] / 20) : 1.0;
    const pression = w.canaux[v].map(x => x * gain);
    const hp = lfilter(B_HP20, A_HP20, pression);
    const a = lfilter(B_A, A_A, hp), c = lfilter(B_C, A_C, hp);
    const params = parametresFftParDefaut(w.fs, pression.length);
    const r = calculerPsd(pression, w.fs, params);
    const psdC = new Float64Array(r.psd.length);
    for (let k = 0; k < r.psd.length; k++) psdC[k] = r.psd[k] * Math.pow(10, -correctionMicroDb(r.freqs[k]) / 10);
    voies.push({ LZeq: leq(hp, pref), LAeq: leq(a, pref), LCeq: leq(c, pref), LAFmax: lmaxFast(a, w.fs, pref), LCpeak: lpeak(c, pref),
      tiers_Z: tiersOctave(r.freqs, psdC, r.df, null, pref), tiers_A: tiersOctave(r.freqs, psdC, r.df, "A", pref),
      laeq1s: niveauTemporel(a, w.fs, pref, 1.0).niveaux, nperseg: r.nperseg });
  }
  sortie = JSON.stringify({ fs: w.fs, voies });
})();`, contexte);
process.stdout.write(contexte.sortie);
