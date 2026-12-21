// Correctifs de l'analyseur (branche correctifs/analyseur), un test par correctif :
//  1. vol.js calculerNiveauxMoyensGps : moyenne energetique des voies, -Infini non propage ;
//  2. dsp.js : WAV dont la frequence n'est pas 44 100 Hz signale (filtres A, C et passe-haut 20 Hz
//     precalcules pour 44 100 Hz) ;
//  3. patient.js : VDV / (a_w.T^1/4) calcule sur la duree valide (trous exclus) ;
//  4. export CSV de synthese : niveaux dans l'ordre du tableau affiche (LCpeak puis LAFmax) ;
//  5. patient.js : la note sur les interruptions dit qu'elles sont exclues (plus d'interpolation depuis v1.11).
const { test, expect } = require("@playwright/test");
const os = require("os");
const path = require("path");
const fsNode = require("fs");
const { amplitudePourNiveauDbfs, construireCalibrationTxt, ecrireWavFichier } = require("./helpers/wav");

function alea(graine) {
  let s = graine;
  return () => { s = (s * 16807) % 2147483647; return s / 2147483647 - 0.5; };
}

async function analyser(page, fichiers) {
  await page.goto("/index.html");
  await page.locator("#inputFichiers").setInputFiles(fichiers);
  await expect(page.locator("#btnAnalyser")).toBeEnabled();
  await page.locator("#btnAnalyser").click();
  await page.locator("#tabsNav button").first().waitFor();
}

/* ------------------------------------------------------------ 1. vol.js */
test("vol.js : niveau sonore moyen sur la trace GPS = moyenne énergétique des voies, -Infini non propagé", async ({ page }) => {
  const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-corr-vol-"));
  // voie 1 : sinus a -20 dBFS sur 4 s ; voie 2 : silence numerique sur les 2 premieres secondes, puis -30 dBFS.
  // Le silence doit etre au debut : filtre IIR au repos, sortie exactement nulle, niveau -Infini (apres du
  // signal, la queue du filtre laisse un niveau fini, de l'ordre de -800 dB).
  const fs = 44100, n = 4 * fs, v1 = new Float64Array(n), v2 = new Float64Array(n);
  const a1 = amplitudePourNiveauDbfs(-20), a2 = amplitudePourNiveauDbfs(-30);
  for (let i = 0; i < n; i++) {
    v1[i] = a1 * Math.sin(2 * Math.PI * 1000 * i / fs);
    v2[i] = i < n / 2 ? 0 : a2 * Math.sin(2 * Math.PI * 500 * i / fs);
  }
  const wav = path.join(dir, "mesure.wav"), txt = path.join(dir, "mesure.txt");
  ecrireWavFichier(wav, fs, [v1, v2]);
  fsNode.writeFileSync(txt, construireCalibrationTxt([100, 100]));
  await analyser(page, [wav, txt]);
  await page.locator('#tabsNav button[data-onglet="vol"]').click();
  // points de trace fictifs (coordonnees de test, aucune mesure reelle)
  const gps = ["Time (s),Latitude (°),Longitude (°),Height (m)", "0.5,45.000,5.000,1000", "1.0,45.001,5.001,1001",
               "3.0,45.002,5.002,1002", "3.5,45.003,5.003,1003"].join("\n");
  const gpsPath = path.join(dir, "gps.csv");
  fsNode.writeFileSync(gpsPath, gps);
  const depot = page.locator("#contenu-vol .vol-depot").nth(0);
  await depot.locator('input[type="file"]').setInputFiles(gpsPath);
  await expect(depot.locator(".filename")).toContainText("gps.csv");

  const r = await page.evaluate(() => {
    const voies = volVoiesValides();
    const niv = (v, t) => niveauInterpoleVol(resultatsBase[v].temporel.temps, resultatsBase[v].temporel.niveaux, t + volDecalages.gps);
    return { voies, moyens: calculerNiveauxMoyensGps(), l1: niv(0, 3.0), l2: niv(1, 3.0), l1deb: [niv(0, 0.5), niv(0, 1.0)],
             l2deb: [niv(1, 0.5), niv(1, 1.0)] };
  });
  expect(r.voies).toEqual([0, 1]);
  expect(r.l2deb[0]).toBe(-Infinity);                          // voie 2 a -Infini au debut...
  expect(Number.isNaN(r.l2deb[1])).toBe(true);                 // ... et NaN entre deux -Infini (interpolation)
  // t = 0,5 s et 1 s : voie 2 exclue, le niveau est celui de la voie 1 (fini)
  for (const k of [0, 1]) {
    expect(Number.isFinite(r.moyens[k])).toBe(true);
    expect(Math.abs(r.moyens[k] - r.l1deb[k])).toBeLessThan(1e-9);
  }
  // t = 3 s : les deux voies sont valides, ~77 et ~67 dB -> moyenne energetique ~74,4 dB (et non 72 dB)
  const energ = 10 * Math.log10((Math.pow(10, r.l1 / 10) + Math.pow(10, r.l2 / 10)) / 2);
  expect(Math.abs(r.moyens[2] - energ)).toBeLessThan(1e-9);
  expect(Math.abs(r.moyens[2] - (r.l1 + r.l2) / 2)).toBeGreaterThan(2);
});

/* ------------------------------------------------------------ 2. dsp.js */
test("dsp.js : un WAV à 8000 Hz est signalé (dépôt et synthèse), pas un WAV à 44 100 Hz", async ({ page }) => {
  const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-corr-fs-"));
  const fabriquer = (nom, fs) => {
    const n = 2 * fs, c = new Float64Array(n), a = amplitudePourNiveauDbfs(-20);
    for (let i = 0; i < n; i++) c[i] = a * Math.sin(2 * Math.PI * 1000 * i / fs);
    const wav = path.join(dir, `${nom}.wav`), txt = path.join(dir, `${nom}.txt`);
    ecrireWavFichier(wav, fs, [c]);
    fsNode.writeFileSync(txt, construireCalibrationTxt([100]));
    return [wav, txt];
  };
  await analyser(page, fabriquer("f8000", 8000));
  const r = await page.evaluate(() => [verifierFrequenceEchantillonnage(44100), verifierFrequenceEchantillonnage(8000)]);
  expect(r[0]).toBe(null);
  expect(r[1]).toContain("8000 Hz");
  await expect(page.locator("#avertDepot")).toBeVisible();
  await expect(page.locator("#avertDepot")).toContainText("8000 Hz");
  await expect(page.locator("#avertDepot")).toContainText("44 100 Hz");
  await expect(page.locator("#panelSynthese .avertissement-frequence")).toContainText("LAeq");

  await analyser(page, fabriquer("f44100", 44100));
  await expect(page.locator("#avertDepot")).toBeHidden();
  await expect(page.locator("#panelSynthese .avertissement-frequence")).toHaveCount(0);
});

/* ----------------------------------------------------- 3 et 5. patient.js */
// Mesure audio de 120 s (2 voies) ; telephone 1 continu, telephone 2 avec une interruption de 60 s
// (de 30 a 90 s) : sa duree valide est 60 s sur une periode de 120 s.
const FS_ACC = 200, DUREE_S = 120;
function csvAccel(graine, trou) {
  const r = alea(graine);
  const lignes = ['"Time (s)","Linear Acceleration x (m/s^2)","Linear Acceleration y (m/s^2)","Linear Acceleration z (m/s^2)"'];
  for (let i = 0; i < DUREE_S * FS_ACC; i++) {
    const t = i / FS_ACC;
    const x = r(), y = r(), z = r();
    if (trou && t > 30 && t < 90) continue;
    lignes.push(`${t.toFixed(5)},${x.toFixed(5)},${y.toFixed(5)},${z.toFixed(5)}`);
  }
  return lignes.join("\n");
}

async function patientAvecTrou(page) {
  const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-corr-pat-"));
  const fsA = 8000, n = DUREE_S * fsA, ext = new Float64Array(n), int = new Float64Array(n), r = alea(7);
  for (let i = 0; i < n; i++) { ext[i] = 0.3 * r(); int[i] = ext[i] / 10; }
  const wav = path.join(dir, "mesure.wav"), txt = path.join(dir, "mesure.txt");
  ecrireWavFichier(wav, fsA, [ext, int]);
  fsNode.writeFileSync(txt, construireCalibrationTxt([100, 100]));
  await analyser(page, [wav, txt]);
  await page.locator('#tabsNav button[data-onglet="vol"]').click();
  for (const [k, trou] of [[1, false], [2, true]]) {
    const p = path.join(dir, `accel${k}.csv`);
    fsNode.writeFileSync(p, csvAccel(10 + k, trou));
    const depot = page.locator("#contenu-vol .vol-depot").nth(k);
    await depot.locator('input[type="file"]').setInputFiles(p);
    await expect(depot.locator(".filename")).toContainText(`accel${k}.csv`);
  }
  await page.locator('#tabsNav button[data-onglet="patient"]').click();
  const selects = page.locator("#contenu-patient .pat-grille select");
  await selects.nth(0).selectOption("1");
  await selects.nth(1).selectOption("0");
  await selects.nth(2).selectOption("1");   // support = telephone 2 (avec trou)
  await selects.nth(4).selectOption("0");   // plancher = telephone 1
  await page.locator("#btnCalculPatient").click();
  await expect(page.locator("#contenu-patient .pat-section")).toHaveCount(3, { timeout: 60_000 });
}

test("patient.js : VDV / (a_w·T^¼) calculé sur la durée valide, trous exclus", async ({ page }) => {
  test.setTimeout(120_000);
  await patientAvecTrou(page);
  const r = await page.evaluate(() => {
    const s = patResultats.support, v = s.axeVert;
    return { duree: s.duree, dureeValide: s.dureeValide, trous: s.trous,
             attendu: s.vdv[v] / (s.aw[v] * Math.pow(s.dureeValide, 0.25)),
             ancien: s.vdv[v] / (s.aw[v] * Math.pow(s.duree, 0.25)) };
  });
  expect(r.trous).toBe(1);
  expect(Math.abs(r.duree - 120)).toBeLessThan(0.5);
  expect(Math.abs(r.dureeValide - 60)).toBeLessThan(0.5);
  // bruit stationnaire : VDV / (a_w.T^1/4) = kurtosis^1/4, ~1,3 pour un signal pondere quasi gaussien
  expect(r.attendu).toBeGreaterThan(1.15);
  expect(r.attendu).toBeLessThan(1.6);
  expect(r.attendu - r.ancien).toBeGreaterThan(0.1);          // l'ancien calcul (T = 120 s) sous-estimait de (60/120)^1/4
  // valeur affichee, ligne "support", derniere colonne du tableau de confort
  const ligne = page.locator("#contenu-patient .pat-table tbody tr", { hasText: "support" }).last();
  const cellule = (await ligne.locator("td").last().textContent()).replace("⚠", "").trim();
  expect(Math.abs(parseFloat(cellule.replace(",", ".")) - r.attendu)).toBeLessThan(0.006);
});

test("patient.js : la note sur les interruptions dit qu'elles sont exclues, pas interpolées", async ({ page }) => {
  test.setTimeout(120_000);
  await patientAvecTrou(page);
  const notes = page.locator("#contenu-patient .note", { hasText: "accel2.csv" });
  await expect(notes).toHaveCount(1);
  await expect(notes).toContainText("1 interruption");
  await expect(notes).toContainText("exclue");
  await expect(page.locator("#contenu-patient")).not.toContainText("interpolées linéairement");
});

/* --------------------------------------------------- 4. export CSV synthese */
test("export CSV de synthèse : niveaux dans l'ordre du tableau affiché, mêmes valeurs", async ({ page }) => {
  const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-corr-csv-"));
  const fs = 44100, n = 2 * fs, c = new Float64Array(n), a = amplitudePourNiveauDbfs(-20);
  for (let i = 0; i < n; i++) c[i] = a * Math.sin(2 * Math.PI * 1000 * i / fs) * (i > fs && i < fs + 2000 ? 4 : 1);
  const wav = path.join(dir, "mesure.wav"), txt = path.join(dir, "mesure.txt");
  ecrireWavFichier(wav, fs, [c, c.map(x => x / 2)]);
  fsNode.writeFileSync(txt, construireCalibrationTxt([100, 100]));
  await analyser(page, [wav, txt]);

  const entetesTableau = (await page.locator("#panelSynthese table thead th").allTextContents()).map(t => t.split(" (")[0]);
  const lignesTableau = await page.locator("#panelSynthese table tbody tr").evaluateAll(trs => trs.map(tr => [...tr.cells].map(td => td.textContent)));
  const [telechargement] = await Promise.all([page.waitForEvent("download"), page.locator("#btnCsv").click()]);
  const csv = fsNode.readFileSync(await telechargement.path(), "utf-8").trim().split("\n").map(l => l.split(","));
  const entetesCsv = csv[0].map(t => t.split(" (")[0]);

  const niveaux = ["OASPL", "LAeq", "LCeq", "LCpeak", "LAFmax"];
  expect(entetesTableau.filter(t => niveaux.includes(t))).toEqual(niveaux);
  expect(entetesCsv.filter(t => niveaux.includes(t))).toEqual(niveaux);
  // chaque niveau du CSV (2 decimales) arrondi a 0,1 = la cellule du tableau de la meme colonne
  for (let l = 1; l < csv.length; l++) {
    for (const nom of niveaux) {
      const vCsv = parseFloat(csv[l][entetesCsv.indexOf(nom)]);
      const vTab = parseFloat(lignesTableau[l - 1][entetesTableau.indexOf(nom)]);
      expect(Math.abs(vCsv - vTab)).toBeLessThanOrEqual(0.051);
    }
  }
  // LCpeak et LAFmax differents ici (crete brève), sinon l'ordre ne serait pas verifie
  const ip = entetesCsv.indexOf("LCpeak"), ia = entetesCsv.indexOf("LAFmax");
  expect(Math.abs(parseFloat(csv[1][ip]) - parseFloat(csv[1][ia]))).toBeGreaterThan(1);
});
