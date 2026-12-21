# Hyperlapse « vue de la route » du trajet du 4/12/2026

Code de la vidéo de 30 s (version 3 : `hyperlapse_route_4-12_30s_v3.mp4`) du trajet de l'ambulance du 4/12/2026 : photos de rue libres de Panoramax le long de la trace GPS,
avec l'heure, la vitesse, le bruit dans la cellule et les vibrations mesurés pendant le trajet.

Ce dossier ne contient que du code et la liste des crédits. Les mesures (`Data/`), la trace GPS, les photos, les caches et la
vidéo restent hors du dépôt, dans `analyse/` (positions GPS et photos de tiers).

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
| `hyperlapse_30s.py` | Plan (loi de temps), images, fondus, recadrage des 360°, stabilisation, rendu, carton, crédits ; sorties `*_v3*` |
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
