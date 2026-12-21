# Rapport de session du 21/12/2026

Session autonome sur la liste en 7 points (thèse, transports néonatals). Commits et pushs seulement sur
`outils/depouillement` et sur la nouvelle branche `correctifs/analyseur`. Rien sur `main`, aucune fusion,
aucune pull request. `Data/` n'a été que lu, aucun fichier n'a été supprimé, aucune donnée brute n'est versionnée.

**Bilan : les 7 points sont faits, aucun n'a échoué.** Les choix faits faute d'indication et les points à
surveiller sont listés à la fin.

## Commits poussés

| Branche | Commit | Contenu |
|---|---|---|
| `outils/depouillement` | [`f4970e2`](https://github.com/Mbotte73/These_AC_Audio_analyzer/commit/f4970e2) | Point 1 : `rediger_rapport.py`, mentions des correctifs |
| `outils/depouillement` | [`f3ec29a`](https://github.com/Mbotte73/These_AC_Audio_analyzer/commit/f3ec29a) | Point 2 : publication des CSV et du LISEZMOI dans `resultats_figures/`, contrôle des positions GPS |
| `outils/depouillement` | [`227a88b`](https://github.com/Mbotte73/These_AC_Audio_analyzer/commit/227a88b) | Point 3 : vibrations par axe |
| `outils/depouillement` | [`f27b3e9`](https://github.com/Mbotte73/These_AC_Audio_analyzer/commit/f27b3e9) | Points 4 et 5 : pondération A analytique contre IIR, repères |
| `outils/depouillement` | commit qui ajoute ce fichier | Point 7 |
| `correctifs/analyseur` (créée depuis `main` = `188e551`) | [`7ce1cd3`](https://github.com/Mbotte73/These_AC_Audio_analyzer/commit/7ce1cd3) | Point 6 : cinq correctifs de l'analyseur et leurs tests |

## 1. `rediger_rapport.py` et régénération des rapports

- « En attente » ne cite plus le commit des correctifs ; la fiche remplie et le mannequin restent.
- « fusionné dans main » est ajouté au titre **3.1** (« Implémenté sur `correctif/horodatage` (v1.11), fusionné dans main, avec
  tests Playwright »). La ligne 382 du fichier est le titre « ## 3. Améliorations de l'analyseur HTML ». Le titre qui parle des
  correctifs est à la ligne 383, et la section 3.2 ne contient que des propositions non faites : la mention va donc au titre 3.1.
  J'ai vérifié que `188e551` est bien dans `main`.
- Rapports régénérés après le commit, pour qu'ils citent le commit qui contient la modification : `analyse/rapport/rapport.md/.html`
  (26/11) et `analyse/2026-12-04/resultats_sans_son.md/.html` (04/12). Ces sorties ne sont pas versionnées.
- Le LISEZMOI ne donne pas de commande pour `rediger_sans_son.py` : j'ai pris celle de l'en-tête du script
  (`--analyse analyse/2026-12-04 --brut analyse/2026-12-04/brut --txt-principal analyse/2026-12-04/brut/120307.TXT`).

**Changements autres que les deux mentions** (comparaison avec les versions précédentes) :

| Rapport | Changement | Cause |
|---|---|---|
| 26/11 | En-tête : « produit le 10/12/2026 … (branche `correctif/horodatage`) » devient « produit le 21/12/2026 … (commit `f4970e2`) » | date et commit courants (commit `85599a1`) |
| 26/11 | Tableau des corrections : les 10 lignes « Fait, **non commité** (diff à valider) » deviennent « Fait (dépôt au commit `f4970e2`) » | même cause |
| 26/11 | GPS Xiaomi : « exporté **2** fois en cours d'acquisition (09:57:32, 09:59:18), archives identiques » devient « exporté **1** fois (09:59:18), archives identiques » | l'export de 09:57:32 a été rangé dans `doublons/` le 20/12 et l'inventaire ne le lit plus. **La phrase est maintenant incohérente** (« 1 fois … archives identiques »), et la check-list dit toujours « exporté deux fois ». Non corrigé : hors du mandat. |
| 04/12 | « Scripts … (non commités) » devient « (commit `f4970e2`) » | commit courant |
| 04/12 | Commande `vibrations_gps.py` : `--ref-roles analyse/roles.json` devient `--ref-roles outils/depouillement/roles/2026-11-26.json` | commit `072ecb7` |

Aucun chiffre n'a changé. Les figures intégrées sont identiques octet pour octet (18 pour le 26/11, 8 pour le 04/12). À noter :
`resultats_sans_son` dit toujours que `120307.WAV` manque. C'est un texte figé du script, inchangé par cette session.

## 2. Publication des données de figures

`figures_these.py` se termine maintenant par la copie de ses CSV et de son `LISEZMOI.md` dans ce dossier
(`outils/depouillement/resultats_figures/`, option `--publier`). Les PNG et le cache restent dans `analyse/figures_these/`,
non versionné. Avant la copie, `controle_positions` refuse la publication si un fichier contient :

- un mot « latitude », « longitude », « lat », « lon », « lng » ou « coordonn… » ;
- un nombre dans l'étendue des positions GPS du trajet du 04/12 (± 0,05°), avec 4 décimales ou plus, ou avec 3 décimales et
  égal à un point du trajet arrondi.

Le contrôle a été testé sur trois faux fichiers (une vraie latitude à 6 décimales, une vraie longitude à 3 décimales, une
colonne « Latitude_deg ») : les trois sont refusés. Sur les fichiers publiés, il ne trouve rien. Les seuls nombres publiés
proches de cette étendue sont des niveaux en dB à une décimale. Aucun fichier publié ne contient de position.

## 3 à 5. Chiffres nouveaux

Tous les chiffres viennent de `figures_these.py`. Le détail et les méthodes sont dans [`LISEZMOI.md`](LISEZMOI.md).

### 3. Vibrations par axe

Part horizontale = (a_w,x² + a_w,y²) / a_v², en part de a_v² puisque a_v est une somme quadratique. Le 04/12, x et y ne sont
pas orientés par rapport au véhicule (position du Huawei non renseignée) : seule la séparation horizontal / vertical est possible,
avec z supposé vertical.

**04/12, Huawei** ([`fig2_av_par_situation_0412.csv`](fig2_av_par_situation_0412.csv), colonnes ajoutées à droite, les anciennes
sont inchangées) :

| Situation | a_w,x | a_w,y | a_w,z | a_v (m/s²) | Part horizontale de a_v² | Durée (s) |
|---|---|---|---|---|---|---|
| Arrêt avant départ | 0,149 | 0,101 | 0,375 | 0,416 | 18,7 % | 286 |
| Route < 90 km/h | 0,187 | 0,149 | 0,721 | 0,760 | 9,9 % | 167 |
| Autoroute ≥ 90 km/h | 0,166 | 0,092 | 0,671 | 0,697 | 7,4 % | 1375 |
| Freinage ou accélération forte | 0,222 | 0,225 | 1,049 | 1,095 | 8,3 % | 54 |
| ±5 s autour du plus fort freinage (11:22:11) | 0,265 | 0,226 | 1,288 | 1,335 | 6,8 % | 10 |

**Réponse à la question : le pic au freinage vient surtout de l'axe vertical.**

- **[Mesure]** Entre l'autoroute et « freinage ou accélération forte », a_v² augmente de 0,714 (m/s²)². L'axe z en porte **91 %**,
  x 3 % et y 6 %. Autour du plus fort freinage, z porte **93 %** de la hausse.
- **[Mesure]** La part horizontale de a_v² reste entre 7 et 10 % en roulage, et vaut 7 % au pic de freinage.
- **[Interprétation]** La décélération du véhicule, qui dure quelques secondes, se situe sous 0,5 Hz, là où Wd l'atténue de 1 dB
  (0,5 Hz) à 24 dB (0,1 Hz). Ce qui augmente au freinage est la vibration verticale au-dessus de 2 Hz : sous 2 Hz, on ne trouve
  que 2 à 3 % de l'a_w² vertical. La cause peut être la plongée de la caisse, l'état de la chaussée là où l'on freine, ou les
  deux ; ces données ne permettent pas de les séparer.
- La classe « forte » ne repose que sur 54 s.

**26/11, plage commune des téléphones et du WAV** (secondes 267 à 1459 du WAV, 1172 s valides) ([`axes_aw_telephones_plage_commune_2611.csv`](axes_aw_telephones_plage_commune_2611.csv),
mêmes a_v que le rapport du 26/11) :

| Téléphone | a_w,x | a_w,y | a_w,z | a_v (m/s²) | Part horizontale de a_v² |
|---|---|---|---|---|---|
| Redmi (couveuse, sans matelas) | 0,034 | 0,027 | 0,405 | 0,408 | 1,2 % |
| Huawei (matelas à gel) | 0,245 | 0,168 | 0,766 | 0,822 | 13,1 % |

Sur le matelas à gel, 55 % de l'a_w² horizontal est sous 2 Hz. **[Interprétation]** Cela peut venir d'un balancement lent sur le
gel, ou d'une différence entre les capteurs (téléphones non étalonnés entre eux).

### 4. Pondération A : filtre IIR contre courbe analytique

L'écart du filtre de `dsp.js` à la courbe analytique (IIR − analytique) est confirmé : −3,05 dB à 20 Hz, −1,50 dB à 10 kHz,
−8,53 dB à 16 kHz. Pour la voie 0 du 26/11 en roulage, la même DSP (sans correction micro, avec le passe-haut 20 Hz) a été
pondérée des deux façons ([`ponderation_A_iir_analytique_voie0_roulage_2611.csv`](ponderation_A_iir_analytique_voie0_roulage_2611.csv)) :

| Calcul | LAeq (dB(A)) |
|---|---|
| Temporel, filtre IIR (valeur de la thèse) | 68,865 |
| DSP × réponse du filtre IIR (contrôle de méthode) | 68,869 |
| DSP × pondération analytique | 68,881 |

**Écart dû au filtre : +0,012 dB** (analytique − IIR). Le contrôle de méthode retrouve le LAeq temporel à 0,004 dB près. Le filtre
n'a pas été modifié. **[Interprétation]** Les écarts de la courbe tombent sous 50 Hz et au-dessus de 5 kHz. Dans le roulage, ces
bandes ne portent que 1,3 % et 0,6 % de l'énergie pondérée A.

### 5. Repères (section « Repères » en tête du LISEZMOI)

- **Part du roulage du 26/11 au-dessus de 60 dB(A) à la tête** (LAeq 1 s, voie 0) : **90,9 %** du temps (19,6 min de roulage).
- **LAeq en roulage du 26/11** ([`laeq_roulage_4_positions_2611.csv`](laeq_roulage_4_positions_2611.csv), identiques au tableau du rapport) :

| Micro | Position | LAeq roulage (dB(A)) |
|---|---|---|
| 1 | Tête, dans la couveuse, sur le matelas à gel | **68,9** |
| 2 | Hors couveuse, même hauteur | **74,5** |
| 3 | Milieu de la cabine, au sol | **76,5** |
| 4 | Côté opposé au patient, au sol | **76,9** |

## 6. Analyseur web, branche `correctifs/analyseur`

| Correctif | Fichier | Ce qui change |
|---|---|---|
| Niveau sonore moyen sur la trace GPS | `js/vol.js` | moyenne énergétique des voies ; une voie à −∞ (ou NaN, obtenu par interpolation entre deux −∞) est exclue au lieu de propager −∞ ; `null` si aucune voie n'est finie, ce que la carte et le KML gèrent déjà |
| Fréquence d'échantillonnage | `js/dsp.js`, `js/app.js` | `verifierFrequenceEchantillonnage(fs)` compare à `FS_ATTENDU`. Un WAV à une autre fréquence est **signalé** au dépôt et dans la synthèse : niveaux globaux faux, spectres valables |
| VDV / (a_w·T^¼) | `js/patient.js` | T = durée valide (trous exclus) au lieu de la durée de la période ; légende du tableau précisée |
| Export CSV de synthèse | `js/app.js` | colonnes dans l'ordre du tableau (… LCeq, LCpeak, LAFmax), tirées de `niveauxGlobaux` |
| Note des interruptions | `js/patient.js` | « exclues des calculs (RMS, VDV, MTVV, DSP, valeurs par minute), sans interpolation à travers les trous » au lieu de « interpolées linéairement » |

**Tests** : `tests/correctifs-analyseur.spec.js` contient un test par correctif.

- Sur `main` sans les correctifs, les 5 nouveaux tests **échouent**. Avec les correctifs, ils passent.
- Suite complète : **94/94 sur `main` avant modification, 99/99 sur `correctifs/analyseur`**.

## Choix faits seul, et points à surveiller

- **Fréquence du WAV : signaler plutôt que refuser.** Le mandat laissait le choix. Plusieurs tests existants (exposition patient,
  horodatage, trajet, qualité, casque) chargent exprès des WAV à 8000 Hz, et l'analyse spectrale reste juste à toute fréquence.
  Refuser aurait cassé ces tests et interdit des usages valables.
- **−∞ exclu, pas compté comme une énergie nulle.** Un niveau de −∞ signale un silence numérique (bloc perdu, micro coupé), pas une
  mesure. Un silence qui suit du signal donne un niveau très bas mais fini (vu dans le test : environ −790 dB, queue du filtre IIR).
  Ce niveau compte alors comme une énergie quasi nulle dans la moyenne. L'exclusion existante des voies « faibles » couvre le cas
  d'un micro débranché sur tout le fichier.
- **Ligne 382** : interprétée comme le titre 3.1 (voir point 1).
- **Rapport du 26/11** : la phrase sur les exports GPS est devenue incohérente après le rangement des doublons (voir point 1). Elle
  n'a pas été corrigée.
- **Premiers essais des tests du point 6** : deux échecs, tous deux dans mes tests, pas dans le code. Un appel de fonction était fait
  avant l'ouverture de la page, et un silence placé après du signal ne donnait pas −∞. Les tests ont été corrigés avant le commit.
- **Pas fait, non demandé** : numéro de version de l'analyseur (toujours v1.11), README, figure PNG de la figure 2 par axe (les
  axes ne sont que dans le CSV et le LISEZMOI).
- `figures_these.py` a tourné avec le cache des calculs audio longs (clé = taille et date des WAV, inchangés), pas avec
  `--recalculer`. La nouvelle DSP pleine bande du point 4 a été calculée sur le WAV.

## Vidéo, 21/12

Hyperlapse « vue de la route » du trajet du 04/12, terminé. Les commits sont sur `outils/depouillement` et poussés :
- `8989c89` : trajectoire par seconde ;
- `385901e` : phrases des rapports ;
- `3816587` : `outils/video/` ;
- le commit de cette section.

### Ce qui a été fait

1. **Source unique des valeurs affichées.**
   - `figures_these.py` écrit `analyse/figures_these/trajet_par_seconde_these.csv`, une ligne par seconde, heure Huawei :
     - vitesse GPS ;
     - LAeq 1 s des 4 voies (moyenne énergétique) ;
     - a_v 1 s ;
     - repères de l'arrêt et du plus fort freinage ;
     - positions.
   - Le recalage est le même que pour la figure 5 : WAV recalé segment par segment, 123205 raccordé par les TXT, GPS + 391.3 s.
   - Les secondes sont sur la grille de la figure 5. En regroupant les lignes par 10, on retrouve les 195 pas de la figure 5 à l'arrondi du CSV près.
   - Le fichier contient des positions. Il est exclu de la publication (`NON_PUBLIES`). À chaque exécution, le contrôle vérifie qu'il y trouve bien des positions (3 362) et que le fichier est absent de `resultats_figures/`.
   - Les autres CSV publiés sont identiques octet pour octet.
2. **Incrustations** (`hyperlapse_30s.py`), toutes lues dans ce fichier :
   - heure ;
   - « × 55 » ;
   - vitesse en km/h ;
   - « Bruit dans la cellule, moyenne des 4 micros » en dB(A) sur 10 s ;
   - « Vibrations a_v » en m/s² sur 10 s ;
   - mini-carte ;
   - repère discret « plus fort freinage » (11:22:11), sous le panneau pendant ±25 s, plus un point orange sur la carte.

   Point décimal et unités partout.
3. **Plage** : de 11:08:06.2 à 11:33:41.8 (fin du son). 700 images de route + 50 de carton = 30 s. Pas de 2.194 s, facteur **54.84** (affiché × 55).
   Les choix validés sont inchangés : photos plates, exceptions du début, cadres, flou, stabilisation, couleurs, carton.
   Un ajout : 2 sous-vues de 11:12:36–37 n'avaient aucune photo plate à 250 m. Elles prennent la photo de la sous-vue suivante (à 254 et 273 m).
   Sans cela, une image grise serait apparue en plein trajet.
4. **Rendu complet et contrôle** : `controle_video.md`, détaillé plus bas.
5. **LISEZMOI et crédits** : `video_finale/LISEZMOI.md` et `photos_utilisees.csv` (1 391 photos) sont réécrits pour la version finale.
   - Licence de la vidéo : CC BY-SA 4.0.
   - Le carton et le LISEZMOI citent Panoramax, les auteurs et le Grand Lyon (Licence Ouverte 2.0, Etalab).
6. **Code versionné dans `outils/video/`.**
   - Une commande : `analyse/.venv/Scripts/python.exe outils/video/regenerer_video.py`.
   - Les modules communs sont copiés depuis `analyse/` ; seuls les chemins changent (`chemins.py`).
   - `credits_photos.csv` donne les crédits par auteur, date et licence, sans identifiant de photo ni position.
   - Le contrôle des positions sur les fichiers versionnés ne trouve rien : nombres du code, mots et nombres du LISEZMOI et des crédits, comparés à la trace et aux 1 391 positions de photos.
   - **La commande a été lancée de bout en bout : 4 min 51 s avec les caches. Elle redonne le même MP4 octet pour octet (même SHA-256).**
7. **Rapports générés** : deux phrases corrigées.
   - 26/11 : « exporté 2 fois (09:57:32, 09:59:18 ; le premier, contenu dans le second, rangé dans `doublons/`), archives identiques ». Cela concorde avec la check-list.
   - 04/12 : 120307.WAV « n'était pas dans le premier téléchargement ; il a été reçu ensuite ». L'option `--wav-principal` ajoute cette mention.
   - Les deux rapports ont été régénérés. J'ai comparé tous les nombres avant et après : seul change le nombre d'exports GPS (1 → 2, avec l'heure du premier). Ailleurs, il ne s'ajoute qu'un chemin de fichier et le hash du commit.

### Résultat

- **MP4** : `analyse/2026-12-04/video_finale/hyperlapse_route_4-12_30s.mp4`.
  - 31 816 745 octets (31.8 Mo) ; 30 s ; 1280 × 720 ; 25 i/s ; H.264 ; sans son.
  - Copie : `C:\Users\marlo\Desktop\hyperlapse_route_4-12_30s.mp4` (même hash).
- **Durée et facteur finaux** : 30 s (28 s de route + 2 s de carton), facteur 54.84 (× 55).

### Résultats du contrôle (`controle_video.md`)

| Image | Heure affichée | Vitesse | Bruit | Vibrations | Écart à la figure 5 (dB ; m/s²) |
| --- | --- | --- | --- | --- | --- |
| Départ (n° 28) | 11:09:08 | 2 km/h | 49.6 dB(A) | 0.34 m/s² | +0.03 ; +0.000 |
| Départ + 2 min (n° 83) | 11:11:09 | 65 km/h | 68.3 dB(A) | 0.61 m/s² | +0.12 ; +0.012 |
| Plus fort freinage (n° 385) | 11:22:11 | 42 km/h | 72.5 dB(A) | 1.52 m/s² | +0.21 ; **+0.228** |
| Autoroute stable, 11:23:49–11:24:49 (n° 443) | 11:24:19 | 130 km/h | 74.3 dB(A) | 0.78 m/s² | +0.04 ; −0.000 |
| Dernière avant le carton (n° 699) | 11:33:40 | 127 km/h | 75.1 dB(A) | 0.48 m/s² | +0.02 ; +0.029 |

- **Affiché = recalculé** indépendamment depuis le trajet par seconde, sur les 5 images. J'ai aussi vérifié à l'œil les textes des images extraites du MP4.
- **Même calcul que la vidéo aux 195 centres de pas de la figure 5** : écarts maximaux de 0.049 km/h, 0.050 dB et 0.0005 m/s². C'est l'arrondi du CSV de la figure 5. Les pas vides sont les mêmes.
- **Pic de vibrations et creux de vitesse** :
  - dans la vidéo, vibrations maximales à 11:22:14 (1.73 m/s², le maximum de toute la vidéo) et vitesse minimale à 11:22:16 (32.8 km/h) : une image d'écart ;
  - dans la figure 5, les deux tombent sur le même pas (11:22:18).
  - Conforme.
- **Écart à la figure 5** : 4 images sur 5 sont dans la tolérance (< 1 dB et < 0.05 m/s²).

### Ce qui a échoué ou reste imparfait

- **Image du freinage hors tolérance** par rapport à la figure 5 : +0.228 m/s², −13.3 km/h.
  - Ce n'est pas une erreur de calcul. La vidéo moyenne les 10 s centrées sur l'image ; la figure 5 a des pas fixes, ici décalés de 3.1 s, en plein freinage, où a_v et la vitesse changent vite.
  - Le contrôle exact (même calcul aux centres des pas) passe.
- **Premier lancement du contrôle** : erreur de ffmpeg 9, qui ne connaît plus `-vsync`. Corrigé (`-fps_mode passthrough`) avant le commit.
- **Téléchargement** des 288 photos absentes du cache : 17 min, avec 10 refus HTTP 429 de Panoramax. Ils ont été réessayés avec succès : les 1 372 photos plates sont lisibles.
- **Défauts visuels non corrigés**, car ce sont des choix validés :
  - traînées en haut de certaines images (bords répétés par l'alignement et la stabilisation, visibles sur l'image 699) ;
  - photo d'un giratoire avec un parapet au premier plan au moment du freinage ;
  - 494 images sur 700 sans flou de mouvement, faute d'alignement accepté. Proportion proche de l'essai validé : 152/200.
- `controle_video.md` contient un § 4 de vérification à l'œil, ajouté à la main. Une régénération l'efface : il faut le recopier.
- Les essais précédents (`*_plates*`, `*_30s*`) et les scripts d'origine dans `analyse/2026-12-04/` sont conservés, non modifiés.

### Retouche : version 2, accéléré lié à la vitesse (21/12, soir)

Demande : la ville passait trop vite (3.5 s à facteur constant). Commit de la retouche sur `outils/depouillement`, poussé. Les sorties de la version 1 sont conservées, non modifiées.

**Ce qui a été fait**

1. **Loi de temps** (`hyperlapse_30s.loi_de_temps`) :
   - facteur instantané k(t) = c · max(v10(t), 25 km/h)^1.5, avec v10 la vitesse GPS sur 10 s centrées, lue dans le trajet par seconde ;
   - c = 0.05522, par bissection, pour 28.00 s de route à l'écran (+ 2 s de carton = 30 s) ;
   - arrêt avant départ (64.0 s) : 1.5 s à l'écran, facteur constant × 42.67 ;
   - puis passage en douceur (log k, smoothstep) vers la loi de vitesse, sur 20 s de temps réel.

   | Vitesse | 30 km/h | 50 km/h | 130 km/h |
   | --- | --- | --- | --- |
   | Facteur | × 9.1 | × 19.5 | × 81.8 |

   | Tronçon | Durée réelle | À l'écran, v2 | À l'écran, v1 |
   | --- | --- | --- | --- |
   | Ville (11:09:10 → 11:12:20) | 190.1 s | **7.72 s** | 3.47 s |
   | Autoroute (freinage exclu) | 1219.4 s | **16.68 s** | 22.24 s |
   | Freinage (11:21:48 → creux de vitesse à 11:22:15) | 27.0 s | **0.90 s** | 0.49 s |
   | Épisode de freinage (jusqu'au retour à 120 km/h) | 62.0 s | 2.10 s | 1.13 s |

   Les définitions des tronçons sont dans `outils/video/LISEZMOI.md` et dans `controle_video.md`.
2. **Facteur affiché = facteur instantané**, arrondi à 1 sous × 20 et à 5 au-dessus (de × 9 à × 90). Les valeurs mesurées restent des moyennes sur 10 s de temps réel centrées sur l'image.
3. **Sélection des photos refaite selon la loi ; fondus enchaînés.**
   - Là où plusieurs images retombent sur la même photo, un fondu passe à la photo suivante : 136 images, dont 22 alignées par homographie et 114 en fondu simple.
   - L'image est tenue pendant l'arrêt (38 images).
   - **Image sans photo : une seule**, l'image 238 (11:12:36–37), où 2 sous-vues n'ont aucune photo plate à 250 m. Elles prennent la photo de la sous-vue suivante (256 et 274 m), comme en version 1. Aucune image grise.
4. **Retouches précédentes** : elles n'étaient pas faites, je les ai faites.
   - Recadrage de stabilisation de 3.5 % au lieu de 10 %, avec une correction réduite si elle découvrait un bord (210 images).
   - Contrôle sur une fenêtre de 10 s centrée sur l'image.
   - `controle_visuel.md` séparé, écrit à la main, que la régénération ne touche pas.
5. **Commande unique** lancée de bout en bout : 11 min 53 s, toutes photos en cache, images brutes recalculées en entier.
   - **MP4** : `analyse/2026-12-04/video_finale/hyperlapse_route_4-12_30s_v2.mp4`, 33 094 558 octets (33.1 Mo), 30 s.
   - Copie : `C:\Users\marlo\Desktop\hyperlapse_route_4-12_30s_v2.mp4`, même SHA-256. La première version du Bureau n'est pas écrasée.

**Contrôle** (`controle_video.md`)

| Image | Heure | Facteur | Vitesse | Bruit | Vibrations | Écart à la fenêtre centrée (dB ; m/s²) |
| --- | --- | --- | --- | --- | --- | --- |
| Ville, départ + 30 s (n° 92) | 11:09:39 | × 9 | 30 km/h | 64.1 dB(A) | 0.49 m/s² | −0.000 ; −0.0000 |
| Ralentissement de 11:11:30 (n° 186) | 11:11:29 | × 19 | 49 km/h | 67.0 dB(A) | 0.46 m/s² | −0.000 ; +0.0000 |
| Autoroute stable (n° 520) | 11:24:21 | × 80 | 130 km/h | 74.2 dB(A) | 0.82 m/s² | +0.098 ; +0.0000 |
| Plus fort freinage (n° 454) | 11:22:11 | × 17 | 46 km/h | 72.5 dB(A) | 1.33 m/s² | −0.000 ; −0.0000 |
| Dernière avant le carton (n° 699) | 11:33:40 | × 80 | 127 km/h | 75.1 dB(A) | 0.45 m/s² | +0.000 ; +0.0000 |

- **Affiché = recalculé** indépendamment depuis le trajet par seconde : heure, facteur, vitesse, bruit et vibrations, sur les 5 images.
- **Écart à la fenêtre centrée dans la tolérance sur les 5 images.**
  - La fenêtre est [image − 5 s, image + 5 s[, avec les règles de la figure 5 appliquées aux données recalées de `figures_these.calc_0412`.
  - La tolérance est de 1 dB et 0.05 m/s².
- **Pas fixe le plus proche de la figure 5, pour information.** Au freinage, l'écart est de −9.3 km/h et +0.042 m/s² (pas décalé de 2.2 s).
- **Même calcul aux 195 centres de pas de la figure 5** : écarts maximaux de 0.049 km/h, 0.050 dB et 0.0005 m/s², l'arrondi du CSV.
- **Pic de vibrations et creux de vitesse** :
  - dans la vidéo, 1.73 m/s² à 11:22:13 et 32.8 km/h à 11:22:16, soit 5 images d'écart ;
  - dans la figure 5, même pas de 10 s ;
  - conforme.
- Les 5 images extraites ont été vérifiées à l'œil (`controle_visuel.md`).

**Ce qui a échoué ou reste imparfait**

- **Plan, premier essai.** Avec l'échantillonnage plus fin, l'avancée n'était plus monotone : une sous-vue à 11:09:43 reculait de 33 m, au passage d'une 360° à une photo plate.
  Corrigé avant le rendu : au début, les 360° restent un recours coûteux (+ 300 m) même là où une photo plate existe. Seules 2 sous-vues changent.
- **Premier rendu.** Le masque de validité supprimait les bords répétés, mais laissait une couture nette dans le ciel là où une photo alignée s'arrête (image 520).
  Corrigé par un masque adouci sur 40 px, puis tout a été régénéré par la commande unique.
- **Téléchargement.** 10 refus HTTP 429 de Panoramax pendant l'étape images (260 fichiers à obtenir pour les vues 360°), tous réessayés avec succès. Les 1 255 photos plates du plan sont en cache, aucune illisible.
- **Défauts visuels non corrigés** :
  - Les fondus simples (114 images) superposent deux photos décalées pendant le passage, notamment au freinage, où la photo est une barrière de péage.
  - Les 360° du début, avec leur tache d'effacement du véhicule au centre, durent maintenant 44 images (1.8 s) au lieu de 7, conséquence de la loi de vitesse au départ.
- **Reproductibilité** : la commande unique relancée (`--sans-figures`, caches d'images utilisés, 4 min 49 s) redonne le même MP4, le même `incrustations_v2.csv`, le même `plan_v2.csv` et le même `loi_temps_v2.csv`, octet pour octet (SHA-256).

### Retouche : version 3 (21/12, soir)

Demande en trois points : ralenti au péage, fin des fondus dédoublés, vues 360° sans la tache d'effacement.
- Commit sur `outils/depouillement`, poussé.
- Versions 1 et 2 conservées, non modifiées : MP4, fichiers `*_final*`, `*_v2*`, copies `*_v1.*` et `*_v2.*` des documents.

**Ce qui a été fait**

1. **Ralenti au péage.** Le plus fort freinage (11:22:11) est l'arrivée à une barrière de péage.
   - Fenêtre : du passage de la vitesse lissée (v10) sous 110 km/h avant 11:22 à son retour au-dessus de 110 km/h, soit **11:21:52.3 → 11:22:44.3**.
   - Durée réelle **52.0 s**, durée à l'écran **4.00 s** (100 images), facteur constant **× 13.0**.
   - Transitions douces (log k, smoothstep) de 20 s de temps réel de chaque côté. Fenêtre et transitions : 92.0 s réelles, 5.44 s à l'écran.
   - Ailleurs, loi en vitesse^1.5 avec **c = 0.06316** (v2 : 0.05522), toujours 28 s de route.
   - **Facteur à 130 km/h : × 93.6** (v2 : × 81.8). Facteur à 30 km/h : × 10.4 ; à 50 km/h : × 22.3.

   | Tronçon | À l'écran, v3 | À l'écran, v2 |
   | --- | --- | --- |
   | Ville | 6.80 s | 7.72 s |
   | Autoroute (épisode de freinage exclu) | 15.01 s | 16.68 s |
   | Fenêtre du péage | 4.00 s | 1.96 s |
   | Épisode de freinage | 4.70 s | 2.10 s |

2. **Fondus.**
   - Entre photos alignées par homographie : fondu long, comme en v2.
   - Entre photos non alignées : la photo est tenue, puis un fondu de 3 images passe à la suivante.
   - Si l'une des deux photos tient 3 images ou moins : passage sec (voir plus bas).
   - Résultat : 31 images de fondu, dont 22 entre photos alignées et 9 en fondu court. En v2, il y avait 136 fondus, dont 114 simples et dédoublés.
3. **Vues 360° du départ** (images 58 à 95, 35 photos). La tache est l'effacement du câble qui pend devant la caméra de prise de vue.
   - Recadrage, même taille de sortie : le plus grand cadre 16:9 sans pixel effacé, d'un côté du câble.
   - La vue est recalculée depuis les tuiles sur le champ recadré.
   - Résultat : 0 pixel effacé dans les cadres, agrandissement de × 1.39 à × 2.39.
4. **Commande unique** lancée de bout en bout : 9 min 24 s, toutes photos en cache.
   - **MP4** : `analyse/2026-12-04/video_finale/hyperlapse_route_4-12_30s_v3.mp4`, 31 187 826 octets (31.2 Mo), 30 s.
   - Copie : `C:\Users\marlo\Desktop\hyperlapse_route_4-12_30s_v3.mp4`, même SHA-256. v1 et v2 sur le Bureau ne sont pas écrasées.
   - Reproductibilité : la commande relancée (`--sans-figures`, 8 min 26 s) redonne le même MP4, le même `incrustations_v3.csv`, le même `plan_v3.csv` et le même `loi_temps_v3.csv`, octet pour octet.

**Contrôle** (`controle_video.md`, 6 images)

| Image | Heure | Facteur | Vitesse | Bruit | Vibrations | Écart à la fenêtre centrée (dB ; m/s²) |
| --- | --- | --- | --- | --- | --- | --- |
| Ville, départ + 30 s (n° 87) | 11:09:39 | × 10 | 30 km/h | 64.1 dB(A) | 0.49 m/s² | −0.000 ; −0.0000 |
| Ralentissement de 11:11:30 (n° 169) | 11:11:30 | × 20 | 49 km/h | 67.0 dB(A) | 0.46 m/s² | −0.000 ; +0.0000 |
| Autoroute stable (n° 542) | 11:24:19 | × 95 | 130 km/h | 74.3 dB(A) | 0.78 m/s² | +0.000 ; +0.0000 |
| Entrée du ralenti du péage (n° 404) | 11:21:52 | × 13 | 110 km/h | 75.0 dB(A) | 1.48 m/s² | +0.123 ; −0.0000 |
| Creux de vitesse au péage (n° 448) | 11:22:15 | × 13 | 34 km/h | 75.0 dB(A) | 1.72 m/s² | −0.005 ; +0.0000 |
| Dernière avant le carton (n° 699) | 11:33:40 | × 90 | 127 km/h | 75.1 dB(A) | 0.45 m/s² | +0.000 ; +0.0000 |

- **Affiché = recalculé** sur les 6 images : heure, facteur, vitesse, bruit et vibrations. Les 6 images sont dans la tolérance par rapport à la fenêtre centrée.
- **Fenêtre du péage** : 100 images, toutes au facteur 13.000 (= 52.0 s / 4 s).
- **Figure 5** : même calcul aux 195 centres de pas, écarts maximaux de 0.049 km/h, 0.050 dB et 0.0005 m/s².
- **Pic de vibrations et creux de vitesse** : 1.73 m/s² à 11:22:13.6 et 32.8 km/h à 11:22:15.6, soit 4 images d'écart ; même pas de la figure 5. Conforme.
- **Vérifié à l'œil** (`controle_visuel.md`) :
  - la fenêtre du péage, images 400 à 507 ;
  - la première et la dernière vue 360° (images 58 et 95, extraites du MP4), puis toutes les vues 360° sur une planche ;
  - les deux images du péage du contrôle.

**Ce qui a échoué ou reste imparfait**

- **Premier essai des fondus courts.** Les 3 images de fondu entre photos non alignées dédoublaient presque toutes les images de la fenêtre du péage : à × 13, la plupart des photos n'y tiennent que 2 ou 3 images, et le fondu occupait alors presque toute la suite.
  Corrigé par le passage sec quand une des deux photos tient 3 images ou moins, puis tout a été régénéré. Le péage avance désormais par petits sauts (une photo toutes les 2 à 3 images). Deux fondus de 3 images voulus (439–441, 445–447) superposent brièvement deux photos.
- **Premier essai du recadrage des 360°.** Une plage de colonnes surestimait la zone effacée : le toit du véhicule remonte sur un côté, et une plaque traitée entoure le câble. Les cadres étaient trop étroits (jusqu'à × 2.75).
  Remplacé par une recherche 2D du plus grand cadre sans pixel effacé.
- **Prix du recadrage des 360°.**
  - Le câble pend près du centre : les vues regardent à droite (images 58 à 88), puis à gauche (89 à 95) de la route, avec un saut de cadre à l'image 89.
  - Elles sont plus douces que les photos plates (agrandissement jusqu'à × 2.39 ; panoramas à 16 px par degré).
- **Ville plus courte qu'en v2** (6.80 s au lieu de 7.72 s) : c'est le prix des 4 s données au péage à durée totale constante.

### Retouche : version 4 (21/12, nuit)

**Demande.** Retour de Marlon sur la v3 : le péage est bon, mais le début est moins bon que la v2. On revient à la v2 pour tout ce qui n'est pas le péage.

Commit sur `outils/depouillement`, poussé. Versions 1 à 3 conservées, non modifiées.

**Ce qui a été fait**

1. **Départ et ville identiques à la v2.**
   - La loi de la v2 (c = 0.05522) est recalculée avec le même code et reprise telle quelle jusqu'à 11:16:17.2 : fin de la ville (image 229) plus 100 images.
   - Les photos de la v2 sont imposées sur ces 330 images (991 sous-vues).
   - Les fondus longs et les vues 360° cadrées vers l'avant, avec la tache acceptée, sont ceux de la v2.
   - La marge de 100 images couvre l'harmonisation des couleurs (±75 images), la stabilisation (±7) et l'encodeur.
2. **Péage de la v3**, seulement dans la fenêtre (11:21:52.3 → 11:22:44.3, 52.0 s, **4.00 s** à × 13.0) et ses transitions de 20 s (images 411 à 545). Ailleurs, fondus longs de la v2.
3. **Temps du péage pris sur l'autoroute.** Après la zone identique, c passe en 20 s de 0.05522 à **0.07264**, soit **× 107.7 à 130 km/h** (v3 : × 93.6 ; v2 : × 81.8).

   | Tronçon | v4 | v3 | v2 |
   | --- | --- | --- | --- |
   | Arrêt | 1.50 s | 1.50 s | 1.50 s |
   | Ville | **7.72 s** | 6.80 s | 7.72 s |
   | Autoroute (épisode de freinage exclu) | **14.09 s** | 15.01 s | 16.68 s |
   | Épisode de freinage (dont fenêtre du péage) | 4.69 s (4.00 s) | 4.70 s (4.00 s) | 2.10 s (1.96 s) |

4. **Commande unique** de bout en bout : 10 min 19 s.
   - **MP4** : `analyse/2026-12-04/video_finale/hyperlapse_route_4-12_30s_v4.mp4`, 32 132 108 octets, 30 s.
   - **Relance** (`--sans-figures`, 5 min 11 s) : même MP4, mêmes `incrustations_v4.csv`, `plan_v4.csv`, `loi_temps_v4.csv` et `sources_images_v4.csv`, octet pour octet.
   - **Copie** : `C:\Users\marlo\Desktop\hyperlapse_route_4-12_30s_v4.mp4`, même SHA-256. v1, v2 et v3 sur le Bureau sont inchangées (hashes vérifiés).

**Contrôle** (`controle_video.md`)

- **6 images** (ville n° 92, 11:11:30 n° 186, autoroute n° 563, entrée du ralenti n° 428, creux de vitesse n° 472, fin n° 699) :
  - affiché = recalculé : heure, facteur, vitesse, bruit et vibrations ;
  - dans la tolérance par rapport à la fenêtre centrée.
- **Figure 5** : écarts maximaux de 0.049 km/h, 0.050 dB et 0.0005 m/s² aux 195 centres de pas.
- **Pic de vibrations et creux de vitesse** : 4 images d'écart, même pas de la figure 5. Fenêtre du péage : 100 images, toutes à × 13.000.
- **Identité avec la v2** : images 0 à 229 (toute la ville) identiques pixel par pixel dans les MP4 décodés, journaux d'incrustation identiques ligne par ligne. Premières différences : image décodée 249, ligne d'incrustation 330. Planches v2 / v4 des images 0 à 200 dans `controle_v4/`.
- **Photos tenues plus de 6 images et passages secs** :

  | Version | Photos tenues plus de 6 images | Passages secs hors péage | Passages secs dans la zone du péage |
  | --- | --- | --- | --- |
  | v2 | 0–37 (arrêt) | 0 | 0 |
  | v3 | 0–37 (arrêt) ; 43–57 | 35 | 47 |
  | v4 | 0–37 (arrêt) | **0** | 48 (38 dans la fenêtre, 5 dans chaque transition) |

  **L'image bloquée du tout début existait déjà en v2** : c'est l'arrêt avant départ, 38 images (1.52 s). Elle est voulue et inévitable, puisque le véhicule ne bouge pas.

**Ce qui reste imparfait ou à décider**

- **Les 10 passages secs des transitions du péage** (images 420 à 427 et 530 à 536) sont hors de la fenêtre au sens strict.
  - Je les ai gardés, car la consigne était d'appliquer la règle de la v3 « dans cette fenêtre et ses transitions ».
  - Pour les supprimer, il suffit de limiter cette règle à la fenêtre elle-même.
- **L'autoroute défile plus vite** (× 107.7 à 130 km/h) : c'est le prix des 4 s du péage, à ville et durée totale constantes.
- **Écart avec la v3** : le recadrage des 360° de la v3 reste dans le code, désactivé (`RECADRER_360 = False`).

### Retouche : version 5 (21/12, nuit)

Demande de Marlon :
- garder les 10 passages secs des transitions du péage ;
- vidéo de moins de 40 s ;
- arrêt avant départ réduit à 0.50 s ;
- ville et autoroute de la v2 ;
- péage de la v4.

Commit sur `outils/depouillement`, poussé. Versions 1 à 4 conservées, non modifiées.

**Ce qui a été fait**

La loi `loi_v5` reprend les temps écran de la v2 et de la v4 :
- **Arrêt** : 0.50 s à × 128, même photo.
- **Ville et autoroute jusqu'à 11:21:00.2** : v2 avancée de 1.00 s, soit 25 images : l'image k de la v5 est l'image k + 25 de la v2.
- **Zone du péage** (11:21:32.3 → 11:23:04.3) : v4 décalée de 2 images.
- **Raccords** : avant la zone, 32.1 s réelles, durée ajustée pour un décalage entier d'images ; après la zone, 20 s.
- **Facteur à 130 km/h : × 81.8**, celui de la v2.

| Segment | v5 | v4 | v2 |
| --- | --- | --- | --- |
| Arrêt avant départ | **0.50 s** | 1.50 s | 1.50 s |
| Ville | **7.72 s** | 7.72 s | 7.72 s |
| Autoroute (épisode de freinage exclu) | **16.93 s** | 14.09 s | 16.68 s |
| Épisode de freinage (dont fenêtre du péage) | **4.69 s (4.00 s)** | 4.69 s (4.00 s) | 2.10 s (1.96 s) |
| Route | **29.84 s** (746 images) | 28.00 s | 28.00 s |
| Total avec le carton | **31.84 s** | 30 s | 30 s |

L'autoroute dure 0.25 s de plus qu'en v2 : les transitions du péage, reprises de la v4, en occupent une partie.

**Vidéo**
- **MP4** : `analyse/2026-12-04/video_finale/hyperlapse_route_4-12_31.8s_v5.mp4`, 34 742 614 octets.
- **Commande unique** de bout en bout : 16 min 34 s.
- **Relance** (`--sans-figures`, 11 min 07 s) : même MP4, mêmes `incrustations_v5.csv`, `plan_v5.csv`, `loi_temps_v5.csv` et `sources_images_v5.csv`, octet pour octet.
- **Copie** : `C:\Users\marlo\Desktop\hyperlapse_route_4-12_31.8s_v5.mp4`, même SHA-256, copiée à 22:43 à la demande de Marlon, pour l'envoyer.

**Contrôle** (`controle_video.md`)

- **6 images** (ville n° 67, 11:11:30 n° 161, autoroute n° 566, entrée du ralenti n° 426, creux de vitesse n° 470, fin n° 745) :
  - affiché = recalculé : heure, facteur, vitesse, bruit et vibrations ;
  - dans la tolérance ; pic de vibrations sur le creux de vitesse ;
  - figure 5 retrouvée à l'arrondi près.
- **Images rendues avant encodage.** Celles de la v2, de la v4 et de la v5 sont recalculées ; chacune, réencodée, redonne son MP4 d'origine octet pour octet.
- **Ville** (images 13 à 204 de la v5 = 38 à 229 de la v2) :
  - mêmes photos, mêmes images avant couleurs, mêmes textes ;
  - identiques au pixel près à partir de l'image 74 ;
  - images 13 à 73 : 14 niveaux sur 255 au plus, 3.08 niveaux en moyenne au plus. La référence de couleurs (±75 images) de la v2 contenait 25 images d'arrêt de plus.
- **Péage** (images 409 à 543 de la v5 = 411 à 545 de la v4) :
  - mêmes sources, mêmes textes, mêmes images avant couleurs sauf la 543 (bord de la zone) ;
  - mêmes 48 passages secs, décalés de 2 images ;
  - images rendues : 1.67 niveau d'écart moyen au plus hors mini-carte, différence invisible à l'œil. La référence de couleurs contient des images d'autoroute hors de la zone, qui ne sont pas les mêmes en v4 et en v5. Le tracé de la mini-carte diffère sur quelques pixels.
- **Photos tenues et passages secs.**
  - Une seule photo tenue plus de 6 images : l'arrêt, images 0 à 12 (13 images, 0.52 s).
  - 48 passages secs, tous dans la zone du péage (37 dans la fenêtre, 11 dans les transitions). Aucun hors du péage.

**Ce qui a échoué ou reste à noter**

- **Premier essai : 360° du départ différentes de la v2.** Le cap de la vue est celui de la ligne centrale de la suite d'images, choisie par `round()`, qui arrondit les demis au pair. Avec un décalage impair de 25 images, la v5 prenait parfois la ligne voisine.
  Corrigé (`DECALAGE_PARITE`) puis tout a été régénéré.
  Avec ce code, une régénération de la v4 ne redonnerait plus exactement la v4. La v4 reste reproductible depuis le commit `a3bb538`.
- **Arrêt : 13 images tenues, et non 12.** 0.50 s à l'écran donnent 13 images tenues, comme 1.50 s en donnaient 38 en v2. La dernière image de l'arrêt tombe sur la fin de l'arrêt.
- **Copies de v2, v3 et v4 absentes du Bureau.** À 22:43, les cinq copies y étaient avec les bons hashes. À 23:15, il n'y avait plus que v1 et v5. Mes commandes n'ont fait que copier et lire, sans rien déplacer ni supprimer. Les originaux dans `video_finale/` sont intacts (hashes vérifiés).
