#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Données des figures de thèse (CSV + PNG de contrôle), régénérées depuis Data/.

Une commande, depuis la racine du dépôt :
  analyse/.venv/Scripts/python.exe outils/depouillement/figures_these.py
Options : --d2611 Data/2026-11-26_ambulance --d0412 Data/2026-12-04 --roles outils/depouillement/roles/2026-11-26.json
          --sortie analyse/figures_these --recalculer (ignore le cache des calculs longs)
          --publier outils/depouillement/resultats_figures (copie versionnée des CSV et du LISEZMOI)

Data/ n'est que lu. Les calculs reprennent les fonctions de la chaîne (depouillement.py :
analyser_audio, analyser_accel, inventaire, conventions de dsp.js / patient.js ;
qualite.evenements pour le début du roulage ; sauts_blocs.sauts et recalage_trajet pour le
recalage du WAV du 4/12 ; vibrations_gps pour le GPS et son recalage ; barres_bandes pour
l'écart de vibration par tiers d'octave). Toute moyenne de plusieurs voies ou de plusieurs
secondes est énergétique (moyenne des carrés de pression), jamais arithmétique en dB.

Sorties (analyse/figures_these/) : figA_*, figB_*, fig2_* ... fig6_* (.csv et .png),
verification_ralenti_0412.png, LISEZMOI.md, comparaison_document_20-12.csv, cache/, et
trajet_par_seconde_these.csv (04/12, par seconde, AVEC positions GPS : source de l'hyperlapse).
Étape finale : les CSV et le LISEZMOI.md sont copiés dans outils/depouillement/resultats_figures/
(versionné), après contrôle qu'aucun ne contient de position GPS (controle_positions) ;
trajet_par_seconde_these.csv n'est jamais copié (NON_PUBLIES).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parent))
import depouillement as dp  # noqa: E402
import qualite  # noqa: E402
import sauts_blocs  # noqa: E402
import recalage_trajet as rt  # noqa: E402
import barres_bandes as bb  # noqa: E402
import vibrations_gps as vg  # noqa: E402

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ACCENT, GRIS = "#0f4c5c", "#a7adb4"
SEUIL_LAF_DBA = 80.0          # dépassements LAF comptés au-dessus de ce niveau
SEP_EVT_S = 1.0               # deux dépassements séparés de moins de 1 s = un seul événement
SEUILS_DEPASSEMENT = (45, 60, 65)
V_ARRET_KMH = 2.0             # arrêt : vitesse GPS < 2 km/h (hyperlapse_30s, document 20/12)
V_AUTOROUTE_KMH = 90.0
SEUIL_DVDT = 0.8              # m/s², « freinage ou accélération forte » (document du 20/12, figure 4)
LISSAGE_V_S = 3               # vitesse GPS lissée sur 3 points (1 Hz) avant dérivation (chaîne : freinage)
OCTAVES = [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000]
VALIDE_MIN = 30               # secondes valides minimales par minute (convention de la chaîne)
F_COUPURE_LENTE = 2.0         # Hz : part « lente » de a_w (même seuil que qualite.iso_periode_commune)

# Valeurs du document du 20/12 (« Mesures en ambulance : matériel et premiers résultats », docx)
DOC = {
    "26/11 LAeq roulage voie 0 (dB(A))": 68.9,
    "26/11 durée de roulage (min)": 19.0,
    "26/11 atténuation octave 125 Hz (dB)": -6.7,
    "26/11 atténuation tiers d'octave 125 Hz (dB, rapport du 10/12)": -8.0,
    "26/11 atténuation octave 500 Hz-8 kHz, min (dB)": 10.0,
    "26/11 atténuation octave 500 Hz-8 kHz, max (dB)": 13.0,
    "26/11 écart matelas 6-25 Hz, min (dB)": 4.0,
    "26/11 écart matelas 6-25 Hz, max (dB)": 9.0,
    "26/11 durée commune téléphones (min)": 21.0,
    "04/12 a_v autoroute (m/s²)": 0.70,
    "04/12 a_v freinage/accélération forte (m/s²)": 1.32,
    "04/12 a_v à l'arrêt avant départ (m/s², demande du 21/12)": 0.44,
    "04/12 LAeq à l'arrêt, médiane des LAeq 1 s 4 voies (dB(A), doc ≈ 50)": 50.0,
    "04/12 LAeq autoroute (dB(A), ≈)": 74.0,
    "04/12 minutes communes": 23,
    "04/12 r(LAeq, vitesse)": 0.78,
    "04/12 pente LAeq (dB(A) par 10 km/h)": 0.7,
    "04/12 r(a_v, vitesse)": -0.35,
    "04/12 r(a_v, vitesse) sans freinage": -0.03,
    "04/12 r(a_v, LAeq)": 0.00,
    "04/12 vitesse après le gros freinage (km/h)": 26.0,
}


# =====================================================================
# Utilitaires
# =====================================================================
def ecrire_csv(chemin: Path, entetes, lignes, decimales=None):
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=",")
        w.writerow(entetes)
        for l in lignes:
            row = []
            for k, v in enumerate(l):
                if v is None or (isinstance(v, float) and not np.isfinite(v)):
                    row.append("")
                elif isinstance(v, (float, np.floating)):
                    d = decimales[k] if decimales else 3
                    row.append(f"{float(v):.{d}f}")
                else:
                    row.append(str(v))
            w.writerow(row)
    return chemin


def moy_energie_db(niveaux_db):
    x = np.asarray(niveaux_db, float)
    x = x[np.isfinite(x)]
    return float(10 * np.log10(np.mean(10 ** (x / 10)))) if len(x) else float("nan")


def cle_cache(*chemins):
    h = hashlib.sha1()
    for p in chemins:
        st_ = Path(p).stat()
        h.update(f"{Path(p).name}:{st_.st_size}:{int(st_.st_mtime)}".encode())
    return h.hexdigest()[:12]


def figure(titre, h=4.2):
    fig, ax = plt.subplots(figsize=(10, h), dpi=120)
    ax.set_title(titre, loc="left", fontsize=10.5)
    ax.grid(alpha=0.3)
    return fig, ax


def heure(ts):
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


# =====================================================================
# Passe STFT par seconde (conventions de analyser_audio / bande_fine) + LAF échantillon
# =====================================================================
def passe_stft(wav: Path, txt: dict, voies_psd, fmax_psd, voie_bandes=None, voie_laf=None, t_max_s=None):
    """Une lecture du WAV :
    - DSP par seconde de 0 à fmax_psd pour voies_psd (Hann symétrique 32 768, 50 %, correction micro,
      trame affectée à la seconde de son centre : comme bande_fine.py) ;
    - pour voie_bandes : puissance par tiers d'octave Z et A (pondération analytique, comme tiers_A
      de analyser_audio) sommée par seconde, avec le nombre de trames ;
    - pour voie_laf : intervalles (échantillons) où LAF (HP 20 Hz, A IIR, Fast 0,125 s) > SEUIL_LAF_DBA."""
    info = sf.info(str(wav))
    fs = info.samplerate
    n = info.frames if t_max_s is None else min(info.frames, int(t_max_s * fs))
    N, hop = dp.NPERSEG_AUDIO, dp.NPERSEG_AUDIO // 2
    win = dp.fenetre_hann(N)
    echelle = 1 / (fs * (win ** 2).sum())
    freqs = np.fft.rfftfreq(N, 1 / fs)
    df = fs / N
    corr = 10 ** (-dp.correction_micro_db(freqs) / 10)
    poids_a = 10 ** (dp.ponderation_db(freqs, "A") / 10)
    bornes = dp.bornes_tiers(freqs)
    kmax = int(np.searchsorted(freqs, fmax_psd)) + 1
    lues = sorted(set(voies_psd) | ({voie_bandes} if voie_bandes is not None else set()))
    gains = {v: dp.PREF * 10 ** (txt["cal"][v] / 20) for v in set(lues) | ({voie_laf} if voie_laf is not None else set())}
    nsec = n // fs
    psd = np.zeros((nsec, len(voies_psd), kmax))
    cpt = np.zeros(nsec)
    bZ = np.zeros((nsec, len(dp.FREQ_TIERS)))
    bA = np.zeros((nsec, len(dp.FREQ_TIERS)))
    tampon = np.zeros((0, len(lues)))
    debut, k_suiv = 0, 0
    # LAF
    alpha = 1 - math.exp(-1 / (dp.TAU_FAST * fs))
    zi_hp, zi_a, zi_f = np.zeros(2), np.zeros(6), np.zeros(1)
    seuil_e = dp.PREF ** 2 * 10 ** (SEUIL_LAF_DBA / 10)
    intervalles, en_cours, lus = [], None, 0
    for blk in sf.blocks(str(wav), blocksize=30 * fs, dtype="int16", always_2d=True, frames=n):
        if voie_laf is not None:
            p = blk[:, voie_laf] / 32768.0 * gains[voie_laf]
            ph, zi_hp = signal.lfilter(dp.B_HP20, dp.A_HP20, p, zi=zi_hp)
            pa, zi_a = signal.lfilter(dp.B_A, dp.A_A, ph, zi=zi_a)
            laf, zi_f = signal.lfilter([alpha], [1, alpha - 1], pa ** 2, zi=zi_f)
            dessus = laf > seuil_e
            ch = np.flatnonzero(np.diff(np.r_[0, dessus.astype(np.int8), 0]))
            for a, b in zip(ch[::2], ch[1::2]):
                a, b = a + lus, b + lus
                if en_cours is not None and a == en_cours[1]:
                    en_cours[1] = b
                else:
                    if en_cours is not None:
                        intervalles.append(tuple(en_cours))
                    en_cours = [a, b]
            # un intervalle se terminant en fin de bloc reste ouvert pour le bloc suivant
            if en_cours is not None and en_cours[1] < lus + len(blk):
                intervalles.append(tuple(en_cours))
                en_cours = None
        lus += len(blk)
        tampon = np.vstack([tampon, np.column_stack([blk[:, v] / 32768.0 * gains[v] for v in lues])])
        k_der = (debut + len(tampon) - N) // hop
        if k_der >= k_suiv:
            ks = np.arange(k_suiv, k_der + 1)
            sec = ((ks * hop + N / 2) / fs).astype(int)
            ok = sec < nsec
            np.add.at(cpt, sec[ok], 1)
            for j, v in enumerate(lues):
                vues = np.lib.stride_tricks.sliding_window_view(tampon[:, j], N)[ks * hop - debut]
                X = np.fft.rfft(vues * win, axis=1)
                P = (X.real ** 2 + X.imag ** 2) * echelle
                P[:, 1:-1] *= 2
                Pc = P * corr
                if v in voies_psd:
                    np.add.at(psd[:, voies_psd.index(v)], sec[ok], Pc[ok, :kmax])
                if v == voie_bandes:
                    np.add.at(bZ, sec[ok], dp.puissance_tiers(Pc[ok], df, bornes))
                    np.add.at(bA, sec[ok], dp.puissance_tiers(Pc[ok] * poids_a, df, bornes))
            k_suiv = k_der + 1
            garde = k_suiv * hop - debut
            tampon, debut = tampon[garde:], debut + garde
    if en_cours is not None:
        intervalles.append(tuple(en_cours))
    psd /= np.maximum(cpt, 1)[:, None, None]
    return dict(fs=fs, nsec=nsec, freqs=freqs[:kmax], psd=psd, cpt=cpt, bZ=bZ, bA=bA, laf_intervalles=intervalles)


def evenements_laf(intervalles, fs, s0, s1):
    """Dépassements fusionnés si séparés de moins de SEP_EVT_S ; gardés si leur début tombe dans [s0, s1) (s)."""
    evts = []
    for a, b in sorted(intervalles):
        if evts and a - evts[-1][1] < SEP_EVT_S * fs:
            evts[-1][1] = max(evts[-1][1], b)
        else:
            evts.append([a, b])
    return [(a / fs, b / fs) for a, b in evts if s0 <= a / fs < s1]


# =====================================================================
# Campagne du 26/11
# =====================================================================
def calc_2611(donnees: Path, roles: dict, cache: Path, recalculer: bool):
    inv = dp.inventaire(donnees)
    wav, txt_p = inv["wav"], inv["txt"]
    txt = dp.lire_txt(txt_p)
    fcache = cache / f"2611_{cle_cache(wav)}.npz"
    if fcache.exists() and not recalculer:
        z = np.load(fcache, allow_pickle=True)
        au = z["au"].item()
        ps = z["ps"].item()
    else:
        print("26/11 : analyse audio (analyser_audio) ...")
        a = dp.analyser_audio(wav, txt, journal=lambda *_: None)
        au = dict(secA=a["sec"]["A"], secLCpic=a["sec"]["LCpic"], prefs=a["prefs"], nsec=a["nsec"], fs=a["fs"], dixBF=a["dix"]["BF"],
                  tiersZ=np.array([v["tiers_Z"] for v in a["voies"]]), LAeq=[v["LAeq"] for v in a["voies"]])
        print("26/11 : passe STFT par seconde (voies 0, 1, 2) et LAF voie 0 ...")
        ps = passe_stft(wav, txt, voies_psd=[1, 2], fmax_psd=2000.0, voie_bandes=0, voie_laf=0)
        np.savez_compressed(fcache, au=np.array(au, dtype=object), ps=np.array(ps, dtype=object))
    # début du roulage : définition de la chaîne (qualite.evenements : fin du 1er épisode de ralenti,
    # raie 18-40 Hz de la voie 2 émergeant de plus de 20 dB)
    ev = qualite.evenements(dict(sec_A=au["secA"], sec_LCpic=au["secLCpic"]), dict(freqs=ps["freqs"], psd=ps["psd"]), None, None)
    # téléphones (ordre de l'inventaire, comme depouillement.main)
    tels = []
    for z in inv["zips"]:
        p = dp.lire_phyphox(z)
        if any("acceleration" in e.lower() for e in p["entetes"]):
            tels.append(dict(ac=dp.preparer_accel(p), nom_court=p["modele"], modele=p["device"].get("deviceModel")))
    return dict(wav=wav, txt=txt, au=au, ps=ps, ev=ev, tels=tels, roles=roles, donnees=donnees)


def sync_tel(a, b, pas=0.1):
    """Décalage téléphone / téléphone, recopié de depouillement.main (t_a = t_b + décalage)."""
    ta0, tb0 = a["ac"]["t"][0], b["ac"]["t"][0]
    na = int((a["ac"]["t"][-1] - ta0) / pas) + 1
    nb_ = int((b["ac"]["t"][-1] - tb0) / pas) + 1
    ea = dp.lisser_soustraire(dp.enveloppe_accel(a["ac"], pas, ta0, na), 301)
    eb = dp.lisser_soustraire(dp.enveloppe_accel(b["ac"], pas, tb0, nb_), 301)
    lags, r, nn = dp.correlation_masquee(ea, eb, -int(900 / pas), int(900 / pas), int(300 / pas))
    i, j = dp.pic_et_marge(lags, r, int(5 / pas))
    return dict(a=a["nom_court"], b=b["nom_court"], decalage_s=float(lags[i] * pas + ta0 - tb0), r=float(r[i]))


def sync_audio_tel(dix_bf, tel, pas=0.1):
    """Décalage audio / téléphone (t_wav = t_tel + décalage), recopié de depouillement.main."""
    env_a = dp.lisser_soustraire(10 * np.log10(np.maximum(dix_bf.mean(1), 1e-30)), 301)
    ac = tel["ac"]
    t0 = ac["t"][0]
    n_ = int((ac["t"][-1] - t0) / pas) + 1
    env_t = dp.lisser_soustraire(dp.enveloppe_accel(ac, pas, t0, n_), 301)
    lags, r, nn = dp.correlation_masquee(env_a, env_t, -int(5400 / pas), int(5400 / pas), int(300 / pas))
    i, j = dp.pic_et_marge(lags, r, int(5 / pas))
    return float(lags[i] * pas - t0), float(r[i])


def dsp_z_fenetre(ac, t_a, t_b, nperseg=1024):
    """DSP de Welch de l'axe z (temps du téléphone) sur [t_a, t_b], grille régulière avec trous."""
    tg, x = dp.grille_reguliere(ac)
    m = (tg >= t_a) & (tg <= t_b)
    f, p, nseg = dp.welch_trous(x[m, 2].copy(), ac["fs"], nperseg)
    return f, p, nseg, float(m.sum() / ac["fs"])


def emergence_18_40(f, p):
    m = (f >= 18) & (f <= 40)
    return float(10 * np.log10(p[m].max() / np.median(p[m]))), float(f[m][np.argmax(p[m])])


def fig_A(c, out):
    au, ps, ev = c["au"], c["ps"], c["ev"]
    s0, s1 = ev["debut_roulage"], au["nsec"]
    pr = au["prefs"][0]
    m = slice(s0, s1)
    n_tr = ps["cpt"][m].sum()
    LZ = dp.db(ps["bZ"][m].sum(0) / n_tr, pr)
    LA = dp.db(ps["bA"][m].sum(0) / n_tr, pr)
    garde = (dp.FREQ_TIERS >= 20) & (dp.FREQ_TIERS <= 10000)
    f = dp.FREQ_TIERS[garde]
    ecrire_csv(out / "figA_tiers_octave_voie0_roulage_2611.csv", ["f_centre_Hz", "L_dB", "LA_dBA"],
               [(float(fc), float(a), float(b)) for fc, a, b in zip(f, LZ[garde], LA[garde])], [1, 1, 1])
    la_tot = dp.db(ps["bA"][m].sum(0)[garde].sum() / n_tr, pr)
    lz_tot = dp.db(ps["bZ"][m].sum(0)[garde].sum() / n_tr, pr)
    la_iir = dp.db(au["secA"][m, 0].mean(), pr)
    k_max = int(np.argmax(LZ[garde]))
    fig, ax = figure(f"Tête du nouveau-né (26/11, roulage) : énergie surtout sous 200 Hz, maximum non pondéré à {f[k_max]:g} Hz ; "
                     f"LAeq = {la_iir:.1f} dB(A)")
    x = np.arange(len(f))
    ax.bar(x - 0.2, LZ[garde], 0.4, color=GRIS, label="non pondéré (dB)")
    ax.bar(x + 0.2, LA[garde], 0.4, color=ACCENT, label="pondéré A (dB(A))")
    ax.set_xticks(x, [f"{v:g}" for v in f], rotation=60, fontsize=7)
    ax.set_xlabel("fréquence centrale du tiers d'octave (Hz)")
    ax.set_ylabel("niveau (dB réf. 20 µPa)")
    ax.set_ylim(0, max(LZ[garde]) + 8)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "figA_tiers_octave_voie0_roulage_2611.png")
    plt.close(fig)
    return dict(s0=s0, s1=s1, duree_s=s1 - s0, la_iir=la_iir, la_somme_bandes=float(la_tot), lz_somme_bandes=float(lz_tot),
                f_max=float(f[k_max]), corr_min=float(dp.correction_micro_db(20)), corr_max=float(dp.correction_micro_db(10000)))


def fig_B(c, out):
    au, ps, ev = c["au"], c["ps"], c["ev"]
    s0, s1 = ev["debut_roulage"], au["nsec"]
    la1 = dp.db(au["secA"][s0:s1, 0], au["prefs"][0])
    niveaux = np.arange(40, 91)
    pct = [float(100 * np.mean(la1 > L)) for L in niveaux]
    ecrire_csv(out / "figB_depassement_LAeq1s_voie0_roulage_2611.csv", ["niveau_dBA", "pct_temps_au_dessus"],
               [(int(L), p) for L, p in zip(niveaux, pct)], [0, 1])
    au_dessus = {L: float(100 * np.mean(la1 > L)) for L in SEUILS_DEPASSEMENT}
    evts = evenements_laf(ps["laf_intervalles"], au["fs"], s0, s1)
    par_h = len(evts) / ((s1 - s0) / 3600)
    fig, ax = figure(f"Tête du nouveau-né (26/11, roulage) : LAeq 1 s au-dessus de 45 dB(A) {au_dessus[45]:.0f} % du temps, "
                     f"de 60 dB(A) {au_dessus[60]:.0f} %, de 65 dB(A) {au_dessus[65]:.0f} %")
    ax.plot(niveaux, pct, color=ACCENT, lw=2)
    for L in SEUILS_DEPASSEMENT:
        ax.axvline(L, color=GRIS, lw=1, ls="--")
    ax.set_xlabel("niveau LAeq 1 s (dB(A))")
    ax.set_ylabel("temps au-dessus du niveau (%)")
    ax.set_xlim(40, 90)
    ax.set_ylim(0, 102)
    fig.tight_layout()
    fig.savefig(out / "figB_depassement_LAeq1s_voie0_roulage_2611.png")
    plt.close(fig)
    return dict(au_dessus=au_dessus, n_evts=len(evts), par_h=par_h, evts=evts[:5], la50=float(np.median(la1)))


def fig_3(c, out):
    au = c["au"]
    vi, ve = c["roles"]["micro_interieur"], c["roles"]["micro_exterieur"]
    Li, Le = au["tiersZ"][vi], au["tiersZ"][ve]
    att = Le - Li
    ecrire_csv(out / "fig3_attenuation_tiers_octave_2611.csv", ["f_centre_Hz", "L_exterieur_voie1_dB", "L_interieur_voie0_dB", "attenuation_dB"],
               [(float(f), float(a), float(b), float(d)) for f, a, b, d in zip(dp.FREQ_TIERS, Le, Li, att)
                if f * 2 ** (1 / 6) <= 22050], [2, 1, 1, 1])
    oct_rows = []
    for fo in OCTAVES:
        k = int(np.argmin(np.abs(dp.FREQ_TIERS - fo)))
        ks = [k - 1, k, k + 1]
        Eo = 10 * np.log10(np.sum(10 ** (Le[ks] / 10)))
        Io = 10 * np.log10(np.sum(10 ** (Li[ks] / 10)))
        oct_rows.append((fo, float(Eo), float(Io), float(Eo - Io), [float(dp.FREQ_TIERS[j]) for j in ks], [float(att[j]) for j in ks],
                         [float(10 ** (Li[j] / 10) / np.sum(10 ** (Li[ks] / 10))) for j in ks]))
    ecrire_csv(out / "fig3_attenuation_octave_2611.csv", ["f_centre_Hz", "L_exterieur_voie1_dB", "L_interieur_voie0_dB", "attenuation_dB"],
               [r[:4] for r in oct_rows], [1, 1, 1, 1])
    o125 = next(r for r in oct_rows if r[0] == 125)
    t125 = float(att[int(np.argmin(np.abs(dp.FREQ_TIERS - 125)))])
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2), dpi=120, gridspec_kw=dict(width_ratios=[1, 2.2]))
    fig.suptitle(f"La couveuse n'atténue pas les graves : {o125[3]:+.1f} dB à l'octave 125 Hz (plus de bruit dedans), "
                 f"{min(r[3] for r in oct_rows if r[0] >= 500):.0f} à {max(r[3] for r in oct_rows if r[0] >= 500):.0f} dB de 500 Hz à 8 kHz (26/11)",
                 x=0.01, ha="left", fontsize=10.5)
    for ax, xs, ys, lab in ((axs[0], [r[0] for r in oct_rows], [r[3] for r in oct_rows], "octave"),
                            (axs[1], [f for f in dp.FREQ_TIERS if f * 2 ** (1 / 6) <= 22050], [a for f, a in zip(dp.FREQ_TIERS, att) if f * 2 ** (1 / 6) <= 22050], "tiers d'octave")):
        x = np.arange(len(xs))
        ax.bar(x, ys, color=[ACCENT if v >= 0 else GRIS for v in ys])
        ax.axhline(0, color="k", lw=0.8)
        ax.set_xticks(x, [f"{v:g}" for v in xs], rotation=60, fontsize=7)
        ax.set_xlabel(f"fréquence centrale de l'{lab} (Hz)" if lab == "octave" else f"fréquence centrale du {lab} (Hz)")
        ax.set_ylabel("atténuation voie 1 − voie 0 (dB)")
        ax.grid(alpha=0.3, axis="y")
    fig.tight_layout()
    fig.savefig(out / "fig3_attenuation_2611.png")
    plt.close(fig)
    return dict(octaves=oct_rows, t125=t125, o125=o125)


def fig_4(c, out):
    tels = c["tels"]
    s = sync_tel(tels[0], tels[1])
    tr = bb.transmissibilite_tiers(c["roles"], {"synchronisation": {"tel": s}}, c["donnees"])
    bandes = [b for b in tr["bandes"] if 6.3 <= b["fc"] <= 40]
    ecrire_csv(out / "fig4_ecart_vibration_verticale_matelas_2611.csv", ["f_centre_Hz", "ecart_dB"],
               [(b["fc"], b["t_vertical_db"]) for b in bandes], [2, 1])
    v = [b["t_vertical_db"] for b in bandes]
    sel = [b["t_vertical_db"] for b in bandes if b["fc"] <= 25]
    fig, ax = figure(f"Sur le matelas à gel, la vibration verticale est plus forte de {min(sel):.0f} à {max(sel):.0f} dB entre 6,3 et 25 Hz "
                     f"(26/11, {tr['duree_s'] / 60:.0f} min communes)")
    x = np.arange(len(bandes))
    ax.bar(x, v, color=ACCENT)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xticks(x, [f"{b['fc']:g}" for b in bandes])
    ax.set_xlabel("fréquence centrale du tiers d'octave (Hz)")
    ax.set_ylabel("écart Huawei (matelas) − Redmi (fond) (dB)")
    fig.tight_layout()
    fig.savefig(out / "fig4_ecart_vibration_verticale_matelas_2611.png")
    plt.close(fig)
    return dict(sync=s, duree_s=tr["duree_s"], nperseg=tr["nperseg"], df=tr["df"], nseg=tr["nseg"], bandes=bandes,
                min_6_25=min(sel), max_6_25=max(sel))


def ponderation_a_2611(c, out, cache, recalculer):
    """LAeq de la voie 0 en roulage (26/11) : filtre IIR de dsp.js contre pondération A analytique (IEC 61672)
    appliquée à la DSP. Pour isoler l'effet de la pondération, les deux calculs fréquentiels partent de la même
    DSP moyenne (Welch de la chaîne, SANS correction micro, comme le LAeq temporel) multipliée par |H_HP20(f)|² :
      - L_dsp_iir : × |H_A,IIR(f)|² (réponse du filtre de dsp.js) : contrôle de méthode, doit redonner le LAeq temporel ;
      - L_dsp_analytique : × 10^(A(f)/10) (formule analytique) ;
    écart dû au filtre = L_dsp_analytique − L_dsp_iir. Le filtre n'est pas modifié."""
    s0, s1 = c["ev"]["debut_roulage"], c["au"]["nsec"]
    fcache = cache / f"2611_dsp_voie0_roulage_{cle_cache(c['wav'])}_{s0}_{s1}.npz"
    if fcache.exists() and not recalculer:
        z = np.load(fcache)
        f, P = z["f"], z["P"]
    else:
        print("26/11 : DSP de la voie 0 en roulage, pleine bande (pondération A analytique) ...")
        ps = passe_stft(c["wav"], c["txt"], voies_psd=[0], fmax_psd=22050.0)
        f = ps["freqs"]
        m = slice(s0, min(s1, ps["nsec"]))
        # moyenne des trames du roulage (passe_stft a divisé chaque seconde par son nombre de trames)
        Pc = (ps["psd"][m, 0] * ps["cpt"][m, None]).sum(0) / ps["cpt"][m].sum()
        P = Pc / 10 ** (-dp.correction_micro_db(f) / 10)              # correction micro retirée
        np.savez_compressed(fcache, f=f, P=P)
    fs = c["au"]["fs"]
    df = f[1] - f[0]
    pr = c["au"]["prefs"][0]
    hp2 = np.abs(signal.freqz(dp.B_HP20, dp.A_HP20, worN=f, fs=fs)[1]) ** 2
    a_iir2 = np.abs(signal.freqz(dp.B_A, dp.A_A, worN=f, fs=fs)[1]) ** 2
    a_ana2 = 10 ** (dp.ponderation_db(f, "A") / 10)
    L = lambda w: float(dp.db((P * w).sum() * df, pr))  # noqa: E731
    la_temps = float(dp.db(c["au"]["secA"][s0:s1, 0].mean(), pr))
    res = dict(s0=s0, s1=s1, la_temporel=la_temps, la_dsp_iir=L(hp2 * a_iir2), la_dsp_analytique=L(hp2 * a_ana2),
               la_dsp_analytique_sans_hp=L(a_ana2), lz_dsp=L(np.ones_like(f)), lz_dsp_hp=L(hp2))
    res["ecart_filtre_dB"] = res["la_dsp_analytique"] - res["la_dsp_iir"]
    res["ecart_methode_dB"] = res["la_dsp_iir"] - la_temps
    # écart du filtre aux fréquences citées, et contribution des bandes à l'écart
    res["ecart_courbe"] = {fq: float(10 * np.log10(np.abs(signal.freqz(dp.B_A, dp.A_A, worN=[fq], fs=fs)[1][0]) ** 2)
                                     - dp.ponderation_db(fq, "A")) for fq in (20.0, 100.0, 1000.0, 10000.0, 16000.0)}
    e_iir, e_ana = P * hp2 * a_iir2 * df, P * hp2 * a_ana2 * df
    res["contrib"] = []
    for fa, fb in ((0, 50), (50, 200), (200, 1000), (1000, 5000), (5000, 10000), (10000, fs / 2 + 1)):
        m_ = (f >= fa) & (f < fb)
        res["contrib"].append((fa, fb, float(100 * e_iir[m_].sum() / e_iir.sum()), float(100 * (e_ana[m_].sum() - e_iir[m_].sum()) / e_iir.sum())))
    ecrire_csv(out / "ponderation_A_iir_analytique_voie0_roulage_2611.csv", ["grandeur", "valeur_dB"],
               [("LAeq temporel (HP 20 Hz + A IIR, dsp.js)", la_temps), ("LAeq DSP x |HP20|^2 x |A IIR|^2", res["la_dsp_iir"]),
                ("LAeq DSP x |HP20|^2 x A analytique", res["la_dsp_analytique"]), ("LAeq DSP x A analytique (sans HP 20 Hz)", res["la_dsp_analytique_sans_hp"]),
                ("ecart du filtre IIR (analytique - IIR)", res["ecart_filtre_dB"]), ("ecart de methode (DSP IIR - temporel)", res["ecart_methode_dB"])],
               [0, 3])
    return res


def reperes_2611(c, out):
    """LAeq en roulage aux 4 positions (26/11), même définition que rediger_rapport (la_ph) : moyenne énergétique
    des LAeq 1 s (HP 20 Hz + A IIR) de debut_roulage à la fin du WAV."""
    s0, s1 = c["ev"]["debut_roulage"], c["au"]["nsec"]
    lignes = []
    for k in range(c["au"]["secA"].shape[1]):
        lignes.append((k, k + 1, c["roles"]["voies"].get(str(k), "?"), float(dp.db(c["au"]["secA"][s0:s1, k].mean(), c["au"]["prefs"][k])),
                       float(dp.db(c["au"]["secA"][:s0, k].mean(), c["au"]["prefs"][k]))))
    ecrire_csv(out / "laeq_roulage_4_positions_2611.csv", ["voie_txt", "micro", "position", "LAeq_roulage_dBA", "LAeq_arret_ralenti_dBA"],
               lignes, [0, 0, 0, 1, 1])
    return dict(s0=s0, s1=s1, lignes=lignes)


def axes_2611(c, out):
    """a_w par axe des deux téléphones du 26/11 sur la plage commune (téléphones et WAV), par la fonction de la
    chaîne (qualite.iso_periode_commune, mêmes valeurs que le rapport du 26/11), décalages audio / téléphone
    recalculés comme dans depouillement.main."""
    tels = []
    for t in c["tels"]:
        role = c["roles"]["telephones"].get(t["modele"], {}).get("role", "?")
        tels.append(dict(t, position=role))
    decs = {}
    for t in tels:
        decs[t["nom_court"]], _ = sync_audio_tel(c["au"]["dixBF"], t)
    t0c = max(t["ac"]["t"][0] + decs[t["nom_court"]] for t in tels)
    t1c = min(min(t["ac"]["t"][-1] + decs[t["nom_court"]] for t in tels), c["au"]["nsec"])
    iso = qualite.iso_periode_commune(tels, decs, t0c, t1c)
    lignes = []
    for i in iso:
        aw, aw2 = i["aw"], i["aw_sans_moins_2hz"]
        lignes.append((i["modele"], i["position"], *aw, i["av"], 100 * (aw[0] ** 2 + aw[1] ** 2) / i["av"] ** 2, *aw2,
                       100 * (1 - (aw2[0] ** 2 + aw2[1] ** 2) / (aw[0] ** 2 + aw[1] ** 2)), 100 * (1 - aw2[2] ** 2 / aw[2] ** 2),
                       i["duree_valide_s"], t0c, t1c))
    ecrire_csv(out / "axes_aw_telephones_plage_commune_2611.csv",
               ["telephone", "position", "a_wx_ms2", "a_wy_ms2", "a_wz_ms2", "a_v_ms2", "part_horizontale_de_av2_pct",
                "a_wx_sans_moins_2Hz_ms2", "a_wy_sans_moins_2Hz_ms2", "a_wz_sans_moins_2Hz_ms2",
                "part_sous_2Hz_horizontal_pct", "part_sous_2Hz_vertical_pct", "duree_valide_s", "debut_wav_s", "fin_wav_s"],
               lignes, [0, 0, 3, 3, 3, 3, 1, 3, 3, 3, 1, 1, 0, 1, 1])
    return dict(lignes=lignes, decs=decs, t0c=t0c, t1c=t1c)


# =====================================================================
# Campagne du 04/12
# =====================================================================
def calc_0412(donnees: Path, cache: Path, recalculer: bool):
    inv = dp.inventaire(donnees, "120307")
    wav, txt = inv["wav"], dp.lire_txt(inv["txt"])
    wav2 = donnees / "audio" / "123205.WAV"
    txt2 = dp.lire_txt(wav2.with_suffix(".TXT"))
    z_acc = next(z for z in inv["zips"] if "célération" in z.name or "celeration" in z.name.lower())
    z_gps = next(z for z in inv["zips"] if "GPS" in z.name)
    fcache = cache / f"0412_{cle_cache(wav, wav2)}.npz"
    if fcache.exists() and not recalculer:
        z = np.load(fcache, allow_pickle=True)
        au, au2, sauts, psd_arret = (z[k].item() for k in ("au", "au2", "sauts", "psd_arret"))
    else:
        print("04/12 : analyse audio 120307 et 123205 (analyser_audio) ...")
        a = dp.analyser_audio(wav, txt, journal=lambda *_: None)
        au = dict(secA=a["sec"]["A"], dixBF=a["dix"]["BF"], prefs=a["prefs"], nsec=a["nsec"], duree_s=a["duree_s"])
        a2 = dp.analyser_audio(wav2, txt2, journal=lambda *_: None)
        au2 = dict(secA=a2["sec"]["A"], prefs=a2["prefs"], nsec=a2["nsec"], duree_s=a2["duree_s"])
        print("04/12 : sauts aux frontières de blocs (sauts_blocs) ...")
        sa = sauts_blocs.sauts(wav)
        sauts = dict(communes_s=sa["communes_s"], duree_s=sa["duree_s"])
        print("04/12 : DSP par seconde des 400 premières secondes (vérification du ralenti) ...")
        psd_arret = passe_stft(wav, txt, voies_psd=[0, 1, 2, 3], fmax_psd=200.0, t_max_s=400)
        psd_arret = dict(freqs=psd_arret["freqs"], psd=psd_arret["psd"])
        np.savez_compressed(fcache, au=np.array(au, dtype=object), au2=np.array(au2, dtype=object),
                            sauts=np.array(sauts, dtype=object), psd_arret=np.array(psd_arret, dtype=object))
    # accéléromètre Huawei, ISO 2631-1 (z vertical), a_w² par seconde (vibrations_gps.par_seconde)
    ph = dp.lire_phyphox(z_acc)
    ac = dp.preparer_accel(ph)
    res = dp.analyser_accel(ac, 2)
    tc, ms = vg.par_seconde(res["pond"], res["fs"], res["tg"])
    # même pondération, contenu sous 2 Hz retiré (part lente : décélération du véhicule, retrait de g par le téléphone)
    pond_hf = np.stack([ponderer_iso_fmin(res["x"][:, k], res["fs"], dp.PAT_WK if k == 2 else dp.PAT_WD, F_COUPURE_LENTE)
                        for k in range(3)], 1)
    _, ms_hf = vg.par_seconde(pond_hf, res["fs"], res["tg"])
    t_acc = ac["t0_abs"] + tc                                    # centres des secondes, horloge Huawei (epoch)
    # recalage WAV 120307 / Huawei, segment par segment (recalage_trajet.main)
    ea, et = rt.env_audio(au["dixBF"]), rt.env_tel(ac)
    t0 = ac["t"][0]
    coup = []
    for cpos in sauts["communes_s"]:
        if not coup or cpos - coup[-1] > 1:
            coup.append(cpos)
    duree = sauts["duree_s"]
    bornes = [0.0] + coup + [duree]
    glob = rt.pic(ea, et, t0, 0, duree, 0.0, 900.0, 300)
    segs = []
    for x, y in zip(bornes[:-1], bornes[1:]):
        p = rt.pic(ea, et, t0, x + 0.2, y - 0.2, glob["decalage_s"], 10.0, min(30.0, 0.8 * (y - x)))
        segs.append(dict(debut_s=x, fin_s=y, decalage_s=p["decalage_s"], r=p["r"]))
    # LAeq 1 s des 4 voies (énergie moyenne des voies), horloge Huawei
    t_son, e_son = [], []
    for s in range(au["nsec"]):
        if any(abs(s + 0.5 - cpos) < 0.5 for cpos in coup):
            continue
        k = min(max(int(np.searchsorted(bornes, s + 0.5) - 1), 0), len(segs) - 1)
        t_son.append(ac["t0_abs"] + s + 0.5 - segs[k]["decalage_s"])
        e_son.append(float(au["secA"][s].mean()))                 # Pa², moyenne énergétique des 4 voies
    trou_txt = (txt2["debut"] - txt["fin"]).total_seconds()
    t_d2 = duree - segs[-1]["decalage_s"] + trou_txt               # recalage_trajet : raccord par les TXT
    for s in range(au2["nsec"]):
        t_son.append(ac["t0_abs"] + t_d2 + s + 0.5)
        e_son.append(float(au2["secA"][s].mean()))
    t_son, e_son = np.array(t_son), np.array(e_son)
    # GPS (vibrations_gps.lire_gps) et recalage GPS / accéléromètre (vibrations_gps.recalage)
    g = vg.lire_gps(z_gps, 180.0)
    rc = vg.recalage(g, ac, [0, 1])
    d_gps = rc["decalage_s"]
    t_gps = g["t0_sys"] + g["t"] + d_gps                          # horloge Huawei (epoch)
    v_kmh = g["v"] * 3.6
    brut = ~g["saut"] & np.isfinite(v_kmh)                        # points bruts (début compris), sauts retirés
    # départ : fin du dernier bloc continu de points à v < 2 km/h avant le premier point gardé
    lent = np.nan_to_num(v_kmh, nan=np.inf) < V_ARRET_KMH
    i_garde0 = int(np.flatnonzero(g["garde"])[0])
    i1 = int(np.flatnonzero(lent[:i_garde0])[-1])
    i0 = i1
    while i0 > 0 and lent[i0 - 1]:
        i0 -= 1
    t_depart = float(t_gps[i1])
    # dérivée de la vitesse lissée sur 3 points (points bruts sans saut)
    tb, vb = t_gps[brut], v_kmh[brut] / 3.6
    vl = np.convolve(vb, np.ones(LISSAGE_V_S) / LISSAGE_V_S, mode="same")
    dvdt = np.gradient(vl, tb)
    dvdt[:1] = dvdt[-1:] = 0
    return dict(ac=ac, res=res, t_acc=t_acc, ms=ms, ms_hf=ms_hf, t_son=t_son, e_son=e_son, segs=segs, coup=coup, g=g, rc=rc,
                t_gps=t_gps, v_kmh=v_kmh, brut=brut, tb=tb, vb_kmh=vb * 3.6, dvdt=dvdt, t_depart=t_depart,
                t_arret0=float(t_gps[i0]), psd_arret=psd_arret, prefs=au["prefs"], trou_txt=trou_txt)


def av_de(ms_sel):
    ms_sel = ms_sel[np.isfinite(ms_sel[:, 0])]
    return (float(np.sqrt(np.sum(np.mean(ms_sel, 0)))), len(ms_sel)) if len(ms_sel) else (float("nan"), 0)


def aw_axes_de(ms_sel):
    """a_w,x, a_w,y, a_w,z (m/s²) : racine de la moyenne de a_w² par axe sur les secondes valides (même calcul que av_de)."""
    ms_sel = ms_sel[np.isfinite(ms_sel[:, 0])]
    return np.sqrt(np.mean(ms_sel, 0)) if len(ms_sel) else np.full(3, np.nan)


def ponderer_iso_fmin(x, fs, p, fmin):
    """dp.ponderer_iso (même FFT par morceau continu) avec mise à zéro sous fmin : sépare la part de a_w
    due au contenu lent (dont la décélération du véhicule) de celle des vibrations au-dessus de fmin.
    Même méthode que qualite.iso_periode_commune (aw_sans_moins_2hz)."""
    out = np.full_like(x, np.nan)
    for a, b in dp.segments_valides(x):
        seg = x[a:b] - np.mean(x[a:b])
        m = dp.pow2_au(len(seg) + math.ceil(20 * fs))
        X = np.fft.rfft(seg, m)
        fr = np.fft.rfftfreq(m, 1 / fs)
        X *= dp.reponse_iso(np.maximum(fr, 1e-9), p) * (fr >= fmin)
        out[a:b] = np.fft.irfft(X, m)[: b - a]
    return out


def fig_2(c, out):
    t_acc, ms = c["t_acc"], c["ms"]
    # vitesse et dérivée au point GPS brut le plus proche (<= 1,5 s)
    j = np.clip(np.searchsorted(c["tb"], t_acc), 1, len(c["tb"]) - 1)
    j = np.where(np.abs(c["tb"][j - 1] - t_acc) < np.abs(c["tb"][j] - t_acc), j - 1, j)
    proche = np.abs(c["tb"][j] - t_acc) <= 1.5
    v, dv = c["vb_kmh"][j], c["dvdt"][j]
    arret = t_acc <= c["t_depart"]
    apres = (t_acc > c["t_depart"]) & proche
    forte = apres & (np.abs(dv) > SEUIL_DVDT)
    route = apres & ~forte & (v < V_AUTOROUTE_KMH)
    auto = apres & ~forte & (v >= V_AUTOROUTE_KMH)
    lignes = []
    for nom, m, crit in (("arret_avant_depart", arret, f"du START du Huawei ({heure(c['ac']['t0_abs'])}) au départ ({heure(c['t_depart'])}), "
                          f"vitesse GPS < {V_ARRET_KMH:g} km/h"),
                         ("route_moins_de_90", route, f"après le départ, v < {V_AUTOROUTE_KMH:g} km/h et |dv/dt| <= {SEUIL_DVDT:g} m/s²"),
                         ("autoroute_90_et_plus", auto, f"après le départ, v >= {V_AUTOROUTE_KMH:g} km/h et |dv/dt| <= {SEUIL_DVDT:g} m/s²"),
                         ("freinage_ou_acceleration_forte", forte, f"après le départ, |dv/dt| > {SEUIL_DVDT:g} m/s² (vitesse GPS lissée sur 3 s)")):
        a, n = av_de(ms[m])
        aw = aw_axes_de(ms[m])
        ok = np.isfinite(ms[:, 0]) & np.isfinite(c["ms_hf"][:, 0])
        aw_hf = aw_axes_de(c["ms_hf"][m & ok])
        aw_m = aw_axes_de(ms[m & ok])                             # mêmes secondes que aw_hf
        part_h = float(100 * (aw[0] ** 2 + aw[1] ** 2) / a ** 2)
        part_lente_h = float(100 * (1 - (aw_hf[0] ** 2 + aw_hf[1] ** 2) / (aw_m[0] ** 2 + aw_m[1] ** 2)))
        part_lente_z = float(100 * (1 - aw_hf[2] ** 2 / aw_m[2] ** 2))
        lignes.append((nom, a, n, crit, *aw, part_h, *aw_hf, part_lente_h, part_lente_z))
    ecrire_csv(out / "fig2_av_par_situation_0412.csv",
               ["situation", "a_v_ms2", "duree_s", "critere", "a_wx_ms2", "a_wy_ms2", "a_wz_ms2", "part_horizontale_de_av2_pct",
                "a_wx_sans_moins_2Hz_ms2", "a_wy_sans_moins_2Hz_ms2", "a_wz_sans_moins_2Hz_ms2",
                "part_sous_2Hz_horizontal_pct", "part_sous_2Hz_vertical_pct"],
               lignes, [0, 3, 0, 0, 3, 3, 3, 1, 3, 3, 3, 1, 1])
    fig, ax = figure(f"Les freinages et accélérations fortes secouent le plus : a_v = {lignes[3][1]:.2f} m/s², contre {lignes[2][1]:.2f} sur autoroute "
                     f"et {lignes[0][1]:.2f} à l'arrêt (04/12)")
    x = np.arange(4)
    ax.bar(x, [l[1] for l in lignes], color=[GRIS, GRIS, GRIS, ACCENT])
    ax.set_xticks(x, ["arrêt avant départ", "route < 90 km/h", "autoroute ≥ 90 km/h", "freinage ou accél. forte"])
    ax.set_ylabel("a_v ISO 2631-1 (m/s²)")
    for xi, l in zip(x, lignes):
        ax.annotate(f"{l[1]:.2f} m/s²\n{l[2]} s", (xi, l[1]), ha="center", va="bottom", fontsize=8)
    ax.set_ylim(0, max(l[1] for l in lignes) * 1.25)
    fig.tight_layout()
    fig.savefig(out / "fig2_av_par_situation_0412.png")
    plt.close(fig)
    # sensibilité : points GPS (bruts sans sauts / gardés par vibrations_gps) et lissage de la vitesse
    g = c["g"]
    variantes = []
    for nom_pts, masque in (("bruts sans sauts", c["brut"]), ("gardés (plage commune)", g["garde"])):
        for lis in (1, 3, 5):
            tb = c["t_gps"][masque]
            vb = g["v"][masque]
            vl = np.convolve(vb, np.ones(lis) / lis, mode="same") if lis > 1 else vb
            d_ = np.gradient(vl, tb)
            jj = np.clip(np.searchsorted(tb, t_acc), 1, len(tb) - 1)
            jj = np.where(np.abs(tb[jj - 1] - t_acc) < np.abs(tb[jj] - t_acc), jj - 1, jj)
            ok = (np.abs(tb[jj] - t_acc) <= 1.5) & (t_acc > c["t_depart"])
            fo = ok & (np.abs(d_[jj]) > SEUIL_DVDT)
            a1, n1 = av_de(ms[fo])
            a2, n2 = av_de(ms[ok & ~fo & (vb[jj] * 3.6 >= V_AUTOROUTE_KMH)])
            variantes.append((nom_pts, lis, a1, n1, a2, n2))
    # d'où vient la hausse de a_v² entre l'autoroute et « freinage ou accélération forte » : part de chaque axe
    au_, fo_ = lignes[2], lignes[3]
    d_av2 = fo_[1] ** 2 - au_[1] ** 2
    hausse = dict(d_av2=d_av2, axes=[float(100 * (fo_[4 + k] ** 2 - au_[4 + k] ** 2) / d_av2) for k in range(3)],
                  axes_hf=[float(100 * (fo_[8 + k] ** 2 - au_[8 + k] ** 2) / d_av2) for k in range(3)])
    return dict(lignes=lignes, variantes=variantes, hausse=hausse,
                non_classees=int(((t_acc > c["t_depart"]) & ~proche & np.isfinite(ms[:, 0])).sum()))


def fig_5(c, out):
    t0 = c["ac"]["t0_abs"] + c["res"]["tg"][0]
    t_fin = c["ac"]["t0_abs"] + c["res"]["tg"][-1]
    nb = int((t_fin - t0) // 10)
    lignes = []
    for k in range(nb):
        a, b = t0 + 10 * k, t0 + 10 * (k + 1)
        mv = (c["tb"] >= a) & (c["tb"] < b)
        v = float(np.mean(c["vb_kmh"][mv])) if mv.sum() >= 5 else float("nan")
        ms_ = (c["t_son"] >= a) & (c["t_son"] < b)
        la = float(dp.db(np.mean(c["e_son"][ms_]), dp.PREF)) if ms_.sum() >= 5 else float("nan")
        ma = (c["t_acc"] >= a) & (c["t_acc"] < b)
        sel = c["ms"][ma]
        sel = sel[np.isfinite(sel[:, 0])]
        av = float(np.sqrt(np.sum(np.mean(sel, 0)))) if len(sel) >= 5 else float("nan")
        lignes.append((10 * k + 5, heure(a + 5), v, la, av))
    ecrire_csv(out / "fig5_trajet_pas10s_0412.csv", ["t_depuis_debut_s", "heure_huawei", "vitesse_GPS_kmh", "LAeq_4voies_dBA", "a_v_10s_ms2"],
               lignes, [0, 0, 1, 1, 3])
    T = np.array([l[0] for l in lignes]) / 60
    V, L, A = (np.array([l[k] for l in lignes]) for k in (2, 3, 4))
    arret = T * 60 <= c["t_depart"] - t0
    fig, axs = plt.subplots(3, 1, figsize=(11, 7), dpi=120, sharex=True)
    fig.suptitle(f"Le bruit suit la vitesse ({moy_energie_db(L[arret]):.0f} dB(A) à l'arrêt, {moy_energie_db(L[V >= 90]):.0f} dB(A) à 90 km/h et plus) ; "
                 f"les vibrations culminent au freinage (04/12, pas de 10 s)", x=0.01, ha="left", fontsize=10.5)
    for ax, y, lab in zip(axs, (V, L, A), ("vitesse GPS (km/h)", "LAeq 4 voies (dB(A))", "a_v sur 10 s (m/s²)")):
        ax.plot(T, y, color=ACCENT, lw=1.4)
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3)
    axs[-1].set_xlabel(f"temps depuis le début ({heure(t0)}, heure Huawei) (min)")
    fig.tight_layout()
    fig.savefig(out / "fig5_trajet_pas10s_0412.png")
    plt.close(fig)
    return dict(t0=t0, n=len(lignes), L_arret=moy_energie_db(L[arret]), L_arret_med=float(np.nanmedian(L[arret])), L_90=moy_energie_db(L[V >= 90]),
                av_arret_10s=float(np.sqrt(np.nanmean(A[arret] ** 2))))


TRAJET_S = "trajet_par_seconde_these.csv"     # contient des positions GPS : jamais publié (voir publier)
NON_PUBLIES = {TRAJET_S}


def trajet_par_seconde(c, out, F6):
    """Trajectoire par seconde du 04/12, horloge Huawei : source unique des valeurs incrustées dans l'hyperlapse
    (outils/video). Mêmes données et même recalage que la figure 5 (WAV 120307 recalé segment par segment,
    123205 raccordé par les TXT, GPS recalé par vibrations_gps.recalage) ; secondes sur la grille de la figure 5
    (seconde k = [t0 + k, t0 + k + 1), t0 = 1er temps de l'accéléromètre), si bien qu'un pas de 10 s de la
    figure 5 = 10 lignes. Pour retrouver exactement une moyenne sur plusieurs secondes :
      vitesse = moyenne des vitesses pondérée par n_points_GPS ; LAeq = 10·log10 de la moyenne de 10^(L/10)
      pondérée par n_secondes_son ; a_v = racine de la moyenne de a_v_1s² (n_secondes_accel = 1).
    Positions : points GPS bruts sans les sauts, interpolés au centre de la seconde s'il y a un point à 1,5 s au plus.
    Ce fichier contient des positions GPS : il reste dans analyse/ et n'est jamais copié dans resultats_figures/."""
    t0 = c["ac"]["t0_abs"] + c["res"]["tg"][0]
    t_fin = c["ac"]["t0_abs"] + c["res"]["tg"][-1]
    n = int((t_fin - t0) // 1)
    rang = lambda t: np.floor(np.asarray(t) - t0).astype(int)  # noqa: E731
    g = c["g"]
    tb, vb = c["tb"], c["vb_kmh"]
    lat_b, lon_b, hacc_b = g["lat"][c["brut"]], g["lon"][c["brut"]], g["hacc"][c["brut"]]
    kv, ks, ka = rang(tb), rang(c["t_son"]), rang(c["t_acc"])
    s_v = np.bincount(kv[(kv >= 0) & (kv < n)], vb[(kv >= 0) & (kv < n)], minlength=n)
    n_v = np.bincount(kv[(kv >= 0) & (kv < n)], minlength=n)
    ok_s = (ks >= 0) & (ks < n)
    s_e = np.bincount(ks[ok_s], c["e_son"][ok_s], minlength=n)
    n_s = np.bincount(ks[ok_s], minlength=n)
    av2 = np.sum(c["ms"], 1)                                           # a_v(1 s)² (NaN si seconde invalide)
    ok_a = (ka >= 0) & (ka < n) & np.isfinite(av2)
    s_a = np.bincount(ka[ok_a], av2[ok_a], minlength=n)
    n_a = np.bincount(ka[ok_a], minlength=n)
    tc = t0 + np.arange(n) + 0.5
    j = np.clip(np.searchsorted(tb, tc), 1, len(tb) - 1)
    proche = np.minimum(np.abs(tb[j - 1] - tc), np.abs(tb[j] - tc)) <= 1.5
    lat = np.where(proche, np.interp(tc, tb, lat_b), np.nan)
    lon = np.where(proche, np.interp(tc, tb, lon_b), np.nan)
    hacc = np.where(proche, np.interp(tc, tb, hacc_b), np.nan)
    k_fr = int(rang(F6["t_freinage_epoch"]))
    lignes = []
    with np.errstate(invalid="ignore", divide="ignore"):
        v = np.where(n_v > 0, s_v / np.maximum(n_v, 1), np.nan)
        la = np.where(n_s > 0, dp.db(s_e / np.maximum(n_s, 1), dp.PREF), np.nan)
        av = np.where(n_a > 0, np.sqrt(s_a / np.maximum(n_a, 1)), np.nan)
    for k in range(n):
        lignes.append((k + 0.5, datetime.fromtimestamp(tc[k]).strftime("%H:%M:%S.%f")[:10], float(tc[k]), float(v[k]), int(n_v[k]),
                       float(la[k]), int(n_s[k]), float(av[k]), int(n_a[k]),
                       int(c["t_arret0"] <= tc[k] <= c["t_depart"]), int(k == k_fr),
                       float(lat[k]), float(lon[k]), float(hacc[k])))
    ecrire_csv(out / TRAJET_S, ["t_depuis_debut_s", "heure_huawei", "t_huawei_epoch_s", "vitesse_GPS_kmh", "n_points_GPS",
                                "LAeq_4voies_1s_dBA", "n_secondes_son", "a_v_1s_ms2", "n_secondes_accel",
                                "arret_avant_depart", "plus_fort_freinage", "latitude", "longitude", "precision_horizontale_m"],
               lignes, [1, 0, 3, 2, 0, 3, 0, 4, 0, 0, 0, 7, 7, 1])
    fin_son = float(c["t_son"].max() + 0.5)
    return dict(fichier=str(out / TRAJET_S), n=n, t0=heure(t0), fin_son=heure(fin_son), fin_son_epoch=fin_son,
                debut_arret=heure(c["t_arret0"]), depart=heure(c["t_depart"]), freinage=heure(F6["t_freinage_epoch"]),
                secondes_sans_son=int((n_s == 0).sum()), secondes_deux_son=int((n_s > 1).sum()))


def fig_6(c, out):
    g = c["g"]
    gk = g["garde"]
    t_gk, v_gk = c["t_gps"][gk], g["v"][gk] * 3.6
    deb = max(t_gk[0], c["t_son"].min(), c["t_acc"].min())
    fin = min(t_gk[-1], c["t_son"].max(), c["t_acc"].max())
    # instant de la plus forte décélération (points gardés, vitesse lissée sur 3 s : vibrations_gps / chaîne)
    vl = np.convolve(g["v"][gk], np.ones(3) / 3, mode="same")
    dv = np.gradient(vl, t_gk)
    dv[:2] = dv[-2:] = 0
    i_fr = int(np.argmin(dv))
    t_fr = float(t_gk[i_fr])
    lignes = []
    m = 0
    while deb + 60 * (m + 1) <= fin + 30:
        a, b = deb + 60 * m, min(deb + 60 * (m + 1), fin)
        mv = (t_gk >= a) & (t_gk < b)
        ms_ = (c["t_son"] >= a) & (c["t_son"] < b)
        ma = (c["t_acc"] >= a) & (c["t_acc"] < b)
        sel = c["ms"][ma]
        sel = sel[np.isfinite(sel[:, 0])]
        if mv.sum() >= VALIDE_MIN and ms_.sum() >= VALIDE_MIN and len(sel) >= VALIDE_MIN:
            lignes.append((m + 1, heure(a), float(np.mean(v_gk[mv])), float(dp.db(np.mean(c["e_son"][ms_]), dp.PREF)),
                           float(np.sqrt(np.sum(np.mean(sel, 0)))), int(a <= t_fr < b), int(min(mv.sum(), ms_.sum(), len(sel)))))
        m += 1
    ecrire_csv(out / "fig6_par_minute_0412.csv", ["minute", "heure_debut_huawei", "vitesse_kmh", "LAeq_4voies_dBA", "a_v_ms2", "freinage", "secondes_valides"],
               lignes, [0, 0, 1, 1, 3, 0, 0])
    V, L, A = (np.array([l[k] for l in lignes]) for k in (2, 3, 4))
    F = np.array([l[5] for l in lignes]).astype(bool)
    r = lambda x, y: float(np.corrcoef(x, y)[0, 1])  # noqa: E731
    pente = float(np.polyfit(V, L, 1)[0] * 10)
    rr = dict(r_LAeq_vitesse=r(L, V), pente_dBA_par_10kmh=pente, r_av_vitesse=r(A, V), r_av_vitesse_sans_freinage=r(A[~F], V[~F]),
              r_av_LAeq=r(A, L), n_minutes=len(lignes), debut=heure(deb), fin=heure(fin), t_freinage=heure(t_fr), t_freinage_epoch=t_fr,
              v_avant=float(np.max(v_gk[max(0, i_fr - 15):i_fr + 1])), v_apres=float(np.min(v_gk[i_fr:i_fr + 15])),
              decel_max=float(-dv[i_fr]))
    with open(out / "fig6_coefficients_r_0412.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["grandeur", "valeur", "unite"])
        for k, u in (("r_LAeq_vitesse", "sans unité"), ("pente_dBA_par_10kmh", "dB(A) par 10 km/h"), ("r_av_vitesse", "sans unité"),
                     ("r_av_vitesse_sans_freinage", "sans unité"), ("r_av_LAeq", "sans unité"), ("n_minutes", "minutes")):
            w.writerow([k, f"{rr[k]:.3f}" if isinstance(rr[k], float) else rr[k], u])
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.4), dpi=120)
    fig.suptitle(f"Par minute (04/12, {len(lignes)} min) : le bruit suit la vitesse (r = {rr['r_LAeq_vitesse']:.2f}), "
                 f"pas les vibrations (r = {rr['r_av_vitesse']:.2f} ; {rr['r_av_vitesse_sans_freinage']:.2f} sans la minute du freinage)",
                 x=0.01, ha="left", fontsize=10.5)
    for ax, y, lab in ((axs[0], L, "LAeq 4 voies (dB(A))"), (axs[1], A, "a_v (m/s²)")):
        ax.scatter(V[~F], y[~F], color=GRIS, s=22, label="minutes")
        ax.scatter(V[F], y[F], color=ACCENT, s=40, label="minute du freinage")
        ax.set_xlabel("vitesse GPS moyenne (km/h)")
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3)
    axs[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "fig6_par_minute_0412.png")
    plt.close(fig)
    return rr


def pic_freinage_axes(c, F2, F6, demi_s=5.0):
    """a_w par axe sur les secondes à ±demi_s de la plus forte décélération (figure 6), comparé à l'autoroute ;
    gain de Wd et Wk aux basses fréquences (une décélération de quelques secondes est sous 0,5 Hz)."""
    t_fr = F6["t_freinage_epoch"]
    m = np.abs(c["t_acc"] - t_fr) <= demi_s
    a, n = av_de(c["ms"][m])
    aw = aw_axes_de(c["ms"][m])
    aw_hf = aw_axes_de(c["ms_hf"][m])
    au_ = F2["lignes"][2]
    d_av2 = a ** 2 - au_[1] ** 2
    gains = {f: (float(20 * np.log10(abs(dp.reponse_iso(np.array([f]), dp.PAT_WD)[0]))),
                 float(20 * np.log10(abs(dp.reponse_iso(np.array([f]), dp.PAT_WK)[0])))) for f in (0.1, 0.2, 0.5, 1.0, 2.0, 8.0)}
    return dict(t=heure(t_fr), demi_s=demi_s, av=a, n=n, aw=aw.tolist(), aw_hf=aw_hf.tolist(),
                part_h=float(100 * (aw[0] ** 2 + aw[1] ** 2) / a ** 2),
                hausse_axes=[float(100 * (aw[k] ** 2 - au_[4 + k] ** 2) / d_av2) for k in range(3)],
                part_lente_h=float(100 * (1 - (aw_hf[0] ** 2 + aw_hf[1] ** 2) / (aw[0] ** 2 + aw[1] ** 2))), gains=gains)


def verif_ralenti(c, c26, out):
    """Raie de ralenti (18-40 Hz) avant le départ du 04/12, dans le son et dans l'accélération,
    comparée au ralenti du 26/11 (même critère que qualite.evenements : émergence > 20 dB)."""
    pa = c["psd_arret"]
    f = pa["freqs"]
    # secondes du WAV avant le départ (1er segment : t_huawei = t0_abs + s + 0,5 - décalage)
    d0 = c["segs"][0]["decalage_s"]
    s_dep = int(c["t_depart"] - c["ac"]["t0_abs"] + d0)
    n = min(s_dep, pa["psd"].shape[0])
    m = (f >= 18) & (f <= 40)
    res_son = []
    for j in range(4):
        Lb = 10 * np.log10(pa["psd"][:n, j][:, m] / dp.PREF ** 2)
        emer = Lb.max(1) - np.median(Lb, 1)
        res_son.append(dict(voie=j, pct_s_emergence_20dB=float(100 * np.mean(emer > 20)), emergence_mediane_dB=float(np.median(emer)),
                            f_pic_median_Hz=float(np.median(f[m][np.argmax(Lb, 1)]))))
    Lm = 10 * np.log10(pa["psd"][:n].mean(0) / dp.PREF ** 2)          # DSP moyenne de l'arrêt, par voie
    # chronologie par 30 s : part des secondes où la raie émerge de plus de 20 dB (voie 2) et LAeq 30 s (4 voies)
    L2 = 10 * np.log10(pa["psd"][:n, 2][:, m] / dp.PREF ** 2)
    em2 = L2.max(1) - np.median(L2, 1)
    t_w0 = c["ac"]["t0_abs"] - d0
    chrono = []
    for k in range(0, n, 30):
        sel = (c["t_son"] >= t_w0 + k) & (c["t_son"] < t_w0 + min(k + 30, n))
        chrono.append((heure(t_w0 + k), float(100 * np.mean(em2[k:k + 30] > 20)), float(dp.db(np.mean(c["e_son"][sel]), dp.PREF))))
    arr = c["t_son"] <= c["t_depart"]
    la1_arret = dp.db(c["e_son"][arr], dp.PREF)
    la_arret_med = float(np.median(la1_arret))
    la_arret = float(dp.db(np.mean(c["e_son"][c["t_son"] <= c["t_depart"]]), dp.PREF))
    # 26/11 : même critère sur la voie 2 pendant le ralenti (référence moteur tournant)
    ps = c26["ps"]
    m26 = (ps["freqs"] >= 18) & (ps["freqs"] <= 40)
    r26 = c26["ev"]["debut_roulage"]
    Lb26 = 10 * np.log10(ps["psd"][:r26, 1][:, m26] / dp.PREF ** 2)
    emer26 = Lb26.max(1) - np.median(Lb26, 1)
    # accélération : DSP de Welch (nperseg 1024) de l'axe z et de la somme, avant le départ et en roulage
    ac, res = c["ac"], c["res"]
    tg_abs = ac["t0_abs"] + res["tg"]
    x = res["x"]
    fs = res["fs"]

    def dsp(msk, axes=(0, 1, 2)):
        out_ = None
        for k in axes:
            xx = x[msk, k].copy()
            fw, pw, nseg = dp.welch_trous(xx, fs, 1024)
            out_ = pw if out_ is None else out_ + pw
        return fw, out_

    fa, pa_z = dsp(tg_abs <= c["t_depart"], (2,))
    _, pr_z = dsp((tg_abs > c["t_depart"] + 120), (2,))
    ma = (fa >= 18) & (fa <= 40)
    em_acc = float(10 * np.log10(pa_z[ma].max() / np.median(pa_z[ma])))
    f_acc = float(fa[ma][np.argmax(pa_z[ma])])
    # 26/11 : accélération z pendant le ralenti (référence moteur tournant) et en roulage, téléphone recalé sur le son
    ref26 = []
    for tel in c26["tels"]:
        dec, r = sync_audio_tel(c26["au"]["dixBF"], tel)
        t_a, t_b = max(0.0 - dec, tel["ac"]["t"][0]), r26 - dec
        if t_b - t_a < 15:
            ref26.append(dict(tel=tel["nom_court"], decalage_s=dec, r=r, duree_ralenti_s=max(0.0, t_b - t_a)))
            continue
        f1, p1, n1, d1 = dsp_z_fenetre(tel["ac"], t_a, t_b)
        f2, p2, n2, d2 = dsp_z_fenetre(tel["ac"], r26 - dec + 60, tel["ac"]["t"][-1])
        e1, fp1 = emergence_18_40(f1, p1)
        e2, fp2 = emergence_18_40(f2, p2)
        ref26.append(dict(tel=tel["nom_court"], decalage_s=dec, r=r, duree_ralenti_s=d1, emergence_ralenti_dB=e1, f_pic_ralenti=fp1,
                          emergence_roulage_dB=e2, f_pic_roulage=fp2, f=f1, p_ralenti=p1, p_roulage=p2))
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.2), dpi=120)
    fig.suptitle(f"04/12 avant le départ : LAeq {la_arret:.0f} dB(A) ; raie 18-40 Hz émergeant de plus de 20 dB dans "
                 f"{max(r['pct_s_emergence_20dB'] for r in res_son):.0f} % des secondes au plus (26/11 au ralenti : {100 * np.mean(emer26 > 20):.0f} %)",
                 x=0.01, ha="left", fontsize=10.5)
    for j in range(4):
        axs[0].semilogx(f, Lm[j], color=ACCENT if j == 2 else GRIS, lw=1.6 if j == 2 else 0.9, label=f"voie {j}")
    axs[0].axvspan(18, 40, color=GRIS, alpha=0.15)
    axs[0].set_xlim(10, 200)
    axs[0].set_xlabel("fréquence (Hz)")
    axs[0].set_ylabel("DSP (dB réf. 20 µPa²/Hz)")
    axs[0].legend(fontsize=7)
    axs[0].grid(alpha=0.3, which="both")
    axs[1].semilogy(fa, pa_z, color=ACCENT, lw=1.4, label="avant le départ")
    axs[1].semilogy(fa, pr_z, color=GRIS, lw=1.0, label="en roulage")
    axs[1].axvspan(18, 40, color=GRIS, alpha=0.15)
    axs[1].set_xlim(0, 50)
    axs[1].set_xlabel("fréquence (Hz)")
    axs[1].set_ylabel("DSP accélération z ((m/s²)²/Hz)")
    axs[1].legend(fontsize=7)
    axs[1].grid(alpha=0.3, which="both")
    axs[1].set_title("04/12, Huawei", fontsize=9)
    ref = next((r for r in ref26 if "p_ralenti" in r), None)
    if ref:
        axs[2].semilogy(ref["f"], ref["p_ralenti"], color=ACCENT, lw=1.4, label="ralenti moteur (avant roulage)")
        axs[2].semilogy(ref["f"], ref["p_roulage"], color=GRIS, lw=1.0, label="en roulage")
        axs[2].axvspan(18, 40, color=GRIS, alpha=0.15)
        axs[2].set_xlim(0, 50)
        axs[2].set_xlabel("fréquence (Hz)")
        axs[2].set_ylabel("DSP accélération z ((m/s²)²/Hz)")
        axs[2].set_title(f"26/11, {ref['tel']} (référence moteur au ralenti)", fontsize=9)
        axs[2].legend(fontsize=7)
        axs[2].grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(out / "verification_ralenti_0412.png")
    plt.close(fig)
    # a_v avant le départ par minute (même calcul que fig. 2)
    arret = c["t_acc"] <= c["t_depart"]
    t_a = c["t_acc"][arret]
    mins = []
    for k in range(int((t_a[-1] - t_a[0]) // 60) + 1):
        mm = arret & (c["t_acc"] >= t_a[0] + 60 * k) & (c["t_acc"] < t_a[0] + 60 * (k + 1))
        a_, n_ = av_de(c["ms"][mm])
        if n_ >= VALIDE_MIN:
            mins.append((heure(t_a[0] + 60 * k), a_, n_))
    # contribution des axes et de la bande < 2 Hz avant le départ
    sel = c["ms"][arret]
    sel = sel[np.isfinite(sel[:, 0])]
    aw = np.sqrt(np.mean(sel, 0))
    ref26 = [{k: v for k, v in r.items() if k not in ("f", "p_ralenti", "p_roulage")} for r in ref26]
    return dict(ref26=ref26, son=res_son, la_arret=la_arret, la_arret_mediane=la_arret_med, chrono=chrono, pct26=float(100 * np.mean(emer26 > 20)), f26=c26["ev"]["f_ralenti_mediane"],
                em_acc_dB=em_acc, f_acc=f_acc, minutes=mins, aw_axes=aw.tolist(), n_wav_s=n,
                rms_z_brut_arret=float(np.sqrt(np.nanmean((x[tg_abs <= c["t_depart"], 2] - np.nanmean(x[tg_abs <= c["t_depart"], 2])) ** 2))))


# =====================================================================
# LISEZMOI et comparaison
# =====================================================================
def ecart_pct(doc, val):
    return float("nan") if doc == 0 else 100 * (val - doc) / abs(doc)


def ecrire_lisezmoi(out, R, comp):
    A, B, F2, F3, F4, F5, F6, VR, C26, C04 = (R[k] for k in ("A", "B", "2", "3", "4", "5", "6", "VR", "c26", "c04"))
    o = []
    w = o.append
    w("# Données des figures de thèse (`analyse/figures_these/`)\n")
    w(f"Produit le {datetime.now():%d/%m/%Y %H:%M} par `outils/depouillement/figures_these.py` (une commande, depuis la racine du dépôt) :\n")
    w("```\nanalyse/.venv/Scripts/python.exe outils/depouillement/figures_these.py\n```\n")
    w("Données lues dans `Data/2026-11-26_ambulance` et `Data/2026-12-04` (jamais modifiées). Les calculs longs "
      "(audio) sont mis en cache dans `cache/` ; `--recalculer` les refait. CSV : séparateur virgule, point décimal, "
      "unités dans les noms de colonnes ; une cellule vide = valeur indisponible. PNG : figures de contrôle, pas de mise en page finale.\n")
    w("Les CSV et ce LISEZMOI sont recopiés, à chaque exécution, dans `outils/depouillement/resultats_figures/` (versionné, lisible sur "
      "GitHub), après un contrôle automatique : aucun fichier publié ne contient de position GPS. Les PNG et le cache restent dans "
      "`analyse/figures_these/` (non versionné).\n")
    w("**Conventions** : celles de `depouillement.py` (= `dsp.js`, `patient.js`). Pression = int16/32768 × 20 µPa × 10^(SPL/20) "
      "(calibration du TXT). Spectres : Welch, Hann 32 768 points, 50 %, signal non filtré, **correction de la courbe typique du "
      f"micro MP23ABS1 appliquée** (de {A['corr_min']:+.1f} dB à 20 Hz à {A['corr_max']:+.1f} dB à 10 kHz, interpolée en log f). "
      "Niveaux intégrés (LAeq, LAF) : passe-haut 20 Hz puis pondération A IIR. Tiers d'octave : somme des raies entre fc·2^(±1/6) ; "
      "pondération A des bandes par la formule analytique (comme `tiers_A`). Vibrations : ISO 2631-1, Wk (z vertical), Wd (x, y), "
      "k = 1 ; a_v = √(Σ axes de la moyenne de a_w² sur la période). **Toute moyenne de voies ou de secondes est énergétique.**\n")

    w("## Définitions retenues\n")
    w(f"- **Roulage (26/11)** : définition de la chaîne (`qualite.evenements`, rapport du 10/12) : du début du roulage = fin du premier "
      f"épisode de ralenti (raie de 18 à 40 Hz de la voie 2 émergeant de plus de 20 dB, ≥ 10 s) à la fin du WAV. Ici : seconde "
      f"{A['s0']} à {A['s1']} du WAV 103711, soit **{A['duree_s']} s = {A['duree_s'] / 60:.1f} min** (document du 20/12 : « 19 min de roulage »). "
      f"Raie de ralenti médiane : {C26['ev']['f_ralenti_mediane']:.2f} Hz.\n")
    w(f"- **Dépassements LAF > {SEUIL_LAF_DBA:g} dB(A)** (voie 0) : LAF calculé échantillon par échantillon (passe-haut 20 Hz, A IIR, Fast "
      f"0,125 s) ; un événement = une période au-dessus du seuil ; deux périodes séparées de moins de {SEP_EVT_S:g} s sont fusionnées ; "
      "un événement compte s'il commence pendant le roulage.\n")
    w(f"- **Départ (04/12)** : fin du dernier bloc continu de points GPS à v < {V_ARRET_KMH:g} km/h avant le premier point gardé par "
      f"`vibrations_gps` (définition de `hyperlapse_30s.py`) : {heure(C04['t_arret0'])} → {heure(C04['t_depart'])} (heure Huawei). "
      "« Arrêt avant départ » = du START du Huawei au départ (le GPS n'a pas de position avant 11:07:48 ; le véhicule est supposé immobile avant).\n")
    w(f"- **Freinage ou accélération forte (04/12)** : |dv/dt| > {SEUIL_DVDT:g} m/s² (seuil du document du 20/12, figure 4), dv/dt = dérivée "
      f"de la vitesse GPS (points bruts sans les sauts, 1 Hz) lissée sur {LISSAGE_V_S} points. Chaque seconde d'accélération prend la vitesse "
      f"du point GPS le plus proche (à 1,5 s au plus). Route / autoroute : seuil de {V_AUTOROUTE_KMH:g} km/h. Secondes après le départ sans "
      f"point GPS à 1,5 s : {F2['non_classees']} (non classées).\n")
    w(f"- **Horloges (04/12)** : t_Huawei = t_GPS + {C04['rc']['decalage_s']:.1f} s (recalage `vibrations_gps.recalage`, R² = {C04['rc']['r2']:.2f}) ; "
      "WAV 120307 recalé sur le Huawei segment par segment entre les blocs perdus (`recalage_trajet`) : "
      + ", ".join(f"{s['decalage_s']:+.2f} s (r = {s['r']:.2f})" for s in C04["segs"])
      + f" ; 123205 raccordé par les TXT (trou de {C04['trou_txt']:.2f} s).\n")
    w("- **Plage commune (04/12, figure 6)** : intersection du son (120307 + 123205), des points GPS gardés par `vibrations_gps` (180 "
      f"premières secondes et sauts exclus) et de l'accéléromètre : {F6['debut']} → {F6['fin']}. Minutes consécutives depuis le début ; "
      f"minute gardée si au moins {VALIDE_MIN} s valides pour chaque grandeur. Minute du freinage = celle qui contient la plus forte "
      f"décélération (vitesse GPS gardée lissée sur 3 s, comme `hyperlapse.freinage`) : {F6['t_freinage']}, {F6['decel_max']:.1f} m/s², "
      f"de {F6['v_avant']:.0f} à {F6['v_apres']:.0f} km/h (extrêmes à ±15 s).\n")
    w("- **Figure 5** : pas de 10 s depuis le START du Huawei ; vitesse = moyenne des points GPS bruts (sans sauts) du pas ; LAeq = moyenne "
      "énergétique des 4 voies et des secondes du pas ; a_v sur les secondes du pas ; valeur vide si moins de 5 s valides. Les rôles des "
      "4 voies du 04/12 ne sont pas renseignés : « 4 voies » = les 4 micros, quelle que soit leur position.\n")
    TS = R["TS"]
    w(f"- **Trajectoire par seconde (04/12)** : `{TRAJET_S}`, {TS['n']} secondes depuis {TS['t0']} (grille de la figure 5 : un pas de "
      "10 s = 10 lignes), vitesse GPS, LAeq 1 s des 4 voies, a_v 1 s, repères de l'arrêt et du plus fort freinage, positions GPS. "
      "Source unique des valeurs affichées par l'hyperlapse (`outils/video/`). **Il contient des positions : il reste dans "
      "`analyse/figures_these/` et n'est jamais copié dans `resultats_figures/`** (exclu de la publication ; le contrôle des positions "
      "vérifie à chaque exécution qu'il les détecte bien dans ce fichier).\n")

    PA, RP = R["PA"], R["RP"]
    w("## Repères (chiffres de la thèse réunis ici)\n")
    w(f"Roulage du 26/11 = secondes {RP['s0']} à {RP['s1']} du WAV 103711 ({(RP['s1'] - RP['s0']) / 60:.1f} min, définition au § « Définitions retenues »). "
      "Niveaux : HP 20 Hz + pondération A IIR de `dsp.js`, moyenne énergétique des secondes, sans correction micro (comme l'analyseur).\n")
    w(f"- **Part du roulage du 26/11 au-dessus de 60 dB(A) à la tête** (voie 0, LAeq 1 s) : **{B['au_dessus'][60]:.1f} %** du temps "
      f"(au-dessus de 45 dB(A) : {B['au_dessus'][45]:.1f} % ; de 65 dB(A) : {B['au_dessus'][65]:.1f} %).")
    w("- **LAeq en roulage aux 4 positions (26/11)** :\n")
    w("| voie du TXT | micro | position | LAeq roulage (dB(A)) | LAeq arrêt, moteur au ralenti (dB(A)) |\n|---|---|---|---|---|")
    for l in RP["lignes"]:
        w(f"| {l[0]} | {l[1]} | {l[2]} | **{l[3]:.1f}** | {l[4]:.1f} |")
    w("")
    w(f"- Pondération A : utiliser la formule analytique au lieu du filtre IIR change le LAeq de la tête en roulage de "
      f"**{PA['ecart_filtre_dB']:+.2f} dB** (détail plus bas).")
    w(f"- Autres chiffres, détaillés plus bas : atténuation de la couveuse à l'octave 125 Hz {F3['o125'][3]:+.1f} dB ; écart de vibration "
      f"verticale matelas − fond {F4['min_6_25']:.0f} à {F4['max_6_25']:.0f} dB (6,3-25 Hz) ; a_v du 04/12 : "
      + ", ".join(f"{l[0]} {l[1]:.2f} m/s²" for l in F2["lignes"]) + ".\n")
    w("## Résultats à reprendre\n")
    w(f"**A. Tiers d'octave, tête du nouveau-né (voie 0), roulage du 26/11.** LAeq (IIR) = {A['la_iir']:.1f} dB(A) ; somme des tiers "
      f"d'octave A de 20 Hz à 10 kHz = {A['la_somme_bandes']:.1f} dB(A) (écart dû au passe-haut 20 Hz, à la correction micro et aux deux "
      f"implémentations de la pondération A) ; maximum non pondéré à {A['f_max']:g} Hz.\n")
    w(f"**B. Dépassements, voie 0, roulage du 26/11** : durée de roulage {A['duree_s']} s ({A['duree_s'] / 60:.1f} min). LAeq 1 s au-dessus de "
      + ", ".join(f"{L} dB(A) : {B['au_dessus'][L]:.1f} % du temps" for L in SEUILS_DEPASSEMENT)
      + f". LAF > {SEUIL_LAF_DBA:g} dB(A) : **{B['n_evts']} événements**, soit **{B['par_h']:.1f} par heure** de roulage. Médiane des LAeq 1 s : {B['la50']:.1f} dB(A).\n")
    w("**2. a_v par situation, 04/12 (Huawei)** :\n")
    w("| situation | a_v (m/s²) | durée (s) |\n|---|---|---|")
    for l in F2["lignes"]:
        w(f"| {l[0]} | {l[1]:.3f} | {l[2]} |")
    w("")
    w(f"Sensibilité de a_v « freinage ou accélération forte » à la définition (seuil {SEUIL_DVDT:g} m/s²) ; la méthode exacte du document du 20/12 "
      "(1,32 m/s²) n'est pas consignée :\n")
    w("| points GPS | lissage de la vitesse (points) | a_v forte (m/s²) | durée (s) | a_v autoroute (m/s²) | durée (s) |\n|---|---|---|---|---|---|")
    for v_ in F2["variantes"]:
        w(f"| {v_[0]} | {v_[1]} | {v_[2]:.3f} | {v_[3]} | {v_[4]:.3f} | {v_[5]} |")
    w("")
    w("Retenu dans le CSV : points bruts sans sauts, lissage sur 3 points : ils couvrent aussi le départ (11:09-11:10:49), exclu des points "
      "gardés. L'a_v « autoroute » ne dépend pas de ce choix (0,70 m/s²) ; l'a_v « forte » repose sur moins d'une minute de données.\n")
    o125 = F3["o125"]
    w(f"**3. Atténuation de la couveuse (voie 1 − voie 0), tout l'enregistrement du 26/11.** Octave 125 Hz : **{o125[3]:+.1f} dB** ; "
      f"tiers d'octave 125 Hz : **{F3['t125']:+.1f} dB**. L'octave 125 Hz regroupe les tiers 100, 125 et 160 Hz "
      f"({', '.join(f'{f:g} Hz : {a:+.1f} dB' for f, a in zip(o125[4], o125[5]))}). Sa valeur est le rapport des énergies totales, "
      f"pas la moyenne des écarts : le tiers 125 Hz pèse {100 * o125[6][1]:.0f} % de l'énergie intérieure de l'octave, 100 Hz "
      f"{100 * o125[6][0]:.0f} %, 160 Hz {100 * o125[6][2]:.0f} %. L'écart entre −8,0 dB (tiers) et la valeur par octave vient donc "
      "du mélange avec les tiers voisins, moins défavorables ; les deux chiffres sont exacts, ils ne mesurent pas la même bande.\n")
    w(f"**4. Écart de vibration verticale matelas − fond de couveuse (26/11)** : {F4['min_6_25']:.1f} à {F4['max_6_25']:.1f} dB entre 6,3 et 25 Hz ; "
      f"plage commune {F4['duree_s'] / 60:.1f} min ; décalage téléphones {F4['sync']['decalage_s']:.1f} s (r = {F4['sync']['r']:.2f}) ; "
      f"Welch {F4['nperseg']} points, Δf = {F4['df']:.3f} Hz, {F4['nseg']} segments ; écart = 10·log10(Σ DSP z Huawei / Σ DSP z Redmi) "
      "sur les raies de la bande (`barres_bandes.transmissibilite_tiers`). Les téléphones ne sont pas étalonnés entre eux.\n")
    w(f"**5. Trajet du 04/12, pas de 10 s** : {F5['n']} pas ; LAeq à l'arrêt = {F5['L_arret']:.1f} dB(A) en moyenne énergétique des pas, médiane des pas {F5['L_arret_med']:.1f} dB(A) (activité à bord jusqu'à 11:06) ; à 90 km/h et plus ≈ {F5['L_90']:.1f} dB(A).\n")
    w(f"**6. Par minute, 04/12** : {F6['n_minutes']} minutes ; r(LAeq, vitesse) = {F6['r_LAeq_vitesse']:.2f} (pente {F6['pente_dBA_par_10kmh']:.2f} dB(A) "
      f"par 10 km/h) ; r(a_v, vitesse) = {F6['r_av_vitesse']:.2f}, {F6['r_av_vitesse_sans_freinage']:.2f} sans la minute du freinage ; "
      f"r(a_v, LAeq) = {F6['r_av_LAeq']:.2f}. Ces r sont descriptifs : des minutes successives ne sont pas indépendantes.\n")

    w("## Pondération A : filtre IIR de `dsp.js` contre courbe analytique IEC 61672\n")
    ec = PA["ecart_courbe"]
    w(f"Le filtre IIR (coefficients de `dsp.js`, fs = 44 100 Hz) s'écarte de la formule analytique de {ec[20.0]:+.2f} dB à 20 Hz, "
      f"{ec[100.0]:+.3f} dB à 100 Hz, {ec[1000.0]:+.3f} dB à 1 kHz, {ec[10000.0]:+.2f} dB à 10 kHz, {ec[16000.0]:+.2f} dB à 16 kHz "
      "(IIR − analytique). Effet sur le LAeq de la voie 0 en roulage du 26/11 (secondes "
      f"{PA['s0']} à {PA['s1']}) ; les trois calculs fréquentiels partent de la même DSP moyenne (Welch de la chaîne, sans correction "
      "micro) multipliée par la réponse du passe-haut 20 Hz, pour ne comparer que la pondération :\n")
    w("| calcul | LAeq (dB(A)) |\n|---|---|")
    w(f"| temporel : HP 20 Hz + A IIR (valeur de la thèse, = analyseur) | {PA['la_temporel']:.2f} |")
    w(f"| DSP × réponse HP 20 Hz × réponse du filtre A IIR (contrôle de méthode) | {PA['la_dsp_iir']:.2f} |")
    w(f"| DSP × réponse HP 20 Hz × pondération A analytique | {PA['la_dsp_analytique']:.2f} |")
    w(f"| DSP × pondération A analytique, sans passe-haut | {PA['la_dsp_analytique_sans_hp']:.2f} |")
    w("")
    w(f"- **[Mesure]** Écart dû au filtre : **{PA['ecart_filtre_dB']:+.3f} dB** (analytique − IIR, même DSP). Le contrôle de méthode "
      f"retrouve le LAeq temporel à {PA['ecart_methode_dB']:+.3f} dB près. Le passe-haut 20 Hz retire {PA['la_dsp_analytique_sans_hp'] - PA['la_dsp_analytique']:.3f} dB de plus.")
    w("- Contribution des bandes (part de l'énergie A, filtre IIR ; écart d'énergie analytique − IIR en % de l'énergie totale) : "
      + "; ".join(f"{fa:g}-{fb:g} Hz : {p_:.1f} %, {d_:+.3f} %" for fa, fb, p_, d_ in PA["contrib"]) + ".")
    w("- **[Interprétation]** Les écarts de la courbe tombent là où le roulage a peu d'énergie pondérée A (sous 50 Hz et au-dessus de "
      "5 kHz) : le filtre ne biaise pas les LAeq de la thèse au-delà de quelques centièmes de dB. Il compterait davantage pour un bruit "
      "riche en très hautes fréquences (alarmes aiguës) ; dans ce cas, comparer aux tiers d'octave pondérés analytiquement. Filtre non modifié.\n")
    AX, PF = R["AX"], R["PF"]
    w("## Vibrations par axe : d'où vient le pic au freinage ?\n")
    w("a_w,k = racine de la moyenne de a_w² de l'axe k sur la période (Wd pour x et y, Wk pour z, k = 1) ; a_v = √(a_w,x² + a_w,y² + a_w,z²). "
      "Comme a_v est une somme quadratique, la **part horizontale** est donnée en part de a_v² : (a_w,x² + a_w,y²) / a_v². "
      f"« Sans < {F_COUPURE_LENTE:g} Hz » : même pondération, contenu sous {F_COUPURE_LENTE:g} Hz mis à zéro par FFT (méthode de "
      "`qualite.iso_periode_commune`) ; la part « sous 2 Hz » est la fraction de a_w² qu'il retire. Le contenu lent contient la décélération du "
      "véhicule, mais aussi ce que le téléphone laisse en retirant la gravité. Sur les deux campagnes, l'axe z est supposé vertical (téléphones à plat) ; "
      "l'orientation de x et y par rapport au véhicule n'est pas renseignée le 04/12 : on ne sépare donc pas longitudinal et latéral, seulement "
      "horizontal (x + y) et vertical (z). CSV : colonnes ajoutées à droite de `fig2_av_par_situation_0412.csv` ; "
      "`axes_aw_telephones_plage_commune_2611.csv`.\n")
    w("**04/12, Huawei, par situation (définitions de la figure 2)** :\n")
    w("| situation | a_w,x | a_w,y | a_w,z | a_v (m/s²) | part horizontale de a_v² | part sous 2 Hz, horizontal / vertical | durée (s) |\n|---|---|---|---|---|---|---|---|")
    for l in F2["lignes"]:
        w(f"| {l[0]} | {l[4]:.3f} | {l[5]:.3f} | {l[6]:.3f} | {l[1]:.3f} | {l[7]:.1f} % | {l[11]:.0f} % / {l[12]:.0f} % | {l[2]} |")
    w(f"| ±{PF['demi_s']:g} s autour du plus fort freinage ({PF['t']}) | {PF['aw'][0]:.3f} | {PF['aw'][1]:.3f} | {PF['aw'][2]:.3f} | {PF['av']:.3f} | "
      f"{PF['part_h']:.1f} % | {PF['part_lente_h']:.0f} % / — | {PF['n']} |")
    w("")
    h = F2["hausse"]
    w(f"- **[Mesure]** Entre l'autoroute et « freinage ou accélération forte », a_v² augmente de {h['d_av2']:.3f} (m/s²)² : l'axe z en porte "
      f"**{h['axes'][2]:.0f} %**, x {h['axes'][0]:.0f} % et y {h['axes'][1]:.0f} %. Autour du plus fort freinage (±{PF['demi_s']:g} s), l'axe z porte "
      f"**{PF['hausse_axes'][2]:.0f} %** de la hausse par rapport à l'autoroute. La part horizontale de a_v² reste entre "
      f"{min(l[7] for l in F2['lignes'][1:]):.0f} et {max(l[7] for l in F2['lignes'][1:]):.0f} % en roulage (route, autoroute, forte), "
      f"{PF['part_h']:.0f} % au pic de freinage ; elle est de {F2['lignes'][0][7]:.0f} % à l'arrêt.")
    w(f"- **[Mesure]** Gain de la pondération Wd (axes horizontaux) : "
      + ", ".join(f"{g_[0]:+.0f} dB à {float(f):g} Hz" for f, g_ in PF["gains"].items())
      + f" ; Wk (vertical) : " + ", ".join(f"{g_[1]:+.0f} dB à {float(f):g} Hz" for f, g_ in PF["gains"].items()) + ".")
    vert = h["axes"][2] > 50 and PF["hausse_axes"][2] > 50
    w("- **[Interprétation]** " + (
        "Le pic au freinage vient **surtout de l'axe vertical**, pas de la décélération du véhicule vue par Wd. La décélération elle-même dure "
        "quelques secondes, donc se situe sous 0,5 Hz, où Wd l'atténue de "
        f"{-PF['gains'][0.5][0]:.0f} à {-PF['gains'][0.1][0]:.0f} dB (de 0,5 à 0,1 Hz) ; de fait, la part horizontale n'augmente presque pas pendant "
        "les freinages. Ce qui monte est la vibration verticale au-dessus de 2 Hz (la part sous 2 Hz de z reste de quelques %) : "
        "plongée de la caisse, état de la chaussée aux endroits où l'on freine (bretelles, ralentisseurs, giratoires), ou les deux ; ces données "
        "ne permettent pas de les départager."
        if vert else
        "Le pic au freinage ne vient pas majoritairement de l'axe vertical : voir les parts ci-dessus.")
      + f" La classe « forte » ne repose que sur {F2['lignes'][3][2]} s, et la fenêtre du pic sur {PF['n']} s.\n")
    w("**26/11, par téléphone, plage commune des téléphones et du WAV** (`qualite.iso_periode_commune`, mêmes valeurs que le rapport du 26/11) : "
      f"secondes {AX['t0c']:.1f} à {AX['t1c']:.0f} du WAV 103711, décalages t_WAV = t_tél + "
      + ", ".join(f"{d:.1f} s ({k})" for k, d in AX["decs"].items()) + ".\n")
    w("| téléphone | position | a_w,x | a_w,y | a_w,z | a_v (m/s²) | part horizontale de a_v² | part sous 2 Hz, horizontal / vertical | durée valide (s) |\n|---|---|---|---|---|---|---|---|---|")
    for l in AX["lignes"]:
        w(f"| {l[0]} | {l[1]} | {l[2]:.3f} | {l[3]:.3f} | {l[4]:.3f} | {l[5]:.3f} | {l[6]:.1f} % | {l[10]:.0f} % / {l[11]:.0f} % | {l[12]:.0f} |")
    w("")
    w("- **[Mesure]** Sur le matelas à gel (Huawei), les axes horizontaux portent une part de a_v² nettement plus grande que dans la couveuse sans "
      "matelas (Redmi), et plus de la moitié de leur a_w² est sous 2 Hz. **[Interprétation]** Balancement lent du téléphone sur le gel, ou "
      "différence de capteurs : les deux téléphones ne sont pas étalonnés entre eux.\n"
      if (hw := next((l for l in AX["lignes"] if "EML" in l[0]), None)) and (rd := next((l for l in AX["lignes"] if "EML" not in l[0]), None))
      and hw[6] > 2 * rd[6] and hw[10] > 50 else "")

    w("## Vérification : le moteur tournait-il avant le départ du 04/12 ?\n")
    w(f"- **Son** (WAV 120307, {VR['n_wav_s']} premières secondes, jusqu'au départ) : LAeq des 4 voies = {VR['la_arret']:.1f} dB(A) en moyenne "
      f"énergétique, **médiane des LAeq 1 s = {VR['la_arret_mediane']:.1f} dB(A)** (la moyenne est tirée par l'activité des deux premières minutes). "
      "Critère de la chaîne (raie de 18 à 40 Hz émergeant de plus de 20 dB de la médiane de la bande, seconde par seconde) : "
      + "; ".join(f"voie {r['voie']} : {r['pct_s_emergence_20dB']:.0f} % des secondes (émergence médiane {r['emergence_mediane_dB']:.1f} dB, "
                  f"pic médian {r['f_pic_median_Hz']:.1f} Hz)" for r in VR["son"])
      + f". Référence moteur au ralenti, 26/11 (voie 2, avant le roulage) : {VR['pct26']:.0f} % des secondes, raie à {VR['f26']:.2f} Hz.\n")
    w("- **Référence 26/11 (moteur au ralenti avant le roulage)**, accélération z, Welch 1024 points, téléphone recalé sur le son : "
      + "; ".join(f"{r['tel']} (t_WAV = t_tel {r['decalage_s']:+.1f} s, r = {r['r']:.2f}) : "
                  + (f"{r['duree_ralenti_s']:.0f} s de ralenti enregistrées, pic 18-40 Hz à {r['f_pic_ralenti']:.1f} Hz émergeant de "
                     f"{r['emergence_ralenti_dB']:.1f} dB (en roulage : {r['f_pic_roulage']:.1f} Hz, {r['emergence_roulage_dB']:.1f} dB)"
                     if "emergence_ralenti_dB" in r else f"seulement {r['duree_ralenti_s']:.0f} s de ralenti enregistrées, non analysé")
                  for r in VR["ref26"]) + ".\n")
    w(f"- **Accélération 04/12** (Huawei, axe z, avant le départ, Welch 1024 points) : pic de 18 à 40 Hz à {VR['f_acc']:.1f} Hz, "
      f"{VR['em_acc_dB']:.1f} dB au-dessus de la médiane de la bande. a_w avant le départ par axe (x, y, z) : "
      + ", ".join(f"{a:.3f}" for a in VR["aw_axes"]) + " m/s² ; RMS brut de z : " + f"{VR['rms_z_brut_arret']:.3f} m/s².\n")
    w("- Chronologie par 30 s (voie 2 : part des secondes où la raie émerge de plus de 20 dB ; LAeq 30 s des 4 voies) : "
      + "; ".join(f"{h} : {p_:.0f} %, {l_:.1f} dB(A)" for h, p_, l_ in VR["chrono"]) + ".\n")
    w("- a_v par minute avant le départ : " + "; ".join(f"{h} : {a:.2f} m/s² ({n} s)" for h, a, n in VR["minutes"]) + ".\n")
    w("- Figure : `verification_ralenti_0412.png` (DSP du son par voie avant le départ ; DSP de l'accélération z avant le départ et en roulage).\n")
    ref = next((r for r in VR["ref26"] if "emergence_ralenti_dB" in r), None)
    son_ok = max(r["pct_s_emergence_20dB"] for r in VR["son"]) > 50
    acc_ok = VR["em_acc_dB"] > 10 and abs(VR["f_acc"] - (ref["f_pic_ralenti"] if ref else VR["f26"])) < 2
    w("- **Lecture [Interprétation]** : "
      + (f"le moteur tournait très probablement au ralenti avant le départ. La raie du ralenti du 26/11 (≈ {VR['f26']:.1f} Hz) se retrouve "
         f"dans le son (≈ {VR['son'][2]['f_pic_median_Hz']:.1f} Hz) et dans l'accélération du Huawei ({VR['f_acc']:.1f} Hz, {VR['em_acc_dB']:.0f} dB "
         "d'émergence) ; dans le son, elle n'est masquée que pendant les phases bruyantes. Les ≈ 0,4 m/s² d'avant le départ ne sont donc pas "
         "le bruit propre du téléphone : ils contiennent la vibration du moteur et l'activité à bord (bruit élevé jusqu'à 11:06). Le bruit propre "
         "du téléphone n'est pas mesurable avec ces données (il faudrait un enregistrement moteur coupé, téléphone immobile)."
         if son_ok and acc_ok else
         "les indices ne concordent pas (voir les chiffres ci-dessus) ; la présence du moteur n'est pas établie.") + "\n")

    w("## Écarts avec le document du 20/12 (> 5 %)\n")
    w("Fichier complet : `comparaison_document_20-12.csv`. Écart relatif = (recalculé − document) / |document|.\n")
    w("| grandeur | document | recalculé | écart |\n|---|---|---|---|")
    for g_, d, v, e in comp:
        w(f"| {g_} | {d:g} | {v:.3f} | {'' if not np.isfinite(e) else f'{e:+.1f} %'}{' **> 5 %**' if np.isfinite(e) and abs(e) > 5 else ''} |")
    w("")
    w("## Fichiers\n")
    for p in sorted(out.glob("*.csv")) + sorted(out.glob("*.png")):
        w(f"- `{p.name}`")
    (out / "LISEZMOI.md").write_text("\n".join(o) + "\n", encoding="utf-8")


MOTS_POSITION = ("latitude", "longitude", "lat", "lon", "lng", "coordonn", "gps_x", "gps_y")


def controle_positions(fichiers, lat, lon, marge=0.05):
    """Aucun fichier publié ne doit contenir de latitude ni de longitude. Cherche :
    - les mots de MOTS_POSITION (mot entier pour lat/lon/lng, préfixe sinon) ;
    - tout nombre tombant dans l'étendue des latitudes ou des longitudes du GPS (± marge en degrés) avec
      4 décimales ou plus (une position) ou 3 décimales et égal à un point GPS arrondi (une position à 100 m près).
    Renvoie la liste des problèmes (vide si le contrôle passe)."""
    import re
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    lat, lon = lat[np.isfinite(lat)], lon[np.isfinite(lon)]
    etendues = [(float(lat.min()) - marge, float(lat.max()) + marge), (float(lon.min()) - marge, float(lon.max()) + marge)]
    arrondis = set(np.round(lat, 3).tolist()) | set(np.round(lon, 3).tolist())
    problemes = []
    for p in fichiers:
        texte = Path(p).read_text(encoding="utf-8")
        for mot in MOTS_POSITION:
            motif = rf"\b{mot}\b" if len(mot) <= 3 else rf"\b{mot}"
            for m in re.finditer(motif, texte, flags=re.IGNORECASE):
                problemes.append(f"{Path(p).name} : mot « {m.group(0)} » (car. {m.start()})")
        for m in re.finditer(r"(?<![\w.])-?\d+\.(\d+)", texte):
            v, dec = float(m.group(0)), len(m.group(1))
            if not any(a <= v <= b for a, b in etendues):
                continue
            if dec >= 4 or (dec == 3 and round(v, 3) in arrondis):
                problemes.append(f"{Path(p).name} : nombre {m.group(0)} dans l'étendue des positions GPS")
    return problemes


def publier(out: Path, dest: Path, g: dict):
    """Copie les CSV et le LISEZMOI.md de `out` dans `dest` (dossier versionné), après contrôle des positions.
    Rien n'est supprimé dans `dest` ; un fichier du même nom est remplacé."""
    import shutil
    fichiers = [p for p in sorted(out.glob("*.csv")) if p.name not in NON_PUBLIES] + [out / "LISEZMOI.md"]
    problemes = controle_positions(fichiers, g["lat"], g["lon"])
    if problemes:
        raise SystemExit("Publication refusée, positions GPS possibles :\n  " + "\n  ".join(problemes))
    # les fichiers non publiés (positions) : le contrôle doit les détecter, et ils ne doivent pas être dans dest
    for nom in sorted(NON_PUBLIES):
        if (out / nom).exists():
            n_pb = len(controle_positions([out / nom], g["lat"], g["lon"]))
            if n_pb == 0:
                raise SystemExit(f"Contrôle des positions inopérant : aucune position trouvée dans {nom}")
            print(f"Non publié : {nom} (le contrôle y trouve {n_pb} positions GPS, comme attendu)")
        if (dest / nom).exists():
            raise SystemExit(f"{nom} (positions GPS) est présent dans {dest} : à retirer à la main")
    dest.mkdir(parents=True, exist_ok=True)
    for p in fichiers:
        shutil.copy2(p, dest / p.name)
    print(f"Publié dans {dest} : {len(fichiers)} fichiers ({', '.join(p.name for p in fichiers)}) ; contrôle des positions GPS : aucune.")
    return [p.name for p in fichiers]


def main():
    # La console Windows (ou un fichier redirigé) est en cp1252 : « ≈ », « ≥ »… y feraient échouer print.
    sys.stdout.reconfigure(encoding="utf-8")
    racine = Path(__file__).resolve().parents[2]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--d2611", type=Path, default=racine / "Data/2026-11-26_ambulance")
    ap.add_argument("--d0412", type=Path, default=racine / "Data/2026-12-04")
    ap.add_argument("--roles", type=Path, default=racine / "outils/depouillement/roles/2026-11-26.json")
    ap.add_argument("--sortie", type=Path, default=racine / "analyse/figures_these")
    ap.add_argument("--recalculer", action="store_true")
    ap.add_argument("--publier", type=Path, default=racine / "outils/depouillement/resultats_figures",
                    help="dossier versionné où copier les CSV et le LISEZMOI (après contrôle des positions GPS)")
    a = ap.parse_args()
    out = a.sortie
    cache = out / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    roles = json.loads(a.roles.read_text(encoding="utf-8"))
    R = {}
    c26 = calc_2611(a.d2611, roles, cache, a.recalculer)
    R["c26"] = c26
    R["A"] = fig_A(c26, out)
    R["B"] = fig_B(c26, out)
    R["3"] = fig_3(c26, out)
    print("26/11 : synchronisation des téléphones et écart par tiers d'octave ...")
    R["4"] = fig_4(c26, out)
    R["AX"] = axes_2611(c26, out)
    R["PA"] = ponderation_a_2611(c26, out, cache, a.recalculer)
    R["RP"] = reperes_2611(c26, out)
    c04 = calc_0412(a.d0412, cache, a.recalculer)
    R["c04"] = c04
    R["2"] = fig_2(c04, out)
    R["5"] = fig_5(c04, out)
    R["6"] = fig_6(c04, out)
    R["TS"] = trajet_par_seconde(c04, out, R["6"])
    R["VR"] = verif_ralenti(c04, c26, out)
    R["PF"] = pic_freinage_axes(c04, R["2"], R["6"])
    # comparaison au document du 20/12
    oct_ = {r[0]: r[3] for r in R["3"]["octaves"]}
    hauts = [oct_[f] for f in (500, 1000, 2000, 4000, 8000)]
    sit = {l[0]: l[1] for l in R["2"]["lignes"]}
    val = {
        "26/11 LAeq roulage voie 0 (dB(A))": R["A"]["la_iir"],
        "26/11 durée de roulage (min)": R["A"]["duree_s"] / 60,
        "26/11 atténuation octave 125 Hz (dB)": oct_[125],
        "26/11 atténuation tiers d'octave 125 Hz (dB, rapport du 10/12)": R["3"]["t125"],
        "26/11 atténuation octave 500 Hz-8 kHz, min (dB)": min(hauts),
        "26/11 atténuation octave 500 Hz-8 kHz, max (dB)": max(hauts),
        "26/11 écart matelas 6-25 Hz, min (dB)": R["4"]["min_6_25"],
        "26/11 écart matelas 6-25 Hz, max (dB)": R["4"]["max_6_25"],
        "26/11 durée commune téléphones (min)": R["4"]["duree_s"] / 60,
        "04/12 a_v autoroute (m/s²)": sit["autoroute_90_et_plus"],
        "04/12 a_v freinage/accélération forte (m/s²)": sit["freinage_ou_acceleration_forte"],
        "04/12 a_v à l'arrêt avant départ (m/s², demande du 21/12)": sit["arret_avant_depart"],
        "04/12 LAeq à l'arrêt, médiane des LAeq 1 s 4 voies (dB(A), doc ≈ 50)": R["VR"]["la_arret_mediane"],
        "04/12 LAeq autoroute (dB(A), ≈)": R["5"]["L_90"],
        "04/12 minutes communes": R["6"]["n_minutes"],
        "04/12 r(LAeq, vitesse)": R["6"]["r_LAeq_vitesse"],
        "04/12 pente LAeq (dB(A) par 10 km/h)": R["6"]["pente_dBA_par_10kmh"],
        "04/12 r(a_v, vitesse)": R["6"]["r_av_vitesse"],
        "04/12 r(a_v, vitesse) sans freinage": R["6"]["r_av_vitesse_sans_freinage"],
        "04/12 r(a_v, LAeq)": R["6"]["r_av_LAeq"],
        "04/12 vitesse après le gros freinage (km/h)": R["6"]["v_apres"],
    }
    comp = [(k, DOC[k], float(val[k]), ecart_pct(DOC[k], float(val[k]))) for k in DOC]
    ecrire_csv(out / "comparaison_document_20-12.csv", ["grandeur", "valeur_document", "valeur_recalculee", "ecart_relatif_pct"],
               comp, [0, 3, 3, 1])
    ecrire_lisezmoi(out, R, comp)
    publier(out, a.publier, c04["g"])
    resume = {k: v for k, v in R.items() if k not in ("c26", "c04")}
    (cache / "resume.json").write_text(json.dumps(resume, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in resume.items() if k != "3"}, indent=1, ensure_ascii=False, default=str)[:6000])
    for k, d, v, e in comp:
        print(f"{k:70s} doc {d:8.3f}  calc {v:8.3f}  {e:+6.1f} %")


if __name__ == "__main__":
    main()
