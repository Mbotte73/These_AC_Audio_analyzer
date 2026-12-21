# Données des figures de thèse (`analyse/figures_these/`)

Produit le 21/12/2026 21:03 par `outils/depouillement/figures_these.py` (une commande, depuis la racine du dépôt) :

```
analyse/.venv/Scripts/python.exe outils/depouillement/figures_these.py
```

Données lues dans `Data/2026-11-26_ambulance` et `Data/2026-12-04` (jamais modifiées). Les calculs longs (audio) sont mis en cache dans `cache/` ; `--recalculer` les refait. CSV : séparateur virgule, point décimal, unités dans les noms de colonnes ; une cellule vide = valeur indisponible. PNG : figures de contrôle, pas de mise en page finale.

Les CSV et ce LISEZMOI sont recopiés, à chaque exécution, dans `outils/depouillement/resultats_figures/` (versionné, lisible sur GitHub), après un contrôle automatique : aucun fichier publié ne contient de position GPS. Les PNG et le cache restent dans `analyse/figures_these/` (non versionné).

**Conventions** : celles de `depouillement.py` (= `dsp.js`, `patient.js`). Pression = int16/32768 × 20 µPa × 10^(SPL/20) (calibration du TXT). Spectres : Welch, Hann 32 768 points, 50 %, signal non filtré, **correction de la courbe typique du micro MP23ABS1 appliquée** (de -2.3 dB à 20 Hz à +1.7 dB à 10 kHz, interpolée en log f). Niveaux intégrés (LAeq, LAF) : passe-haut 20 Hz puis pondération A IIR. Tiers d'octave : somme des raies entre fc·2^(±1/6) ; pondération A des bandes par la formule analytique (comme `tiers_A`). Vibrations : ISO 2631-1, Wk (z vertical), Wd (x, y), k = 1 ; a_v = √(Σ axes de la moyenne de a_w² sur la période). **Toute moyenne de voies ou de secondes est énergétique.**

## Définitions retenues

- **Roulage (26/11)** : définition de la chaîne (`qualite.evenements`, rapport du 10/12) : du début du roulage = fin du premier épisode de ralenti (raie de 18 à 40 Hz de la voie 2 émergeant de plus de 20 dB, ≥ 10 s) à la fin du WAV. Ici : seconde 286 à 1459 du WAV 103711, soit **1173 s = 19.6 min** (document du 20/12 : « 19 min de roulage »). Raie de ralenti médiane : 25.57 Hz.

- **Dépassements LAF > 80 dB(A)** (voie 0) : LAF calculé échantillon par échantillon (passe-haut 20 Hz, A IIR, Fast 0,125 s) ; un événement = une période au-dessus du seuil ; deux périodes séparées de moins de 1 s sont fusionnées ; un événement compte s'il commence pendant le roulage.

- **Départ (04/12)** : fin du dernier bloc continu de points GPS à v < 2 km/h avant le premier point gardé par `vibrations_gps` (définition de `hyperlapse_30s.py`) : 11:08:06 → 11:09:10 (heure Huawei). « Arrêt avant départ » = du START du Huawei au départ (le GPS n'a pas de position avant 11:07:48 ; le véhicule est supposé immobile avant).

- **Freinage ou accélération forte (04/12)** : |dv/dt| > 0.8 m/s² (seuil du document du 20/12, figure 4), dv/dt = dérivée de la vitesse GPS (points bruts sans les sauts, 1 Hz) lissée sur 3 points. Chaque seconde d'accélération prend la vitesse du point GPS le plus proche (à 1,5 s au plus). Route / autoroute : seuil de 90 km/h. Secondes après le départ sans point GPS à 1,5 s : 74 (non classées).

- **Horloges (04/12)** : t_Huawei = t_GPS + 391.3 s (recalage `vibrations_gps.recalage`, R² = 0.53) ; WAV 120307 recalé sur le Huawei segment par segment entre les blocs perdus (`recalage_trajet`) : +0.57 s (r = 0.46), +0.25 s (r = 0.28), -2.61 s (r = 0.18) ; 123205 raccordé par les TXT (trou de 3.32 s).

- **Plage commune (04/12, figure 6)** : intersection du son (120307 + 123205), des points GPS gardés par `vibrations_gps` (180 premières secondes et sauts exclus) et de l'accéléromètre : 11:10:49 → 11:33:41. Minutes consécutives depuis le début ; minute gardée si au moins 30 s valides pour chaque grandeur. Minute du freinage = celle qui contient la plus forte décélération (vitesse GPS gardée lissée sur 3 s, comme `hyperlapse.freinage`) : 11:22:11, 2.2 m/s², de 99 à 26 km/h (extrêmes à ±15 s).

- **Figure 5** : pas de 10 s depuis le START du Huawei ; vitesse = moyenne des points GPS bruts (sans sauts) du pas ; LAeq = moyenne énergétique des 4 voies et des secondes du pas ; a_v sur les secondes du pas ; valeur vide si moins de 5 s valides. Les rôles des 4 voies du 04/12 ne sont pas renseignés : « 4 voies » = les 4 micros, quelle que soit leur position.

- **Trajectoire par seconde (04/12)** : `trajet_par_seconde_these.csv`, 1956 secondes depuis 11:04:23 (grille de la figure 5 : un pas de 10 s = 10 lignes), vitesse GPS, LAeq 1 s des 4 voies, a_v 1 s, repères de l'arrêt et du plus fort freinage, positions GPS. Source unique des valeurs affichées par l'hyperlapse (`outils/video/`). **Il contient des positions : il reste dans `analyse/figures_these/` et n'est jamais copié dans `resultats_figures/`** (exclu de la publication ; le contrôle des positions vérifie à chaque exécution qu'il les détecte bien dans ce fichier).

## Repères (chiffres de la thèse réunis ici)

Roulage du 26/11 = secondes 286 à 1459 du WAV 103711 (19.6 min, définition au § « Définitions retenues »). Niveaux : HP 20 Hz + pondération A IIR de `dsp.js`, moyenne énergétique des secondes, sans correction micro (comme l'analyseur).

- **Part du roulage du 26/11 au-dessus de 60 dB(A) à la tête** (voie 0, LAeq 1 s) : **90.9 %** du temps (au-dessus de 45 dB(A) : 100.0 % ; de 65 dB(A) : 71.3 %).
- **LAeq en roulage aux 4 positions (26/11)** :

| voie du TXT | micro | position | LAeq roulage (dB(A)) | LAeq arrêt, moteur au ralenti (dB(A)) |
|---|---|---|---|---|
| 0 | 1 | micro 1, dans la couveuse, sur le matelas à gel, à hauteur de la tête | **68.9** | 60.3 |
| 1 | 2 | micro 2, hors couveuse, même hauteur que le micro 1 | **74.5** | 65.1 |
| 2 | 3 | micro 3, milieu de la cabine, au sol | **76.5** | 60.5 |
| 3 | 4 | micro 4, côté opposé au patient, au sol | **76.9** | 62.0 |

- Pondération A : utiliser la formule analytique au lieu du filtre IIR change le LAeq de la tête en roulage de **+0.01 dB** (détail plus bas).
- Autres chiffres, détaillés plus bas : atténuation de la couveuse à l'octave 125 Hz -6.7 dB ; écart de vibration verticale matelas − fond 4 à 9 dB (6,3-25 Hz) ; a_v du 04/12 : arret_avant_depart 0.42 m/s², route_moins_de_90 0.76 m/s², autoroute_90_et_plus 0.70 m/s², freinage_ou_acceleration_forte 1.10 m/s².

## Résultats à reprendre

**A. Tiers d'octave, tête du nouveau-né (voie 0), roulage du 26/11.** LAeq (IIR) = 68.9 dB(A) ; somme des tiers d'octave A de 20 Hz à 10 kHz = 69.1 dB(A) (écart dû au passe-haut 20 Hz, à la correction micro et aux deux implémentations de la pondération A) ; maximum non pondéré à 20 Hz.

**B. Dépassements, voie 0, roulage du 26/11** : durée de roulage 1173 s (19.6 min). LAeq 1 s au-dessus de 45 dB(A) : 100.0 % du temps, 60 dB(A) : 90.9 % du temps, 65 dB(A) : 71.3 % du temps. LAF > 80 dB(A) : **4 événements**, soit **12.3 par heure** de roulage. Médiane des LAeq 1 s : 67.8 dB(A).

**2. a_v par situation, 04/12 (Huawei)** :

| situation | a_v (m/s²) | durée (s) |
|---|---|---|
| arret_avant_depart | 0.416 | 286 |
| route_moins_de_90 | 0.760 | 167 |
| autoroute_90_et_plus | 0.697 | 1375 |
| freinage_ou_acceleration_forte | 1.095 | 54 |

Sensibilité de a_v « freinage ou accélération forte » à la définition (seuil 0.8 m/s²) ; la méthode exacte du document du 20/12 (1,32 m/s²) n'est pas consignée :

| points GPS | lissage de la vitesse (points) | a_v forte (m/s²) | durée (s) | a_v autoroute (m/s²) | durée (s) |
|---|---|---|---|---|---|
| bruts sans sauts | 1 | 0.926 | 64 | 0.698 | 1364 |
| bruts sans sauts | 3 | 1.082 | 56 | 0.697 | 1373 |
| bruts sans sauts | 5 | 1.049 | 48 | 0.698 | 1375 |
| gardés (plage commune) | 1 | 1.032 | 46 | 0.699 | 1352 |
| gardés (plage commune) | 3 | 1.246 | 39 | 0.698 | 1361 |
| gardés (plage commune) | 5 | 1.183 | 35 | 0.699 | 1364 |

Retenu dans le CSV : points bruts sans sauts, lissage sur 3 points : ils couvrent aussi le départ (11:09-11:10:49), exclu des points gardés. L'a_v « autoroute » ne dépend pas de ce choix (0,70 m/s²) ; l'a_v « forte » repose sur moins d'une minute de données.

**3. Atténuation de la couveuse (voie 1 − voie 0), tout l'enregistrement du 26/11.** Octave 125 Hz : **-6.7 dB** ; tiers d'octave 125 Hz : **-8.0 dB**. L'octave 125 Hz regroupe les tiers 100, 125 et 160 Hz (100 Hz : -6.6 dB, 125 Hz : -8.0 dB, 160 Hz : +0.5 dB). Sa valeur est le rapport des énergies totales, pas la moyenne des écarts : le tiers 125 Hz pèse 32 % de l'énergie intérieure de l'octave, 100 Hz 66 %, 160 Hz 2 %. L'écart entre −8,0 dB (tiers) et la valeur par octave vient donc du mélange avec les tiers voisins, moins défavorables ; les deux chiffres sont exacts, ils ne mesurent pas la même bande.

**4. Écart de vibration verticale matelas − fond de couveuse (26/11)** : 3.8 à 8.7 dB entre 6,3 et 25 Hz ; plage commune 21.3 min ; décalage téléphones 107.2 s (r = 0.88) ; Welch 1024 points, Δf = 0.098 Hz, 242 segments ; écart = 10·log10(Σ DSP z Huawei / Σ DSP z Redmi) sur les raies de la bande (`barres_bandes.transmissibilite_tiers`). Les téléphones ne sont pas étalonnés entre eux.

**5. Trajet du 04/12, pas de 10 s** : 195 pas ; LAeq à l'arrêt = 63.3 dB(A) en moyenne énergétique des pas, médiane des pas 51.1 dB(A) (activité à bord jusqu'à 11:06) ; à 90 km/h et plus ≈ 73.4 dB(A).

**6. Par minute, 04/12** : 23 minutes ; r(LAeq, vitesse) = 0.78 (pente 0.69 dB(A) par 10 km/h) ; r(a_v, vitesse) = -0.35, -0.04 sans la minute du freinage ; r(a_v, LAeq) = -0.00. Ces r sont descriptifs : des minutes successives ne sont pas indépendantes.

## Pondération A : filtre IIR de `dsp.js` contre courbe analytique IEC 61672

Le filtre IIR (coefficients de `dsp.js`, fs = 44 100 Hz) s'écarte de la formule analytique de -3.05 dB à 20 Hz, -0.001 dB à 100 Hz, +0.005 dB à 1 kHz, -1.50 dB à 10 kHz, -8.53 dB à 16 kHz (IIR − analytique). Effet sur le LAeq de la voie 0 en roulage du 26/11 (secondes 286 à 1459) ; les trois calculs fréquentiels partent de la même DSP moyenne (Welch de la chaîne, sans correction micro) multipliée par la réponse du passe-haut 20 Hz, pour ne comparer que la pondération :

| calcul | LAeq (dB(A)) |
|---|---|
| temporel : HP 20 Hz + A IIR (valeur de la thèse, = analyseur) | 68.86 |
| DSP × réponse HP 20 Hz × réponse du filtre A IIR (contrôle de méthode) | 68.87 |
| DSP × réponse HP 20 Hz × pondération A analytique | 68.88 |
| DSP × pondération A analytique, sans passe-haut | 68.90 |

- **[Mesure]** Écart dû au filtre : **+0.012 dB** (analytique − IIR, même DSP). Le contrôle de méthode retrouve le LAeq temporel à +0.004 dB près. Le passe-haut 20 Hz retire 0.018 dB de plus.
- Contribution des bandes (part de l'énergie A, filtre IIR ; écart d'énergie analytique − IIR en % de l'énergie totale) : 0-50 Hz : 1.3 %, +0.174 %; 50-200 Hz : 53.4 %, +0.016 %; 200-1000 Hz : 40.6 %, -0.025 %; 1000-5000 Hz : 4.1 %, +0.006 %; 5000-10000 Hz : 0.5 %, +0.047 %; 10000-22051 Hz : 0.1 %, +0.068 %.
- **[Interprétation]** Les écarts de la courbe tombent là où le roulage a peu d'énergie pondérée A (sous 50 Hz et au-dessus de 5 kHz) : le filtre ne biaise pas les LAeq de la thèse au-delà de quelques centièmes de dB. Il compterait davantage pour un bruit riche en très hautes fréquences (alarmes aiguës) ; dans ce cas, comparer aux tiers d'octave pondérés analytiquement. Filtre non modifié.

## Vibrations par axe : d'où vient le pic au freinage ?

a_w,k = racine de la moyenne de a_w² de l'axe k sur la période (Wd pour x et y, Wk pour z, k = 1) ; a_v = √(a_w,x² + a_w,y² + a_w,z²). Comme a_v est une somme quadratique, la **part horizontale** est donnée en part de a_v² : (a_w,x² + a_w,y²) / a_v². « Sans < 2 Hz » : même pondération, contenu sous 2 Hz mis à zéro par FFT (méthode de `qualite.iso_periode_commune`) ; la part « sous 2 Hz » est la fraction de a_w² qu'il retire. Le contenu lent contient la décélération du véhicule, mais aussi ce que le téléphone laisse en retirant la gravité. Sur les deux campagnes, l'axe z est supposé vertical (téléphones à plat) ; l'orientation de x et y par rapport au véhicule n'est pas renseignée le 04/12 : on ne sépare donc pas longitudinal et latéral, seulement horizontal (x + y) et vertical (z). CSV : colonnes ajoutées à droite de `fig2_av_par_situation_0412.csv` ; `axes_aw_telephones_plage_commune_2611.csv`.

**04/12, Huawei, par situation (définitions de la figure 2)** :

| situation | a_w,x | a_w,y | a_w,z | a_v (m/s²) | part horizontale de a_v² | part sous 2 Hz, horizontal / vertical | durée (s) |
|---|---|---|---|---|---|---|---|
| arret_avant_depart | 0.149 | 0.101 | 0.375 | 0.416 | 18.7 % | 66 % / 1 % | 286 |
| route_moins_de_90 | 0.187 | 0.149 | 0.721 | 0.760 | 9.9 % | 61 % / 3 % | 167 |
| autoroute_90_et_plus | 0.166 | 0.092 | 0.671 | 0.697 | 7.4 % | 48 % / 3 % | 1375 |
| freinage_ou_acceleration_forte | 0.222 | 0.225 | 1.049 | 1.095 | 8.3 % | 47 % / 2 % | 54 |
| ±5 s autour du plus fort freinage (11:22:11) | 0.265 | 0.226 | 1.288 | 1.335 | 6.8 % | 36 % / — | 10 |

- **[Mesure]** Entre l'autoroute et « freinage ou accélération forte », a_v² augmente de 0.714 (m/s²)² : l'axe z en porte **91 %**, x 3 % et y 6 %. Autour du plus fort freinage (±5 s), l'axe z porte **93 %** de la hausse par rapport à l'autoroute. La part horizontale de a_v² reste entre 7 et 10 % en roulage (route, autoroute, forte), 7 % au pic de freinage ; elle est de 19 % à l'arrêt.
- **[Mesure]** Gain de la pondération Wd (axes horizontaux) : -24 dB à 0.1 Hz, -12 dB à 0.2 Hz, -1 dB à 0.5 Hz, +0 dB à 1 Hz, -1 dB à 2 Hz, -12 dB à 8 Hz ; Wk (vertical) : -30 dB à 0.1 Hz, -18 dB à 0.2 Hz, -8 dB à 0.5 Hz, -6 dB à 1 Hz, -5 dB à 2 Hz, +0 dB à 8 Hz.
- **[Interprétation]** Le pic au freinage vient **surtout de l'axe vertical**, pas de la décélération du véhicule vue par Wd. La décélération elle-même dure quelques secondes, donc se situe sous 0,5 Hz, où Wd l'atténue de 1 à 24 dB (de 0,5 à 0,1 Hz) ; de fait, la part horizontale n'augmente presque pas pendant les freinages. Ce qui monte est la vibration verticale au-dessus de 2 Hz (la part sous 2 Hz de z reste de quelques %) : plongée de la caisse, état de la chaussée aux endroits où l'on freine (bretelles, ralentisseurs, giratoires), ou les deux ; ces données ne permettent pas de les départager. La classe « forte » ne repose que sur 54 s, et la fenêtre du pic sur 10 s.

**26/11, par téléphone, plage commune des téléphones et du WAV** (`qualite.iso_periode_commune`, mêmes valeurs que le rapport du 26/11) : secondes 267.2 à 1459 du WAV 103711, décalages t_WAV = t_tél + 160.0 s (Redmi 22011119UY), 267.2 s (HUAWEI EML-L29).

| téléphone | position | a_w,x | a_w,y | a_w,z | a_v (m/s²) | part horizontale de a_v² | part sous 2 Hz, horizontal / vertical | durée valide (s) |
|---|---|---|---|---|---|---|---|---|
| Redmi 22011119UY | rouge : dans la couveuse, hors matelas, à hauteur de la tête | 0.034 | 0.027 | 0.405 | 0.408 | 1.2 % | 10 % / 0 % | 1172 |
| HUAWEI EML-L29 | rose : dans la couveuse, sur le matelas à gel, à hauteur de la tête | 0.245 | 0.168 | 0.766 | 0.822 | 13.1 % | 55 % / 5 % | 1171 |

- **[Mesure]** Sur le matelas à gel (Huawei), les axes horizontaux portent une part de a_v² nettement plus grande que dans la couveuse sans matelas (Redmi), et plus de la moitié de leur a_w² est sous 2 Hz. **[Interprétation]** Balancement lent du téléphone sur le gel, ou différence de capteurs : les deux téléphones ne sont pas étalonnés entre eux.

## Vérification : le moteur tournait-il avant le départ du 04/12 ?

- **Son** (WAV 120307, 286 premières secondes, jusqu'au départ) : LAeq des 4 voies = 63.3 dB(A) en moyenne énergétique, **médiane des LAeq 1 s = 48.6 dB(A)** (la moyenne est tirée par l'activité des deux premières minutes). Critère de la chaîne (raie de 18 à 40 Hz émergeant de plus de 20 dB de la médiane de la bande, seconde par seconde) : voie 0 : 65 % des secondes (émergence médiane 27.2 dB, pic médian 25.6 Hz); voie 1 : 61 % des secondes (émergence médiane 23.9 dB, pic médian 25.6 Hz); voie 2 : 63 % des secondes (émergence médiane 23.8 dB, pic médian 25.6 Hz); voie 3 : 63 % des secondes (émergence médiane 26.5 dB, pic médian 25.6 Hz). Référence moteur au ralenti, 26/11 (voie 2, avant le roulage) : 99 % des secondes, raie à 25.57 Hz.

- **Référence 26/11 (moteur au ralenti avant le roulage)**, accélération z, Welch 1024 points, téléphone recalé sur le son : Redmi 22011119UY (t_WAV = t_tel +160.0 s, r = 0.47) : 126 s de ralenti enregistrées, pic 18-40 Hz à 25.9 Hz émergeant de 31.8 dB (en roulage : 19.0 Hz, 4.6 dB); HUAWEI EML-L29 (t_WAV = t_tel +267.2 s, r = 0.43) : 19 s de ralenti enregistrées, pic 18-40 Hz à 25.9 Hz émergeant de 49.0 dB (en roulage : 18.9 Hz, 5.6 dB).

- **Accélération 04/12** (Huawei, axe z, avant le départ, Welch 1024 points) : pic de 18 à 40 Hz à 25.9 Hz, 18.8 dB au-dessus de la médiane de la bande. a_w avant le départ par axe (x, y, z) : 0.149, 0.101, 0.375 m/s² ; RMS brut de z : 0.444 m/s².

- Chronologie par 30 s (voie 2 : part des secondes où la raie émerge de plus de 20 dB ; LAeq 30 s des 4 voies) : 11:04:23 : 73 %, 72.1 dB(A); 11:04:53 : 53 %, 62.4 dB(A); 11:05:23 : 0 %, 59.7 dB(A); 11:05:53 : 20 %, 60.3 dB(A); 11:06:23 : 63 %, 50.8 dB(A); 11:06:53 : 67 %, 50.0 dB(A); 11:07:23 : 83 %, 48.3 dB(A); 11:07:53 : 83 %, 53.2 dB(A); 11:08:23 : 100 %, 46.8 dB(A); 11:08:53 : 100 %, 46.9 dB(A).

- a_v par minute avant le départ : 11:04:24 : 0.47 m/s² (60 s); 11:05:24 : 0.56 m/s² (60 s); 11:06:24 : 0.39 m/s² (60 s); 11:07:24 : 0.31 m/s² (60 s); 11:08:24 : 0.26 m/s² (46 s).

- Figure : `verification_ralenti_0412.png` (DSP du son par voie avant le départ ; DSP de l'accélération z avant le départ et en roulage).

- **Lecture [Interprétation]** : le moteur tournait très probablement au ralenti avant le départ. La raie du ralenti du 26/11 (≈ 25.6 Hz) se retrouve dans le son (≈ 25.6 Hz) et dans l'accélération du Huawei (25.9 Hz, 19 dB d'émergence) ; dans le son, elle n'est masquée que pendant les phases bruyantes. Les ≈ 0,4 m/s² d'avant le départ ne sont donc pas le bruit propre du téléphone : ils contiennent la vibration du moteur et l'activité à bord (bruit élevé jusqu'à 11:06). Le bruit propre du téléphone n'est pas mesurable avec ces données (il faudrait un enregistrement moteur coupé, téléphone immobile).

## Écarts avec le document du 20/12 (> 5 %)

Fichier complet : `comparaison_document_20-12.csv`. Écart relatif = (recalculé − document) / |document|.

| grandeur | document | recalculé | écart |
|---|---|---|---|
| 26/11 LAeq roulage voie 0 (dB(A)) | 68.9 | 68.865 | -0.1 % |
| 26/11 durée de roulage (min) | 19 | 19.550 | +2.9 % |
| 26/11 atténuation octave 125 Hz (dB) | -6.7 | -6.657 | +0.6 % |
| 26/11 atténuation tiers d'octave 125 Hz (dB, rapport du 10/12) | -8 | -7.986 | +0.2 % |
| 26/11 atténuation octave 500 Hz-8 kHz, min (dB) | 10 | 9.955 | -0.4 % |
| 26/11 atténuation octave 500 Hz-8 kHz, max (dB) | 13 | 12.718 | -2.2 % |
| 26/11 écart matelas 6-25 Hz, min (dB) | 4 | 3.774 | -5.7 % **> 5 %** |
| 26/11 écart matelas 6-25 Hz, max (dB) | 9 | 8.652 | -3.9 % |
| 26/11 durée commune téléphones (min) | 21 | 21.303 | +1.4 % |
| 04/12 a_v autoroute (m/s²) | 0.7 | 0.697 | -0.4 % |
| 04/12 a_v freinage/accélération forte (m/s²) | 1.32 | 1.095 | -17.0 % **> 5 %** |
| 04/12 a_v à l'arrêt avant départ (m/s², demande du 21/12) | 0.44 | 0.416 | -5.5 % **> 5 %** |
| 04/12 LAeq à l'arrêt, médiane des LAeq 1 s 4 voies (dB(A), doc ≈ 50) | 50 | 48.634 | -2.7 % |
| 04/12 LAeq autoroute (dB(A), ≈) | 74 | 73.438 | -0.8 % |
| 04/12 minutes communes | 23 | 23.000 | +0.0 % |
| 04/12 r(LAeq, vitesse) | 0.78 | 0.782 | +0.2 % |
| 04/12 pente LAeq (dB(A) par 10 km/h) | 0.7 | 0.687 | -1.9 % |
| 04/12 r(a_v, vitesse) | -0.35 | -0.348 | +0.5 % |
| 04/12 r(a_v, vitesse) sans freinage | -0.03 | -0.035 | -17.2 % **> 5 %** |
| 04/12 r(a_v, LAeq) | 0 | -0.001 |  |
| 04/12 vitesse après le gros freinage (km/h) | 26 | 26.172 | +0.7 % |

## Fichiers

- `axes_aw_telephones_plage_commune_2611.csv`
- `comparaison_document_20-12.csv`
- `fig2_av_par_situation_0412.csv`
- `fig3_attenuation_octave_2611.csv`
- `fig3_attenuation_tiers_octave_2611.csv`
- `fig4_ecart_vibration_verticale_matelas_2611.csv`
- `fig5_trajet_pas10s_0412.csv`
- `fig6_coefficients_r_0412.csv`
- `fig6_par_minute_0412.csv`
- `figA_tiers_octave_voie0_roulage_2611.csv`
- `figB_depassement_LAeq1s_voie0_roulage_2611.csv`
- `laeq_roulage_4_positions_2611.csv`
- `ponderation_A_iir_analytique_voie0_roulage_2611.csv`
- `trajet_par_seconde_these.csv`
- `fig2_av_par_situation_0412.png`
- `fig3_attenuation_2611.png`
- `fig4_ecart_vibration_verticale_matelas_2611.png`
- `fig5_trajet_pas10s_0412.png`
- `fig6_par_minute_0412.png`
- `figA_tiers_octave_voie0_roulage_2611.png`
- `figB_depassement_LAeq1s_voie0_roulage_2611.png`
- `verification_ralenti_0412.png`
