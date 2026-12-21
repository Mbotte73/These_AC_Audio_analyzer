# Hyperlapse « vue de la route » du trajet du 4/12/2026

Code de la vidéo de 30 s du trajet de l'ambulance du 4/12/2026 : photos de rue libres de Panoramax le long de la trace GPS,
avec l'heure, la vitesse, le bruit dans la cellule et les vibrations mesurés pendant le trajet.

Ce dossier ne contient que du code et la liste des crédits. Les mesures (`Data/`), la trace GPS, les photos, les caches et la
vidéo restent hors du dépôt, dans `analyse/` (positions GPS et photos de tiers).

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
| `hyperlapse_30s.py` | Version finale : plan, rendu, carton, crédits |
| `controle_video.py` | Contrôle des valeurs affichées |
| `hyperlapse.py`, `hyperlapse_plates.py` | Fonctions communes : vues 360°, masques, alignement, stabilisation, couleurs |
| `video_route.py`, `couverture_panoramax.py`, `couverture_complete.py` | Vidéo test et couverture Panoramax : fonctions de base et requêtes |
| `chemins.py` | Chemins des données et des dossiers de travail |
| `credits_photos.csv` | Crédits par auteur, date de prise de vue et licence. Sans identifiant de photo ni position. La liste photo par photo est dans `video_finale/photos_utilisees.csv`, hors dépôt. |

Les modules communs sont des copies des scripts de `analyse/2026-12-04/video_test/` et `video_finale/`. Seuls les chemins ont changé.
Ces scripts d'origine restent en place, non modifiés.

## Licence

La vidéo est diffusée sous licence **CC BY-SA 4.0**. Elle dérive de photos Panoramax sous CC BY-SA 4.0 et de photos 360° du Grand Lyon sous Licence Ouverte 2.0 (Etalab).
Les auteurs sont cités dans le carton de fin et dans `credits_photos.csv`.
