# Dépouillement d'une campagne (audio Teensy + téléphones phyphox)

Scripts Python et Node pour dépouiller hors navigateur un enregistrement du Teensy (WAV 4 voies + TXT)
et les exports ZIP phyphox (accéléromètres, GPS), avec **les mêmes conventions que l'analyseur web**
(`js/dsp.js`, `js/patient.js`, v1.11). Ils lisent le WAV par blocs, même s'il fait plusieurs Go, et
n'écrivent jamais dans le dossier des données.

## Installation

```
python -m venv analyse/.venv
analyse/.venv/Scripts/python -m pip install numpy scipy soundfile matplotlib pandas markdown
npm install && npx playwright install chromium      # pour figures_analyseur.js
```

## Rangement des données

Un dossier par campagne dans `Data/` (jamais versionné), rangé par `ranger_donnees.py` :

```
Data/<campagne>/
  audio/                 WAV + TXT du Teensy, par paire
  accelero/<appareil>/   exports phyphox de l'accéléromètre (appareil = deviceBrand + deviceModel de meta/device.csv)
  gps/<appareil>/        exports phyphox du GPS
  doublons/              exports cumulatifs déjà contenus dans un export plus récent (même appareil, même START) ; jamais lu
```

`python outils/depouillement/ranger_donnees.py Data/<campagne> [--archive ZIP_DRIVE]` affiche le plan ;
`--appliquer` l'exécute. Rien n'est supprimé ni écrasé : les fichiers du dossier sont déplacés (les liens
physiques restent valides), ceux de l'archive sont extraits en copie, vérifiés par taille et SHA-256.

Les scripts lisent aussi l'ancien rangement à plat (WAV, TXT et ZIP directement dans le dossier). Les ZIP
sont triés sur leur nom de fichier seul : l'ordre est le même dans les deux rangements (`roles.json` →
`accel_ordre` en dépend). Quand `audio/` contient plusieurs WAV, choisir l'enregistrement avec `--wav`
(par ex. `--wav 120307`), pour `depouillement.py`, `qualite.py`, `rediger_rapport.py` et `figures_analyseur.js`.

## Ordre d'exécution (depuis la racine du dépôt)

| Étape | Commande | Produit |
|---|---|---|
| 0. Vérification | `python outils/depouillement/verification.py` | 37 contrôles sur signaux de synthèse (sinus 1 kHz et 100 Hz, bruit rose, silence, découpage en blocs, ISO 2631-1, pauses, corrélation) |
| 0 bis. Comparaison à l'analyseur | `python outils/depouillement/comparer_dsp_js.py Data/2026-11-26_ambulance/audio/103711.WAV 60` | écart Python / `dsp.js` sur 60 s du vrai fichier (attendu < 0,1 dB ; obtenu < 0,001 dB) |
| 1. Rôles | fichiers versionnés dans `outils/depouillement/roles/` : `2026-11-26.json` (fiche test 2, ambulance + couveuse), `2026-12-04_provisoire.json` (configuration non renseignée, seul l'axe vertical du Huawei est connu). Pour une nouvelle campagne, copier `roles_exemple.json` en `roles/<campagne>.json` et le remplir d'après la fiche | voies intérieure et extérieure, téléphones, axes verticaux, transmissibilité |
| 2. Dépouillement | `python outils/depouillement/depouillement.py --donnees Data/2026-11-26_ambulance --sortie analyse --config outils/depouillement/roles/2026-11-26.json` | `resultats.json`, `niveaux_par_seconde.csv`, `tiers_octave_global.csv`, `synthese.md`, figures, extraits de 30 s |
| 3. Bande fine | `python outils/depouillement/bande_fine.py Data/2026-11-26_ambulance/audio/103711.WAV analyse/bande_fine.npz 1,2 2000` | DSP par seconde 0-2 kHz (raies, tonalités) |
| 4. Qualité | `python outils/depouillement/qualite.py --donnees Data/2026-11-26_ambulance --analyse analyse --sortie analyse/rapport --config outils/depouillement/roles/2026-11-26.json` | `qualite.json`, figures `py_*` (style de l'analyseur), extraits tonaux |
| 5. Figures de l'analyseur | `node outils/depouillement/figures_analyseur.js Data/2026-11-26_ambulance analyse/rapport/figures outils/depouillement/roles/2026-11-26.json` | figures `analyseur_*` exportées par `index.html` lui-même (Playwright) |
| 6. Rapport | `python outils/depouillement/rediger_rapport.py --donnees Data/2026-11-26_ambulance --analyse analyse --config outils/depouillement/roles/2026-11-26.json` | `analyse/rapport/rapport.md` et `rapport.html` (autonome, figures intégrées) |

## Conventions (identiques à l'analyseur)

- Échantillon normalisé = int16 / 32768. Pression = x × 20 µPa × 10^(SPL_pleine_echelle / 20), d'après le TXT ;
  une voie `A_COMPLETER` reste en dBFS.
- Passe-haut Butterworth d'ordre 2 à 20 Hz, puis pondérations A et C (coefficients de `dsp.js`), pour les niveaux
  intégrés seulement : LZeq, LAeq, LCeq, LAFmax (Fast, 0,125 s), LCpeak.
- Spectres et tiers d'octave sur le signal non filtré : Welch, Hann symétrique de 32 768 points, recouvrement de 50 %,
  correction de la courbe typique du MP23ABS1.
- Téléphones : pauses réinsérées depuis `meta/time.csv`. Les trous restent vides, sans interpolation. Welch avec
  nperseg = puissance de 2 ≥ fs. Pondérations ISO 2631-1 Wk (vertical) et Wd (horizontal), k = 1, comme `patient.js`.
- Recalage : t_WAV = t_téléphone + décalage (même sens que l'onglet Trajet). Il est obtenu par corrélation des
  enveloppes : son 20-200 Hz contre énergie d'accélération au-dessus de 1 Hz, pas de 0,1 s, tendance lente retirée.

## Limites connues

- Le TXT des firmwares antérieurs à v1.11 donne l'heure de **fin** : le début est estimé par fin − durée.
- Le firmware ne compte pas toutes les pertes de blocs audio. `depouillement.py` et l'analyseur v1.11 les détectent
  par les sauts aux frontières de blocs de 128 échantillons.
- Les bandes de tiers d'octave de 20 à 40 Hz ne contiennent que 3 à 6 raies de Welch : ±0,5 dB d'incertitude de méthode.
