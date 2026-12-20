// Produit les figures du rapport avec l'analyseur lui-meme (index.html),
// pilote par Playwright : charge le WAV et le TXT, les exports phyphox des
// accelerometres et du GPS, recale les telephones par correlation (bouton
// de l'onglet Trajet), renseigne les roles de l'onglet Exposition patient,
// puis enregistre en PNG chaque graphique (canvas) des onglets Voie,
// Comparaison, Trajet et Exposition patient, et une capture des tableaux.
//
// Usage (depuis la racine du depot) :
//   node outils/depouillement/figures_analyseur.js <dossier_donnees> <dossier_sortie> [roles.json] [--wav NOM]
// Dossier de donnees range en sous-dossiers (audio/, accelero/<appareil>/,
// gps/<appareil>/ ; doublons/ ignore) ou a plat (ancien rangement), comme
// depouillement.inventaire. --wav : WAV a charger quand audio/ en contient plusieurs.
// roles.json : meme fichier que depouillement.py (micro_interieur,
// micro_exterieur, transmissibilite.entree / .sortie = deviceModel).
const { chromium } = require("@playwright/test");
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");
const http = require("http");

const argv = process.argv.slice(2);
const iWav = argv.indexOf("--wav");
const wavChoisi = iWav >= 0 ? argv.splice(iWav, 2)[1] : null;
const [dossierDonnees, dossierSortie, cheminRoles] = argv;
if (!dossierDonnees || !dossierSortie) { console.error("Usage : node figures_analyseur.js <donnees> <sortie> [roles.json]"); process.exit(2); }
const racine = path.resolve(__dirname, "..", "..");
const roles = cheminRoles ? JSON.parse(fs.readFileSync(cheminRoles, "utf8")) : {};
if (!process.env.INVENTAIRE_SEUL) fs.mkdirSync(dossierSortie, { recursive: true });

// Fichiers de la campagne, en chemins relatifs a dossierDonnees. Les ZIP sont
// tries sur leur nom de fichier seul : meme ordre qu'avec le rangement a plat
// (roles.accel_ordre en depend).
function inventaire(dossier, wavVoulu) {
  const estDossier = (rel) => fs.existsSync(path.join(dossier, rel)) && fs.statSync(path.join(dossier, rel)).isDirectory();
  const lister = (rel) => fs.readdirSync(path.join(dossier, rel)).map(f => path.join(rel, f)).filter(f => fs.statSync(path.join(dossier, f)).isFile());
  const sousDossiers = (rel) => estDossier(rel) ? fs.readdirSync(path.join(dossier, rel)).map(d => path.join(rel, d)).filter(estDossier) : [];
  const range = ["audio", "accelero", "gps"].some(estDossier);
  const fichiersAudio = range ? (estDossier("audio") ? lister("audio") : []) : lister(".");
  const zips = (range ? ["accelero", "gps"].flatMap(sousDossiers).flatMap(lister) : fichiersAudio).filter(f => /\.zip$/i.test(f));
  // comparaison par code de caractere, comme le .sort() de l'ancien rangement a plat
  const cmp = (x, y) => (x < y ? -1 : x > y ? 1 : 0);
  const parNom = (a, b) => cmp(path.basename(a), path.basename(b)) || cmp(a, b);
  const wavs = fichiersAudio.filter(f => /\.wav$/i.test(f)).sort(parNom);
  let wav = null;
  if (wavVoulu) wav = wavs.find(f => path.basename(f).toLowerCase() === wavVoulu.toLowerCase() || path.parse(f).name.toLowerCase() === path.parse(wavVoulu).name.toLowerCase());
  else if (wavs.length === 1) wav = wavs[0];
  if (!wav) throw new Error(`WAV introuvable ou ambigu dans ${dossier} (${wavs.map(f => path.basename(f)).join(", ") || "aucun"}) : choisir avec --wav`);
  const txt = fichiersAudio.find(f => f.toLowerCase() === wav.toLowerCase().replace(/\.wav$/, ".txt"));
  return {
    range, wav, txt,
    accs: zips.filter(f => /^acc.*\.zip$/i.test(path.basename(f))).sort(parNom),
    gps: zips.filter(f => /gps.*\.zip$/i.test(path.basename(f))).sort(parNom),
  };
}

function attendreServeur(url, delaiMs) {
  const fin = Date.now() + delaiMs;
  return new Promise((ok, ko) => {
    (function essai() {
      http.get(url, r => { r.resume(); ok(); }).on("error", () => Date.now() > fin ? ko(new Error("serveur absent")) : setTimeout(essai, 200));
    })();
  });
}

async function enregistrerCanvas(page, selecteur, prefixe) {
  const images = await page.evaluate((sel) => {
    viderDessinsEnAttente();
    return Array.from(document.querySelectorAll(sel + " canvas")).filter(c => c.width > 0 && c.offsetParent !== null)
      .map(c => ({ id: c.id || "canvas", url: c.toDataURL("image/png") }));
  }, selecteur);
  const noms = [];
  for (const { id, url } of images) {
    const nom = `${prefixe}_${id.replace(/^c-/, "")}.png`;
    fs.writeFileSync(path.join(dossierSortie, nom), Buffer.from(url.split(",")[1], "base64"));
    noms.push(nom);
  }
  return noms;
}

// INVENTAIRE_SEUL=1 : affiche les fichiers retenus et s'arrete (controle du rangement).
if (process.env.INVENTAIRE_SEUL) { console.log(JSON.stringify(inventaire(dossierDonnees, wavChoisi), null, 1)); process.exit(0); }

(async () => {
  const serveur = spawn(process.execPath, [path.join(racine, "tests", "static-server.js")], { cwd: racine, stdio: "ignore" });
  const journal = {};
  try {
    await attendreServeur("http://127.0.0.1:4173/index.html", 10000);
    const navigateur = await chromium.launch();
    const page = await navigateur.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2 });
    page.setDefaultTimeout(600000);
    const erreurs = [];
    page.on("pageerror", e => erreurs.push(e.message));
    await page.goto("http://127.0.0.1:4173/index.html");

    const { wav, txt, accs, gps } = inventaire(dossierDonnees, wavChoisi);
    console.log("Chargement de", wav, "et", txt);
    await page.locator("#inputFichiers").setInputFiles([path.join(dossierDonnees, wav), path.join(dossierDonnees, txt)]);
    await page.locator("#btnAnalyser").waitFor({ state: "visible" });
    await page.waitForFunction(() => !document.getElementById("btnAnalyser").disabled);
    const t0 = Date.now();
    await page.locator("#btnAnalyser").click();
    await page.locator("#tabsNav button").first().waitFor();
    journal.dureeAnalyseS = (Date.now() - t0) / 1000;
    console.log(`Analyse : ${journal.dureeAnalyseS.toFixed(0)} s`);

    // Tableaux de synthese et de qualite (captures d'ecran)
    await page.locator("#panelSynthese").screenshot({ path: path.join(dossierSortie, "analyseur_tableau_synthese.png") });
    await page.locator("#panelQualite").screenshot({ path: path.join(dossierSortie, "analyseur_tableau_qualite.png") });
    journal.qualite = await page.evaluate(() => ({ discontinuites: discontinuitesWav(), voies: voiesAnalysees().map(v => resultatsBase[v].qualite) }));

    // Onglets Voie et Comparaison
    const onglets = await page.evaluate(() => Array.from(document.querySelectorAll("#tabsNav button")).map(b => b.dataset.onglet));
    journal.figures = [];
    for (const id of onglets.filter(o => o.startsWith("voie"))) {
      console.log("Onglet", id);
      await page.evaluate((o) => activerOnglet(o), id);
      await page.waitForTimeout(500);
      journal.figures.push(...await enregistrerCanvas(page, `#contenu-${id}`, `analyseur_${id}`));
    }
    await page.evaluate(() => activerOnglet("comparaison"));
    await page.waitForTimeout(800);
    journal.figures.push(...await enregistrerCanvas(page, "#contenu-comparaison", "analyseur_comparaison"));

    // Onglet Trajet : mode ambulance, depots phyphox, recalage par correlation
    console.log("Onglet Trajet");
    await page.evaluate(() => activerOnglet("vol"));
    await page.selectOption("#vol-mode-transport", "ambulance");
    const depots = page.locator("#contenu-vol .vol-depot");
    journal.trajet = { gps: [], accel: [] };
    if (gps.length) {
      await depots.nth(0).locator('input[type="file"]').setInputFiles(path.join(dossierDonnees, gps[gps.length - 1]));
      await page.waitForTimeout(500);
      journal.trajet.gps.push({ fichier: path.basename(gps[gps.length - 1]), message: (await depots.nth(0).locator(".avertissement").textContent()).trim() });
    }
    for (let i = 0; i < accs.length; i++) {
      const depot = depots.nth(1 + i);
      await depot.locator('input[type="file"]').setInputFiles(path.join(dossierDonnees, accs[i]));
      await page.waitForFunction((k) => volAccel[k], i);
      const charge = (await depot.locator(".filename").textContent()).trim();
      await depot.locator(".vol-recaler-correlation").click();
      const resultat = (await depot.locator(".vol-resultat-correlation").textContent()).trim();
      const modele = await page.evaluate(k => volAccel[k].nomFichier, i);
      journal.trajet.accel.push({ fichier: path.basename(accs[i]), charge, resultat, decalage: await page.evaluate(k => volDecalages.accel[k], i), modele });
      console.log(" ", accs[i], "->", resultat);
    }
    await page.evaluate(() => redessinerVol());
    await page.waitForTimeout(800);
    journal.figures.push(...await enregistrerCanvas(page, "#contenu-vol", "analyseur_trajet"));
    await page.locator("#contenu-vol .vol-depots").screenshot({ path: path.join(dossierSortie, "analyseur_trajet_depots.png") });

    // Onglet Exposition patient
    console.log("Onglet Exposition patient");
    const modeles = await page.evaluate(() => volAccel.map(a => a ? a.nomFichier : null));
    // Le modele du telephone n'est pas dans le nom du fichier : l'ordre des
    // depots suit l'ordre alphabetique des ZIP ; roles.transmissibilite
    // donne entree/sortie par deviceModel, rapproche ici via accelOrdre.
    const ordre = (roles.accel_ordre || []);
    const idx = (m) => ordre.indexOf(m);
    const tr = roles.transmissibilite || {};
    await page.evaluate(({ mi, me, sup, pla }) => {
      patRoles.micInt = mi; patRoles.micExt = me;
      patRoles.accSupport = sup; patRoles.accPlancher = pla;
      patRoles.vertSupport = 2; patRoles.vertPlancher = 2;
      return activerOnglet("patient");
    }, { mi: roles.micro_interieur ?? null, me: roles.micro_exterieur ?? null, sup: idx(tr.sortie) >= 0 ? idx(tr.sortie) : null, pla: idx(tr.entree) >= 0 ? idx(tr.entree) : null });
    await page.locator("#btnCalculPatient").click();
    await page.waitForFunction(() => !patCalculEnCours && patResultats);
    await page.waitForTimeout(1500);
    journal.figures.push(...await enregistrerCanvas(page, "#contenu-patient", "analyseur_patient"));
    const tables = page.locator("#contenu-patient table");
    for (let k = 0; k < await tables.count(); k++) await tables.nth(k).screenshot({ path: path.join(dossierSortie, `analyseur_patient_tableau_${k + 1}.png`) });
    journal.patient = await page.evaluate(() => {
      const r = patResultats, s = (x) => x && !x.erreur ? { fichier: x.nomFichier, fs: x.fs, av: x.av, aw: x.aw, vdv: x.vdv, vdvTotal: x.vdvTotal, mtvv: x.mtvv, crete: x.crete, rms120: x.rms120, rmsLarge: x.rmsLarge, dureeValide: x.dureeValide, trous: x.trous } : x;
      return { t0: r.t0, t1: r.t1, laeqInt: r.bruit && r.bruit.int.laeq, laeqExt: r.bruit && r.bruit.ext.laeq, support: s(r.support), plancher: s(r.plancher), erreurBruit: r.erreurBruit };
    });
    journal.modelesDeposes = modeles;
    journal.erreursPage = erreurs;
    fs.writeFileSync(path.join(dossierSortie, "analyseur_journal.json"), JSON.stringify(journal, null, 1));
    console.log(`${journal.figures.length} figures ; erreurs de page : ${erreurs.length}`);
    await navigateur.close();
  } finally {
    serveur.kill();
  }
})().catch(e => { console.error(e); process.exit(1); });
