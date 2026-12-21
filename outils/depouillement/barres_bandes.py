# -*- coding: utf-8 -*-
"""Rendu en barres de l'attenuation de la couveuse (tiers d'octave, exterieur
- interieur) et de la transmissibilite (tiers d'octave 1-40 Hz), dans le style
de l'analyseur. Complement des courbes de l'onglet Exposition patient.

- Attenuation : memes valeurs que l'analyseur (difference des LZeq par tiers
  d'octave, resultats.json -> attenuation.tiers).
- Transmissibilite : T_bande = 10 log10( somme DSP sortie / somme DSP entree )
  sur les raies de la bande ; DSP de Welch par morceau continu (welch_trous),
  periode commune apres recalage telephone/telephone (resultats.json).
  nperseg = 1024 (df = 0,098 Hz a 100 Hz) pour avoir assez de raies dans les
  bandes basses ; bande retenue si elle contient au moins 3 raies.

Usage :
  python barres_bandes.py --analyse analyse --donnees Data/2026-11-26_ambulance
                          --config outils/depouillement/roles/2026-11-26.json --sortie DOSSIER [--suffixe _2611]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from matplotlib.patches import Patch

sys.path.insert(0, str(Path(__file__).parent))
import depouillement as dp  # noqa: E402
import style_analyseur as st  # noqa: E402

TIERS_VIB = np.array([1, 1.25, 1.6, 2, 2.5, 3.15, 4, 5, 6.3, 8, 10, 12.5, 16, 20, 25, 31.5, 40])
F_FIABLE = 2.0   # en dessous : acceleration lineaire du telephone peu fiable (retrait de la gravite)


def libelle_f(f):
    return f"{f / 1000:g}k" if f >= 1000 else f"{f:g}"


def transmissibilite_tiers(cfg, res, donnees, nperseg=1024):
    ct = cfg.get("transmissibilite", {})
    zips = dp.inventaire(donnees)["zips"]
    tels = {}
    for z in zips:
        p = dp.lire_phyphox(z)
        if any("acceleration" in e.lower() for e in p["entetes"]):
            tels[p["device"].get("deviceModel")] = dict(ac=dp.preparer_accel(p), nom_court=p["modele"],
                                                       axe=dp.AXES.index(cfg["telephones"][p["device"].get("deviceModel")]["axe_vertical"]))
    sor, ent = tels.get(ct.get("sortie")), tels.get(ct.get("entree"))
    if not (sor and ent):
        return None
    s = res["synchronisation"]["tel"]
    a_est_sor = s["a"] == sor["nom_court"]
    dec_s = 0.0 if a_est_sor else s["decalage_s"]
    dec_e = s["decalage_s"] if a_est_sor else 0.0
    fs = min(sor["ac"]["fs"], ent["ac"]["fs"])
    t0 = max(sor["ac"]["t"][0] + dec_s, ent["ac"]["t"][0] + dec_e)
    t1 = min(sor["ac"]["t"][-1] + dec_s, ent["ac"]["t"][-1] + dec_e)
    _, xs = dp.grille_reguliere(sor["ac"], fs, t0 - dec_s, t1 - dec_s)
    _, xe = dp.grille_reguliere(ent["ac"], fs, t0 - dec_e, t1 - dec_e)
    n = min(len(xs), len(xe))
    xs, xe = xs[:n].copy(), xe[:n].copy()
    trou = np.isnan(xs[:, 0]) | np.isnan(xe[:, 0])
    xs[trou] = np.nan
    xe[trou] = np.nan
    ws = [dp.welch_trous(xs[:, k], fs, nperseg) for k in range(3)]
    we = [dp.welch_trous(xe[:, k], fs, nperseg) for k in range(3)]
    f = ws[0][0]
    out = []
    for fc in TIERS_VIB:
        lo, hi = fc * 2 ** (-1 / 6), fc * 2 ** (1 / 6)
        m = (f >= lo) & (f < hi)
        if m.sum() < 3 or hi > 0.9 * fs / 2:
            continue
        tv = ws[sor["axe"]][1][m].sum() / we[ent["axe"]][1][m].sum()
        ts = sum(w[1][m].sum() for w in ws) / sum(w[1][m].sum() for w in we)
        out.append(dict(fc=float(fc), n_raies=int(m.sum()), t_vertical_db=float(10 * np.log10(tv)), t_somme_db=float(10 * np.log10(ts))))
    return dict(libelle=ct.get("libelle", ""), fs=float(fs), nperseg=nperseg, df=float(fs / nperseg), duree_s=float(t1 - t0),
                nseg=int(ws[0][2]), bandes=out)


def valeurs_barres(ax, x, y, dec=1, decal=0.35):
    for xi, yi in zip(x, y):
        ax.annotate(f"{yi:.{dec}f}".replace(".", ","), (xi, yi), xytext=(0, 3 if yi >= 0 else -3), textcoords="offset points",
                    ha="center", va="bottom" if yi >= 0 else "top", fontsize=7.5, color="#4a4f57")


def fig_attenuation(att, voies, dossier, suffixe, legende):
    st.appliquer()
    fig, axs = st.figure(1180, 360)
    ax = axs[0]
    fc_all = dp.FREQ_TIERS[:len(att["tiers"])]
    garde = fc_all * 2 ** (1 / 6) <= 44100 / 2   # comme patAnalyserBruit : bande entiere sous Nyquist
    y = np.array(att["tiers"])[garde]
    fcs = fc_all[garde]
    x = np.arange(len(y))
    coul = [st.PALETTE_VOIES[0] if v >= 0 else st.PALETTE_VOIES[1] for v in y]
    ax.bar(x, y, width=0.78, color=coul)
    ax.axhline(0, color="#30343b", lw=1, ls=(0, (5, 4)))
    valeurs_barres(ax, x, y)
    ax.set_xticks(x, [libelle_f(f) for f in fcs], rotation=0, fontsize=8)
    ax.set_xlim(-0.6, len(y) - 0.4)
    ax.set_xlabel("fréquence centrale du tiers d'octave (Hz)")
    ax.set_ylabel("atténuation (dB)")
    la = voies[att["ext"]]["LAeq"] - voies[att["int"]]["LAeq"]
    lz = voies[att["ext"]]["LZeq"] - voies[att["int"]]["LZeq"]
    ax.set_title("Atténuation par tiers d'octave (extérieur − intérieur) ; négatif = plus de bruit dedans" + legende +
                 f"\nglobal : ΔLAeq = {la:.1f} dB, ΔLZeq = {lz:.1f} dB".replace(".", ","), loc="left")
    return st.enregistrer(fig, dossier / f"py_attenuation_barres{suffixe}.png")


def fig_transmissibilite(tr, dossier, suffixe, legende):
    st.appliquer()
    fig, axs = st.figure(1180, 360)
    ax = axs[0]
    b = tr["bandes"]
    x = np.arange(len(b))
    w = 0.38
    yv = np.array([d["t_vertical_db"] for d in b])
    ys = np.array([d["t_somme_db"] for d in b])
    peu = np.array([d["fc"] < F_FIABLE for d in b])
    for xs_, ys_, c, lab in ((x - w / 2, yv, st.PALETTE_VOIES[0], "axe vertical (z / z)"),
                             (x + w / 2, ys, st.PALETTE_VOIES[2], "somme des trois axes")):
        ax.bar(xs_[~peu], ys_[~peu], width=w, color=c, label=lab)
        ax.bar(xs_[peu], ys_[peu], width=w, color=c, alpha=0.35, hatch="///", edgecolor="white", linewidth=0)
        valeurs_barres(ax, xs_, ys_)
    ax.axhline(0, color="#30343b", lw=1, ls=(0, (5, 4)))
    ax.set_xticks(x, [libelle_f(d["fc"]) for d in b], fontsize=8)
    ax.set_xlim(-0.6, len(b) - 0.4)
    ax.set_xlabel("fréquence centrale du tiers d'octave (Hz)")
    ax.set_ylabel("T (dB)")
    poignees, libs = ax.get_legend_handles_labels()
    if peu.any():
        poignees.append(Patch(facecolor=st.GRIS_REF, alpha=0.45, hatch="///", edgecolor="white", linewidth=0))
        libs.append(f"bandes < {F_FIABLE:g} Hz : accélération du téléphone peu fiable")
    ax.legend(poignees, libs, loc="upper right", fontsize=8)
    ax.set_title(f"Transmissibilité {tr['libelle']} par tiers d'octave, T = DSP sortie / DSP entrée (au-dessus de 0 dB : amplification)"
                 + legende + f"\nWelch {tr['nperseg']} points, Δf = {tr['df']:.3f} Hz, {tr['duree_s'] / 60:.1f} min, {tr['nseg']} segments".replace(".", ","),
                 loc="left")
    return st.enregistrer(fig, dossier / f"py_transmissibilite_barres{suffixe}.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyse", type=Path, required=True, help="dossier contenant resultats.json")
    ap.add_argument("--donnees", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--sortie", type=Path, required=True)
    ap.add_argument("--suffixe", default="")
    ap.add_argument("--legende", default="", help="texte ajoute au titre (ex. date de la campagne)")
    a = ap.parse_args()
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    res = json.loads((a.analyse / "resultats.json").read_text(encoding="utf-8"))
    a.sortie.mkdir(parents=True, exist_ok=True)
    out = {}
    if res.get("attenuation"):
        out["attenuation"] = dict(int=res["attenuation"]["int"], ext=res["attenuation"]["ext"],
                                  tiers=dict(zip([float(f) for f in dp.FREQ_TIERS], res["attenuation"]["tiers"])))
        print(fig_attenuation(res["attenuation"], res["audio"]["voies"], a.sortie, a.suffixe, a.legende))
    tr = transmissibilite_tiers(cfg, res, a.donnees)
    if tr:
        out["transmissibilite"] = tr
        print(fig_transmissibilite(tr, a.sortie, a.suffixe, a.legende))
    (a.sortie / f"barres{a.suffixe}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
