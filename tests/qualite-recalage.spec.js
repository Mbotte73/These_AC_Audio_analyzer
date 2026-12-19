// v1.11 : controle qualite du signal (pleine echelle, blocs perdus),
// recalage par correlation son / accelerometre, exclusion des trous (pauses
// phyphox) dans l'onglet Exposition patient.
const { test, expect } = require("@playwright/test");
const os = require("os");
const path = require("path");
const fsNode = require("fs");
const { construireCalibrationTxt, ecrireWavFichier } = require("./helpers/wav");

test.describe("dsp.js — contrôle qualité", () => {
  test("controleQualiteVoie : pleine échelle, crête, composante continue, palier", async ({ page }) => {
    await page.goto("/index.html");
    const q = await page.evaluate(() => {
      const c = new Float32Array(1000);
      for (let i = 0; i < 1000; i++) c[i] = 0.25 * Math.sin(2 * Math.PI * i / 50) + 100 / 32768;
      c[10] = 32767 / 32768; c[20] = -1;                 // 2 echantillons a pleine echelle
      for (let i = 500; i < 540; i++) c[i] = 0.1;        // palier de 40 echantillons
      let m = 0; for (let i = 0; i < 1000; i++) m += c[i];
      return { ...controleQualiteVoie(c), dcAttendu: (m / 1000) * 32768 };
    });
    expect(q.nPleineEchelle).toBe(2);
    expect(q.creteDbfs).toBeCloseTo(0, 3);
    expect(q.plusLongPalier).toBe(40);
    expect(q.composanteContinueLsb).toBeCloseTo(q.dcAttendu, 3);
    expect(q.composanteContinueLsb).toBeGreaterThan(100);
  });

  test("discontinuitesBlocs : blocs retirés détectés à la bonne frontière, témoin nul", async ({ page }) => {
    await page.goto("/index.html");
    const r = await page.evaluate(() => {
      // 4 voies, sinusoides lentes de phases differentes (aucun saut naturel)
      const n = 128 * 400, canaux = [];
      for (let v = 0; v < 4; v++) {
        const c = new Float32Array(n);
        for (let i = 0; i < n; i++) c[i] = 0.3 * Math.sin(2 * Math.PI * 37 * i / 44100 + v) + 0.002 * Math.sin(2 * Math.PI * 3000 * i / 44100);
        canaux.push(c);
      }
      // retire 30 blocs a partir du bloc 100, et 7 blocs a partir du bloc 300
      const couper = (c) => { const a = Array.from(c); a.splice(300 * 128, 7 * 128); a.splice(100 * 128, 30 * 128); return Float32Array.from(a); };
      const sans = discontinuitesBlocs(canaux, 128, 12);
      const avec = discontinuitesBlocs(canaux.map(couper), 128, 12);
      return { sans, avec };
    });
    expect(r.sans.positions).toEqual([]);
    expect(r.avec.positions).toEqual([100 * 128, (300 - 30) * 128]);
    expect(r.avec.temoin).toBe(0);
  });
});

test.describe("panneau Contrôle de la qualité du signal", () => {
  test("WAV avec blocs perdus : discontinuités signalées avec leur instant", async ({ page }) => {
    const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-test-qualite-"));
    const fs = 8000, n = fs * 6, canaux = [];
    for (let v = 0; v < 2; v++) {
      const c = new Float64Array(n);
      for (let i = 0; i < n; i++) c[i] = 0.3 * Math.sin(2 * Math.PI * 23 * i / fs + v);
      canaux.push(c);
    }
    // 25 blocs retires apres 2,048 s (bloc 128) : saut a l'echantillon 16384
    const coupes = canaux.map(c => { const a = Array.from(c); a.splice(128 * 128, 25 * 128); return Float64Array.from(a); });
    const wavPath = path.join(dir, "blocs.wav"), txtPath = path.join(dir, "blocs.txt");
    ecrireWavFichier(wavPath, fs, coupes);
    fsNode.writeFileSync(txtPath, construireCalibrationTxt([100, 100]));
    await page.goto("/index.html");
    await page.locator("#inputFichiers").setInputFiles([wavPath, txtPath]);
    await page.locator("#btnAnalyser").click();
    await page.locator("#tabsNav button").first().waitFor();
    await expect(page.locator("#panelQualite")).toBeVisible();
    await expect(page.locator("#qualiteDiscontinuites")).toContainText("1 discontinuité");
    await expect(page.locator("#qualiteDiscontinuites")).toContainText("0:02,05");
    await expect(page.locator("#panelQualite tbody tr")).toHaveCount(2);
  });
});

test.describe("onglet Trajet — recalage par corrélation", () => {
  test("son et accéléromètre synthétiques : décalage connu retrouvé à 0,5 s près", async ({ page }) => {
    const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-test-corr-"));
    // Enveloppe commune : niveau aleatoire par seconde (cahots), 400 s
    let graine = 7;
    const alea = () => { graine = (graine * 16807) % 2147483647; return graine / 2147483647; };
    const dureeWav = 400, env = Array.from({ length: dureeWav }, () => Math.pow(10, (alea() * 20) / 20));
    const fs = 2000, n = fs * dureeWav, canal = new Float64Array(n);
    for (let i = 0; i < n; i++) canal[i] = 0.02 * env[Math.floor(i / fs)] * Math.sin(2 * Math.PI * 60 * i / fs + 3 * alea());
    const wavPath = path.join(dir, "son.wav"), txtPath = path.join(dir, "son.txt");
    ecrireWavFichier(wavPath, fs, [canal]);
    fsNode.writeFileSync(txtPath, construireCalibrationTxt([110]));
    // Telephone demarre 63,4 s apres le WAV : t_WAV = t_tel + 63,4 ; 300 s a 100 Hz
    const decalage = 63.4, lignes = ["Time (s),Linear Acceleration x (m/s^2),Linear Acceleration y (m/s^2),Linear Acceleration z (m/s^2)"];
    for (let k = 0; k < 300 * 100; k++) {
      const t = k / 100, s = Math.floor(t + decalage);
      const a = 0.05 * env[Math.min(s, dureeWav - 1)] * (alea() - 0.5);
      lignes.push(`${t.toFixed(3)},${(a * 0.3).toFixed(5)},${(a * 0.2).toFixed(5)},${a.toFixed(5)}`);
    }
    const accPath = path.join(dir, "acc.csv");
    fsNode.writeFileSync(accPath, lignes.join("\n"));

    await page.goto("/index.html");
    await page.locator("#inputFichiers").setInputFiles([wavPath, txtPath]);
    await page.locator("#btnAnalyser").click();
    await page.locator("#tabsNav button").first().waitFor();
    await page.locator('#tabsNav button[data-onglet="vol"]').click();
    const depot = page.locator("#contenu-vol .vol-depot").nth(1);
    await depot.locator('input[type="file"]').setInputFiles(accPath);
    await expect(depot.locator(".filename")).toContainText("acc.csv");
    const erreurs = [];
    page.on("pageerror", e => erreurs.push(e.message));
    await depot.locator(".vol-recaler-correlation").click();
    await page.waitForTimeout(300);
    expect(erreurs).toEqual([]);
    await expect(depot.locator(".vol-resultat-correlation")).toContainText("Décalage trouvé");
    const dec = await page.evaluate(() => volDecalages.accel[0]);
    expect(Math.abs(dec - decalage)).toBeLessThan(0.5);
    expect(parseFloat(await depot.locator(".vol-decalage input").inputValue())).toBeCloseTo(dec, 5);
    await expect(depot.locator(".vol-resultat-correlation")).not.toHaveClass(/avertissement/);
  });

  test("sans fichier déposé : message clair, pas de plantage", async ({ page }) => {
    const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-test-corr-"));
    const wavPath = path.join(dir, "son.wav"), txtPath = path.join(dir, "son.txt");
    ecrireWavFichier(wavPath, 8000, [new Float64Array(8000 * 3).map((_, i) => 0.1 * Math.sin(i / 10))]);
    fsNode.writeFileSync(txtPath, construireCalibrationTxt([110]));
    await page.goto("/index.html");
    await page.locator("#inputFichiers").setInputFiles([wavPath, txtPath]);
    await page.locator("#btnAnalyser").click();
    await page.locator("#tabsNav button").first().waitFor();
    await page.locator('#tabsNav button[data-onglet="vol"]').click();
    const depot = page.locator("#contenu-vol .vol-depot").nth(1);
    await depot.locator(".vol-recaler-correlation").click();
    await expect(depot.locator(".vol-resultat-correlation")).toContainText("Recalage impossible");
  });
});

test.describe("patient.js — trous et pauses exclus des calculs", () => {
  test("rééchantillonnage : NaN dans une pause, Welch, RMS, VDV et MTVV sur les seuls points valides", async ({ page }) => {
    await page.goto("/index.html");
    const r = await page.evaluate(() => {
      // 100 Hz, sinus 5 Hz d'amplitude 1, pause de 20 s entre 60 et 80 s
      const temps = [], val = [];
      for (let k = 0; k <= 140 * 100; k++) { const t = k / 100; if (t > 60 && t < 80) continue; temps.push(t); val.push(Math.sin(2 * Math.PI * 5 * t)); }
      const x = patReechantillonner(temps, val, 0, 0, 140, 100, 100);
      let nNaN = 0; for (const v of x) if (isNaN(v)) nNaN++;
      const w = patWelch(x, 100, 128);
      const rmsBande = patRmsBande(w, 1, 20);
      return { nNaN, rms: patRms(x), rmsBande, nSeg: w.nSeg, mtvv: patMtvv(x, 100), valides: patNbValides(x) };
    });
    expect(r.nNaN).toBeGreaterThan(1900);             // ~20 s a 100 Hz
    expect(r.nNaN).toBeLessThan(2010);
    expect(r.rms).toBeCloseTo(Math.SQRT1_2, 2);       // pas dilue par la pause
    expect(r.rmsBande).toBeCloseTo(Math.SQRT1_2, 1);
    expect(r.mtvv).toBeCloseTo(Math.SQRT1_2, 2);
    expect(r.valides).toBe(14000 - r.nNaN);
    // segments de Welch (128 points, pas 64) entierement hors pause seulement
    expect(r.nSeg).toBeLessThan(Math.floor((14000 - 128) / 64) + 1);
  });

  test("ponderation ISO : les trous restent NaN, le reste n'est pas affecté", async ({ page }) => {
    await page.goto("/index.html");
    const r = await page.evaluate(() => {
      const fs = 100, n = 120 * fs, x = new Float64Array(n);
      for (let i = 0; i < n; i++) x[i] = Math.sin(2 * Math.PI * 5 * i / fs);
      for (let i = 50 * fs; i < 70 * fs; i++) x[i] = NaN;
      const y = patPonderer(x, fs, PAT_WK);
      let nNaN = 0; for (const v of y) if (isNaN(v)) nNaN++;
      const debut = patRms(y.subarray(5 * fs, 45 * fs));
      return { nNaN, rapport: debut / Math.SQRT1_2, attendu: patModulePonderation(5, PAT_WK) };
    });
    expect(r.nNaN).toBe(2000);
    expect(r.rapport).toBeCloseTo(r.attendu, 2);
  });
});
