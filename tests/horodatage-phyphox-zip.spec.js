// v1.11 : heure de debut du WAV (TXT ancien et nouveau format), lecture des
// exports ZIP phyphox (meta/time.csv : heure absolue, pauses reinserees),
// garde-fou du recalage automatique. Les valeurs de reference viennent des
// fichiers reels de la premiere campagne ambulance (103711.TXT, export ZIP
// du telephone Huawei, export GPS vide).
const { test, expect } = require("@playwright/test");
const os = require("os");
const path = require("path");
const fsNode = require("fs");
const { amplitudePourNiveauDbfs, construireCalibrationTxt, ecrireWavFichier } = require("./helpers/wav");
const { construireZip } = require("./helpers/zip");

// Extrait du 103711.TXT reel (ancien format : "Date et heure" = heure de fin).
const TXT_ANCIEN = [
  "Fichier audio associe : ",
  "20261126/103711.WAV",
  "Date et heure : 2026-11-26 11:01:35",
  "Frequence d'echantillonnage (Hz) : 44100",
  "Nombre de voies : 4",
  "Resolution (bits) : 16",
  "Duree (ms) : 1459780",
].join("\n");

// meta/time.csv reel du telephone Huawei (une pause de 20,457 s).
const TIME_CSV_HUAWEI = [
  '"event","experiment time","system time","system time text"',
  '"START",0.000000000E0,1795682571.686,"2026-11-26 09:42:51.686 UTC+01:00"',
  '"PAUSE",3.289811729E2,1795682900.667,"2026-11-26 09:48:20.667 UTC+01:00"',
  '"START",3.289811729E2,1795682921.124,"2026-11-26 09:48:41.124 UTC+01:00"',
].join("\n");

const ENTETE_ACCEL = '"Time (s)","Linear Acceleration x (m/s^2)","Linear Acceleration y (m/s^2)","Linear Acceleration z (m/s^2)","Absolute acceleration (m/s^2)"';
const ENTETE_GPS = '"Time (s)","Latitude (°)","Longitude (°)","Altitude (m)","Altitude WGS84 (m)","Speed (m/s)","Direction (°)","Distance (km)","Horizontal Accuracy (m)","Vertical Accuracy (m)","Satellites"';

test.describe("vol.js — heure de debut du WAV", () => {
  test("ancien format : debut = fin - duree, ecart avec le nom de fichier (fichier reel 103711)", async ({ page }) => {
    await page.goto("/index.html");
    const r = await page.evaluate((txt) => {
      const i = extraireInfoHorodatageTxt(txt);
      const d = extraireHorodatageTxt(txt);
      return { methode: i.methode, incertitude: i.incertitudeS, debutMs: i.debut.getTime(),
        attenduMs: new Date(2026, 10, 26, 11, 1, 35).getTime() - 1459780,
        ecart: i.ecartNomFichierS, memeDate: d.getTime() === i.debut.getTime(), note: noteHorodatageTxt(i) };
    }, TXT_ANCIEN);
    expect(r.methode).toBe("fin-moins-duree");
    expect(r.incertitude).toBeNull();
    expect(r.debutMs).toBe(r.attenduMs);           // 10:37:15,220
    expect(r.ecart).toBeCloseTo(4.22, 2);          // nom de fichier : 10:37:11
    expect(r.memeDate).toBe(true);
    expect(r.note).toContain("10:37:11");
    expect(r.note).toContain("+4,2 s");
  });

  test("nouveau format : lignes de debut et de fin distinctes", async ({ page }) => {
    await page.goto("/index.html");
    const r = await page.evaluate(() => {
      const i = extraireInfoHorodatageTxt([
        "Fichier audio associe : ", "20261126/103711.WAV",
        "Date et heure de debut : 2026-11-26 10:37:11",
        "Date et heure de fin : 2026-11-26 11:01:32",
        "Duree (ms) : 1459780",
      ].join("\n"));
      return { methode: i.methode, incertitude: i.incertitudeS,
        debut: [i.debut.getHours(), i.debut.getMinutes(), i.debut.getSeconds()],
        fin: [i.fin.getHours(), i.fin.getMinutes(), i.fin.getSeconds()],
        ecart: i.ecartNomFichierS, note: noteHorodatageTxt(i) };
    });
    expect(r.methode).toBe("debut");
    expect(r.incertitude).toBe(1);
    expect(r.debut).toEqual([10, 37, 11]);
    expect(r.fin).toEqual([11, 1, 32]);
    expect(r.ecart).toBe(0);
    expect(r.note).toBeNull();
  });

  test("horloge non synchronisee, ou ancien format sans duree : pas d'heure de debut", async ({ page }) => {
    await page.goto("/index.html");
    const r = await page.evaluate(() => [
      extraireHorodatageTxt("Date et heure de debut : NON DISPONIBLE, horloge non synchronisee\nDate et heure de fin : NON DISPONIBLE, horloge non synchronisee\nDuree (ms) : 1000"),
      extraireHorodatageTxt("Date et heure : NON DISPONIBLE, horloge non synchronisee\nDuree (ms) : 1000"),
      extraireHorodatageTxt("Date et heure : 2026-11-26 11:01:35"),
      extraireHorodatageTxt(null),
    ]);
    expect(r).toEqual([null, null, null, null]);
  });
});

test.describe("phyphox.js — export ZIP et pauses", () => {
  test("chronologie du telephone Huawei reel : heure du premier START, pause de 20,457 s reinseree", async ({ page }) => {
    await page.goto("/index.html");
    const r = await page.evaluate((csv) => {
      const c = chronologiePhyphox(parserTimeCsvPhyphox(csv));
      return { t0: c.instantAbsoluDebut.getTime(), pauses: c.pauses,
        temps: reinsererPausesPhyphox([0, 100, 328.98, 328.9811729, 328.982, 1257.759], c) };
    }, TIME_CSV_HUAWEI);
    expect(r.t0).toBe(1795682571686);
    expect(r.pauses.length).toBe(1);
    expect(r.pauses[0].tReel).toBeCloseTo(328.981, 3);
    expect(r.pauses[0].dureeS).toBeCloseTo(20.457, 3);
    const attendu = [0, 100, 328.98, 328.9811729, 328.982 + 20.457, 1257.759 + 20.457];
    r.temps.forEach((t, i) => expect(t).toBeCloseTo(attendu[i], 2));
  });

  test("lireZip : fichiers deflate et stockes, noms avec dossier", async ({ page }) => {
    await page.goto("/index.html");
    const texte = "Time (s),x\n" + Array.from({ length: 2000 }, (_, i) => `${i / 100},${Math.sin(i)}`).join("\n");
    const zip = construireZip([
      { nom: "Raw Data.csv", contenu: texte },
      { nom: "meta/time.csv", contenu: TIME_CSV_HUAWEI, stocke: true },
    ]);
    const r = await page.evaluate(async (b64) => {
      const bin = atob(b64), buf = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
      const f = await lireZip(buf.buffer);
      const dec = new TextDecoder();
      return { noms: [...f.keys()], raw: dec.decode(f.get("Raw Data.csv")), time: dec.decode(f.get("meta/time.csv")) };
    }, zip.toString("base64"));
    expect(r.noms).toEqual(["Raw Data.csv", "meta/time.csv"]);
    expect(r.raw).toBe(texte);
    expect(r.time).toBe(TIME_CSV_HUAWEI);
  });
});

test.describe("onglet Trajet — depot des ZIP phyphox", () => {
  // WAV de 60 s ; TXT au nouveau format, debut 2026-11-26 09:42:41.
  async function chargerMesure(page, dir) {
    const wavPath = path.join(dir, "mesure.wav"), txtPath = path.join(dir, "mesure.txt");
    const n = 60 * 8000, canal = new Float64Array(n), amp = amplitudePourNiveauDbfs(-30);
    for (let i = 0; i < n; i++) canal[i] = amp * Math.sin(2 * Math.PI * 1000 * i / 8000);
    ecrireWavFichier(wavPath, 8000, [canal]);
    fsNode.writeFileSync(txtPath, construireCalibrationTxt([100])
      + "Date et heure de debut : 2026-11-26 09:42:41\nDate et heure de fin : 2026-11-26 09:43:41\nDuree (ms) : 60000\n");
    await page.goto("/index.html");
    await page.locator("#inputFichiers").setInputFiles([wavPath, txtPath]);
    await page.locator("#btnAnalyser").click();
    await page.locator("#tabsNav button").first().waitFor();
    await page.locator('#tabsNav button[data-onglet="vol"]').click();
  }

  // Accelerometre : 40 s de temps d'experience a 100 Hz, pause de 5 s a t = 10 s.
  function zipAccel(dir, nom, tSysDebut) {
    const lignes = [ENTETE_ACCEL];
    for (let i = 0; i <= 4000; i++) lignes.push(`${(i / 100).toFixed(2)},${Math.sin(i / 10).toFixed(4)},0,0,${Math.abs(Math.sin(i / 10)).toFixed(4)}`);
    const time = ['"event","experiment time","system time","system time text"',
      `"START",0,${tSysDebut.toFixed(3)},"x"`, `"PAUSE",10,${(tSysDebut + 10).toFixed(3)},"x"`, `"START",10,${(tSysDebut + 15).toFixed(3)},"x"`].join("\n");
    const p = path.join(dir, nom);
    fsNode.writeFileSync(p, construireZip([{ nom: "Raw Data.csv", contenu: lignes.join("\n") }, { nom: "meta/time.csv", contenu: time }]));
    return p;
  }

  test("accelerometre ZIP : pause reinseree, recalage automatique applique (heure du telephone coherente)", async ({ page }) => {
    const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-test-zip-"));
    await chargerMesure(page, dir);
    await expect(page.locator(".vol-note-horodatage")).toHaveCount(0);
    const tWav = await page.evaluate(() => new Date(2026, 10, 26, 9, 42, 41).getTime() / 1000);
    const depot = page.locator("#contenu-vol .vol-depot").nth(1);
    await depot.locator('input[type="file"]').setInputFiles(zipAccel(dir, "accel.zip", tWav + 10));
    await expect(depot.locator(".avertissement")).toBeHidden();
    await expect(depot.locator(".filename")).toContainText("1 pause réinsérée (5,0 s à 0:10)");
    await expect(depot.locator(".filename")).toContainText("recalage automatique : 10,0 s");
    const r = await page.evaluate(() => ({ dec: volDecalages.accel[0], tFin: volAccel[0].temps[volAccel[0].temps.length - 1], axes: !!volAccel[0].axes }));
    expect(r.dec).toBeCloseTo(10, 3);
    expect(r.tFin).toBeCloseTo(45, 3);
    expect(r.axes).toBe(true);
    expect(parseFloat(await depot.locator(".vol-decalage input").inputValue())).toBeCloseTo(10, 3);
  });

  test("garde-fou : horloge du telephone fausse (2022), recalage non applique et signale", async ({ page }) => {
    const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-test-zip-"));
    await chargerMesure(page, dir);
    const depot = page.locator("#contenu-vol .vol-depot").nth(1);
    await depot.locator('input[type="file"]').setInputFiles(zipAccel(dir, "accel-2022.zip", 1667459077.152));
    await expect(depot.locator(".filename")).toContainText("décalage non appliqué");
    expect(await page.evaluate(() => volDecalages.accel[0] || 0)).toBe(0);
  });

  test("GPS ZIP sans aucune position (export reel vide) : message explicite", async ({ page }) => {
    const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-test-zip-"));
    await chargerMesure(page, dir);
    const p = path.join(dir, "gps-vide.zip");
    fsNode.writeFileSync(p, construireZip([{ nom: "Raw Data.csv", contenu: ENTETE_GPS + "\n" }, { nom: "meta/time.csv", contenu: TIME_CSV_HUAWEI }]));
    const depot = page.locator("#contenu-vol .vol-depot").nth(0);
    await depot.locator('input[type="file"]').setInputFiles(p);
    await expect(depot.locator(".avertissement")).toBeVisible();
    await expect(depot.locator(".avertissement")).toContainText("aucune position");
  });

  test("ancien TXT : note d'incertitude sous le titre", async ({ page }) => {
    const dir = await fsNode.promises.mkdtemp(path.join(os.tmpdir(), "aac-test-zip-"));
    const wavPath = path.join(dir, "103711.wav"), txtPath = path.join(dir, "103711.txt");
    const n = 4 * 8000, canal = new Float64Array(n), amp = amplitudePourNiveauDbfs(-30);
    for (let i = 0; i < n; i++) canal[i] = amp * Math.sin(2 * Math.PI * 1000 * i / 8000);
    ecrireWavFichier(wavPath, 8000, [canal]);
    fsNode.writeFileSync(txtPath, construireCalibrationTxt([100]) + TXT_ANCIEN + "\n");
    await page.goto("/index.html");
    await page.locator("#inputFichiers").setInputFiles([wavPath, txtPath]);
    await page.locator("#btnAnalyser").click();
    await page.locator("#tabsNav button").first().waitFor();
    await page.locator('#tabsNav button[data-onglet="vol"]').click();
    await expect(page.locator("#contenu-vol h3")).toContainText("26/11/2026 à 10:37:15");
    await expect(page.locator(".vol-note-horodatage")).toContainText("fin − durée");
  });
});
