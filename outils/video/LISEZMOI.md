# Hyperlapse « vue de la route » du trajet du 4/12/2026

Code de l'hyperlapse (version 5 : `hyperlapse_route_4-12_31.8s_v5.mp4`, 31.84 s) du trajet de l'ambulance du 4/12/2026 : photos de rue libres de Panoramax le long de la trace GPS,
avec l'heure, la vitesse, le bruit dans la cellule et les vibrations mesurés pendant le trajet.

Ce dossier ne contient que du code et la liste des crédits. Les mesures (`Data/`), la trace GPS, les photos, les caches et la
vidéo restent hors du dépôt, dans `analyse/` (positions GPS et photos de tiers).

## Version 5 (21/12) : arrêt raccourci, autoroute de la v2, péage de la v4, 31.84 s

Vidéo : `hyperlapse_route_4-12_31.8s_v5.mp4` (746 images de route + 50 de carton), sorties `*_v5*`. Les versions 1 à 4 restent en place, non modifiées.

Retour sur la v4 : on garde le péage, y compris les 10 passages secs des transitions. La vidéo peut maintenant durer jusqu'à 40 s, strictement moins.

La loi de la v5 (`loi_v5`) est construite sur les temps écran de la v2 et de la v4, qui sont repris tels quels :
- **Arrêt avant départ** (64.0 s réelles) : **0.50 s** à l'écran au lieu de 1.50 s, facteur constant × 128, même photo.
  - 13 images tenues (0 à 12, 0.52 s), comme les 38 images (1.52 s) de la v2 pour 1.50 s : la dernière image de l'arrêt tombe sur l'instant de fin de l'arrêt.
- **Ville et autoroute jusqu'à 11:21:00.2** : loi de la v2 (c = 0.05522), avancée de 1.00 s exactement, soit 25 images.
  - L'image k de la v5 est l'image k + 25 de la v2 : mêmes instants, mêmes photos, mêmes fondus.
  - Le cap des vues 360° est choisi avec l'arrondi de la v2 (`DECALAGE_PARITE`).
- **Zone du péage** (fenêtre 11:21:52.3 → 11:22:44.3 à × 13, et ses transitions de 20 s : 11:21:32.3 → 11:23:04.3) : temps écran de la v4, décalé de 2 images.
  - L'image k de la v5 est l'image k + 2 de la v4 : mêmes instants, mêmes photos, mêmes fondus, mêmes passages secs.
- **Raccord avant la zone** (11:21:00.2 → 11:21:32.3, 32.1 s réelles, 0.35 s à l'écran) : log c passe de la loi v2 à celle de la v4 (c = 0.07264). Sa durée est ajustée pour que le décalage avec la v4 tombe sur un nombre entier d'images.
- **Raccord après la zone** (20 s réelles, 0.21 s à l'écran) : retour à la loi v2, qui s'applique ensuite jusqu'à la fin.

| Segment | v5 | v4 | v2 |
| --- | --- | --- | --- |
| Arrêt avant départ | **0.50 s** | 1.50 s | 1.50 s |
| Ville (11:09:10.2 → 11:12:20.3) | **7.72 s** | 7.72 s | 7.72 s |
| Autoroute (épisode de freinage exclu) | **16.93 s** | 14.09 s | 16.68 s |
| Épisode de freinage (11:21:48.2 → 11:22:50.3) | **4.69 s** | 4.69 s | 2.10 s |
| dont fenêtre du péage | 4.00 s | 4.00 s | 1.96 s |
| Route | **29.84 s** (746 images) | 28.00 s | 28.00 s |
| Total avec le carton | **31.84 s** | 30 s | 30 s |

**Facteur à 130 km/h : × 81.8**, loi de la v2.

L'autoroute dure 0.25 s de plus qu'en v2 : les parties des transitions du péage hors de l'épisode de freinage (11:21:32 → 11:21:48 et 11:22:50 → 11:23:04) sont ralenties comme en v4, et les raccords n'en rendent qu'une partie.

**Contrôle** (`controle_video.py`, § 5 et 6) : les images rendues avant encodage de la v2, de la v4 et de la v5 sont recalculées.
- Chaque recalcul, réencodé, redonne son MP4 d'origine octet pour octet.
- La v5 est ensuite comparée pixel par pixel à la v2 (ville) et à la v4 (zone du péage), avec les décalages ci-dessus.

## Version 4 (21/12) : v2 partout, sauf le ralenti au péage de la v3

Vidéo : `hyperlapse_route_4-12_30s_v4.mp4`, sorties `*_v4*`. Les versions 1, 2 et 3 restent en place, non modifiées.

Retour sur la v3 : le péage est bon, mais le début est moins bon que la v2. On y voyait une image bloquée, des sauts, et une caméra tournée à droite. La v4 reprend donc la v2 partout, sauf le péage.

**Départ et ville identiques à la v2.**
- La loi de temps de la v2 (c = 0.05522) est recalculée avec le même code et reprise telle quelle (mêmes nombres) jusqu'à 11:16:17.2. C'est la fin de la ville en v2 (11:12:20.3, image 229) plus 100 images.
- Les photos choisies par la v2 sont imposées à la programmation dynamique sur cette zone (330 images, 991 sous-vues). Le plan v2 est recalculé dans le script, sans lire de fichier de la v2.
- Mêmes fondus longs et vues 360° cadrées vers l'avant de la route, comme en v2. La tache d'effacement du câble est acceptée.
- Pourquoi 100 images de marge : l'harmonisation des couleurs d'une image utilise les images à ±75, et la stabilisation celles à ±7. Les images de la ville ne voient ainsi que des images identiques à la v2.

**Péage comme en v3, seulement dans la fenêtre et ses transitions.**
- Fenêtre 11:21:52.3 → 11:22:44.3 : 52.0 s réelles, **4.00 s** à l'écran à × 13.0, transitions douces de 20 s de chaque côté.
- Dans cette zone (11:21:32.3 → 11:23:04.3, images 411 à 545) : règle de fondu de la v3 (fondu long entre photos alignées, sinon photo tenue puis fondu de 3 images, ou passage sec).
- Ailleurs : fondus longs de la v2.

**Le temps du péage est pris sur l'autoroute.** Après la zone identique, log c passe en 20 s de temps réel de c_v2 à **c_autoroute = 0.07264**, choisi pour garder 28 s de route.

| Vitesse (autoroute) | 90 km/h | 110 km/h | 130 km/h |
| --- | --- | --- | --- |
| Facteur v4 | × 62.0 | × 83.8 | **× 107.7** |
| Facteur v3 | × 53.9 | × 72.9 | × 93.6 |
| Facteur v2 | × 47.1 | × 63.7 | × 81.8 |

| Tronçon | v4 | v3 | v2 |
| --- | --- | --- | --- |
| Arrêt avant départ | 1.50 s | 1.50 s | 1.50 s |
| Ville | **7.72 s** | 6.80 s | 7.72 s |
| Autoroute (épisode de freinage exclu) | **14.09 s** | 15.01 s | 16.68 s |
| Épisode de freinage (11:21:48.2 → 11:22:50.3) | 4.69 s | 4.70 s | 2.10 s |
| Total de route | 28.0 s | 28.0 s | 28.0 s |
| dont fenêtre du péage | 4.00 s | 4.00 s | 1.96 s |

**Contrôle supplémentaire** (`controle_video.py`, § 5 et 6) :
- images v2 et v4 décodées et comparées pixel par pixel, journaux d'incrustation comparés ligne par ligne ;
- planches des images 0 à 200 côte à côte ;
- liste des photos tenues plus de 6 images et des passages secs, en v2, v3 et v4.

Les sources de chaque image de la v4 sont dans `video_finale/sources_images_v4.csv`.

Les vues 360° recadrées de la v3 restent dans le code (`RECADRER_360 = False`).

## Version 3 (21/12) : ralenti au péage, fondus courts, 360° recadrées

Vidéo : `hyperlapse_route_4-12_30s_v3.mp4`, sorties `*_v3*`. Les versions 1 et 2 restent en place, non modifiées.

**Ralenti au péage.** Le plus fort freinage (11:22:11) est l'arrivée à une barrière de péage.
- Fenêtre : du passage de v10 sous 110 km/h avant le freinage à son retour au-dessus de 110 km/h après le creux.
- Ici : **11:21:52.3 → 11:22:44.3**, soit **52.0 s** réelles, **4.00 s** à l'écran (100 images), au facteur constant **× 13.0**.
- De part et d'autre, transition douce (log k, smoothstep) sur 20 s de temps réel. Fenêtre et transitions : 92.0 s réelles, 5.44 s à l'écran.
- Ailleurs, la loi en vitesse^1.5 reste appliquée, avec c recalculé pour 28 s de route : **c = 0.06316**.

| vitesse | 30 km/h | 50 km/h | 90 km/h | 130 km/h |
| --- | --- | --- | --- | --- |
| facteur v3 | × 10.4 | × 22.3 | × 53.9 | **× 93.6** |
| facteur v2 | × 9.1 | × 19.5 | × 47.1 | × 81.8 |

| tronçon | à l'écran, v3 | à l'écran, v2 |
| --- | --- | --- |
| arrêt avant départ | 1.50 s | 1.50 s |
| ville | 6.80 s | 7.72 s |
| autoroute (épisode de freinage exclu) | 15.01 s | 16.68 s |
| épisode de freinage (11:21:48.2 → 11:22:50.3) | 4.70 s | 2.10 s |
| fenêtre du péage (11:21:52.3 → 11:22:44.3) | 4.00 s | 1.96 s |

Les tronçons sont définis comme en version 2 (voir plus bas).

**Fondus.**
- Fondu long, d'une ancre à l'autre, seulement entre deux photos alignées par homographie.
- Sinon : la photo est tenue, puis un fondu de 3 images (1/4, 1/2, 3/4) passe à la suivante, à la limite des deux suites d'images.
- Si l'une des deux photos tient 3 images ou moins, il n'y a pas la place de la tenir : passage sec, sans fondu.
  Un premier essai de la version 3 sans cette règle dédoublait presque toutes les images de la fenêtre du péage : la plupart des photos n'y tiennent que 2 ou 3 images.

**Vues 360° du départ recadrées.** Ces vues avaient au centre une tache : l'effacement par inpainting du câble qui pend devant la caméra de prise de vue, et de la zone traitée autour.
- La zone effacée de chaque vue est la différence entre la vue sans et avec effacement, élargie de 16 px.
- Le cadre est le plus grand 16:9 sans aucun pixel effacé, d'un côté du câble, horizon à la même hauteur relative que dans la vue entière.
- Le côté change une fois au plus sur la suite. La largeur est lissée d'une image à l'autre.
- Même taille de sortie (1280 × 720). La vue est recalculée depuis les tuiles sur le champ recadré : même cadre qu'un recadrage, sans agrandir l'image de 1280 px.
- Les cadres sont dans `video_finale/recadrages_360_v3.json`.

## Version 2 (21/12) : accéléré lié à la vitesse

La version 1 avait un facteur constant (× 54.84) : la ville passait en 3.5 s.
La version 2 (`hyperlapse_route_4-12_30s_v2.mp4`, sorties `*_v2*`) donne au facteur une valeur qui dépend de la vitesse.
La version 1 (sorties `*_final*`) reste en place, non modifiée.

**Loi de temps.**

k(t) = c · max(v10(t), 25 km/h)^1.5, avec :
- v10 : vitesse GPS moyenne sur les 10 s centrées sur t, lue dans `trajet_par_seconde_these.csv` ;
- c = 0.05522 : la route dure 28 s à l'écran, plus 2 s de carton, soit 30 s.

Exception : l'arrêt avant départ (11:08:06.2 → 11:09:10.2, 64 s) dure 1.5 s à l'écran, à facteur constant (× 42.67).
Le facteur passe ensuite progressivement (en log k, smoothstep) à la loi de vitesse, sur 20 s de temps réel (1.24 s à l'écran).

| vitesse | 30 km/h | 50 km/h | 90 km/h | 130 km/h |
| --- | --- | --- | --- | --- |
| facteur | × 9.1 | × 19.5 | × 47.1 | × 81.8 |

| tronçon | heures (Huawei) | durée réelle | à l'écran, v2 | à l'écran, v1 (× 54.84) |
| --- | --- | --- | --- | --- |
| arrêt avant départ | 11:08:06.2 → 11:09:10.2 | 64.0 s | 1.50 s | 1.17 s |
| ville (1) | 11:09:10.2 → 11:12:20.3 | 190.1 s | 7.72 s (× 24.6 en moyenne) | 3.47 s |
| autoroute (2) | 11:12:20.3 → 11:33:41.8, freinage exclu | 1219.4 s | 16.68 s (× 73.1) | 22.24 s |
| freinage (3) | 11:21:48.2 → 11:22:15.3 | 27.0 s | 0.90 s (× 29.9) | 0.49 s |
| épisode de freinage (4) | 11:21:48.2 → 11:22:50.3 | 62.0 s | 2.10 s (× 29.5) | 1.13 s |

(1) De la fin de l'arrêt au premier instant à partir duquel v10 reste ≥ 90 km/h pendant 60 s.
(2) De la fin de la ville à la fin du son, sans l'épisode de freinage.
(3) De la dernière v10 ≥ 120 km/h avant le plus fort freinage (11:22:11) jusqu'au creux de vitesse (32.8 km/h).
(4) Du début du freinage jusqu'au retour de v10 à 120 km/h.

Le total fait 1.50 + 7.72 + 16.68 + 2.10 = 28.0 s.

**Affichage.**
- Le facteur affiché est le facteur instantané de l'image, arrondi à 1 sous × 20 et à 5 au-dessus.
- Les valeurs mesurées restent des moyennes sur 10 s de temps réel centrées sur l'image.

**Fondus.** À faible facteur, plusieurs images successives retombent sur la même photo. Au lieu de la répéter, un fondu enchaîné passe d'une photo à la suivante :
- chaque photo est pure au milieu de la suite d'images où elle est choisie ;
- entre deux milieux, les images mélangent les deux photos.

Le fondu est aligné par homographie quand l'alignement est fiable (fondu simple sinon). Pendant l'arrêt, l'image est tenue.

**Retouches reprises.**
- Recadrage de stabilisation de 3.5 % au lieu de 10 %. La correction est réduite si elle découvrait un bord.
- Moyennes d'images (flou de mouvement, fondus) pondérées par un masque de validité adouci sur 40 px : ni bords répétés, ni couture là où une photo alignée s'arrête.
- Contrôle sur une fenêtre de 10 s centrée sur l'image : `controle_video.md`, régénéré à chaque fois.
- Vérification à l'œil dans un fichier séparé, `controle_visuel.md`, écrit à la main et jamais écrasé.

**Sélection des photos.**
- La sélection est refaite selon la nouvelle loi.
- Au début, les 360° Grand Lyon restent un recours coûteux même là où une photo plate existe, pour que l'avancée reste monotone. Sans ce recours, l'échantillonnage plus fin faisait reculer de 33 m une sous-vue à 11:09:43.
- Une seule image sans photo, l'image 238 (11:12:36–37), dont 2 sous-vues n'ont aucune photo plate à 250 m. Elles prennent la photo de la sous-vue suivante (256 et 274 m) ; le fondu fait le reste.

## Régénérer la vidéo (une commande)

Depuis la racine du dépôt :

```
analyse/.venv/Scripts/python.exe outils/video/regenerer_video.py
```

1. `outils/depouillement/figures_these.py` : figures de thèse et `analyse/figures_these/trajet_par_seconde_these.csv`.
   Ce fichier donne, seconde par seconde : l'heure Huawei, la vitesse GPS, le LAeq 1 s moyen des 4 micros, a_v (ISO 2631-1), les repères de l'arrêt et du plus fort freinage, et les positions.
   C'est la seule source des valeurs affichées. Il contient des positions : il n'est jamais publié dans `resultats_figures/`.
2. Couverture Panoramax (`couverture_panoramax.py`, puis `couverture_complete.py`).
   Cette étape ne tourne que si la trace ou le cache de l'API manquent.
3. `hyperlapse_30s.py` : plan, images, images brutes, rendu, crédits.
   Seules les photos absentes du cache local sont téléchargées.
4. `controle_video.py` : 5 images extraites du MP4, comparées au trajet par seconde et à la figure 5.
   Le résultat est écrit dans `analyse/2026-12-04/video_finale/controle_video.md`.

Options :
- `--sans-figures` : garde le trajet par seconde existant.
- `--sans-controle` : saute l'étape 4.

Les étapes de `hyperlapse_30s.py` se lancent aussi une à une : `--etapes plan,images,brutes,rendu,credits`.

Dépendances de `analyse/.venv` : numpy, scipy, matplotlib, soundfile, Pillow, `opencv-python-headless`, `imageio-ffmpeg`.
Polices : Segoe UI (Windows).

## Régénérer la v5 après archivage

Le 23/12/2026, les photos, les tuiles, les caches de l'API, les images calculées et les versions 1 à 4 ont été déplacés du PC vers le disque dur externe, dans `D:\These_AC_archive\2026-12-23\`.
Ce dossier garde l'arborescence d'origine ; `MANIFEST.txt` y donne le chemin d'origine, la taille et le SHA-256 de chaque fichier.

**Avant de lancer la commande unique**, recopier `video_finale` et `video_test` à leur emplacement d'origine (7,6 Go environ). Dans PowerShell, depuis la racine du dépôt :

```
$src = "D:\These_AC_archive\2026-12-23\C\Users\marlo\These_AC_Audio_analyzer\analyse\2026-12-04"
robocopy "$src\video_finale" "analyse\2026-12-04\video_finale" /E /XC /XN /XO
robocopy "$src\video_test" "analyse\2026-12-04\video_test" /E /XC /XN /XO
```

- `/XC /XN /XO` : les fichiers déjà présents sur le PC ne sont pas remplacés.
- Adapter la lettre `D:` si le disque en a reçu une autre.
- robocopy renvoie un code de 0 à 7 quand la copie a réussi.

Lancer ensuite `regenerer_video.py` comme ci-dessus.

Sans cette recopie :
- la commande unique retélécharge tout depuis Panoramax ; si des photos y ont été ajoutées ou retirées, la vidéo peut différer de la v5 ;
- le contrôle (étape 4) échoue, car il relit des fichiers des versions 2, 3 et 4 que la commande unique ne produit pas.

## Dossiers de travail (hors dépôt, `chemins.py`)

| Dossier | Contenu |
| --- | --- |
| `Data/2026-12-04/` | Mesures, lues seulement |
| `analyse/figures_these/` | `trajet_par_seconde_these.csv`, `fig5_trajet_pas10s_0412.csv` |
| `analyse/2026-12-04/video_test/` | Trace GPS gardée (`trace_couverture.csv`), cache de l'API (`cache_api/`), tuiles 360° du test (`images/`) |
| `analyse/2026-12-04/video_finale/` | Caches des photos, plan, images intermédiaires, vidéo, contrôle, LISEZMOI de la vidéo |

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `regenerer_video.py` | Commande unique |
| `hyperlapse_30s.py` | Plan (loi de temps), images, fondus, recadrage des 360°, stabilisation, rendu, carton, crédits ; sorties `*_v5*` |
| `controle_video.py` | Contrôle des valeurs affichées et de la loi de temps (`controle_video.md`) |
| `hyperlapse.py`, `hyperlapse_plates.py` | Fonctions communes : vues 360°, masques, alignement, stabilisation, couleurs |
| `video_route.py`, `couverture_panoramax.py`, `couverture_complete.py` | Vidéo test et couverture Panoramax : fonctions de base et requêtes |
| `chemins.py` | Chemins des données et des dossiers de travail |
| `credits_photos.csv` | Crédits par auteur, date de prise de vue et licence. Sans identifiant de photo ni position. La liste photo par photo est dans `video_finale/photos_utilisees.csv`, hors dépôt. |

Les modules communs sont des copies des scripts de `analyse/2026-12-04/video_test/` et `video_finale/`. Seuls les chemins ont changé.
Ces scripts d'origine restent en place, non modifiés.

## Licence

La vidéo est diffusée sous licence **CC BY-SA 4.0**. Elle dérive de photos Panoramax sous CC BY-SA 4.0 et de photos 360° du Grand Lyon sous Licence Ouverte 2.0 (Etalab).
Les auteurs sont cités dans le carton de fin et dans `credits_photos.csv`.
