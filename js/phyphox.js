"use strict";
/* =========================================================================
   PHYPHOX.JS — parseur tolerant des exports CSV de l'application phyphox
   (GPS/localisation, accelerometre "acceleration lineaire"), pour l'onglet
   "Vol". Les noms de colonnes varient selon la version de l'app et la
   langue du telephone : la detection se fait par mots-cles, pas par
   position fixe.

   Format phyphox usuel (export CSV d'un capteur) : une ligne d'en-tete,
   puis une ligne par echantillon. Le separateur est "," en general, mais
   certains telephones configures en locale europeenne exportent avec ";"
   comme separateur de colonnes et "," comme separateur decimal : les deux
   formes sont acceptees ici.

   D'apres la documentation et le forum officiels de phyphox (consultes en
   session), l'export CSV simple d'un capteur ne contient PAS d'horodatage
   absolu (heure systeme) : seulement un temps relatif en secondes depuis le
   debut de l'enregistrement. Le format JSON/zip complet peut en contenir
   un, sous une forme non garantie selon la version. Par prudence, cette
   detection reste tolerante (voir trouverColonneTempsAbsolu) mais NE DOIT
   PAS etre consideree comme fiable sans verification sur un export reel :
   le reglage manuel du decalage (vol.js) est le filet de securite.
   ========================================================================= */

function normaliserTexteColonne(s) {
  return s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
}

function detecterSeparateurCsv(ligneEntete) {
  const nPointVirgule = (ligneEntete.match(/;/g) || []).length;
  const nVirgule = (ligneEntete.match(/,/g) || []).length;
  return nPointVirgule > nVirgule ? ";" : ",";
}

function analyserCsvPhyphox(texte) {
  const lignes = texte.split(/\r\n|\n|\r/).filter(l => l.trim().length > 0);
  if (!lignes.length) throw new Error("Fichier CSV vide.");
  const sep = detecterSeparateurCsv(lignes[0]);

  const entetes = lignes[0].split(sep).map(c => c.trim().replace(/^"|"$/g, ""));
  const entetesNorm = entetes.map(normaliserTexteColonne);

  const donnees = [];
  for (let i = 1; i < lignes.length; i++) {
    const cellules = lignes[i].split(sep).map(c => {
      c = c.trim().replace(/^"|"$/g, "");
      if (sep === ";") c = c.replace(",", ".");
      return parseFloat(c);
    });
    donnees.push(cellules);
  }
  return { entetes, entetesNorm, donnees };
}

function trouverColonne(entetesNorm, motsCles, exclusions) {
  exclusions = exclusions || [];
  for (let i = 0; i < entetesNorm.length; i++) {
    const h = entetesNorm[i];
    if (exclusions.some(ex => h.includes(ex))) continue;
    if (motsCles.some(mc => h.includes(mc))) return i;
  }
  return -1;
}

// Colonne d'axe (x, y ou z) d'un capteur vectoriel : le mot-cle doit
// apparaitre comme lettre isolee (pas a l'interieur d'un autre mot), dans
// une colonne qui contient par ailleurs "acceleration".
function trouverColonneAxe(entetesNorm, axe) {
  const re = new RegExp("(^|[^a-z])" + axe + "([^a-z]|$)");
  for (let i = 0; i < entetesNorm.length; i++) {
    if (entetesNorm[i].includes("acceleration") && re.test(entetesNorm[i])) return i;
  }
  return -1;
}

// Cf. avertissement en tete de fichier : detection defensive, non garantie
// fiable. Une colonne "system time" / "temps systeme" / "unix" / "epoch"
// dont la premiere valeur ressemble a un temps Unix (secondes depuis 1970,
// donc > 1e9) est interpretee comme horodatage absolu de depart.
function trouverColonneTempsAbsolu(entetesNorm) {
  return trouverColonne(entetesNorm, ["system time", "temps systeme", "unix", "epoch"]);
}

function extraireInstantAbsoluDebut(entetesNorm, donnees) {
  const iAbs = trouverColonneTempsAbsolu(entetesNorm);
  if (iAbs < 0) return null;
  for (const ligne of donnees) {
    const v = ligne[iAbs];
    if (isFinite(v) && v > 1e9) return new Date(v * 1000);
  }
  return null;
}

function parserGpsPhyphox(texte) {
  const { entetesNorm, donnees } = analyserCsvPhyphox(texte);
  const iT = trouverColonne(entetesNorm, ["time", "temps"]);
  const iLat = trouverColonne(entetesNorm, ["latitude"]);
  const iLon = trouverColonne(entetesNorm, ["longitude"]);
  const iAlt = trouverColonne(entetesNorm, ["height", "altitude", "hauteur"], ["accuracy", "precision"]);
  // Vitesse fournie par le recepteur GPS (effet Doppler, en m/s) : plus
  // fiable que la derivee des positions, surtout en ville. Facultative.
  const iVit = trouverColonne(entetesNorm, ["velocity", "vitesse", "speed"], ["accuracy", "precision"]);

  if (iT < 0 || iLat < 0 || iLon < 0) {
    throw new Error("Fichier non reconnu comme export GPS phyphox : colonnes temps/latitude/longitude introuvables. Verifiez qu'il s'agit bien d'un export du capteur \"Localisation\" (GPS).");
  }

  const temps = [], lat = [], lon = [], alt = [], vitesse = [];
  for (const l of donnees) {
    if (!isFinite(l[iT]) || !isFinite(l[iLat]) || !isFinite(l[iLon])) continue;
    temps.push(l[iT]); lat.push(l[iLat]); lon.push(l[iLon]);
    alt.push(iAlt >= 0 && isFinite(l[iAlt]) ? l[iAlt] : null);
    vitesse.push(iVit >= 0 && isFinite(l[iVit]) && l[iVit] >= 0 ? l[iVit] : null);
  }
  if (!temps.length) throw new Error(donnees.length
    ? "Export GPS phyphox reconnu, mais aucune ligne de donnees valide n'a ete trouvee."
    : "Export GPS phyphox sans aucune position (en-tete seul) : le telephone n'a obtenu aucun point de localisation pendant l'enregistrement (pas de fix GPS, localisation refusee ou desactivee, ou economie d'energie qui coupe le GPS ecran eteint).");

  return {
    temps, lat, lon, alt,
    altitudeDisponible: iAlt >= 0,
    vitesse: iVit >= 0 ? vitesse : null, // m/s, null par point si absente
    instantAbsoluDebut: extraireInstantAbsoluDebut(entetesNorm, donnees),
  };
}

function magnitude3(x, y, z) { return Math.sqrt(x*x + y*y + z*z); }

function parserAccelPhyphox(texte) {
  const { entetesNorm, donnees } = analyserCsvPhyphox(texte);
  const iT = trouverColonne(entetesNorm, ["time", "temps"]);
  if (iT < 0) throw new Error("Fichier non reconnu comme export accelerometre phyphox : colonne de temps introuvable.");

  const iX = trouverColonneAxe(entetesNorm, "x");
  const iY = trouverColonneAxe(entetesNorm, "y");
  const iZ = trouverColonneAxe(entetesNorm, "z");
  const parAxes = iX >= 0 && iY >= 0 && iZ >= 0;

  let iMag = -1;
  if (!parAxes) iMag = trouverColonne(entetesNorm, ["acceleration"]);
  if (!parAxes && iMag < 0) {
    throw new Error("Fichier non reconnu comme export accelerometre phyphox : colonnes d'acceleration (x/y/z ou magnitude) introuvables. Verifiez qu'il s'agit bien d'un export du capteur \"Acceleration lineaire\".");
  }

  const temps = [], magnitude = [];
  // Composantes par axe (onglet Exposition patient : spectres, ponderations
  // ISO 2631-1), conservees seulement quand les trois axes sont presents.
  const ax = [], ay = [], az = [];
  for (const l of donnees) {
    if (!isFinite(l[iT])) continue;
    let m;
    if (parAxes && isFinite(l[iX]) && isFinite(l[iY]) && isFinite(l[iZ])) {
      m = magnitude3(l[iX], l[iY], l[iZ]);
      ax.push(l[iX]); ay.push(l[iY]); az.push(l[iZ]);
    }
    else if (!parAxes && iMag >= 0 && isFinite(l[iMag])) m = Math.abs(l[iMag]);
    else continue;
    temps.push(l[iT]); magnitude.push(m);
  }
  if (!temps.length) throw new Error("Export accelerometre phyphox reconnu, mais aucune ligne de donnees valide n'a ete trouvee.");

  return {
    temps, magnitude, parAxes,
    axes: parAxes ? [ax, ay, az] : null,
    instantAbsoluDebut: extraireInstantAbsoluDebut(entetesNorm, donnees),
  };
}

/* =========================================================================
   EXPORT ZIP PHYPHOX (v1.11)
   Le bouton "Exporter" de phyphox (et la telecommande) produit un ZIP :
     Raw Data.csv    les mesures, temps en "temps d'experience" ;
     meta/time.csv   une ligne par evenement START / PAUSE avec l'heure
                     systeme du telephone (secondes Unix, UTC) ;
     meta/device.csv le modele et les capteurs du telephone.
   Verifie sur les exports reels de la premiere campagne ambulance
   (phyphox 1.2.1) : le temps de Raw Data.csv EXCLUT les pauses (il reprend
   a la valeur de la pause, sans saut). Lire meta/time.csv permet a la fois
   d'obtenir l'heure absolue du debut et de reinserer les pauses dans la
   chronologie, faute de quoi tout ce qui suit une pause est decale de sa
   duree.
   ========================================================================= */

// Lecteur ZIP minimal (repertoire central, methodes 0 "stocke" et 8
// "deflate"), decompression native du navigateur (DecompressionStream).
// Renvoie Map(nom -> Uint8Array).
async function lireZip(buffer) {
  const dv = new DataView(buffer);
  let fin = -1;
  for (let i = buffer.byteLength - 22; i >= Math.max(0, buffer.byteLength - 65557); i--) {
    if (dv.getUint32(i, true) === 0x06054b50) { fin = i; break; }
  }
  if (fin < 0) throw new Error("Archive ZIP illisible (fin de repertoire central introuvable).");
  const nEntrees = dv.getUint16(fin + 10, true);
  let pos = dv.getUint32(fin + 16, true);
  const fichiers = new Map();
  const decodeur = new TextDecoder();
  for (let k = 0; k < nEntrees; k++) {
    if (dv.getUint32(pos, true) !== 0x02014b50) throw new Error("Archive ZIP illisible (repertoire central corrompu).");
    const methode = dv.getUint16(pos + 10, true);
    const tailleComp = dv.getUint32(pos + 20, true);
    const lNom = dv.getUint16(pos + 28, true), lExtra = dv.getUint16(pos + 30, true), lCom = dv.getUint16(pos + 32, true);
    const offLocal = dv.getUint32(pos + 42, true);
    const nom = decodeur.decode(new Uint8Array(buffer, pos + 46, lNom));
    pos += 46 + lNom + lExtra + lCom;
    if (nom.endsWith("/")) continue;
    const debutDonnees = offLocal + 30 + dv.getUint16(offLocal + 26, true) + dv.getUint16(offLocal + 28, true);
    const brut = new Uint8Array(buffer, debutDonnees, tailleComp);
    if (methode === 0) fichiers.set(nom, brut);
    else if (methode === 8) {
      const flux = new Blob([brut]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
      fichiers.set(nom, new Uint8Array(await new Response(flux).arrayBuffer()));
    } else throw new Error(`Archive ZIP : methode de compression ${methode} non prise en charge (${nom}).`);
  }
  return fichiers;
}

// meta/time.csv -> [{ evenement: "START"|"PAUSE", tExp, tSys }] (tSys en s Unix).
function parserTimeCsvPhyphox(texte) {
  const evts = [];
  for (const ligne of texte.split(/\r\n|\n|\r/).slice(1)) {
    const c = ligne.split(/[,;]/).map(s => s.trim().replace(/^"|"$/g, ""));
    if (c.length < 3) continue;
    const tExp = parseFloat(c[1]), tSys = parseFloat(c[2]);
    if (!/^(START|PAUSE)$/i.test(c[0]) || !isFinite(tExp) || !isFinite(tSys)) continue;
    evts.push({ evenement: c[0].toUpperCase(), tExp, tSys });
  }
  return evts;
}

// Pauses et heure de debut d'apres les evenements de meta/time.csv.
// Renvoie { instantAbsoluDebut: Date, segments: [{ tExp, decalage }], pauses:
// [{ tReel, dureeS }] } : un echantillon de temps d'experience t, pris apres
// le START d'indice k, est a t + segments[k].decalage secondes du premier
// START (decalage = duree cumulee des pauses precedentes).
function chronologiePhyphox(evts) {
  const starts = evts.filter(e => e.evenement === "START");
  if (!starts.length) return null;
  const t0 = starts[0].tSys;
  const segments = starts.map(s => ({ tExp: s.tExp, decalage: (s.tSys - t0) - s.tExp }));
  const pauses = [];
  for (let k = 1; k < segments.length; k++) {
    const dureeS = segments[k].decalage - segments[k-1].decalage;
    pauses.push({ tReel: starts[k].tExp + segments[k-1].decalage, dureeS });
  }
  return { instantAbsoluDebut: new Date(t0 * 1000), segments, pauses };
}

// Reinsere les pauses dans un tableau de temps d'experience (croissant).
function reinsererPausesPhyphox(temps, chrono) {
  if (!chrono || chrono.segments.length < 2) return temps;
  const segs = chrono.segments;
  const out = new Array(temps.length);
  let k = 0;
  for (let i = 0; i < temps.length; i++) {
    // Un echantillon pile a l'instant de reprise appartient au segment qui
    // commence (le temps d'experience a la PAUSE et au START suivant est le
    // meme) ; les echantillons sont croissants, k ne fait qu'avancer.
    while (k + 1 < segs.length && temps[i] > segs[k+1].tExp) k++;
    out[i] = temps[i] + segs[k].decalage;
  }
  return out;
}

// Lit un fichier phyphox (CSV seul ou ZIP d'export) et le parse avec
// `parseur` (parserGpsPhyphox ou parserAccelPhyphox). Pour un ZIP, temps
// recales (pauses reinserees), heure absolue de debut lue dans
// meta/time.csv, et description des pauses dans donnees.pauses.
async function lireFichierPhyphox(fichier, parseur) {
  const estZip = /\.zip$/i.test(fichier.name);
  if (!estZip) return parseur(await fichier.text());
  const fichiers = await lireZip(await fichier.arrayBuffer());
  const decodeur = new TextDecoder();
  let nomCsv = null;
  for (const nom of fichiers.keys()) if (/(^|\/)raw data\.csv$/i.test(nom)) { nomCsv = nom; break; }
  if (!nomCsv) for (const nom of fichiers.keys()) if (/\.csv$/i.test(nom) && !/(^|\/)meta\//i.test(nom)) { nomCsv = nom; break; }
  if (!nomCsv) throw new Error("Archive phyphox sans fichier de mesures (Raw Data.csv introuvable).");
  const donnees = parseur(decodeur.decode(fichiers.get(nomCsv)));
  let nomTime = null;
  for (const nom of fichiers.keys()) if (/(^|\/)meta\/time\.csv$/i.test(nom)) { nomTime = nom; break; }
  donnees.pauses = [];
  if (nomTime) {
    const chrono = chronologiePhyphox(parserTimeCsvPhyphox(decodeur.decode(fichiers.get(nomTime))));
    if (chrono) {
      donnees.temps = reinsererPausesPhyphox(donnees.temps, chrono);
      donnees.instantAbsoluDebut = chrono.instantAbsoluDebut;
      donnees.pauses = chrono.pauses;
    }
  }
  return donnees;
}
