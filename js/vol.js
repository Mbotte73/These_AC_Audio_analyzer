"use strict";
/* =========================================================================
   VOL.JS — onglet "Vol" : recalage temporel et visualisation conjointe du
   WAV (Teensy, deja analyse par app.js/dsp.js), d'un export GPS phyphox et
   d'un nombre variable d'exports accelerometre phyphox (0 a VOL_MAX_ACCEL
   telephones esclaves, selon le vol), sur une carte satellite (Leaflet) et
   trois graphiques empiles a zoom lie.

   Reutilise sans les recalculer : le parseur WAV (dsp.js), le niveau LAeq
   court terme deja calcule par voie dans resultatsBase (app.js), et les
   utilitaires de dessin Canvas (charts.js). N'ajoute que ce qui est propre
   au vol : parsing phyphox (phyphox.js), horodatage, recalage, carte, KML.
   ========================================================================= */

let volGps = null;                 // { temps, lat, lon, alt, altitudeDisponible, instantAbsoluDebut, nomFichier }

// Accelerometres esclaves : nombre variable selon le vol (0 a VOL_MAX_ACCEL),
// une zone de depot par element du tableau. volAccel[i] = donnees parsees
// (ou null si la zone i est encore vide) ; volDecalages.accel[i] = decalage
// (s) de cette meme zone, independant de volAccel (un decalage peut avoir
// ete regle a la main avant meme qu'un fichier y soit depose).
const VOL_MAX_ACCEL = 4;
let volAccel = [];
let volNombreZonesAccel = 2;        // zones de depot affichees (2 par defaut, "+ Ajouter" jusqu'a VOL_MAX_ACCEL)
let volDecalages = { gps: 0, accel: [] }; // secondes ajoutees au temps natif du fichier phyphox pour rejoindre le temps WAV
let volZoomMin = null, volZoomMax = null; // minutes ; null = domaine complet
let volSurvolMinutes = null;
let volDragEtat = null;
let volCanvases = null;
let volMapInstance = null, volTrajectoireLayer = null, volCurseurMarker = null;
let volEcouteursGlobauxInstalles = false;
let volRedessinPlanifie = false;

// Horloge de lecture animee (Tache A) : etat unique, avance par
// requestAnimationFrame (temps reel ecoule x vitesse). Tous les elements
// visuels (troncature des 3 courbes, ligne verticale, marqueur carte) sont
// de simples fonctions de volLecturePosition, pas des horloges separees.
// volLecturePosition === null : mode normal (pas de lecture entamee), les 3
// courbes s'affichent completes comme aujourd'hui, aucune ligne verticale ;
// des qu'elle est non-nulle (lecture demarree ou glissiere utilisee au moins
// une fois), l'onglet passe en "mode lecture" (cf. volModeLectureActif()).
let volLecturePosition = null;   // minutes, dans le domaine du vol
let volLectureEnCours = false;
let volLectureVitesse = 60;      // x1, x10, x60, x300 (defaut x60 : vol de plusieurs dizaines de minutes)
let volLectureFrameId = null;
let volLectureDernierTs = null;
let volControlesLecture = null;  // { btnPlay, slider, labelTemps } (references DOM)

// Couleur de la trace GPS (Tache B) : bascule altitude / niveau sonore
// moyen, altitude par defaut pour ne rien changer a l'usage existant.
let volCouleurTrace = "altitude";     // "altitude" | "vitesse" | "son"

// Type de transport : le meme onglet sert a l'helicoptere et a l'ambulance.
// Seuls changent le 1er graphique (altitude ou vitesse), les couleurs de
// trace proposees, la vitesse maximale plausible (rejet des points GPS
// aberrants : 150 m/s pour l'helicoptere, marge large car vitesse sol = vitesse
// air + vent ; 60 m/s pour l'ambulance) et l'export KML (3D ou au sol).
const VOL_MODES = {
  helico:    { libelle: "Hélicoptère", nom: "Vol",    vitesseMaxMs: 150, couleurs: ["altitude", "vitesse", "son"], couleurDefaut: "altitude" },
  ambulance: { libelle: "Ambulance",   nom: "Trajet", vitesseMaxMs: 60,  couleurs: ["vitesse", "son"],             couleurDefaut: "vitesse" },
};
const VOL_LIBELLES_COULEUR = { altitude: "Altitude", vitesse: "Vitesse", son: "Niveau sonore" };
let volModeTransport = "helico";
function volMode() { return VOL_MODES[volModeTransport]; }
// Ecart sans position au-dela duquel on considere le signal GPS perdu
// (tunnel, parking couvert) : pas de segment trace, pas de vitesse calculee.
const VOL_GPS_TROU_S = 10;
let volInclureVoiesFaibles = false;   // reintegrer dans la moyenne les voies signalees "niveau anormalement faible"
let volControleCouleurTrace = null;   // { sel, optSon }
let volLegendeCouleurTrace = null;    // { min, titre, max }
// Cache de calculerAvertissementsNiveaux(niveauxRapidesParVoie()) (app.js) :
// ce calcul relit l'integralite du signal brut de chaque voie (leq(), cout
// O(n)) ; recalcule une seule fois par (re)rendu de l'onglet (rendreOngletVol)
// plutot qu'a chaque frame de lecture ou chaque survol souris, qui appellent
// redessinerVol() jusqu'a 60 fois par seconde (cf. volVoiesValides()).
let volAvertissementsNiveauxCache = null;

/* ------------------------------------------------------------- horodatage */
// Le fichier .TXT ecrit par le firmware Teensy (cf. projet_enregistreur.ino)
// est ecrit A L'ARRET de l'enregistrement. Deux formats :
//  - depuis la v1.11 du firmware : "Date et heure de debut : AAAA-MM-JJ
//    HH:MM:SS" (heure RTC memorisee au demarrage) et "Date et heure de fin :
//    ..." ;
//  - avant : une seule ligne "Date et heure : ...", qui est l'heure de FIN
//    (lue a l'ecriture du TXT), et non celle du debut comme le supposait
//    l'analyseur jusqu'a la v1.10. Le debut s'en deduit en retirant "Duree
//    (ms)", a quelques secondes pres (resolution d'une seconde de la RTC aux
//    deux bouts, delai de fermeture du fichier, blocs audio perdus non
//    comptes) : l'ecart avec l'heure portee par le nom du fichier (HHMMSS,
//    lue a la creation du fichier) est donne a titre de controle.
// "NON DISPONIBLE" (horloge non synchronisee) : aucun horodatage.
// Les heures sont celles de la RTC, sans fuseau : interpretees ici dans le
// fuseau du navigateur, comme l'heure systeme des telephones.
const HORODATAGE_TXT_RE = "(\\d{4})-(\\d{2})-(\\d{2})[ T](\\d{2}):(\\d{2}):(\\d{2})";
function dateTxt(texte, prefixe) {
  const m = new RegExp(prefixe + "\\s*:\\s*" + HORODATAGE_TXT_RE).exec(texte);
  if (!m) return null;
  return new Date(Number(m[1]), Number(m[2])-1, Number(m[3]), Number(m[4]), Number(m[5]), Number(m[6]));
}

// Renvoie { debut, fin, methode, incertitudeS, debutNomFichier, ecartNomFichierS }
// ou null. methode : "debut" (ligne de debut, nouveaux fichiers) ou
// "fin-moins-duree" (anciens fichiers). incertitudeS : 1 s pour la ligne de
// debut (resolution de la RTC) ; null pour l'estimation (quelques secondes,
// non bornee : voir ecartNomFichierS).
function extraireInfoHorodatageTxt(texte) {
  if (!texte) return null;
  const debutLu = dateTxt(texte, "Date et heure de d[eé]but");
  const fin = dateTxt(texte, "Date et heure de fin") || dateTxt(texte, "Date et heure");
  const mDuree = /Duree \(ms\)\s*:\s*(\d+)/.exec(texte);
  const dureeS = mDuree ? Number(mDuree[1]) / 1000 : null;
  // Nom du fichier : DOSSIER AAAAMMJJ / HHMMSS[_n].WAV, heure de creation.
  const mNom = /(\d{4})(\d{2})(\d{2})\/(\d{2})(\d{2})(\d{2})(?:_\d+)?\.WAV/i.exec(texte);
  const debutNomFichier = mNom
    ? new Date(Number(mNom[1]), Number(mNom[2])-1, Number(mNom[3]), Number(mNom[4]), Number(mNom[5]), Number(mNom[6]))
    : null;
  let debut, methode, incertitudeS;
  if (debutLu) { debut = debutLu; methode = "debut"; incertitudeS = 1; }
  else if (fin && dureeS !== null) { debut = new Date(fin.getTime() - dureeS * 1000); methode = "fin-moins-duree"; incertitudeS = null; }
  else return null;
  const ecartNomFichierS = debutNomFichier ? (debut.getTime() - debutNomFichier.getTime()) / 1000 : null;
  return { debut, fin, methode, incertitudeS, debutNomFichier, ecartNomFichierS };
}

// Heure de DEBUT du WAV (Date) ou null : seule valeur utile au recalage.
function extraireHorodatageTxt(texte) {
  const info = extraireInfoHorodatageTxt(texte);
  return info ? info.debut : null;
}

// Note affichee sous le titre quand l'heure de debut n'est qu'estimee.
function noteHorodatageTxt(info) {
  if (!info || info.methode !== "fin-moins-duree") return null;
  let t = "Heure de début estimée : le fichier .TXT (ancien format du firmware) ne donne que l'heure de fin ; "
        + "début = fin − durée, à quelques secondes près.";
  if (info.ecartNomFichierS !== null) {
    const e = info.ecartNomFichierS;
    t += ` Écart avec l'heure du nom de fichier (${pad2(info.debutNomFichier.getHours())}:${pad2(info.debutNomFichier.getMinutes())}:${pad2(info.debutNomFichier.getSeconds())}) : `
       + `${e >= 0 ? "+" : "−"}${Math.abs(e).toFixed(1).replace(".", ",")} s.`;
  }
  return t;
}

function pad2(n) { return String(n).padStart(2, "0"); }
function formatDateVolFr(d) {
  return `${pad2(d.getDate())}/${pad2(d.getMonth()+1)}/${d.getFullYear()} à ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}

/* ---------------------------------------------------------- degrade viridis */
const VIRIDIS_STOPS = [
  [0.000,68,1,84],[0.067,72,26,108],[0.133,71,47,125],[0.200,65,68,135],
  [0.267,57,86,140],[0.333,49,104,142],[0.400,42,120,142],[0.467,35,136,142],
  [0.533,31,152,139],[0.600,34,168,132],[0.667,53,183,121],[0.733,84,197,104],
  [0.800,122,209,81],[0.867,165,219,54],[0.933,210,226,27],[1.000,253,231,37],
];
function viridisRGB(t) {
  t = Math.min(Math.max(t, 0), 1);
  let i = 0; while (i < VIRIDIS_STOPS.length-2 && t > VIRIDIS_STOPS[i+1][0]) i++;
  const [t0,r0,g0,b0] = VIRIDIS_STOPS[i], [t1,r1,g1,b1] = VIRIDIS_STOPS[i+1];
  const f = (t-t0)/(t1-t0 || 1);
  return [Math.round(r0+f*(r1-r0)), Math.round(g0+f*(g1-g0)), Math.round(b0+f*(b1-b0))];
}
function viridisCss(t) { const [r,g,b] = viridisRGB(t); return `rgb(${r},${g},${b})`; }

/* ------------------------------------------------------------- domaine temps */
function tempsCommunSecondes(serie, decalage) { return serie.temps.map(t => t + decalage); }

function volDomaineComplet() {
  let mn = 0, mx = wavData ? wavData.dureeS : 1;
  function etendre(temps) { for (const t of temps) { if (t < mn) mn = t; if (t > mx) mx = t; } }
  if (volGps) etendre(tempsCommunSecondes(volGps, volDecalages.gps));
  for (let i = 0; i < volAccel.length; i++) {
    if (volAccel[i]) etendre(tempsCommunSecondes(volAccel[i], volDecalages.accel[i] || 0));
  }
  return { min: mn/60, max: mx/60 };
}

/* ============================================================ construction UI */
function rendreOngletVol(conteneur) {
  conteneur.innerHTML = "";
  volAvertissementsNiveauxCache = calculerAvertissementsNiveaux(niveauxRapidesParVoie());
  conteneur.appendChild(creerTitreImpression(volMode().nom));

  const infoHorodatage = extraireInfoHorodatageTxt(txtTexte);
  const horodatage = infoHorodatage ? infoHorodatage.debut : null;
  const titre = document.createElement("h3");
  titre.textContent = horodatage
    ? `${volMode().nom} du ${formatDateVolFr(horodatage)}`
    : `${volMode().nom} : horodatage du WAV indisponible (fichier .TXT absent, ou horloge RTC du Teensy non synchronisee lors de l'enregistrement)`;
  conteneur.appendChild(titre);
  const texteNote = noteHorodatageTxt(infoHorodatage);
  if (texteNote) {
    const note = document.createElement("p");
    note.className = "note vol-note-horodatage";
    note.textContent = texteNote;
    conteneur.appendChild(note);
  }

  conteneur.appendChild(creerSelecteurModeVol());

  conteneur.appendChild(creerZoneDepotVol());

  const barreOutils = document.createElement("div");
  barreOutils.className = "vol-outils no-print";
  const btnReset = document.createElement("button");
  btnReset.type = "button"; btnReset.className = "secondaire";
  btnReset.textContent = "Réinitialiser le zoom";
  btnReset.addEventListener("click", () => { volZoomMin = null; volZoomMax = null; redessinerVol(); });
  barreOutils.appendChild(btnReset);
  const noteZoom = document.createElement("span");
  noteZoom.className = "note"; noteZoom.style.marginLeft = ".8rem";
  noteZoom.textContent = "Glissez sur un graphique pour zoomer sur une période, molette pour zoomer/dézoomer, tous les graphiques restent synchronisés.";
  barreOutils.appendChild(noteZoom);
  conteneur.appendChild(barreOutils);

  // "Scene" : barre de lecture + graphiques + carte. C'est elle qui passe en
  // vue 16:9 (plein ecran) pour un enregistrement d'ecran de l'animation.
  const scene = document.createElement("div");
  scene.className = "vol-scene";
  conteneur.appendChild(scene);
  const btn169 = document.createElement("button");
  btn169.type = "button"; btn169.className = "secondaire"; btn169.style.marginLeft = ".8rem";
  btn169.textContent = "Vue 16:9 plein écran";
  btn169.title = "Affiche altitude, son, accélération et carte dans un cadre 16:9, pour enregistrer l'animation (enregistreur d'écran). Échap pour quitter.";
  btn169.addEventListener("click", () => basculerVue169Vol(scene));
  barreOutils.appendChild(btn169);

  scene.appendChild(creerBarreLectureVol());

  const layout = document.createElement("div");
  layout.className = "vol-layout";
  scene.appendChild(layout);

  const colGauche = document.createElement("div");
  colGauche.className = "vol-col-gauche";
  layout.appendChild(colGauche);

  const colDroite = document.createElement("div");
  colDroite.className = "vol-col-droite";
  layout.appendChild(colDroite);

  // Premier dessin via creerBlocGraphique (app.js) : passe par la meme file
  // d'attente que les autres onglets (dessinsEnAttente), videe soit au
  // prochain requestAnimationFrame (usage normal), soit de facon synchrone
  // par viderDessinsEnAttente() pendant preparerVueImpression() (export
  // PDF) — indispensable pour que l'onglet "Vol" s'imprime correctement,
  // comme les autres onglets.
  function domaineCourant() {
    const d = volDomaineComplet();
    return { xMin: volZoomMin ?? d.min, xMax: volZoomMax ?? d.max };
  }
  const ambulance = volModeTransport === "ambulance";
  colGauche.appendChild(creerBlocGraphique("vol-altitude", ambulance ? "Vitesse" : "Altitude du vol",
    (canvas) => { const { xMin, xMax } = domaineCourant(); dessinerPremierGraphiqueVol(canvas, xMin, xMax); },
    () => `${baseNomFichier()}_${ambulance ? "trajet_vitesse" : "vol_altitude"}.png`));
  colGauche.appendChild(creerBlocGraphique("vol-son", `Niveau sonore, LAeq court terme (1 s), ${voiesAnalysees().length} voies`,
    (canvas) => { const { xMin, xMax } = domaineCourant(); dessinerSonVol(canvas, xMin, xMax); },
    () => `${baseNomFichier()}_vol_son.png`));
  colGauche.appendChild(creerBlocGraphique("vol-accel", libelleAccelVol(volAccel.filter(Boolean).length),
    (canvas) => { const { xMin, xMax } = domaineCourant(); dessinerAccelVol(canvas, xMin, xMax); },
    () => `${baseNomFichier()}_vol_acceleration.png`));

  const canvasAlt = document.getElementById("c-vol-altitude");
  const canvasSon = document.getElementById("c-vol-son");
  const canvasAccel = document.getElementById("c-vol-accel");

  colDroite.appendChild(creerControleCouleurTraceVol());

  const mapDiv = document.createElement("div");
  mapDiv.id = "vol-map"; mapDiv.className = "vol-map no-print";
  colDroite.appendChild(mapDiv);

  colDroite.appendChild(creerLegendeCouleurTraceVol());

  const btnKml = document.createElement("button");
  btnKml.type = "button"; btnKml.className = "secondaire no-print"; btnKml.style.marginTop = ".6rem";
  btnKml.textContent = "Exporter la trajectoire en KML";
  btnKml.addEventListener("click", () => exporterKmlVol());
  colDroite.appendChild(btnKml);

  volCanvases = { alt: canvasAlt, son: canvasSon, accel: canvasAccel };
  attacherInteractionZoom(canvasAlt);
  attacherInteractionZoom(canvasSon);
  attacherInteractionZoom(canvasAccel);

  // La carte (Leaflet, .no-print) n'a pas besoin d'etre prete pour
  // l'impression : elle reste initialisee au prochain frame seulement.
  requestAnimationFrame(() => {
    initialiserCarteVol(mapDiv);
    mettreAJourCarteVol();
  });
}

/* ------------------------------------------------------ type de transport */
function creerSelecteurModeVol() {
  const wrap = document.createElement("div");
  wrap.className = "vol-mode no-print";
  const label = document.createElement("label");
  label.appendChild(document.createTextNode("Type de transport : "));
  const sel = document.createElement("select");
  sel.id = "vol-mode-transport";
  for (const [cle, m] of Object.entries(VOL_MODES)) {
    const opt = document.createElement("option");
    opt.value = cle; opt.textContent = m.libelle;
    sel.appendChild(opt);
  }
  sel.value = volModeTransport;
  sel.addEventListener("change", () => changerModeTransportVol(sel.value));
  label.appendChild(sel);
  wrap.appendChild(label);
  return wrap;
}

function changerModeTransportVol(mode) {
  if (!VOL_MODES[mode] || mode === volModeTransport) return;
  arreterLectureVol();
  volModeTransport = mode;
  if (!volMode().couleurs.includes(volCouleurTrace)) volCouleurTrace = volMode().couleurDefaut;
  rafraichirOngletActif(); // reconstruit l'onglet (titres, graphique 1, couleurs, carte)
}

function dessinerPremierGraphiqueVol(canvas, xMin, xMax) {
  if (volModeTransport === "ambulance") dessinerVitesseVol(canvas, xMin, xMax);
  else dessinerAltitudeVol(canvas, xMin, xMax);
}

/* ------------------------------------------------- qualite GPS et vitesse */
function distanceM(lat1, lon1, lat2, lon2) {
  const mLon = 111320 * Math.cos(((lat1 + lat2) / 2) * Math.PI / 180);
  return Math.hypot((lon2 - lon1) * mLon, (lat2 - lat1) * 111132);
}

// Points aberrants (sauts de position dus aux reflexions sur les batiments) :
// un point est rejete si l'atteindre depuis le dernier point retenu impose
// une vitesse impossible pour le mode (marge de 20 m pour le bruit normal).
// Apres 3 rejets de suite, le point suivant est accepte : c'est alors un
// vrai deplacement (ou un point de reference lui-meme errone).
function volPointsGpsValides() {
  if (!volGps) return null;
  if (volGps._valides && volGps._validesCle === volModeTransport) return volGps._valides;
  const n = volGps.lat.length, vmax = volMode().vitesseMaxMs;
  const ok = new Array(n).fill(true);
  let ref = 0, rejets = 0;
  for (let i = 1; i < n; i++) {
    const dt = Math.max(1e-3, volGps.temps[i] - volGps.temps[ref]);
    const d = distanceM(volGps.lat[ref], volGps.lon[ref], volGps.lat[i], volGps.lon[i]);
    if ((d - 20) / dt > vmax && rejets < 3) { ok[i] = false; rejets++; }
    else { ref = i; rejets = 0; }
  }
  volGps._valides = ok; volGps._validesCle = volModeTransport;
  return ok;
}

// Segments de trace entre points valides consecutifs. trou = true : plus de
// VOL_GPS_TROU_S secondes sans position, dessine a part (pointilles).
function volSegmentsGps() {
  if (!volGps) return [];
  if (volGps._segments && volGps._segmentsCle === volModeTransport) return volGps._segments;
  const ok = volPointsGpsValides();
  const segs = [];
  let prec = -1;
  for (let i = 0; i < ok.length; i++) {
    if (!ok[i]) continue;
    if (prec >= 0) segs.push({ a: prec, b: i, trou: volGps.temps[i] - volGps.temps[prec] > VOL_GPS_TROU_S });
    prec = i;
  }
  volGps._segments = segs; volGps._segmentsCle = volModeTransport;
  return segs;
}

// Vitesse (km/h) par point GPS, NaN si inconnue. Source preferee : la
// vitesse Doppler fournie par le recepteur (colonne "Velocity" de phyphox),
// sinon derivee des positions (moins precise en ville), filtree par une
// mediane glissante sur 5 points. Valeurs impossibles pour le mode rejetees.
function volVitessesKmh() {
  if (!volGps) return null;
  if (volGps._vitesses && volGps._vitessesCle === volModeTransport) return volGps._vitesses;
  const n = volGps.lat.length, vmax = volMode().vitesseMaxMs;
  const ok = volPointsGpsValides();
  const out = new Array(n).fill(NaN);
  const nbDoppler = volGps.vitesse ? volGps.vitesse.filter(v => v !== null).length : 0;
  const doppler = nbDoppler >= 0.5 * n;
  if (doppler) {
    for (let i = 0; i < n; i++) {
      const v = volGps.vitesse[i];
      if (ok[i] && v !== null && v <= vmax) out[i] = v * 3.6;
    }
  } else {
    const idx = [];
    for (let i = 0; i < n; i++) if (ok[i]) idx.push(i);
    const brut = new Array(n).fill(NaN);
    for (let k = 0; k < idx.length; k++) {
      const a = idx[Math.max(0, k-1)], b = idx[Math.min(idx.length-1, k+1)];
      const dt = volGps.temps[b] - volGps.temps[a];
      if (a === b || dt <= 0 || dt > 2*VOL_GPS_TROU_S) continue;
      const v = distanceM(volGps.lat[a], volGps.lon[a], volGps.lat[b], volGps.lon[b]) / dt;
      if (v <= vmax) brut[idx[k]] = v * 3.6;
    }
    for (let k = 0; k < idx.length; k++) {
      const voisins = [];
      for (let d = -2; d <= 2; d++) {
        const q = k + d;
        if (q < 0 || q >= idx.length) continue;
        if (Math.abs(volGps.temps[idx[q]] - volGps.temps[idx[k]]) > VOL_GPS_TROU_S) continue;
        if (isFinite(brut[idx[q]])) voisins.push(brut[idx[q]]);
      }
      if (voisins.length) { voisins.sort((x, y) => x - y); out[idx[k]] = voisins[voisins.length >> 1]; }
    }
  }
  volGps._vitesses = out; volGps._vitessesCle = volModeTransport;
  volGps._vitesseSource = doppler ? "Doppler GPS" : "dérivée des positions GPS";
  return out;
}

function dessinerVitesseVol(canvas, xMin, xMax) {
  if (!volGps) {
    const { ctx, w, h } = preparerCanvas(canvas);
    ctx.clearRect(0,0,w,h);
    ctx.font = "13px sans-serif"; ctx.fillStyle = "#20242b"; ctx.fillText("Vitesse", 52, 16);
    ctx.fillStyle = "#5b6270"; ctx.fillText("Déposez un export GPS phyphox ci-dessus pour afficher cette courbe.", 52, h/2);
    return;
  }
  const v = volVitessesKmh();
  const xs = [], ys = [];
  let tPrec = null;
  for (let i = 0; i < v.length; i++) {
    if (!isFinite(v[i])) continue;
    const t = volGps.temps[i];
    if (tPrec !== null && t - tPrec > VOL_GPS_TROU_S) { xs.push((t + volDecalages.gps) / 60); ys.push(NaN); } // coupure (signal perdu)
    xs.push((t + volDecalages.gps) / 60); ys.push(v[i]);
    tPrec = t;
  }
  const tronquer = volModeLectureActif() ? volLecturePosition : null;
  let serie = { xs, ys };
  if (tronquer !== null) serie = volTronquerSeries(xs, ys, tronquer);
  let vMax = 10;
  for (const y of ys) if (isFinite(y) && y > vMax) vMax = y;
  tracerCourbe(canvas, [{ xs: serie.xs, ys: serie.ys, couleur: PALETTE_VOIES[0], label: "Vitesse" }], {
    titre: `Vitesse (${volGps._vitesseSource})`,
    xlabel: "temps (min)", ylabel: "vitesse (km/h)",
    xMin, xMax, yMin: 0, yMax: Math.ceil(vMax / 10) * 10, ligneVerticaleX: tronquer,
  });
}

/* ------------------------------------------------------------ vue 16:9 */
function appliquerVue169Vol(scene, active) {
  scene.classList.toggle("vol-16-9", active);
  const rafraichir = () => { if (volMapInstance) volMapInstance.invalidateSize(); redessinerVol(); };
  requestAnimationFrame(rafraichir);
  setTimeout(rafraichir, 150);
}

function basculerVue169Vol(scene) {
  const active = !scene.classList.contains("vol-16-9");
  appliquerVue169Vol(scene, active);
  if (active && scene.requestFullscreen) {
    scene.requestFullscreen().catch(() => {}); // refus : le cadre 16:9 reste affiche dans la page
    scene.addEventListener("fullscreenchange", function quitter() {
      if (!document.fullscreenElement) { appliquerVue169Vol(scene, false); scene.removeEventListener("fullscreenchange", quitter); }
      else planifierRedessinVol();
    });
  } else if (!active && document.fullscreenElement) {
    document.exitFullscreen().catch(() => {});
  }
}

/* ------------------------------------------------------------ depot phyphox */
// Libelle du graphique d'acceleration, adapte au nombre d'accelerometres
// reellement CHARGES (pas au nombre de zones de depot affichees) : plus de
// "2 telephones" fige, correct que 0, 1, 2, 3 ou 4 exports soient presents.
function libelleAccelVol(nCharges) {
  if (nCharges === 0) return "Accélération linéaire (magnitude)";
  return `Accélération linéaire (magnitude), ${nCharges} téléphone${nCharges>1?"s":""}`;
}

function creerZoneDepotVol() {
  const wrap = document.createElement("div");
  wrap.className = "vol-depots no-print";

  wrap.appendChild(creerBlocDepotVol({
    titre: "Export GPS phyphox (position + altitude), téléphone maître",
    onFichier: async (f) => {
      const donnees = await lireFichierPhyphox(f, parserGpsPhyphox);
      donnees.nomFichier = f.name;
      volGps = donnees;
      return infoChargementPhyphox(donnees,
        appliquerRecalageAutomatique(donnees.instantAbsoluDebut, (dec) => { volDecalages.gps = dec; }, donnees));
    },
    decalageValeur: () => volDecalages.gps,
    decalageSet: (v) => { volDecalages.gps = v; },
  }));

  // Nombre variable de zones de depot accelerometre (2 par defaut, jusqu'a
  // VOL_MAX_ACCEL) : structure en liste plutot que deux variables/slots fixes
  // (volAccel[0]/volAccel[1] codes en dur auparavant), pour suivre le nombre
  // reel de telephones esclaves embarques, different a chaque vol.
  for (let i = 0; i < volNombreZonesAccel; i++) {
    wrap.appendChild(creerBlocDepotVol({
      titre: `Export accéléromètre phyphox (Accélération linéaire), téléphone esclave ${i+1}`,
      onFichier: async (f) => {
        const donnees = await lireFichierPhyphox(f, parserAccelPhyphox);
        donnees.nomFichier = f.name;
        volAccel[i] = donnees;
        return infoChargementPhyphox(donnees,
          appliquerRecalageAutomatique(donnees.instantAbsoluDebut, (dec) => { volDecalages.accel[i] = dec; }, donnees));
      },
      decalageValeur: () => volDecalages.accel[i] || 0,
      decalageSet: (v) => { volDecalages.accel[i] = v; },
      recaler: () => {
        if (!volAccel[i]) return { erreur: "déposez d'abord un export" };
        const res = recalerParCorrelation(volAccel[i]);
        if (!res.erreur) volDecalages.accel[i] = Math.round(res.decalageS * 10) / 10;
        return res;
      },
    }));
  }

  if (volNombreZonesAccel < VOL_MAX_ACCEL) {
    const btnAjouter = document.createElement("button");
    btnAjouter.type = "button"; btnAjouter.className = "secondaire";
    btnAjouter.textContent = "+ Ajouter un accéléromètre";
    btnAjouter.addEventListener("click", () => {
      volNombreZonesAccel++;
      activerOnglet("vol"); // reconstruit l'onglet, une zone de depot supplementaire apparait
    });
    wrap.appendChild(btnAjouter);
  }

  return wrap;
}

// Recalage automatique : seulement si a la fois le WAV (via le .TXT) et le
// fichier phyphox exposent un horodatage absolu (cf. avertissement dans
// phyphox.js — rarement le cas pour un export CSV standard). Sinon le
// decalage reste a la valeur courante (0 par defaut, ou deja reglee a la
// main) : c'est le filet de securite demande. `setDecalage` generalise
// l'ancien acces par cle fixe (volDecalages.gps / volDecalages.accel0 /
// volDecalages.accel1) a n'importe quel emplacement du nouveau tableau
// volDecalages.accel.
//
// Garde-fou (v1.11) : les horloges du Teensy et des telephones ne sont pas
// toujours a l'heure (premiere campagne ambulance : un telephone date de
// 2022, et le Teensy en avance d'environ une heure sur les telephones). Un
// decalage qui ne laisse AUCUN recouvrement entre le fichier et le WAV n'est
// pas applique : il est renvoye pour etre signale, et le decalage reste a
// regler a la main (ou par correlation, cf. outils/depouillement).
// Renvoie { applique, decalageS } ou null si aucun horodatage n'est disponible.
function appliquerRecalageAutomatique(instantAbsoluFichier, setDecalage, donnees) {
  const instantAbsoluWav = extraireHorodatageTxt(txtTexte);
  if (!instantAbsoluWav || !instantAbsoluFichier) return null;
  const decalageS = (instantAbsoluFichier.getTime() - instantAbsoluWav.getTime()) / 1000;
  const temps = donnees && donnees.temps;
  const dureeWav = wavData ? wavData.dureeS : Infinity;
  const recouvre = !temps || !temps.length
    || (temps[0] + decalageS < dureeWav && temps[temps.length - 1] + decalageS > 0);
  if (recouvre) setDecalage(decalageS);
  return { applique: recouvre, decalageS };
}

/* ------------------------------------------- recalage par correlation (v1.11)
   Quand les horloges ne concordent pas (premiere campagne ambulance : Teensy
   en avance d'environ une heure, un telephone date de 2022), le decalage se
   retrouve en correlant deux enveloppes a 1 s :
     - son : LZeq 1 s (passe-haut 20 Hz), moyenne energetique des voies
       analysees : domine par les basses frequences du roulage ;
     - telephone : energie de l'acceleration par seconde (variance de chaque
       axe dans la seconde, sommee sur les axes), en dB.
   Tendance lente retiree (mediane glissante de 31 s) pour garder les
   evenements (cahots, freinages, arrets). Coefficient de Pearson calcule sur
   les seules secondes valides des deux series (trous et pauses exclus), pour
   chaque decalage entier, puis pic affine par interpolation parabolique.
   Valide sur la campagne ambulance contre une correlation a 0,1 s en Python
   (outils/depouillement) : ecart < 0,1 s. Precision visee : environ 1 s. */
const VOL_CORR_DEMI_FENETRE = 15;     // mediane glissante sur 31 s
const VOL_CORR_EXCLUSION_S = 5;      // second pic cherche hors de +/- 5 s

function volEnveloppeSonZ() {
  const voies = voiesAnalysees().filter(v => resultatsBase[v] && resultatsBase[v].temporelZ);
  if (!voies.length) return null;
  const n = Math.min(...voies.map(v => resultatsBase[v].temporelZ.niveaux.length));
  const env = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    let s = 0, c = 0;
    for (const v of voies) { const L = resultatsBase[v].temporelZ.niveaux[i]; if (isFinite(L)) { s += Math.pow(10, L / 10); c++; } }
    env[i] = c ? 10 * Math.log10(s / c) : NaN;
  }
  return env;   // indice i : seconde [i, i+1) du WAV
}

function volEnergieAccelParSeconde(acc) {
  const t = acc.temps, N = t.length;
  const axes = acc.axes || [acc.magnitude];
  const t0 = Math.floor(t[0]);
  const n = Math.floor(t[N - 1]) - t0 + 1;
  const cpt = new Float64Array(n), s1 = axes.map(() => new Float64Array(n)), s2 = axes.map(() => new Float64Array(n));
  for (let i = 0; i < N; i++) {
    const k = Math.floor(t[i]) - t0;
    cpt[k]++;
    for (let a = 0; a < axes.length; a++) { const x = axes[a][i]; s1[a][k] += x; s2[a][k] += x * x; }
  }
  const fs = patFsMedian(t);
  const env = new Float64Array(n);
  for (let k = 0; k < n; k++) {
    if (cpt[k] < 0.5 * fs) { env[k] = NaN; continue; }
    let v = 0;
    for (let a = 0; a < axes.length; a++) v += s2[a][k] / cpt[k] - Math.pow(s1[a][k] / cpt[k], 2);
    env[k] = v > 0 ? 10 * Math.log10(v) : NaN;
  }
  return { env, t0 };  // indice k : seconde [t0 + k, t0 + k + 1) du telephone
}

function volRetirerTendance(env, demi) {
  const out = new Float64Array(env.length);
  for (let i = 0; i < env.length; i++) {
    if (!isFinite(env[i])) { out[i] = NaN; continue; }
    const f = [];
    for (let k = Math.max(0, i - demi); k <= Math.min(env.length - 1, i + demi); k++) if (isFinite(env[k])) f.push(env[k]);
    f.sort((x, y) => x - y);
    out[i] = env[i] - f[f.length >> 1];
  }
  return out;
}

// r(lag) : Pearson entre a[i] et b[i - lag], points valides seulement.
function volCorrelationMasquee(a, b, nMin) {
  const lags = [], rs = [];
  for (let lag = -(b.length - nMin); lag <= a.length - nMin; lag++) {
    let n = 0, sa = 0, sb = 0, saa = 0, sbb = 0, sab = 0;
    const i0 = Math.max(0, lag), i1 = Math.min(a.length, b.length + lag);
    for (let i = i0; i < i1; i++) {
      const x = a[i], y = b[i - lag];
      if (!isFinite(x) || !isFinite(y)) continue;
      n++; sa += x; sb += y; saa += x * x; sbb += y * y; sab += x * y;
    }
    lags.push(lag);
    if (n < nMin) { rs.push(NaN); continue; }
    const cov = sab - sa * sb / n, va = saa - sa * sa / n, vb = sbb - sb * sb / n;
    rs.push(va > 0 && vb > 0 ? cov / Math.sqrt(va * vb) : NaN);
  }
  return { lags, rs };
}

// Renvoie { decalageS, r, rSecond, fiable } ou { erreur }.
function recalerParCorrelation(acc) {
  const son = volEnveloppeSonZ();
  if (!son) return { erreur: "niveaux par seconde du WAV indisponibles" };
  const a = volRetirerTendance(son, VOL_CORR_DEMI_FENETRE);
  const { env, t0 } = volEnergieAccelParSeconde(acc);
  const b = volRetirerTendance(env, VOL_CORR_DEMI_FENETRE);
  const nMin = Math.max(60, Math.round(0.25 * Math.min(a.length, b.length)));
  if (a.length < nMin || b.length < nMin) return { erreur: "enregistrements trop courts (au moins 60 s en commun nécessaires)" };
  const { lags, rs } = volCorrelationMasquee(a, b, nMin);
  let iMax = -1;
  for (let i = 0; i < rs.length; i++) if (isFinite(rs[i]) && (iMax < 0 || rs[i] > rs[iMax])) iMax = i;
  if (iMax < 0) return { erreur: "aucun recouvrement exploitable" };
  let rSecond = -Infinity;
  for (let i = 0; i < rs.length; i++) if (isFinite(rs[i]) && Math.abs(lags[i] - lags[iMax]) > VOL_CORR_EXCLUSION_S && rs[i] > rSecond) rSecond = rs[i];
  let affinage = 0;
  if (iMax > 0 && iMax < rs.length - 1 && isFinite(rs[iMax - 1]) && isFinite(rs[iMax + 1])) {
    const d = rs[iMax - 1] - 2 * rs[iMax] + rs[iMax + 1];
    if (d < 0) affinage = 0.5 * (rs[iMax - 1] - rs[iMax + 1]) / d;
  }
  const r = rs[iMax];
  return { decalageS: lags[iMax] + affinage - t0, r, rSecond, fiable: r >= 0.3 && r - rSecond >= 0.1 };
}

// Texte affiche sous la zone de depot apres chargement : pauses reinserees
// (export ZIP) et resultat du recalage automatique.
function infoChargementPhyphox(donnees, recalage) {
  const morceaux = [];
  const fmt = (v) => v.toFixed(1).replace(".", ",");
  if (donnees.pauses && donnees.pauses.length) {
    morceaux.push(`${donnees.pauses.length} pause${donnees.pauses.length > 1 ? "s" : ""} réinsérée${donnees.pauses.length > 1 ? "s" : ""} (`
      + donnees.pauses.map(p => `${fmt(p.dureeS)} s à ${formatMinSecVol(p.tReel / 60)}`).join(", ") + ")");
  }
  if (recalage && recalage.applique) morceaux.push(`recalage automatique : ${fmt(recalage.decalageS)} s`);
  else if (recalage) morceaux.push(`horodatage incohérent avec le WAV (décalage calculé ${fmt(recalage.decalageS)} s, aucun recouvrement) : décalage non appliqué, à régler à la main`);
  return morceaux.join(" ; ");
}

// Bloc de depot generique (GPS ou accelerometre) : decalageValeur/decalageSet
// remplacent l'ancienne cle fixe unique, pour que GPS (volDecalages.gps) et
// chaque accelerometre (volDecalages.accel[i]) partagent le meme composant
// sans dupliquer sa logique — seul ce point est partage, le reste du
// traitement du GPS (parsing, carte, export KML) reste inchange.
function creerBlocDepotVol({ titre, onFichier, decalageValeur, decalageSet, recaler }) {
  const bloc = document.createElement("div");
  bloc.className = "vol-depot";

  const label = document.createElement("div");
  label.className = "vol-depot-titre";
  label.textContent = titre;
  bloc.appendChild(label);

  const input = document.createElement("input");
  input.type = "file"; input.accept = ".csv,.zip";
  bloc.appendChild(input);

  const nomFichierDiv = document.createElement("div");
  nomFichierDiv.className = "filename";
  bloc.appendChild(nomFichierDiv);

  const erreurDiv = document.createElement("div");
  erreurDiv.className = "avertissement"; erreurDiv.style.display = "none"; erreurDiv.style.marginTop = ".5rem";
  bloc.appendChild(erreurDiv);

  const labelDecalage = document.createElement("label");
  labelDecalage.className = "vol-decalage";
  labelDecalage.appendChild(document.createTextNode("Décalage (s) : "));
  const inputDecalage = document.createElement("input");
  inputDecalage.type = "number"; inputDecalage.step = "0.1";
  inputDecalage.value = String(decalageValeur());
  inputDecalage.addEventListener("input", () => {
    decalageSet(parseFloat(inputDecalage.value) || 0);
    redessinerVol();
  });
  labelDecalage.appendChild(inputDecalage);
  bloc.appendChild(labelDecalage);

  if (recaler) {
    const btnCorr = document.createElement("button");
    btnCorr.type = "button"; btnCorr.className = "secondaire vol-recaler-correlation";
    btnCorr.style.marginLeft = ".6rem";
    btnCorr.textContent = "Recaler par corrélation avec le son";
    btnCorr.title = "Cherche le décalage qui aligne au mieux le niveau sonore par seconde (LZeq 1 s) et l'énergie d'accélération par seconde. À utiliser quand les horloges ne concordent pas.";
    const resultatCorr = document.createElement("div");
    resultatCorr.className = "note vol-resultat-correlation";
    btnCorr.addEventListener("click", () => {
      const res = recaler();
      const fmt = (v, d) => v.toFixed(d).replace(".", ",");
      if (res.erreur) { resultatCorr.textContent = "Recalage impossible : " + res.erreur + "."; return; }
      inputDecalage.value = String(decalageValeur());
      resultatCorr.textContent = `Décalage trouvé : ${fmt(res.decalageS, 1)} s (r = ${fmt(res.r, 2)} ; second pic hors ±${VOL_CORR_EXCLUSION_S} s : r = ${isFinite(res.rSecond) ? fmt(res.rSecond, 2) : "—"})`
        + (res.fiable ? "." : ". Pic peu marqué : à vérifier sur les courbes avant de l'utiliser.");
      resultatCorr.classList.toggle("avertissement", !res.fiable);
      redessinerVol();
    });
    bloc.appendChild(btnCorr);
    bloc.appendChild(resultatCorr);
  }

  input.addEventListener("change", async () => {
    if (!input.files.length) return;
    erreurDiv.style.display = "none";
    try {
      const info = await onFichier(input.files[0]);
      inputDecalage.value = String(decalageValeur());
      nomFichierDiv.textContent = "Chargé : " + input.files[0].name + (info ? " — " + info : "");
      redessinerVol();
    } catch (err) {
      erreurDiv.style.display = "";
      erreurDiv.textContent = "Erreur : " + err.message;
      nomFichierDiv.textContent = "";
    }
    input.value = "";
  });

  return bloc;
}

/* ==================================================== lecture animee (Tache A) */
// "Mode lecture" actif <=> une position de lecture a ete choisie (demarrage
// ou glissiere) ET on n'est pas en train de generer la vue d'impression —
// l'export PDF/PNG (preparerVueImpression, app.js) doit toujours produire les
// courbes completes, quel que soit l'etat de la lecture au moment du clic
// (Tache A.5). preparerVueImpression() ajoute la classe "impression" au body
// de facon synchrone pendant tout le rendu, y compris le vidage de la file de
// dessins en attente : verifier cette classe ici suffit, sans etat separe.
function volModeLectureActif() {
  return volLecturePosition !== null && !document.body.classList.contains("impression");
}

// Ne garde que les points dont le temps (meme unite que `limite`, ici des
// minutes) est <= limite. xs suppose croissant (serie temporelle) : on peut
// s'arreter des le premier point au-dela, pas besoin de tout parcourir.
function volTronquerSeries(xs, ys, limite) {
  // Recherche dichotomique du premier indice au-dela de la limite (xs
  // croissant), puis vue sans copie pour les tableaux types : appele a
  // chaque image de lecture sur des series de ~90 000 points.
  let lo = 0, hi = xs.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (xs[mid] > limite) hi = mid; else lo = mid + 1; }
  const coupe = a => a.subarray ? a.subarray(0, lo) : a.slice(0, lo);
  return { xs: coupe(xs), ys: coupe(ys) };
}

// Temps (en minutes) d'une serie phyphox, avec decalage : calcule une fois
// et mis en cache tant que le decalage ne change pas (evite de recreer un
// tableau de ~90 000 valeurs a chaque image de lecture).
// Enveloppe min/max par blocs de 1 s (50 echantillons) : resume une serie
// de ~90 000 points en ~3 600, calcule une fois. Utilisee quand la fenetre
// affichee est large (plus de 3 min) : l'image est la meme qu'avec tous les
// points (un pixel couvre plusieurs secondes), pour un cout constant par
// image de lecture. En zoom serre, les points d'origine sont utilises.
const VOL_BLOC_ENVELOPPE = 50;
function volEnveloppeAccel(serie, decalage) {
  if (serie._env && serie._envDecalage === decalage) return serie._env;
  const xsFull = volXsMinutes(serie, decalage), ysFull = serie.magnitude;
  const n = xsFull.length, B = VOL_BLOC_ENVELOPPE;
  const xs = [], ys = [];
  for (let d = 0; d < n; d += B) {
    const f = Math.min(n, d + B);
    let iMin = d, iMax = d;
    for (let i = d + 1; i < f; i++) { if (ysFull[i] < ysFull[iMin]) iMin = i; if (ysFull[i] > ysFull[iMax]) iMax = i; }
    const a = Math.min(iMin, iMax), b = Math.max(iMin, iMax);
    xs.push(xsFull[a]); ys.push(ysFull[a]);
    if (b !== a) { xs.push(xsFull[b]); ys.push(ysFull[b]); }
  }
  serie._env = { xs: Float64Array.from(xs), ys: Float64Array.from(ys) };
  serie._envDecalage = decalage;
  return serie._env;
}

function volXsMinutes(serie, decalage) {
  if (serie._xsMin && serie._xsMinDecalage === decalage) return serie._xsMin;
  const out = new Float64Array(serie.temps.length);
  for (let i = 0; i < out.length; i++) out[i] = (serie.temps[i] + decalage) / 60;
  serie._xsMin = out; serie._xsMinDecalage = decalage;
  return out;
}

function formatMinSecVol(minutes) {
  if (!isFinite(minutes)) return "0:00";
  const totalS = Math.max(0, Math.round(minutes*60));
  const m = Math.floor(totalS/60), s = totalS%60;
  return `${m}:${String(s).padStart(2,"0")}`;
}

// Zoom lie (point A.6) : si la lecture depasse la fenetre zoomee, fait
// glisser cette fenetre pour garder le curseur visible, a largeur constante.
// Choix simplifie (pas de suivi "en douceur" anime a part) : suffisant car
// deja appele a chaque frame de lecture, donc le glissement suit la lecture
// image par image des que le bord est atteint.
function volSuivreFenetreZoom() {
  if (volZoomMin === null || volZoomMax === null || volLecturePosition === null) return;
  const largeur = volZoomMax - volZoomMin;
  if (volLecturePosition > volZoomMax) {
    volZoomMax = volLecturePosition;
    volZoomMin = volZoomMax - largeur;
  } else if (volLecturePosition < volZoomMin) {
    volZoomMin = volLecturePosition;
    volZoomMax = volZoomMin + largeur;
  }
}

function volLectureTick(ts) {
  if (!volLectureEnCours) { volLectureFrameId = null; return; }
  if (volLectureDernierTs === null) volLectureDernierTs = ts;
  const dtS = Math.max(0, (ts - volLectureDernierTs) / 1000);
  volLectureDernierTs = ts;
  const domaine = volDomaineComplet();
  volLecturePosition = Math.min(domaine.max, (volLecturePosition ?? domaine.min) + (dtS*volLectureVitesse)/60);
  volSurvolMinutes = volLecturePosition; // pilote le marqueur carte existant (mettreAJourCarteVol)
  volSuivreFenetreZoom();
  if (volLecturePosition >= domaine.max - 1e-9) volLectureEnCours = false; // fin de vol : pause automatique
  redessinerVol();
  volLectureFrameId = volLectureEnCours ? requestAnimationFrame(volLectureTick) : null;
}

function demarrerLectureVol() {
  const domaine = volDomaineComplet();
  if (volLecturePosition === null || volLecturePosition >= domaine.max - 1e-9) volLecturePosition = domaine.min;
  volLectureEnCours = true;
  volLectureDernierTs = null;
  if (volLectureFrameId === null) volLectureFrameId = requestAnimationFrame(volLectureTick);
}

function arreterLectureVol() {
  volLectureEnCours = false;
  if (volLectureFrameId !== null) { cancelAnimationFrame(volLectureFrameId); volLectureFrameId = null; }
}

function creerBarreLectureVol() {
  const bar = document.createElement("div");
  bar.className = "vol-lecture no-print";

  const btnPlay = document.createElement("button");
  btnPlay.type = "button"; btnPlay.className = "secondaire";
  btnPlay.addEventListener("click", () => {
    if (volLectureEnCours) arreterLectureVol(); else demarrerLectureVol();
    redessinerVol();
  });
  bar.appendChild(btnPlay);

  const labelVitesse = document.createElement("label");
  labelVitesse.className = "vol-lecture-vitesse";
  labelVitesse.appendChild(document.createTextNode("Vitesse "));
  const selVitesse = document.createElement("select");
  for (const v of [1, 10, 60, 150, 200, 300]) {
    const opt = document.createElement("option");
    opt.value = String(v); opt.textContent = "x" + v;
    if (v === volLectureVitesse) opt.selected = true;
    selVitesse.appendChild(opt);
  }
  selVitesse.addEventListener("change", () => { volLectureVitesse = parseInt(selVitesse.value, 10); });
  labelVitesse.appendChild(selVitesse);
  bar.appendChild(labelVitesse);

  const slider = document.createElement("input");
  slider.type = "range"; slider.className = "vol-lecture-slider";
  slider.min = "0"; slider.max = "1"; slider.step = "0.001"; slider.value = "0";
  slider.addEventListener("input", () => {
    arreterLectureVol();
    volLecturePosition = parseFloat(slider.value);
    volSurvolMinutes = volLecturePosition;
    volSuivreFenetreZoom();
    redessinerVol();
  });
  bar.appendChild(slider);

  const labelTemps = document.createElement("span");
  labelTemps.className = "vol-lecture-temps note";
  bar.appendChild(labelTemps);

  volControlesLecture = { btnPlay, slider, labelTemps };
  mettreAJourControlesLectureVol();
  return bar;
}

function mettreAJourControlesLectureVol() {
  if (!volControlesLecture) return;
  const { btnPlay, slider, labelTemps } = volControlesLecture;
  const domaine = volDomaineComplet();
  slider.min = String(domaine.min);
  slider.max = String(domaine.max);
  slider.step = String((domaine.max - domaine.min) / 1000 || 0.001);
  // Ne pas ecraser la valeur pendant que l'utilisatrice la manipule au
  // clavier/souris (le champ a le focus) : redessinerVol() est aussi appele
  // depuis le gestionnaire "input" du meme slider.
  if (document.activeElement !== slider) slider.value = String(volLecturePosition ?? domaine.min);
  btnPlay.textContent = volLectureEnCours ? "⏸ Pause" : "▶ Lecture";
  const pos = volLecturePosition ?? domaine.min;
  labelTemps.textContent = `${formatMinSecVol(pos)} / ${formatMinSecVol(domaine.max)}`;
}

/* ============================================================== redessin */
function planifierRedessinVol() {
  if (volRedessinPlanifie) return;
  volRedessinPlanifie = true;
  requestAnimationFrame(() => { volRedessinPlanifie = false; redessinerVol(); });
}

function redessinerVol() {
  if (!wavData || !volCanvases) return;
  mettreAJourControlesLectureVol();
  mettreAJourControleCouleurTraceVol();
  const domaine = volDomaineComplet();
  const xMin = volZoomMin ?? domaine.min;
  const xMax = volZoomMax ?? domaine.max;

  dessinerPremierGraphiqueVol(volCanvases.alt, xMin, xMax);
  dessinerSonVol(volCanvases.son, xMin, xMax);
  dessinerAccelVol(volCanvases.accel, xMin, xMax);
  mettreAJourCarteVol();
  mettreAJourLegendeCouleurTraceVol();
}

function dessinerSonVol(canvas, xMin, xMax) {
  const voies = voiesAnalysees();
  const tronquer = volModeLectureActif() ? volLecturePosition : null;
  const series = [];
  for (const v of voies) {
    const r = resultatsBase[v];
    let xs = r.temporel.temps.map(t => t/60), ys = r.temporel.niveaux;
    if (tronquer !== null) ({ xs, ys } = volTronquerSeries(xs, ys, tronquer));
    series.push({ xs, ys, couleur: PALETTE_VOIES[v], label: nomVoie(v) });
  }
  tracerCourbe(canvas, series, {
    titre: `Niveau sonore, LAeq court terme (1 s), ${voies.length} voie${voies.length>1?"s":""}`,
    xlabel: "temps (min)", ylabel: `niveau (${uniteCourante()})`,
    xMin, xMax, ligneVerticaleX: tronquer,
  });
}

function dessinerAccelVol(canvas, xMin, xMax) {
  const tronquer = volModeLectureActif() ? volLecturePosition : null;
  const series = [];
  for (let i = 0; i < volAccel.length; i++) {
    if (!volAccel[i]) continue;
    const decalage = volDecalages.accel[i] || 0;
    let xs, ys;
    if ((xMax - xMin) > 3) ({ xs, ys } = volEnveloppeAccel(volAccel[i], decalage));
    else { xs = volXsMinutes(volAccel[i], decalage); ys = volAccel[i].magnitude; }
    if (tronquer !== null) ({ xs, ys } = volTronquerSeries(xs, ys, tronquer));
    series.push({
      xs, ys,
      couleur: PALETTE_VOIES[i % PALETTE_VOIES.length], label: `Téléphone esclave ${i+1}`,
      enveloppe: true, // dense (50 Hz) : trace en surface min/max par colonne de pixels
    });
  }
  const titre = libelleAccelVol(series.length);
  if (!series.length) {
    const { ctx, w, h } = preparerCanvas(canvas);
    ctx.clearRect(0,0,w,h);
    ctx.font = "13px sans-serif"; ctx.fillStyle = "#20242b";
    ctx.fillText(titre, 52, 16);
    ctx.fillStyle = "#5b6270";
    ctx.fillText("Aucun accéléromètre importé. Déposez un export accéléromètre phyphox ci-dessus pour afficher cette courbe.", 52, h/2);
    return;
  }
  tracerCourbe(canvas, series, {
    titre,
    xlabel: "temps (min)", ylabel: "accélération (m/s²)",
    xMin, xMax, ligneVerticaleX: tronquer, decimalesYAuto: true,
  });
}

// Graphique specifique (pas une reutilisation de tracerCourbe) : bandes de
// fond colorees par tranche d'altitude (degrade viridis), en plus de la
// courbe elle-meme. Meme disposition/marges que tracerCourbe pour rester
// visuellement coherent avec le reste de l'outil.
function dessinerAltitudeVol(canvas, xMin, xMax) {
  const { ctx, w, h } = preparerCanvas(canvas);
  const M = { l: 52, r: 16, t: 26, b: 40 };
  ctx.clearRect(0,0,w,h);
  ctx.font = "13px sans-serif"; ctx.fillStyle = "#20242b";
  ctx.fillText("Altitude du vol", M.l, 16);

  if (!volGps || !volGps.altitudeDisponible) {
    ctx.fillStyle = "#5b6270";
    ctx.fillText("Déposez un export GPS phyphox ci-dessus (avec altitude) pour afficher cette courbe.", M.l, h/2);
    return;
  }

  const xs = volGps.temps.map(t => (t+volDecalages.gps)/60);
  const ys = volGps.alt;
  const tronquer = volModeLectureActif() ? volLecturePosition : null;

  let aMin = Infinity, aMax = -Infinity;
  for (let i = 0; i < xs.length; i++) {
    if (xs[i] < xMin || xs[i] > xMax) continue;
    if (ys[i] === null || !isFinite(ys[i])) continue;
    if (ys[i] < aMin) aMin = ys[i];
    if (ys[i] > aMax) aMax = ys[i];
  }
  if (!isFinite(aMin) || !isFinite(aMax)) { aMin = 0; aMax = 1; }
  if (aMax - aMin < 1) { aMax += 0.5; aMin -= 0.5; }

  function px(x) { return M.l + (x-xMin)/((xMax-xMin) || 1)*(w-M.l-M.r); }
  function py(y) { return h-M.b - (y-aMin)/(aMax-aMin)*(h-M.t-M.b); }

  const ticksY = ticksLineaires(aMin, aMax, 6);
  ctx.textAlign = "right"; ctx.textBaseline = "middle";
  for (const val of ticksY) {
    const y = py(val);
    ctx.strokeStyle = "#eeece6"; ctx.beginPath(); ctx.moveTo(M.l,y); ctx.lineTo(w-M.r,y); ctx.stroke();
    ctx.fillStyle = "#5b6270"; ctx.fillText(val.toFixed(0), M.l-6, y);
  }
  const ticksX = ticksLineaires(xMin, xMax, 8);
  ctx.textAlign = "center"; ctx.textBaseline = "top";
  for (const val of ticksX) {
    const x = px(val);
    if (x < M.l-1 || x > w-M.r+1) continue;
    ctx.strokeStyle = "#f2f0eb"; ctx.beginPath(); ctx.moveTo(x,M.t); ctx.lineTo(x,h-M.b); ctx.stroke();
    ctx.strokeStyle = "#c8c4ba"; ctx.beginPath(); ctx.moveTo(x,h-M.b); ctx.lineTo(x,h-M.b+4); ctx.stroke();
    ctx.fillStyle = "#5b6270"; ctx.fillText(val.toFixed(val<10 && val!==Math.round(val) ? 1 : 0), x, h-M.b+6);
  }
  ctx.strokeStyle = "#20242b"; ctx.beginPath(); ctx.moveTo(M.l,M.t); ctx.lineTo(M.l,h-M.b); ctx.lineTo(w-M.r,h-M.b); ctx.stroke();

  ctx.save(); ctx.beginPath(); ctx.rect(M.l,M.t,w-M.l-M.r,h-M.t-M.b); ctx.clip();
  ctx.strokeStyle = PALETTE_VOIES[0]; ctx.lineWidth = 1.5; ctx.beginPath();
  let started = false;
  let dernier = null;
  for (let i = 0; i < xs.length; i++) {
    if (tronquer !== null && xs[i] > tronquer) break; // xs croissant : rien au-dela a tracer
    if (xs[i] < xMin || xs[i] > xMax || ys[i] === null || !isFinite(ys[i])) { started = false; continue; }
    const x = px(xs[i]), y = py(ys[i]);
    dernier = { x, y };
    if (!started) { ctx.moveTo(x,y); started = true; } else ctx.lineTo(x,y);
  }
  ctx.stroke();

  // point rouge au temps courant de lecture, sur le dernier point de la courbe.
  if (tronquer !== null && dernier) {
    ctx.fillStyle = "#d62828"; ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(dernier.x, dernier.y, 4.5, 0, 2*Math.PI); ctx.fill(); ctx.stroke();
  }
  ctx.restore();

  dessinerTitresAxes(ctx, h, { gauche: M.l, droite: w-M.r, haut: M.t, bas: h-M.b }, "temps (min)", "altitude (m)");
}

/* ------------------------------------------------------- interaction zoom */
function xPixelVersMinuteVol(canvas, xPx) {
  const M_L = 52, M_R = 16;
  const w = canvas.clientWidth;
  const domaine = volDomaineComplet();
  const xMin = volZoomMin ?? domaine.min, xMax = volZoomMax ?? domaine.max;
  const frac = (xPx - M_L) / Math.max(1, w-M_L-M_R);
  return xMin + frac*(xMax-xMin);
}

function volPointDansCanvas(canvas, e) {
  const rect = canvas.getBoundingClientRect();
  return e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom;
}

// Ecouteurs installes une seule fois (pas a chaque rendu d'onglet, sinon
// accumulation de gestionnaires sur window a chaque revisite de l'onglet
// "Vol") ; ils regardent volCanvases (mis a jour a chaque rendu) pour
// savoir sur quel canvas courant agir.
function assurerEcouteursGlobauxVol() {
  if (volEcouteursGlobauxInstalles) return;
  volEcouteursGlobauxInstalles = true;

  window.addEventListener("mousemove", (e) => {
    if (volDragEtat || !volCanvases) return;
    for (const cle of ["alt", "son", "accel"]) {
      const canvas = volCanvases[cle];
      if (canvas && volPointDansCanvas(canvas, e)) {
        const rect = canvas.getBoundingClientRect();
        volSurvolMinutes = xPixelVersMinuteVol(canvas, e.clientX - rect.left);
        planifierRedessinVol();
        return;
      }
    }
  });

  window.addEventListener("mouseleave", () => { volSurvolMinutes = null; planifierRedessinVol(); });

  window.addEventListener("mouseup", (e) => {
    if (!volDragEtat) return;
    const canvas = volDragEtat.canvas;
    const rect = canvas.getBoundingClientRect();
    const xFinPx = e.clientX - rect.left;
    if (Math.abs(xFinPx - volDragEtat.xDebutPx) > 6) {
      const a = xPixelVersMinuteVol(canvas, volDragEtat.xDebutPx);
      const b = xPixelVersMinuteVol(canvas, xFinPx);
      volZoomMin = Math.min(a,b); volZoomMax = Math.max(a,b);
    }
    volDragEtat = null;
    redessinerVol();
  });
}

function attacherInteractionZoom(canvas) {
  assurerEcouteursGlobauxVol();

  canvas.addEventListener("mousedown", (e) => {
    const rect = canvas.getBoundingClientRect();
    volDragEtat = { xDebutPx: e.clientX - rect.left, canvas };
  });

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const domaine = volDomaineComplet();
    const xMin = volZoomMin ?? domaine.min, xMax = volZoomMax ?? domaine.max;
    const rect = canvas.getBoundingClientRect();
    const centre = xPixelVersMinuteVol(canvas, e.clientX - rect.left);
    const facteur = e.deltaY > 0 ? 1/0.85 : 0.85;
    const largeurMax = domaine.max - domaine.min;
    let largeur = Math.min(Math.max((xMax-xMin)*facteur, largeurMax/200), largeurMax);
    let nMin = centre - (centre-xMin)/((xMax-xMin) || 1)*largeur;
    let nMax = nMin + largeur;
    if (nMin < domaine.min) { nMax += domaine.min-nMin; nMin = domaine.min; }
    if (nMax > domaine.max) { nMin -= nMax-domaine.max; nMax = domaine.max; }
    volZoomMin = nMin; volZoomMax = nMax;
    planifierRedessinVol();
  }, { passive: false });
}

/* ============================================== couleur de la trace (Tache B) */
// Voies retenues pour le calcul du niveau sonore moyen de la trace GPS :
// reutilise voiesAnalysees() (js/app.js, session precedente — une voie
// decochee n'a de toute facon aucune entree dans resultatsBase, donc ne peut
// pas etre incluse par erreur), en excluant par defaut celles signalees
// "niveau anormalement faible" par calculerAvertissementsNiveaux() (meme
// fichier, meme session) : un micro probablement debranche ne doit pas tirer
// la moyenne vers le bas. volInclureVoiesFaibles permet de les reintegrer
// explicitement (case a cocher, cf. creerControleCouleurTraceVol).
function volVoiesValides() {
  const avert = volAvertissementsNiveauxCache || [];
  return voiesAnalysees().filter(v => volInclureVoiesFaibles || !avert[v]);
}

// Interpolation lineaire simple entre les deux points de la courbe de niveau
// les plus proches de `t` (secondes, meme referentiel que `temps`) ; hors de
// la plage couverte par `temps`, renvoie la valeur la plus proche disponible
// (pas d'extrapolation), comme demande (Tache B.2).
function niveauInterpoleVol(temps, niveaux, t) {
  const n = temps.length;
  if (!n) return null;
  if (t <= temps[0]) return niveaux[0];
  if (t >= temps[n-1]) return niveaux[n-1];
  let i = 0;
  while (i < n-1 && temps[i+1] < t) i++;
  const t0 = temps[i], t1 = temps[i+1], y0 = niveaux[i], y1 = niveaux[i+1];
  const f = (t-t0) / ((t1-t0) || 1);
  return y0 + f*(y1-y0);
}

// Niveau sonore moyen (voies valides uniquement) a l'instant de chaque point
// GPS, apres recalage temporel (volDecalages.gps) : null si aucune voie
// valide ou pas de trace GPS chargee.
// Moyenne ENERGETIQUE des voies, 10.log10(moyenne des 10^(L/10)), et non
// moyenne arithmetique des dB (qui sous-estime le niveau des que les voies
// different : 77 et 67 dB donnent 74,4 dB, pas 72). Une voie dont le niveau
// interpole n'est pas fini (-Infini sur un silence numerique, NaN entre deux
// -Infini, bloc perdu, micro coupe) est exclue de la moyenne en ce point au
// lieu de propager -Infini ; si aucune voie n'est finie, le point vaut null
// (non colore), comme les autres valeurs manquantes de la trace.
function calculerNiveauxMoyensGps() {
  if (!volGps || !volGps.lat.length) return null;
  const voies = volVoiesValides();
  if (!voies.length) return null;
  const n = volGps.lat.length;
  const niveaux = new Array(n);
  for (let i = 0; i < n; i++) {
    const tWav = volGps.temps[i] + volDecalages.gps;
    let energie = 0, nb = 0;
    for (const v of voies) {
      const l = niveauInterpoleVol(resultatsBase[v].temporel.temps, resultatsBase[v].temporel.niveaux, tWav);
      if (l === null || !isFinite(l)) continue;
      energie += Math.pow(10, l / 10);
      nb++;
    }
    niveaux[i] = nb ? 10 * Math.log10(energie / nb) : null;
  }
  return niveaux;
}

// Valeurs (altitude ou niveau sonore moyen) et normalisation associees, selon
// le mode courant (volCouleurTrace) : partagees par la carte, la legende et
// l'export KML (Tache B.5), pour qu'ils restent toujours coherents entre eux.
function volValeursCouleurTrace() {
  if (!volGps || !volGps.lat.length) return null;
  let valeurs;
  if (volCouleurTrace === "son") {
    valeurs = calculerNiveauxMoyensGps();
    if (!valeurs) return null;
  } else if (volCouleurTrace === "vitesse") {
    valeurs = volVitessesKmh();
  } else {
    valeurs = volGps.alt;
  }
  let vMin = Infinity, vMax = -Infinity;
  for (const v of valeurs) if (v !== null && isFinite(v)) { if (v<vMin) vMin=v; if (v>vMax) vMax=v; }
  const ok = isFinite(vMin) && isFinite(vMax) && vMax > vMin;
  return { valeurs, vMin, vMax, ok };
}

function creerControleCouleurTraceVol() {
  const wrap = document.createElement("div");
  wrap.className = "vol-couleur-trace no-print";

  const label = document.createElement("label");
  label.appendChild(document.createTextNode("Couleur de la trace : "));
  const sel = document.createElement("select");
  let optSon = null;
  for (const cle of volMode().couleurs) {
    const opt = document.createElement("option"); opt.value = cle; opt.textContent = VOL_LIBELLES_COULEUR[cle];
    sel.appendChild(opt);
    if (cle === "son") optSon = opt;
  }
  sel.value = volCouleurTrace;
  sel.addEventListener("change", () => { volCouleurTrace = sel.value; redessinerVol(); });
  label.appendChild(sel);
  wrap.appendChild(label);

  const labelInclure = document.createElement("label");
  labelInclure.className = "vol-inclure-faibles";
  const cbInclure = document.createElement("input");
  cbInclure.type = "checkbox"; cbInclure.checked = volInclureVoiesFaibles;
  cbInclure.addEventListener("change", () => { volInclureVoiesFaibles = cbInclure.checked; redessinerVol(); });
  labelInclure.appendChild(cbInclure);
  labelInclure.appendChild(document.createTextNode(" inclure les voies signalées faibles"));
  labelInclure.title = "Une voie cochée mais signalée \"niveau anormalement faible\" (page d'accueil) est exclue par défaut de la moyenne du niveau sonore : un micro probablement débranché ne doit pas tirer la moyenne vers le bas.";
  wrap.appendChild(labelInclure);

  volControleCouleurTrace = { sel, optSon };
  mettreAJourControleCouleurTraceVol();
  return wrap;
}

// Desactive l'option "Niveau sonore" (avec explication) quand aucune voie
// valide n'est retenue (Tache B.4), et rebascule sur "Altitude" si le mode
// "son" etait actif et devient indisponible.
function mettreAJourControleCouleurTraceVol() {
  if (!volControleCouleurTrace) return;
  const { sel, optSon } = volControleCouleurTrace;
  const dispo = volVoiesValides().length > 0;
  optSon.disabled = !dispo;
  optSon.title = dispo ? "" : "Aucune voie valide retenue pour calculer un niveau sonore moyen (toutes décochées, ou toutes signalées comme anormalement faibles).";
  if (!dispo && volCouleurTrace === "son") { volCouleurTrace = volMode().couleurDefaut; sel.value = volCouleurTrace; }
}

function creerLegendeCouleurTraceVol() {
  const wrap = document.createElement("div");
  wrap.className = "vol-legende no-print";
  const barre = document.createElement("div");
  barre.className = "vol-legende-barre";
  const grad = VIRIDIS_STOPS.map(s => `${viridisCss(s[0])} ${(s[0]*100).toFixed(1)}%`).join(", ");
  barre.style.background = `linear-gradient(to right, ${grad})`;
  wrap.appendChild(barre);
  const labels = document.createElement("div");
  labels.className = "vol-legende-labels";
  const min = document.createElement("span"), titre = document.createElement("span"), max = document.createElement("span");
  labels.appendChild(min); labels.appendChild(titre); labels.appendChild(max);
  wrap.appendChild(labels);
  volLegendeCouleurTrace = { min, titre, max };
  mettreAJourLegendeCouleurTraceVol();
  return wrap;
}

function mettreAJourLegendeCouleurTraceVol() {
  if (!volLegendeCouleurTrace) return;
  const { min, titre, max } = volLegendeCouleurTrace;
  titre.textContent = volCouleurTrace === "son" ? `Niveau sonore moyen (${uniteCourante()})` : volCouleurTrace === "vitesse" ? "Vitesse (km/h)" : "Altitude (m)";
  const couleurs = volValeursCouleurTrace();
  const chiffres = volCouleurTrace === "son" ? 1 : 0;
  if (couleurs && couleurs.ok) {
    min.textContent = couleurs.vMin.toFixed(chiffres);
    max.textContent = couleurs.vMax.toFixed(chiffres);
  } else {
    min.textContent = "—"; max.textContent = "—";
  }
}

/* ===================================================================== carte */
function initialiserCarteVol(mapDiv) {
  if (volMapInstance) { volMapInstance.remove(); volMapInstance = null; }
  if (typeof L === "undefined") return; // Leaflet non charge (pas d'acces reseau) : carte simplement absente

  volMapInstance = L.map(mapDiv, { zoomControl: true }).setView([0,0], 2);
  L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
    maxZoom: 19,
    attribution: "Tiles &copy; Esri — Source : Esri, Maxar, Earthstar Geographics, GIS User Community",
  }).addTo(volMapInstance);
  // Noms de villes, routes et frontieres (calque de reference Esri, meme
  // fournisseur et memes conditions que l'imagerie satellite) par-dessus.
  L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {
    maxZoom: 19, attribution: "Labels &copy; Esri",
  }).addTo(volMapInstance);
  volTrajectoireLayer = L.layerGroup().addTo(volMapInstance);
  volCurseurMarker = null;
  volTraceSignature = null; volTraceNbSegments = 0; // nouvelle couche : tout redessiner
  requestAnimationFrame(() => { if (volMapInstance) volMapInstance.invalidateSize(); });
}

// Etat du dessin de la trace : en lecture, on ajoute seulement les nouveaux
// segments a chaque image (au lieu de recreer toute la trace, couteux a 60
// images/s), sauf si ce qui determine l'apparence a change.
let volTraceSignature = null, volTraceNbSegments = 0;

function mettreAJourCarteVol() {
  if (!volMapInstance) return;
  if (!volGps || !volGps.lat.length) { volTrajectoireLayer.clearLayers(); volTraceSignature = null; return; }

  const pts = volGps.lat.map((lat,i) => ({ lat, lon: volGps.lon[i], t: (volGps.temps[i]+volDecalages.gps)/60 }));
  const valides = volPointsGpsValides();
  const segs = volSegmentsGps();
  const couleurs = volValeursCouleurTrace();
  const lecture = volModeLectureActif() ? volLecturePosition : null;

  // Mode lecture : la trace se construit au fur et a mesure (seuls les
  // segments deja parcourus sont dessines), au lieu d'afficher toute la trace.
  let nbSeg = 0;
  for (const sg of segs) { if (lecture !== null && pts[sg.b].t > lecture) break; nbSeg++; }

  const signature = [pts.length, volModeTransport, volDecalages.gps, volCouleurTrace, couleurs && couleurs.ok ? couleurs.vMin+"/"+couleurs.vMax : "-", lecture === null ? "complet" : "lecture"].join("|");
  if (signature !== volTraceSignature || nbSeg < volTraceNbSegments) {
    volTrajectoireLayer.clearLayers();
    volTraceNbSegments = 0;
    volTraceSignature = signature;
    const iDep = valides.indexOf(true), iArr = valides.lastIndexOf(true);
    const dep = pts[Math.max(0, iDep)], arr = pts[Math.max(0, iArr)];
    L.circleMarker([dep.lat,dep.lon], { radius:7, color:"#1d6b3a", fillColor:"#2e8b57", fillOpacity:1, weight:2 }).bindTooltip("Départ").addTo(volTrajectoireLayer);
    if (lecture === null) L.circleMarker([arr.lat,arr.lon], { radius:7, color:"#8a2040", fillColor:"#c94b6a", fillOpacity:1, weight:2 }).bindTooltip("Arrivée").addTo(volTrajectoireLayer);
  }
  for (let k = volTraceNbSegments; k < nbSeg; k++) {
    const { a, b, trou } = segs[k];
    const ligne = [[pts[a].lat,pts[a].lon],[pts[b].lat,pts[b].lon]];
    if (trou) {
      L.polyline(ligne, { color: "#ffffff", weight: 2, opacity: .8, dashArray: "6 6" }).bindTooltip("Signal GPS perdu").addTo(volTrajectoireLayer);
      continue;
    }
    let couleur = viridisCss(0.5);
    if (couleurs && couleurs.ok) {
      const va = couleurs.valeurs[a], vb = couleurs.valeurs[b];
      const fa = va !== null && isFinite(va), fb = vb !== null && isFinite(vb);
      const v = fa && fb ? (va+vb)/2 : fa ? va : fb ? vb : NaN;
      couleur = isFinite(v) ? viridisCss((v-couleurs.vMin)/(couleurs.vMax-couleurs.vMin)) : "#9e9e9e";
    }
    L.polyline(ligne, { color: couleur, weight: 4, opacity: .9 }).addTo(volTrajectoireLayer);
  }
  volTraceNbSegments = nbSeg;

  if (!volMapInstance._volBoundsFites) {
    volMapInstance.fitBounds(L.latLngBounds(pts.filter((p,i) => valides[i]).map(p => [p.lat,p.lon])), { padding: [20,20] });
    volMapInstance._volBoundsFites = true;
  }

  if (volSurvolMinutes !== null) {
    let idx = 0, ecartMin = Infinity;
    for (let i = 0; i < pts.length; i++) { if (!valides[i]) continue; const e = Math.abs(pts[i].t-volSurvolMinutes); if (e<ecartMin) { ecartMin=e; idx=i; } }
    const p = pts[idx];
    if (!volCurseurMarker) volCurseurMarker = L.circleMarker([p.lat,p.lon], { radius:6, color:"#fff", fillColor:"#d62828", fillOpacity:1, weight:2 }).addTo(volMapInstance);
    else { volCurseurMarker.setLatLng([p.lat,p.lon]); if (!volMapInstance.hasLayer(volCurseurMarker)) volCurseurMarker.addTo(volMapInstance); }
  } else if (volCurseurMarker) {
    volMapInstance.removeLayer(volCurseurMarker);
  }
}

/* ==================================================================== KML */
function couleurKmlDepuisRgb(r, g, b, alpha) {
  alpha = alpha === undefined ? 255 : alpha;
  const h = n => n.toString(16).padStart(2, "0");
  return h(alpha) + h(b) + h(g) + h(r); // KML : aabbggrr
}

// ---------------------------------------------------------------- visite KML
// Visite guidee Google Earth (gx:Tour) de 25 s qui SUIT l'appareil (camera
// d'observation a distance, pas la vue du pilote) et fait apparaitre la trace
// au fur et a mesure (chaque segment porte un horodatage ; la camera pilote la
// frise temporelle). Vitesse variable : 2 s d'approche, 3 s de vue fixe au
// decollage, sortie de ville lente, croisiere rapide, arrivee lente.
// Dans Google Earth : selectionner "Survol du vol" puis bouton de lecture.
const DUREE_VISITE_S = 25;
// Phases de la visite par type de transport : [nom, duree de visite (s),
// distance camera (m)]. Distances de fin de "sortie de ville" et de debut
// d'"arrivee" le long du trajet (plafonnees a 30 % du trajet total).
const VISITE_PAR_MODE = {
  helico: {
    phases: [
      { nom: "approche", dureeS: 2, range: 500 },
      { nom: "decollage", dureeS: 3, range: 500 },     // vue fixe
      { nom: "sortie de ville", dureeS: 7, range: 1600 },
      { nom: "croisiere", dureeS: 8, range: 7000 },
      { nom: "arrivee", dureeS: 5, range: 1600 },
    ],
    distanceVilleM: 6000, distanceArriveeM: 5000, tilt: 58, nom: "Survol du vol",
  },
  ambulance: {
    phases: [
      { nom: "approche", dureeS: 2, range: 300 },
      { nom: "depart", dureeS: 3, range: 300 },        // vue fixe
      { nom: "sortie de ville", dureeS: 7, range: 800 },
      { nom: "route", dureeS: 8, range: 3000 },
      { nom: "arrivee", dureeS: 5, range: 800 },
    ],
    distanceVilleM: 4000, distanceArriveeM: 4000, tilt: 55, nom: "Suivi du trajet",
  },
};
const KML_EPOQUE_MS = Date.UTC(2000, 0, 1); // frise temporelle fictive (le vol a la duree reelle)

function kmlHorodatage(tSecondes) { return new Date(KML_EPOQUE_MS + tSecondes*1000).toISOString(); }

// pts : points GPS retenus, { lat, lon, alt, t } (t en s, temps du fichier).
// Trace complete fine et translucide, toujours visible (sans horodatage) :
// repere du trajet a venir, et filet de securite si la frise temporelle de
// Google Earth masque les segments colores.
function construireTraceFondKmlVol(pts, altitudeModeOk) {
  const coord = pts.map(p => `${p.lon},${p.lat},${altitudeModeOk && p.alt !== null && isFinite(p.alt) ? p.alt : 0}`).join(" ");
  return `<Placemark>
      <name>Trace complete</name>
      <Style><LineStyle><color>66ffffff</color><width>2</width></LineStyle></Style>
      <LineString>
        <altitudeMode>${altitudeModeOk ? "absolute" : "clampToGround"}</altitudeMode>
        <coordinates>${coord}</coordinates>
      </LineString>
    </Placemark>`;
}

// Point rouge qui se deplace avec la frise temporelle de Google Earth.
function construireMarqueurKmlVol(pts, altitudeModeOk) {
  const quand = pts.map(p => `<when>${kmlHorodatage(p.t - pts[0].t)}</when>`).join("");
  const coord = pts.map(p => `<gx:coord>${p.lon} ${p.lat} ${altitudeModeOk && p.alt !== null && isFinite(p.alt) ? p.alt : 0}</gx:coord>`).join("");
  return `<Placemark>
      <name>Appareil</name>
      <Style>
        <IconStyle><color>ff2828d6</color><scale>1.1</scale><Icon><href>http://maps.google.com/mapfiles/kml/shapes/placemark_circle.png</href></Icon></IconStyle>
        <LineStyle><width>0</width></LineStyle>
      </Style>
      <gx:Track>
        <altitudeMode>${altitudeModeOk ? "absolute" : "clampToGround"}</altitudeMode>
        ${quand}
        ${coord}
      </gx:Track>
    </Placemark>`;
}

function construireVisiteKmlVol(pts, altitudeModeOk) {
  const n = pts.length;
  if (n < 2) return "";
  const temps = pts.map(p => p.t);
  const config = VISITE_PAR_MODE[volModeTransport];
  const VISITE_PHASES = config.phases;
  const mLat = 111132;
  const mLon = lat => 111320 * Math.cos(lat * Math.PI/180);
  const distM = (a, b) => Math.hypot((b.lon-a.lon)*mLon(a.lat), (b.lat-a.lat)*mLat);
  const capDeg = (a, b) => (Math.atan2((b.lon-a.lon)*mLon(a.lat), (b.lat-a.lat)*mLat) * 180/Math.PI + 360) % 360;
  const altDe = p => (altitudeModeOk && p.alt !== null && isFinite(p.alt)) ? p.alt : 0;

  // abscisse curviligne (m) et instants charniere du vol
  const cum = [0];
  for (let i = 1; i < n; i++) cum.push(cum[i-1] + distM(pts[i-1], pts[i]));
  const total = cum[n-1];
  const premierIndex = pred => { for (let i = 0; i < n; i++) if (pred(i)) return i; return n-1; };
  const iDepart = premierIndex(i => distM(pts[0], pts[i]) > 30);                       // debut du deplacement
  const iVille = Math.max(iDepart, premierIndex(i => cum[i] >= Math.min(config.distanceVilleM, total*0.3)));
  const iArrivee = Math.max(iVille, premierIndex(i => total - cum[i] <= Math.min(config.distanceArriveeM, total*0.3)));
  const bornesVol = [temps[0], temps[0], temps[iDepart], temps[iVille], temps[iArrivee], temps[n-1]]; // debut de chaque phase + fin

  // vitesse relative (secondes de vol par seconde de visite), par phase,
  // puis lissee pour eviter les a-coups aux changements de phase
  const PAS = 0.1;
  const nPas = Math.round(DUREE_VISITE_S / PAS);
  const vitesse = new Array(nPas).fill(0);
  const phaseDe = new Array(nPas).fill(0);
  let debutPhase = 0;
  for (let k = 0; k < VISITE_PHASES.length; k++) {
    const dureeVol = bornesVol[k+1] - bornesVol[k];
    const fin = debutPhase + VISITE_PHASES[k].dureeS;
    for (let j = 0; j < nPas; j++) {
      const tau = j * PAS;
      if (tau >= debutPhase && tau < fin) { vitesse[j] = k === 0 ? 0 : dureeVol / VISITE_PHASES[k].dureeS; phaseDe[j] = k; }
    }
    debutPhase = fin;
  }
  vitesse[nPas-1] = vitesse[nPas-2];
  const lisse = vitesse.map((_, j) => {
    let somme = 0, nb = 0;
    for (let d = -12; d <= 12; d++) { const q = j + d; if (q >= 0 && q < nPas) { somme += vitesse[q]; nb++; } }
    return somme / nb;
  });
  const f = [temps[0]]; // temps de vol atteint a chaque pas de visite
  for (let j = 1; j <= nPas; j++) f.push(f[j-1] + lisse[Math.min(j-1, nPas-1)] * PAS);
  const echelle = (temps[n-1] - temps[0]) / ((f[nPas] - f[0]) || 1);
  for (let j = 0; j <= nPas; j++) f[j] = temps[0] + (f[j] - temps[0]) * echelle; // finit exactement a la fin du vol

  // position / altitude interpolees au temps de vol t
  function etatA(t) {
    let lo = 0, hi = n-1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (temps[m] <= t) lo = m; else hi = m; }
    const u = temps[hi] > temps[lo] ? Math.min(1, Math.max(0, (t - temps[lo]) / (temps[hi] - temps[lo]))) : 0;
    return { lat: pts[lo].lat + u*(pts[hi].lat-pts[lo].lat), lon: pts[lo].lon + u*(pts[hi].lon-pts[lo].lon), alt: altDe(pts[lo]) + u*(altDe(pts[hi])-altDe(pts[lo])) };
  }

  // distance de la camera : lissee entre phases (smoothstep sur 1,5 s)
  const rangePhase = j => VISITE_PHASES[phaseDe[j]].range;
  const rangeLisse = j => { let s = 0, nb = 0; for (let d = -15; d <= 15; d++) { const q = Math.min(nPas-1, Math.max(0, j+d)); s += rangePhase(q); nb++; } return s / nb; };

  const capVol = (iDepart < n-1) ? capDeg(pts[0], pts[iDepart]) : 0;
  const posDepart = { lat: pts[0].lat, lon: pts[0].lon, alt: altDe(pts[0]) + 20 };
  let capCam = capVol;
  let etapes = "";
  const PAS_ETAPE = 2; // une etape de camera tous les 0,2 s de visite
  for (let j = 0; j <= nPas; j += PAS_ETAPE) {
    const jj = Math.min(j, nPas-1);
    const t = f[j];
    const fixe = phaseDe[jj] <= 1; // approche + decollage : vue fixe sur la plateforme
    const cible = fixe ? posDepart : etatA(t);
    // cap de la camera : direction de deplacement sur +/- 40 s de vol, filtre
    const A = etatA(t - 40), B = etatA(t + 40);
    let capVise = fixe ? capVol : (distM(A, B) > 30 ? capDeg(A, B) : capCam);
    let ecart = ((capVise - capCam + 540) % 360) - 180;
    capCam = (capCam + (fixe ? ecart : ecart * 0.25) + 360) % 360;
    const dureeS = j === 0 ? 0.1 : PAS_ETAPE * PAS;
    etapes += `
        <gx:FlyTo>
          <gx:duration>${dureeS.toFixed(2)}</gx:duration>
          <gx:flyToMode>${j === 0 ? "bounce" : "smooth"}</gx:flyToMode>
          <LookAt>
            <gx:TimeStamp><when>${kmlHorodatage(t - temps[0])}</when></gx:TimeStamp>
            <longitude>${cible.lon.toFixed(7)}</longitude><latitude>${cible.lat.toFixed(7)}</latitude>
            <altitude>${cible.alt.toFixed(1)}</altitude>
            <heading>${capCam.toFixed(1)}</heading><tilt>${config.tilt}</tilt><range>${rangeLisse(jj).toFixed(0)}</range>
            <altitudeMode>${altitudeModeOk ? "absolute" : "relativeToGround"}</altitudeMode>
          </LookAt>
        </gx:FlyTo>`;
  }
  return `<gx:Tour>
      <name>${config.nom} (${DUREE_VISITE_S} s)</name>
      <gx:Playlist>${etapes}
      </gx:Playlist>
    </gx:Tour>`;
}

function exporterKmlVol() {
  if (!volGps || !volGps.lat.length) { alert("Aucune trajectoire GPS chargée à exporter."); return; }
  const valides = volPointsGpsValides();
  const tous = volGps.lat.map((lat,i) => ({ lat, lon: volGps.lon[i], alt: volGps.alt[i], t: volGps.temps[i] }));
  const pts = tous.filter((p, i) => valides[i]); // sans les points GPS aberrants
  if (pts.length < 2) { alert("Trajectoire GPS trop courte pour être exportée."); return; }

  // altitudeMode du KML : 3D (altitude GPS absolue) pour l'helicoptere si
  // l'altitude est disponible ; toujours plaque au sol pour l'ambulance
  // (l'altitude GPS au sol est trop bruitee pour etre affichee en 3D).
  let aMin = Infinity, aMax = -Infinity;
  for (const p of pts) if (p.alt !== null && isFinite(p.alt)) { if (p.alt<aMin) aMin=p.alt; if (p.alt>aMax) aMax=p.alt; }
  const altitudeModeOk = volModeTransport === "helico" && isFinite(aMin) && isFinite(aMax) && aMax > aMin;

  // Couleur de la trace exportee : suit le mode actuellement affiche a
  // l'ecran (altitude, vitesse ou niveau sonore).
  const couleurs = volValeursCouleurTrace();

  let placemarks = "";
  for (const { a: ia, b: ib, trou } of volSegmentsGps()) {
    if (trou) continue; // signal GPS perdu : pas de segment
    let t = 0.5;
    if (couleurs && couleurs.ok) {
      const va = couleurs.valeurs[ia], vb = couleurs.valeurs[ib];
      const fa = va !== null && isFinite(va), fb = vb !== null && isFinite(vb);
      const v = fa && fb ? (va+vb)/2 : fa ? va : fb ? vb : NaN;
      if (isFinite(v)) t = (v-couleurs.vMin)/(couleurs.vMax-couleurs.vMin);
    }
    const [r,g,b] = viridisRGB(t);
    const pa = tous[ia], pb = tous[ib];
    const alt1 = altitudeModeOk ? pa.alt : 0, alt2 = altitudeModeOk ? pb.alt : 0;
    placemarks += `
    <Placemark>
      <Style><LineStyle><color>${couleurKmlDepuisRgb(r,g,b)}</color><width>4</width></LineStyle></Style>
      <TimeSpan><begin>${kmlHorodatage(pb.t - pts[0].t)}</begin></TimeSpan>
      <LineString>
        <altitudeMode>${altitudeModeOk ? "absolute" : "clampToGround"}</altitudeMode>
        <coordinates>${pa.lon},${pa.lat},${alt1} ${pb.lon},${pb.lat},${alt2}</coordinates>
      </LineString>
    </Placemark>`;
  }

  const kml = `<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2" xmlns:gx="http://www.google.com/kml/ext/2.2">
  <Document>
    <name>Trajectoire (${volMode().libelle})</name>
    ${placemarks}
    ${construireTraceFondKmlVol(pts, altitudeModeOk)}
    ${construireMarqueurKmlVol(pts, altitudeModeOk)}
    ${construireVisiteKmlVol(pts, altitudeModeOk)}
  </Document>
</kml>`;

  const blob = new Blob([kml], { type: "application/vnd.google-earth.kml+xml" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = (wavData ? baseNomFichier() : volMode().nom.toLowerCase()) + "_trajectoire.kml";
  a.click();
}
