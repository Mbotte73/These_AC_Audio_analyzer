# -*- coding: utf-8 -*-
"""Style matplotlib calque sur l'analyseur web (js/charts.js, css/style.css) :
fond blanc, grille #eeece6 (horizontale) et #f2f0eb (verticale), axes
#20242b, graduations #5b6270 en 11 px, titres d'axes 12 px #5b6270, titre
13 px #20242b aligne a gauche, traits de 1,5 px, palette PALETTE_VOIES, et
degrade du spectrogramme COULEUR_DB_STOPS."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

PALETTE_VOIES = ["#0f4c5c", "#c98a3b", "#7a3b8a", "#2e8b57"]
ENCRE, ENCRE_DOUCE, GRILLE_H, GRILLE_V = "#20242b", "#5b6270", "#eeece6", "#f2f0eb"
GRIS_REF = "#9aa0a8"
_STOPS = [(0.00, (15, 20, 60)), (0.25, (20, 90, 150)), (0.50, (40, 170, 120)), (0.75, (235, 200, 40)), (1.00, (210, 40, 30))]
CMAP_DB = LinearSegmentedColormap.from_list("analyseur_db", [(t, tuple(c / 255 for c in rgb)) for t, rgb in _STOPS])

# 1 px CSS = 1/96 in ; figures exportees a 2x comme l'analyseur (deviceScaleFactor 2)
PX = 1 / 96


def appliquer():
    plt.rcParams.update({
        "font.family": ["Segoe UI", "DejaVu Sans", "sans-serif"],
        "font.size": 11 * 0.75, "axes.titlesize": 13 * 0.75, "axes.labelsize": 12 * 0.75,
        "xtick.labelsize": 11 * 0.75, "ytick.labelsize": 11 * 0.75, "legend.fontsize": 12 * 0.75,
        "axes.edgecolor": ENCRE, "axes.linewidth": 0.75, "axes.labelcolor": ENCRE_DOUCE,
        "xtick.color": "#c8c4ba", "ytick.color": "#c8c4ba", "xtick.labelcolor": ENCRE_DOUCE, "ytick.labelcolor": ENCRE_DOUCE,
        "axes.titlecolor": ENCRE, "axes.titlelocation": "left", "axes.titleweight": "normal", "axes.titlepad": 8,
        "lines.linewidth": 1.5 * 0.75, "figure.facecolor": "white", "axes.facecolor": "white",
        "savefig.dpi": 192, "legend.frameon": False, "axes.prop_cycle": plt.cycler(color=PALETTE_VOIES),
    })


def figure(largeur_px=1180, hauteur_px=340, n=1, sharex=False, hauteurs=None):
    fig, axs = plt.subplots(n, 1, figsize=(largeur_px * PX, hauteur_px * PX * n), sharex=sharex,
                            gridspec_kw={"height_ratios": hauteurs} if hauteurs else None, squeeze=False)
    axs = axs[:, 0]
    for ax in axs:
        grille(ax)
    return fig, axs


def grille(ax):
    ax.set_axisbelow(True)
    ax.grid(True, axis="y", color=GRILLE_H, linewidth=0.75)
    ax.grid(True, axis="x", color=GRILLE_V, linewidth=0.75)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def enregistrer(fig, chemin):
    fig.tight_layout()
    fig.savefig(chemin)
    plt.close(fig)
    return chemin
