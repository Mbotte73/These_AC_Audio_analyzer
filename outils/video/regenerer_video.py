# -*- coding: utf-8 -*-
"""Commande unique : régénère l'hyperlapse « vue de la route » du 4/12 depuis Data/ et le cache local de photos.

Depuis la racine du dépôt :
  analyse/.venv/Scripts/python.exe outils/video/regenerer_video.py

Étapes (chacune s'arrête à la première erreur) :
  1. outils/depouillement/figures_these.py : figures de thèse et analyse/figures_these/trajet_par_seconde_these.csv
     (valeurs affichées dans la vidéo ; ce fichier contient des positions et n'est jamais publié) ;
  2. couverture Panoramax, seulement si elle manque : couverture_panoramax.py (trace GPS gardée, requêtes par boîte,
     cache video_test/cache_api/) puis couverture_complete.py (boîtes tronquées réinterrogées, cache video_finale/cache_api/) ;
  3. hyperlapse_30s.py : plan (loi de temps liée à la vitesse), images (ne télécharge que les photos absentes du cache),
     brutes (flou, fondus, recadrage des 360°, stabilisation), rendu, crédits -> video_finale/hyperlapse_route_4-12_<durée>s_v5.mp4 ;
  4. controle_video.py : 5 images extraites du MP4 et comparées au trajet par seconde, à une fenêtre de 10 s centrée
     sur l'image (données recalées) et à la figure 5 -> analyse/2026-12-04/video_finale/controle_video.md
     (la vérification à l'œil, controle_visuel.md, est écrite à la main et n'est pas touchée).
Options : --sans-figures (garde le trajet par seconde existant), --sans-controle.
Data/ n'est que lu. Tout est écrit dans analyse/ (non versionné), sauf outils/video/credits_photos.csv
(crédits par auteur, sans identifiant de photo ni position) et outils/depouillement/resultats_figures/ (étape 1).
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import chemins  # noqa: E402


def lancer(args, titre):
    t = time.time()
    print(f"\n=== {titre}", flush=True)
    r = subprocess.run([sys.executable, "-X", "utf8", *map(str, args)], cwd=chemins.RACINE)
    if r.returncode:
        raise SystemExit(f"Échec : {titre} (code {r.returncode})")
    print(f"=== {titre} : {time.time() - t:.0f} s", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sans-figures", action="store_true")
    ap.add_argument("--sans-controle", action="store_true")
    a = ap.parse_args()
    if not a.sans_figures or not chemins.TRAJET.exists():
        lancer([chemins.DEPOUILLEMENT / "figures_these.py"], "1. figures de thèse et trajet par seconde")
    if not (chemins.TEST / "trace_couverture.csv").exists():
        lancer([ICI / "couverture_panoramax.py"], "2a. couverture Panoramax (trace gardée)")
    if not (chemins.FINALE / "cache_api").exists() or not any((chemins.FINALE / "cache_api").glob("*.json")):
        lancer([ICI / "couverture_complete.py"], "2b. couverture complète (boîtes tronquées)")
    lancer([ICI / "hyperlapse_30s.py", "--etapes", "plan,images,brutes,rendu,credits"], "3. hyperlapse")
    if not a.sans_controle:
        lancer([ICI / "controle_video.py"], "4. contrôle de la vidéo")


if __name__ == "__main__":
    main()
