# -*- coding: utf-8 -*-
"""Vibrations ISO 2631-1 d'un telephone phyphox, croisees avec une trace GPS
phyphox enregistree par un autre telephone, sans le son.

1. ISO 2631-1 sur tout l'enregistrement (memes fonctions que depouillement.py,
   donc memes conventions que patient.js) : a_w par axe, a_v, VDV, MTVV, chocs,
   et les memes grandeurs minute par minute.
2. Recalage de l'horloge du telephone accelerometre sur celle du telephone GPS :
   l'acceleration horizontale du vehicule tiree du GPS (dv/dt et v.dpsi/dt) est
   comparee a l'acceleration basse frequence (< 0,25 Hz) des deux axes
   horizontaux du telephone, par regression signee (orientation inconnue dans
   le plan) ; le decalage retenu maximise R2. Incertitude : ecart entre les deux
   moities du trajet et largeur du pic.
3. Sur la plage commune : vibrations par classes de vitesse, arrets et
   ralentissements, carte et KML colores par a_v (1 s).
4. Comparaison avec une campagne de reference (resultats.json + ZIP bruts).

Usage :
  python vibrations_gps.py --accel ACC.zip --gps GPS.zip --sortie DOSSIER
         [--axe-vertical z] [--exclure-gps-s 180]
         [--ref-donnees Data/2026-11-26_ambulance --ref-analyse analyse --ref-roles outils/depouillement/roles/2026-11-26.json]
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).parent))
import depouillement as dp  # noqa: E402
import style_analyseur as st  # noqa: E402

st.appliquer()
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import BoundaryNorm, ListedColormap  # noqa: E402

TZ = None  # heures affichees dans le fuseau de l'export (UTC+01:00 dans time.csv)
R_TERRE = 6371000.0
F_PB_RECALAGE = 0.25          # Hz, passe-bas du telephone pour le recalage
SEUIL_SAUT_MS = 10.0          # m/s, |vitesse implicite - vitesse GPS| au-dela : point aberrant
CLASSES_V = np.arange(0, 161, 20)  # km/h
BORNES_CONFORT = [0, 0.315, 0.63, 1.0, 1.6, 2.5, 5.0]
COULEURS_CONFORT = ["#2e8b57", "#9acd32", "#f2c200", "#f47230", "#d7301f", "#7f0000"]


def heure(ts: float, ms=False) -> str:
    d = datetime.fromtimestamp(ts)
    return d.strftime("%H:%M:%S,%f")[:-5] if ms else d.strftime("%H:%M:%S")


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(lon2 - lon1)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * R_TERRE * np.arcsin(np.sqrt(a))


# ---------------------------------------------------------------- GPS
def lire_gps(chemin: Path, exclure_s: float) -> dict:
    ph = dp.lire_phyphox(chemin)
    ent = [e.lower() for e in ph["entetes"]]
    col = lambda mot: next(i for i, e in enumerate(ent) if mot in e)  # noqa: E731
    D = ph["donnees"]
    g = dict(ph=ph, t=D[:, col("time")], lat=D[:, col("latitude")], lon=D[:, col("longitude")],
             alt=D[:, ent.index(next(e for e in ent if e.startswith("altitude (")))], v=D[:, col("speed")],
             cap=D[:, col("direction")], hacc=D[:, col("horizontal accuracy")], vacc=D[:, col("vertical accuracy")],
             sat=D[:, col("satellites")], t0_sys=ph["chrono"]["t0_sys"])
    n = len(g["t"])
    dist = haversine(g["lat"][:-1], g["lon"][:-1], g["lat"][1:], g["lon"][1:])
    vimp = dist / np.diff(g["t"])
    saut = np.zeros(n, bool)
    saut[1:] = np.abs(vimp - np.nan_to_num(g["v"][1:])) > SEUIL_SAUT_MS
    t_fix0 = g["t"][0]
    debut_exclu = g["t"] < t_fix0 + exclure_s
    garde = ~debut_exclu & ~saut & ~np.isnan(g["v"])
    dt = np.diff(g["t"])
    g.update(n=n, dist_totale=float(dist.sum()), vimp=vimp, saut=saut, debut_exclu=debut_exclu, garde=garde,
             qc=dict(
                 n_points=n, cadence_mediane_s=float(np.median(dt)), dt_max_s=float(dt.max()),
                 trous_sup_1_5s=int((dt > 1.5).sum()),
                 premier_fix_s=float(t_fix0), dernier_point_s=float(g["t"][-1]),
                 premier_fix=heure(g["t0_sys"] + t_fix0, True), dernier_point=heure(g["t0_sys"] + g["t"][-1], True),
                 distance_km=float(dist.sum() / 1000),
                 hacc_mediane=float(np.median(g["hacc"])), hacc_p95=float(np.percentile(g["hacc"], 95)),
                 hacc_max=float(g["hacc"].max()), n_hacc_sup_30=int((g["hacc"] > 30).sum()),
                 t_hacc_sup_30=[float(g["t"][g["hacc"] > 30].min()), float(g["t"][g["hacc"] > 30].max())] if (g["hacc"] > 30).any() else None,
                 vacc_mediane=float(np.median(g["vacc"])),
                 sat_mediane=float(np.median(g["sat"])), sat_min=int(g["sat"].min()), sat_max=int(g["sat"].max()),
                 n_sat_0=int((g["sat"] == 0).sum()), n_sat_inf_6=int((g["sat"] < 6).sum()),
                 n_vitesse_absente=int(np.isnan(g["v"]).sum()),
                 sauts=[dict(t=float(g["t"][i]), distance_m=float(dist[i - 1]), v_implicite=float(vimp[i - 1]),
                             v_gps=float(g["v"][i]), hacc=float(g["hacc"][i]), sat=int(g["sat"][i])) for i in np.flatnonzero(saut)],
                 n_exclus_debut=int(debut_exclu.sum()), n_gardes=int(garde.sum()),
                 v_mediane_kmh=float(np.nanmedian(g["v"]) * 3.6), v_max_kmh=float(np.nanmax(g["v"]) * 3.6),
             ))
    # arrets sur toute la trace (v < 1 m/s pendant >= 5 s), avant exclusion
    g["qc"]["arrets_bruts"] = segments_bool(g["t"], np.nan_to_num(g["v"], nan=0) < 1.0, 5)
    return g


def segments_bool(t, b, duree_min):
    out, i = [], 0
    while i < len(b):
        if b[i]:
            j = i
            while j < len(b) and b[j]:
                j += 1
            d = t[j - 1] - t[i] + 1
            if d >= duree_min:
                out.append(dict(t_debut=float(t[i]), t_fin=float(t[j - 1]), duree_s=float(d)))
            i = j
        else:
            i += 1
    return out


def accel_gps(g):
    """Acceleration longitudinale et laterale du vehicule (1 Hz), points gardes."""
    m = g["garde"]
    t, v = g["t"][m], g["v"][m]
    cap = np.unwrap(np.radians(g["cap"][m]))
    along = np.gradient(v, t)
    alat = v * np.gradient(cap, t)
    alat[v < 5] = np.nan  # cap non defini a basse vitesse
    return t, along, alat


# ---------------------------------------------------------------- recalage
def recalage(g, ac, axes_h):
    """Decalage d (s) tel que t_tel_accel(horloge propre) = t_gps(horloge propre) + d."""
    tg, along, alat = accel_gps(g)
    ts_gps = g["t0_sys"] + tg
    fs = ac["fs"]
    sos = signal.butter(2, F_PB_RECALAGE, "lowpass", fs=fs, output="sos")
    tg_tel, x = dp.grille_reguliere(ac)
    lp = np.full_like(x, np.nan)
    for a, b in dp.segments_valides(x[:, 0]):
        if b - a > 50:
            lp[a:b] = signal.sosfiltfilt(sos, x[a:b], axis=0)
    ts_tel = ac["t0_abs"] + tg_tel
    ok = ~np.isnan(alat)
    A = np.column_stack([along, np.nan_to_num(alat)])

    def r2(d, masque=None, detail=False):
        Y = np.column_stack([np.interp(ts_gps + d, ts_tel, lp[:, k], left=np.nan, right=np.nan) for k in range(3)])
        m = ok & ~np.isnan(Y[:, 0])
        if masque is not None:
            m &= masque
        if m.sum() < 300:
            return (np.nan, None, 0) if detail else np.nan
        X = np.column_stack([A[m], np.ones(m.sum())])
        res = ss = 0.0
        coefs = []
        for k in range(3):
            c = np.linalg.lstsq(X, Y[m, k], rcond=None)[0]
            coefs.append(c)
            if k in axes_h:
                res += np.sum((Y[m, k] - X @ c) ** 2)
                ss += np.sum((Y[m, k] - Y[m, k].mean()) ** 2)
        val = 1 - res / ss
        if detail:
            r2_axes = []
            for k in range(3):
                pr = X @ coefs[k]
                r2_axes.append(float(1 - np.sum((Y[m, k] - pr) ** 2) / np.sum((Y[m, k] - Y[m, k].mean()) ** 2)))
            return val, dict(coefs=[c.tolist() for c in coefs], r2_axes=r2_axes), int(m.sum())
        return val

    lags = np.arange(-900, 900.01, 0.5)
    rr = np.array([r2(d) for d in lags])
    i = int(np.nanargmax(rr))
    o = rr.copy()
    o[np.abs(lags - lags[i]) < 30] = np.nan
    j = int(np.nanargmax(o))
    fin = np.arange(lags[i] - 3, lags[i] + 3.001, 0.1)
    rf = np.array([r2(d) for d in fin])
    k = int(np.nanargmax(rf))
    d0 = float(fin[k])
    largeur = fin[rf >= rf[k] - 0.01]
    mid = np.median(ts_gps)
    moities = []
    for msk in (ts_gps < mid, ts_gps >= mid):
        rm = np.array([r2(d, msk) for d in fin])
        moities.append(float(fin[int(np.nanargmax(rm))]))
    val, det, n = r2(d0, detail=True)
    M = np.array([[det["coefs"][a][0], det["coefs"][a][1]] for a in axes_h])
    sv = np.linalg.svd(M, compute_uv=False)
    return dict(decalage_s=d0, r2=float(val), r2_second=float(o[j]), lag_second=float(lags[j]),
                largeur_r2_moins_001=[float(largeur.min()), float(largeur.max())], moities=moities,
                incertitude_s=float(max(abs(moities[0] - d0), abs(moities[1] - d0), (largeur.max() - largeur.min()) / 2)),
                n_points=n, coefs_par_axe=det["coefs"], r2_par_axe=det["r2_axes"], gains_svd=sv.tolist(),
                det=float(np.linalg.det(M)), courbe=dict(lags=lags.tolist(), r2=[None if np.isnan(x) else float(x) for x in rr]),
                tel_lp=(ts_tel, lp), gps_acc=(ts_gps, along, alat))


# ---------------------------------------------------------------- ISO par minute / seconde
def iso_par_fenetre(pond, fs, tg, L_s, t0_abs, chocs):
    L = int(round(L_s * fs))
    lignes = []
    for d in range(0, len(tg), L):
        b = pond[d:d + L]
        nv = int(np.sum(~np.isnan(b[:, 0])))
        if nv < 0.5 * L:
            continue
        aw = [float(np.sqrt(np.nansum(b[:, k] ** 2) / nv)) for k in range(3)]
        vdv = [float((np.nansum(b[:, k] ** 4) / fs) ** 0.25) for k in range(3)]
        t_a, t_b = tg[d], tg[min(d + L, len(tg)) - 1] + 1 / fs
        nch = sum(1 for c in chocs if t_a <= c["t"] < t_b)
        av = math.sqrt(sum(a * a for a in aw))
        lignes.append(dict(minute=len(lignes) + 1, t_debut_s=float(t_a), duree_s=float(nv / fs), heure_debut=heure(t0_abs + t_a),
                           aw_x=aw[0], aw_y=aw[1], aw_z=aw[2], a_v=av, classe=dp.classe_confort(av),
                           vdv_x=vdv[0], vdv_y=vdv[1], vdv_z=vdv[2], vdv_total=float(sum(v ** 4 for v in vdv) ** 0.25),
                           mtvv_z=dp.mtvv(b[:, 2], fs), chocs=nch))
    return lignes


def par_seconde(pond, fs, tg):
    L = int(round(fs))
    n = len(tg) // L
    b = pond[: n * L].reshape(n, L, 3)
    nv = np.sum(~np.isnan(b[:, :, 0]), 1)
    ms = np.nansum(b ** 2, 1) / np.maximum(nv, 1)[:, None]
    ms[nv < 0.5 * L] = np.nan
    tc = tg[0] + (np.arange(n) + 0.5) * L / fs
    return tc, ms  # ms par axe ; a_v(1 s) = sqrt(somme)


def classe_couleur(a):
    for k in range(len(BORNES_CONFORT) - 1):
        if a < BORNES_CONFORT[k + 1]:
            return k
    return len(BORNES_CONFORT) - 2


# ---------------------------------------------------------------- reference
def ponderer_bande(x, fs, p, fmax):
    """dp.ponderer_iso avec mise a zero au-dela de fmax (comparaison a bande egale)."""
    out = np.full_like(x, np.nan)
    for a, b in dp.segments_valides(x):
        seg = x[a:b] - np.mean(x[a:b])
        m = dp.pow2_au(len(seg) + math.ceil(20 * fs))
        X = np.fft.rfft(seg, m)
        f = np.maximum(np.fft.rfftfreq(m, 1 / fs), 1e-9)
        X *= dp.reponse_iso(f, p)
        X[f > fmax] = 0
        out[a:b] = np.fft.irfft(X, m)[: b - a]
    return out


def resume_tel(nom, support, ac, res, fs_bande=None):
    pond = res["pond"]
    fs = res["fs"]
    mins = [m[1] for m in res["minutes_av"]]
    duree = res["duree_valide"]
    d = dict(nom=nom, support=support, modele=ac["ph"]["modele"], fs=float(fs), duree_valide_s=float(duree),
             aw=res["aw"], av=res["av"], classe=res["classe"], vdv=res["vdv"], vdv_total=res["vdv_total"],
             mtvv=res["mtvv"], crete=res["crete"], n_chocs=len(res["chocs"]), chocs_par_min=len(res["chocs"]) / (duree / 60),
             seuil_choc=res["seuil_choc"], av_minute_mediane=float(np.median(mins)), av_minute_p90=float(np.percentile(mins, 90)),
             av_minute_max=float(np.max(mins)), n_minutes=len(mins))
    f, p, _ = dp.welch_trous(pond[:, res["axe_vertical"]], fs, dp.pow2_au(fs))
    d["_dsp_z"] = (f, p)
    d["_minutes_av"] = mins
    if fs_bande and fs / 2 > fs_bande:
        tg, x = dp.grille_reguliere(ac)
        pb = np.stack([ponderer_bande(x[:, k], fs, dp.PAT_WK if k == 2 else dp.PAT_WD, fs_bande) for k in range(3)], 1)
        aw = [float(np.sqrt(np.nanmean(pb[:, k] ** 2))) for k in range(3)]
        d["bande_limitee"] = dict(fmax=fs_bande, aw=aw, av=math.sqrt(sum(a * a for a in aw)))
    return d


# ---------------------------------------------------------------- KML
def ecrire_kml(chemin, lat, lon, av, v, heures, pas=10):
    def kml_couleur(hexa):
        r, g, b = hexa[1:3], hexa[3:5], hexa[5:7]
        return f"ff{b}{g}{r}"
    lignes = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
              "<name>Trace colorée par a_v (ISO 2631-1, 1 s, moyenne quadratique sur 10 s)</name>"]
    noms = ["< 0,315", "0,315-0,63", "0,63-1,0", "1,0-1,6", "1,6-2,5", "> 2,5"]
    for k, c in enumerate(COULEURS_CONFORT):
        lignes.append(f'<Style id="c{k}"><LineStyle><color>{kml_couleur(c)}</color><width>5</width></LineStyle></Style>')
    for k, nm in enumerate(noms):
        lignes.append(f"<!-- c{k} : a_v {nm} m/s2 -->")
    n = len(lat)
    for a in range(0, n - 1, pas):
        b = min(a + pas, n - 1)
        sl = slice(a, b + 1)
        if np.isnan(av[a:b]).all():
            continue
        avm = float(np.sqrt(np.nanmean(av[a:b] ** 2)))
        coords = " ".join(f"{lo:.6f},{la:.6f},0" for la, lo in zip(lat[sl], lon[sl]))
        lignes.append(f"<Placemark><name>{heures[a]}</name><description>a_v = {avm:.2f} m/s² ; v = {np.nanmean(v[a:b]) * 3.6:.0f} km/h"
                      f"</description><styleUrl>#c{classe_couleur(avm)}</styleUrl><LineString><tessellate>1</tessellate>"
                      f"<coordinates>{coords}</coordinates></LineString></Placemark>")
    lignes.append("</Document></kml>")
    Path(chemin).write_text("\n".join(lignes), encoding="utf-8")


# ---------------------------------------------------------------- programme
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--accel", type=Path, required=True)
    ap.add_argument("--gps", type=Path, required=True)
    ap.add_argument("--sortie", type=Path, required=True)
    ap.add_argument("--axe-vertical", default="z", choices=list("xyz"))
    ap.add_argument("--exclure-gps-s", type=float, default=180.0)
    ap.add_argument("--support", default="support non renseigné")
    ap.add_argument("--ref-donnees", type=Path)
    ap.add_argument("--ref-analyse", type=Path)
    ap.add_argument("--ref-roles", type=Path)
    a = ap.parse_args()
    out = a.sortie
    (out / "figures").mkdir(parents=True, exist_ok=True)
    av_idx = "xyz".index(a.axe_vertical)
    axes_h = [k for k in range(3) if k != av_idx]
    R = dict(fichiers=dict(accel=a.accel.name, gps=a.gps.name), axe_vertical=a.axe_vertical,
             exclusion_gps_s=a.exclure_gps_s)

    # ------------------------------------------------ telephone accelerometre
    ph = dp.lire_phyphox(a.accel)
    ac = dp.preparer_accel(ph)
    res = dp.analyser_accel(ac, av_idx)
    T0h = ac["t0_abs"]
    fs = res["fs"]
    pond, tg = res["pond"], res["tg"]
    R["accel"] = dict(modele=ph["modele"], start=heure(T0h, True), fin=heure(T0h + tg[-1], True), fs=float(fs),
                      n=int(len(ac["t"])), duree_s=float(res["duree"]), duree_valide_s=float(res["duree_valide"]),
                      pauses=len(ac["ph"]["chrono"]["pauses"]), coupures=int(len(ac["coupures"])),
                      zeros_initiaux=int(ac["zeros_initiaux"]), f_haut_welch=float(res["f_haut"]),
                      aw=res["aw"], av=res["av"], classe=res["classe"], vdv=res["vdv"], vdv_total=res["vdv_total"],
                      mtvv=res["mtvv"], crete=res["crete"], seuil_choc=res["seuil_choc"], n_chocs=len(res["chocs"]),
                      rms_brut=res["rms_brut"])
    chocs = [dict(t_s=c["t"], heure=heure(T0h + c["t"], True), pic=c["pic"], rapport_aw=c["pic"] / res["aw"][av_idx]) for c in res["chocs"]]
    minutes = iso_par_fenetre(pond, fs, tg, 60, T0h, res["chocs"])
    with open(out / "iso_par_minute.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(minutes[0].keys()), delimiter=";")
        w.writeheader()
        for m in minutes:
            w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in m.items()})
    with open(out / "chocs.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["t_s", "heure_tel_accel", "pic_m_s2", "pic_sur_aw_z"])
        for c in chocs:
            w.writerow([f"{c['t_s']:.2f}", c["heure"], f"{c['pic']:.3f}", f"{c['rapport_aw']:.1f}"])
    R["minutes"] = minutes
    R["chocs"] = chocs

    # ------------------------------------------------ GPS
    g = lire_gps(a.gps, a.exclure_gps_s)
    R["gps"] = dict(modele=g["ph"]["modele"], start=heure(g["t0_sys"], True), **g["qc"])

    # ------------------------------------------------ recalage
    rc = recalage(g, ac, axes_h)
    d = rc["decalage_s"]
    R["recalage"] = {k: v for k, v in rc.items() if k not in ("tel_lp", "gps_acc", "courbe")}
    # controle independant : saut de vibration au depart vs fin de l'arret GPS
    tc, ms = par_seconde(pond, fs, tg)
    av1 = np.sqrt(np.nansum(ms, 1))
    av1[np.isnan(ms[:, 0])] = np.nan
    la = np.log10(np.maximum(av1, 1e-6))
    nfen = int(min(len(la), 900))
    best, kbest = -1, None
    for kk in range(30, nfen - 30):
        x1, x2 = la[:kk], la[kk:nfen]
        sc = (np.nanmean(x2) - np.nanmean(x1))
        if sc > best:
            best, kbest = sc, kk
    t_saut_h = T0h + tc[kbest] - 0.5
    arrets_gps = g["qc"]["arrets_bruts"]
    fin_arret = g["t0_sys"] + arrets_gps[-1]["t_fin"] if arrets_gps else None
    R["recalage"]["controle_depart"] = dict(
        saut_vibration_heure_accel=heure(t_saut_h, True), saut_vibration_en_horloge_gps=heure(t_saut_h - d, True),
        av_median_avant=float(np.nanmedian(av1[:kbest])), av_median_apres_10min=float(np.nanmedian(av1[kbest:kbest + 600])),
        fin_dernier_arret_gps=heure(fin_arret, True) if fin_arret else None,
        ecart_s=float((t_saut_h - d) - fin_arret) if fin_arret else None)

    # ------------------------------------------------ plage commune, par seconde
    t_abs_h = T0h + tc
    t_gps = t_abs_h - d - g["t0_sys"]
    gm = g["garde"]
    tgk = g["t"][gm]
    dans = (t_gps >= tgk[0]) & (t_gps <= tgk[-1])
    # pas de valeur si le point GPS garde le plus proche est a plus de 1,5 s
    proche = np.abs(t_gps[:, None] - tgk[None, :]).min(1) <= 1.5 if len(tgk) else np.zeros(len(t_gps), bool)
    com = dans & proche & ~np.isnan(av1)
    v_s = np.interp(t_gps, tgk, g["v"][gm])
    lat_s = np.interp(t_gps, tgk, g["lat"][gm])
    lon_s = np.interp(t_gps, tgk, g["lon"][gm])
    R["commun"] = dict(n_s=int(com.sum()), debut_gps=heure(g["t0_sys"] + t_gps[com][0], True),
                       fin_gps=heure(g["t0_sys"] + t_gps[com][-1], True), debut_accel=heure(t_abs_h[com][0], True),
                       fin_accel=heure(t_abs_h[com][-1], True))
    msc = ms[com]
    awc = np.sqrt(np.nanmean(msc, 0))
    R["commun"].update(aw=awc.tolist(), av=float(np.sqrt((awc ** 2).sum())),
                       distance_km=float(np.nansum(v_s[com]) / 1000), v_mediane_kmh=float(np.median(v_s[com]) * 3.6))
    with open(out / "secondes_plage_commune.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["heure_tel_accel", "heure_tel_gps", "v_kmh", "lat", "lon", "aw_x_1s", "aw_y_1s", "aw_z_1s", "a_v_1s"])
        for i in np.flatnonzero(com):
            w.writerow([heure(t_abs_h[i]), heure(t_abs_h[i] - d), f"{v_s[i] * 3.6:.1f}", f"{lat_s[i]:.6f}", f"{lon_s[i]:.6f}",
                        *[f"{math.sqrt(x):.4f}" for x in ms[i]], f"{av1[i]:.4f}"])

    # classes de vitesse
    vk = v_s * 3.6
    t_chocs_h = np.array([c["t"] for c in res["chocs"]])
    classes = []
    for lo, hi in zip(CLASSES_V[:-1], CLASSES_V[1:]):
        m = com & (vk >= lo) & (vk < hi)
        if m.sum() == 0:
            continue
        aw = np.sqrt(np.nanmean(ms[m], 0))
        sec_idx = np.flatnonzero(m)
        nch = sum(1 for tch in t_chocs_h if np.any(np.abs(tc[sec_idx] - tch) <= 0.5))
        av_s = av1[m]
        classes.append(dict(classe=f"{lo}-{hi}", duree_s=int(m.sum()), aw_x=float(aw[0]), aw_y=float(aw[1]), aw_z=float(aw[2]),
                            a_v=float(np.sqrt((aw ** 2).sum())), av_1s_mediane=float(np.median(av_s)),
                            av_1s_p90=float(np.percentile(av_s, 90)), chocs=nch))
    R["classes_vitesse"] = classes
    with open(out / "classes_vitesse.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(classes[0].keys()), delimiter=";")
        w.writeheader()
        for c in classes:
            w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in c.items()})

    # arrets et ralentissements dans la plage commune
    ic = np.flatnonzero(com)
    arrets = segments_bool(tc[ic], vk[ic] < 3.6, 5)
    vlis = signal.medfilt(vk[ic], 5)
    ral = []
    for j in range(60, len(ic) - 10):
        fen = vlis[max(0, j - 10): j + 11]
        if vlis[j] != fen.min():
            continue
        vmax_av = vlis[j - 60: j].max()
        if vmax_av - vlis[j] < 20:
            continue
        if ral and tc[ic[j]] - ral[-1]["_t"] < 60:
            if vlis[j] < ral[-1]["v_min_kmh"]:
                ral.pop()
            else:
                continue
        i0 = ic[j]
        f1 = com & (tc >= tc[i0] - 10) & (tc <= tc[i0] + 10)
        f0 = com & (tc >= tc[i0] - 70) & (tc < tc[i0] - 10)
        ral.append(dict(_t=float(tc[i0]), heure_tel_accel=heure(T0h + tc[i0]), heure_tel_gps=heure(T0h + tc[i0] - d),
                        v_min_kmh=float(vlis[j]), v_max_60s_avant_kmh=float(vmax_av), baisse_kmh=float(vmax_av - vlis[j]),
                        av_pm10s=float(np.sqrt(np.nansum(ms[f1]) / f1.sum())), av_60s_avant=float(np.sqrt(np.nansum(ms[f0]) / f0.sum()))))
    for r_ in ral:
        r_.pop("_t")
    R["arrets_plage_commune"] = arrets
    R["ralentissements"] = ral

    # ------------------------------------------------ figures
    figs = {}
    hx = lambda ts: [datetime.fromtimestamp(x) for x in ts]  # noqa: E731
    import matplotlib.dates as mdates
    fmt_h = mdates.DateFormatter("%H:%M")

    # 1. ISO minute par minute (horloge du telephone accelerometre)
    fig, axs = st.figure(1180, 260, n=3, sharex=True, hauteurs=[1.2, 1, 0.8])
    tm = hx([T0h + m["t_debut_s"] + m["duree_s"] / 2 for m in minutes])
    axs[0].bar(tm, [m["a_v"] for m in minutes], width=50 / 86400, color=[COULEURS_CONFORT[classe_couleur(m["a_v"])] for m in minutes])
    axs[0].plot(hx(t_abs_h), av1, color=st.ENCRE_DOUCE, lw=0.5, alpha=0.6, label="a_v sur 1 s")
    for b_ in BORNES_CONFORT[1:4]:
        axs[0].axhline(b_, color=st.GRIS_REF, lw=0.75, ls="--")
    axs[0].set_ylabel("a_v (m/s²)")
    axs[0].set_title(f"ISO 2631-1, {ph['modele']} : a_v par minute (barres, couleur = classe de confort) et sur 1 s (trait)")
    axs[0].legend(frameon=False, loc="upper left")
    for k, c in enumerate(st.PALETTE_VOIES[:3]):
        axs[1].plot(tm, [m[f"vdv_{'xyz'[k]}"] for m in minutes], "o-", color=c, ms=3, lw=1.5, label=f"VDV {'xyz'[k]}")
    axs[1].set_ylabel("VDV par minute (m/s^1,75)")
    axs[1].legend(frameon=False, ncol=3, loc="upper left")
    axs[2].vlines(hx([T0h + c["t_s"] for c in chocs]), 0, [c["pic"] for c in chocs], color=st.PALETTE_VOIES[2], lw=1.5)
    axs[2].axhline(res["seuil_choc"], color=st.GRIS_REF, ls="--", lw=0.75)
    axs[2].set_ylabel("chocs : pic pondéré z (m/s²)")
    axs[2].xaxis.set_major_formatter(fmt_h)
    axs[2].set_xlabel(f"heure du téléphone {ph['modele']}")
    figs["iso_minutes"] = st.enregistrer(fig, out / "figures" / "py_iso_minutes.png")

    # 2. recalage
    ts_tel, lp = rc["tel_lp"]
    ts_gps_r, along, alat = rc["gps_acc"]
    fig, axs = st.figure(1180, 230, n=3, hauteurs=[0.8, 1, 1])
    axs[0].plot(rc["courbe"]["lags"], rc["courbe"]["r2"], color=st.ENCRE, lw=1)
    axs[0].axvline(d, color=st.PALETTE_VOIES[1], lw=1)
    axs[0].set_xlabel("décalage testé d (s) : t_accel = t_gps + d")
    axs[0].set_ylabel("R² (axes horizontaux)")
    axs[0].set_title(f"Recalage : R² maximal {rc['r2']:.2f} à d = {d:.1f} s (second pic {rc['r2_second']:.2f} à {rc['lag_second']:.0f} s)")
    cx = rc["coefs_par_axe"]
    for ax_, comp, nom in ((axs[1], along, "longitudinale (dv/dt)"), (axs[2], alat, "latérale (v·dψ/dt)")):
        ax_.plot(hx(ts_gps_r), comp, color=st.ENCRE, lw=1, label=f"GPS : accélération {nom}")
    pred_y = np.interp(ts_gps_r + d, ts_tel, lp[:, axes_h[1]])
    pred_x = np.interp(ts_gps_r + d, ts_tel, lp[:, axes_h[0]])
    axs[1].plot(hx(ts_gps_r), pred_y, color=st.PALETTE_VOIES[1], lw=1, label=f"téléphone : axe {'xyz'[axes_h[1]]} (< 0,25 Hz), recalé")
    axs[2].plot(hx(ts_gps_r), pred_x, color=st.PALETTE_VOIES[0], lw=1, label=f"téléphone : axe {'xyz'[axes_h[0]]} (< 0,25 Hz), recalé")
    for ax_ in axs[1:]:
        ax_.set_ylabel("m/s²")
        ax_.legend(frameon=False, loc="lower left", ncol=2)
        ax_.xaxis.set_major_formatter(fmt_h)
    axs[2].set_xlabel(f"heure du téléphone GPS ({g['ph']['modele']})")
    figs["recalage"] = st.enregistrer(fig, out / "figures" / "py_recalage_gps.png")

    # 3. vitesse et a_v dans le temps (plage commune, horloge GPS)
    fig, axs = st.figure(1180, 250, n=2, sharex=True)
    tgg = hx(g["t0_sys"] + g["t"])
    axs[0].plot(tgg, g["v"] * 3.6, color=st.GRIS_REF, lw=1, label="toute la trace")
    axs[0].plot(hx(g["t0_sys"] + g["t"][gm]), g["v"][gm] * 3.6, color=st.ENCRE, lw=1.2, label="points gardés")
    for r_ in ral:
        axs[0].axvline(datetime.strptime(r_["heure_tel_gps"], "%H:%M:%S").replace(year=tgg[0].year, month=tgg[0].month, day=tgg[0].day),
                       color=st.PALETTE_VOIES[1], lw=0.75, ls="--")
    axs[0].set_ylabel("vitesse GPS (km/h)")
    axs[0].legend(frameon=False, loc="lower right")
    axs[0].set_title("Vitesse (GPS) et a_v sur 1 s (téléphone accéléromètre recalé), horloge du téléphone GPS ; tirets : ralentissements")
    axs[1].plot(hx(t_abs_h - d), av1, color=st.GRIS_REF, lw=0.5, label="hors plage commune")
    avc = np.where(com, av1, np.nan)
    axs[1].plot(hx(t_abs_h - d), avc, color=st.PALETTE_VOIES[0], lw=0.6, label="plage commune")
    axs[1].set_ylabel("a_v 1 s (m/s²)")
    axs[1].legend(frameon=False, loc="upper left")
    axs[1].xaxis.set_major_formatter(fmt_h)
    axs[1].set_xlabel("heure du téléphone GPS")
    figs["vitesse_av"] = st.enregistrer(fig, out / "figures" / "py_vitesse_av.png")

    # 4. classes de vitesse
    fig, axs = st.figure(1180, 300, n=1)
    ax = axs[0]
    xs = np.arange(len(classes))
    lab = [f"{c['classe']}\n{c['duree_s']} s" for c in classes]
    wdt = 0.2
    for k in range(3):
        ax.bar(xs + (k - 1.5) * wdt, [c[f"aw_{'xyz'[k]}"] for c in classes], wdt, color=st.PALETTE_VOIES[k], label=f"a_w {'xyz'[k]}")
    ax.bar(xs + 1.5 * wdt, [c["a_v"] for c in classes], wdt, color=st.ENCRE, label="a_v")
    ax.set_xticks(xs, lab)
    ax.set_xlabel("classe de vitesse (km/h) et durée dans la classe")
    ax.set_ylabel("m/s²")
    ax.legend(frameon=False, ncol=4)
    ax.set_title("ISO 2631-1 par classe de vitesse de 20 km/h, plage commune accéléromètre et GPS")
    figs["classes"] = st.enregistrer(fig, out / "figures" / "py_classes_vitesse.png")

    # 5. carte
    fig, axs = st.figure(1180, 620, n=1)
    ax = axs[0]
    ax.plot(g["lon"], g["lat"], color=st.GRIS_REF, lw=1, zorder=1, label="trace complète (y compris points exclus)")
    cmap = ListedColormap(COULEURS_CONFORT)
    norm = BoundaryNorm(BORNES_CONFORT, cmap.N)
    sc = ax.scatter(lon_s[com], lat_s[com], c=av1[com], cmap=cmap, norm=norm, s=6, zorder=2)
    cb = fig.colorbar(sc, ax=ax, fraction=0.03, pad=0.01)
    cb.set_label("a_v sur 1 s (m/s²), classes de confort ISO 2631-1")
    i0, i1 = np.flatnonzero(com)[[0, -1]]
    ax.annotate(f"début {heure(t_abs_h[i0] - d)}", (lon_s[i0], lat_s[i0]), fontsize=8, color=st.ENCRE)
    ax.annotate(f"fin {heure(t_abs_h[i1] - d)}", (lon_s[i1], lat_s[i1]), fontsize=8, color=st.ENCRE)
    ax.set_aspect(1 / math.cos(math.radians(np.mean(g["lat"]))))
    ax.set_xlabel("longitude (°)")
    ax.set_ylabel("latitude (°)")
    ax.legend(frameon=False, loc="upper right")
    ax.set_title("Trace GPS colorée par a_v (1 s) sur la plage commune ; heures du téléphone GPS ; sans fond de carte")
    figs["carte"] = st.enregistrer(fig, out / "figures" / "py_carte_av.png")

    ecrire_kml(out / "trace_vibrations.kml", lat_s[com], lon_s[com], av1[com], v_s[com], [heure(x - d) for x in t_abs_h[com]])

    # ------------------------------------------------ reference
    if a.ref_donnees and a.ref_analyse:
        ref_json = json.loads((a.ref_analyse / "resultats.json").read_text(encoding="utf-8"))
        roles = json.loads(a.ref_roles.read_text(encoding="utf-8")) if a.ref_roles else {}
        comp = []
        for z in dp.inventaire(a.ref_donnees)["zips"]:
            p = dp.lire_phyphox(z)
            if not any("acceleration" in e.lower() for e in p["entetes"]):
                continue
            acr = dp.preparer_accel(p)
            mod = p["device"].get("deviceModel", "?")
            tel_role = roles.get("telephones", {}).get(mod, {})
            axr = "xyz".index(tel_role.get("axe_vertical", "z"))
            rr_ = dp.analyser_accel(acr, axr)
            ref_av = next((t["res"]["av"] for t in ref_json["telephones"] if t["modele"].endswith(mod)), None)
            dsum = resume_tel(f"26/11 {mod}", tel_role.get("role", "?"), acr, rr_, fs_bande=50)
            dsum["ecart_av_resultats_json"] = None if ref_av is None else float(rr_["av"] - ref_av)
            comp.append(dsum)
        cur = resume_tel(f"4/12 {ph['device'].get('deviceModel', '?')}", a.support, ac, res)
        cur_com = dict(nom="4/12, plage commune GPS", aw=awc.tolist(), av=R["commun"]["av"], duree_valide_s=int(com.sum()))
        R["comparaison"] = dict(reference=[{k: v for k, v in c.items() if not k.startswith("_")} for c in comp],
                                courant={k: v for k, v in cur.items() if not k.startswith("_")}, courant_plage_commune=cur_com)
        fig, axs = st.figure(1180, 300, n=2)
        tous = comp + [cur]
        coul = [dp.COULEURS_TEL[k % 4] for k in range(len(tous))]
        for k, t_ in enumerate(tous):
            f, p_ = t_["_dsp_z"]
            m = f > 0.4
            axs[0].semilogy(f[m], p_[m], color=coul[k], lw=1.5, label=f"{t_['nom']} ({t_['support'][:45]})")
        axs[0].set_xlabel("fréquence (Hz)")
        axs[0].set_ylabel("DSP de a_z pondérée Wk ((m/s²)²/Hz)")
        axs[0].legend(frameon=False, fontsize=7)
        axs[0].set_title("Axe vertical pondéré Wk : DSP de Welch sur tout l'enregistrement")
        # distribution des a_v minute par minute
        bp = axs[1].boxplot([t_["_minutes_av"] for t_ in tous], vert=False, tick_labels=[t_["nom"] for t_ in tous],
                            patch_artist=True, widths=0.5)
        for patch, c in zip(bp["boxes"], coul):
            patch.set_facecolor(c)
            patch.set_alpha(0.5)
        axs[1].set_xlabel("a_v par minute (m/s²)")
        axs[1].set_title("Distribution des a_v minute par minute (ISO 2631-1, k = 1)")
        for b_ in BORNES_CONFORT[1:4]:
            axs[1].axvline(b_, color=st.GRIS_REF, lw=0.75, ls="--")
        figs["comparaison"] = st.enregistrer(fig, out / "figures" / "py_comparaison_2611.png")

    R["figures"] = {k: str(Path(v).name) for k, v in figs.items()}
    (out / "resultats_vibrations.json").write_text(json.dumps(R, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: R[k] for k in ("accel", "recalage", "commun")}, ensure_ascii=False, indent=1, default=float)[:4000])


if __name__ == "__main__":
    main()
