# -*- coding: utf-8 -*-
"""Chemins de l'hyperlapse du 4/12 : code versionné dans outils/video/, données et caches hors dépôt.

- Data/2026-12-04/ : mesures, lues seulement ;
- analyse/figures_these/trajet_par_seconde_these.csv : valeurs affichées (figures_these.py) ;
- analyse/2026-12-04/video_test/ : trace GPS gardée, couverture Panoramax du test, cache de l'API et des tuiles 360° ;
- analyse/2026-12-04/video_finale/ : cache des photos, plan, images intermédiaires, vidéo.
Aucun de ces dossiers n'est versionné (positions GPS, photos).
"""
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
DATA = RACINE / "Data" / "2026-12-04"
A412 = RACINE / "analyse" / "2026-12-04"
TEST = A412 / "video_test"
FINALE = A412 / "video_finale"
FIGURES = RACINE / "analyse" / "figures_these"
TRAJET = FIGURES / "trajet_par_seconde_these.csv"
DEPOUILLEMENT = RACINE / "outils" / "depouillement"
