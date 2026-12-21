#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Depouillement d'une campagne de mesures en transport medicalise : audio du
Teensy (WAV 4 voies + TXT) et telephones phyphox (ZIP d'export).

Memes conventions que l'analyseur web (js/dsp.js, js/patient.js, v1.11) :
coefficients A, C et passe-haut 20 Hz repris tels quels, passe-haut avant
ponderation pour les niveaux integres seulement, LAFmax en Fast 0,125 s,
tiers d'octave par integration de la DSP de Welch (fenetre de Hann
symetrique, 32768 points, recouvrement 50 %) corrigee de la courbe typique
du MP23ABS1, ponderations ISO 2631-1 de patient.js.

Le WAV est lu par blocs (jamais en entier en memoire), filtres IIR a etat
conserve d'un bloc a l'autre. Rien n'est ecrit dans le dossier des donnees.

Usage :
  python depouillement.py --donnees Data/2026-11-26_ambulance --sortie analyse [--config roles.json] [--wav 103711]

Le dossier de donnees peut etre range en sous-dossiers (audio/, accelero/<appareil>/,
gps/<appareil>/, doublons/ ignore ; voir ranger_donnees.py) ou a plat (ancien
rangement). --wav est requis quand audio/ contient plusieurs WAV.

Sans --config (ou si un role y manque), les analyses qui dependent des roles
(attenuation couveuse, transmissibilite, ISO 2631-1, chocs) sont sautees et
signalees dans le rapport.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

# =====================================================================
# Constantes reprises de js/dsp.js (a garder identiques)
# =====================================================================
FS_ATTENDU = 44100
B_A = np.array([2.5574112520e-01, -5.1148225041e-01, -2.5574112520e-01, 1.0229645008e+00, -2.5574112520e-01, -5.1148225041e-01, 2.5574112520e-01])
A_A = np.array([1.0000000000e+00, -4.0195761811e+00, 6.1894064429e+00, -4.4531989035e+00, 1.4208429496e+00, -1.4182547383e-01, 4.3511772335e-03])
B_C = np.array([2.1700856195e-01, 1.7647146405e-17, -4.3401712390e-01, -1.7647146405e-17, 2.1700856195e-01])
A_C = np.array([1.0000000000e+00, -2.1346749637e+00, 1.2793335332e+00, -1.4955984609e-01, 4.9087001746e-03])
B_HP20 = np.array([9.9798711568e-01, -1.9959742314e+00, 9.9798711568e-01])
A_HP20 = np.array([1.0000000000e+00, -1.9959701796e+00, 9.9597828306e-01])
PREF = 20e-6
FREQ_TIERS = np.array([20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250,
                       1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000], float)
COURBE_MICRO_HZ = np.array([20, 30, 50, 70, 100, 200, 500, 1000, 1500, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000,
                            10000, 11000, 12000, 13000, 14000, 15000, 16000, 17000, 18000, 19000, 20000], float)
COURBE_MICRO_DB = np.array([-2.3, -1.3, -0.7, -0.4, -0.2, -0.1, 0.0, -0.3, 0.0, 0.0, 0.1, 0.2, 0.3, 0.4, 0.6, 0.8, 1.2,
                            1.7, 2.0, 2.3, 2.6, 3.0, 3.5, 4.5, 6.0, 7.5, 9.0, 10.0])
NPERSEG_AUDIO = 32768          # pow2Below(44100), parametresFftParDefaut
TAU_FAST = 0.125
TAILLE_BLOC_TEENSY = 128       # AUDIO_BLOCK_SAMPLES

# js/patient.js
G0 = 9.80665
PAT_WK = dict(f1=0.4, f2=100, f3=12.5, f4=12.5, Q4=0.63, f5=2.37, Q5=0.91, f6=3.35, Q6=0.91)
PAT_WD = dict(f1=0.4, f2=100, f3=2.0, f4=2.0, Q4=0.63)
CLASSES_CONFORT = [(0.315, "pas inconfortable"), (0.63, "un peu inconfortable"), (1.0, "assez inconfortable"),
                   (1.6, "inconfortable"), (2.5, "très inconfortable"), (math.inf, "extrêmement inconfortable")]
FACTEUR_CHOC = 6               # patFacteurChoc
AXES = ["x", "y", "z"]

# Palette categorielle (voies 0 a 3, puis telephones)
COULEURS_VOIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
COULEURS_TEL = ["#6a4ce2", "#008a17", "#ec4647", "#ee7fac"]


# =====================================================================
# Fonctions de base (equivalents de dsp.js)
# =====================================================================
def commit_courant() -> str:
    """Commit courant du dépôt des scripts (git rev-parse --short HEAD), ou « inconnu »."""
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=Path(__file__).resolve().parent,
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "inconnu"
    except (OSError, subprocess.SubprocessError):
        return "inconnu"


def correction_micro_db(f):
    """correctionMicroDb : interpolation lineaire en log(f), bornee aux extremites."""
    fc = np.clip(np.asarray(f, float), COURBE_MICRO_HZ[0], COURBE_MICRO_HZ[-1])
    return np.interp(np.log10(fc), np.log10(COURBE_MICRO_HZ), COURBE_MICRO_DB)


def ponderation_db(f, type_):
    """reponsePonderationDb (formule analytique IEC 61672, 0 dB a 1 kHz)."""
    f = np.maximum(np.asarray(f, float), 1e-6)

    def ra(x):
        return (12200**2 * x**4) / ((x**2 + 20.6**2) * (x**2 + 12200**2) * np.sqrt(x**2 + 107.7**2) * np.sqrt(x**2 + 737.9**2))

    def rc(x):
        return (12200**2 * x**2) / ((x**2 + 20.6**2) * (x**2 + 12200**2))

    r = ra if type_ == "A" else rc
    return 20 * np.log10(r(f) / r(1000.0))


def db(moyenne_carres, pref):
    with np.errstate(divide="ignore", invalid="ignore"):
        return 10 * np.log10(np.asarray(moyenne_carres, float) / pref**2)


def bornes_tiers(freqs):
    """Indices [a, b) des raies de chaque tiers d'octave : fc/2^(1/6) <= f < fc*2^(1/6)."""
    res = []
    for fc in FREQ_TIERS:
        idx = np.nonzero((freqs >= fc / 2 ** (1 / 6)) & (freqs < fc * 2 ** (1 / 6)))[0]
        res.append((int(idx[0]), int(idx[-1]) + 1) if len(idx) else (0, 0))
    return res


def puissance_tiers(psd, df, bornes):
    """Puissance (unite^2) par tiers d'octave, psd de forme (..., nbins)."""
    return np.stack([psd[..., a:b].sum(-1) * df for a, b in bornes], -1)


def fenetre_hann(n):
    """genererFenetre('hann') : 0,5 - 0,5 cos(2 pi i / (n - 1)) (symetrique)."""
    return signal.windows.hann(n, sym=True)


def pow2_au(n):
    p = 1
    while p < n:
        p *= 2
    return p


# =====================================================================
# Lecture du TXT du Teensy
# =====================================================================
def lire_txt(chemin: Path) -> dict:
    t = chemin.read_text(encoding="utf-8", errors="replace")
    cal = {}
    for m in re.finditer(r"voie (\d+), SPL_pleine_echelle \(dB\) = (\S+)", t):
        val = m.group(2)
        cal[int(m.group(1))] = None if val.upper() == "A_COMPLETER" else float(val)

    def date(prefixe):
        m = re.search(prefixe + r"\s*:\s*(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})", t)
        return datetime(*map(int, m.groups())) if m else None

    debut_lu = date(r"Date et heure de d[eé]but")
    fin = date(r"Date et heure de fin") or date(r"Date et heure")
    m = re.search(r"Duree \(ms\)\s*:\s*(\d+)", t)
    duree = int(m.group(1)) / 1000 if m else None
    m = re.search(r"(\d{4})(\d{2})(\d{2})/(\d{2})(\d{2})(\d{2})(?:_\d+)?\.WAV", t, re.I)
    debut_nom = datetime(*map(int, m.groups())) if m else None
    if debut_lu:
        debut, methode = debut_lu, "ligne « Date et heure de debut » (±1 s)"
    elif fin and duree is not None:
        debut, methode = fin - timedelta(seconds=duree), "fin − durée (ancien format, à quelques secondes près)"
    else:
        debut, methode = None, "indisponible"
    cretes = {int(a): float(b) for a, b in re.findall(r"^\s*voie (\d) : (-?[\d.]+)\s*$", t, re.M)}
    m = re.search(r"Blocs perdus pendant l'enregistrement : (\d+)", t)
    pertes = int(m.group(1)) if m else None
    m = re.search(r"Echantillons satures : (\d+)", t)
    satures = int(m.group(1)) if m else None
    affect = dict(re.findall(r"^\s*voie (\d) = (.+?)\s*$", t, re.M))
    return dict(chemin=chemin, texte=t, cal=cal, debut=debut, methode=methode, fin=fin, duree_s=duree,
                debut_nom=debut_nom, cretes=cretes, pertes=pertes, satures=satures, affectation=affect)


# =====================================================================
# Analyse audio par blocs
# =====================================================================
def analyser_audio(chemin_wav: Path, txt: dict, bloc_s: int = 30, journal=print, max_s: float | None = None) -> dict:
    info = sf.info(str(chemin_wav))
    fs, nch, n_total = info.samplerate, info.channels, info.frames
    if fs != FS_ATTENDU:
        raise SystemExit(f"Fréquence {fs} Hz : les coefficients de dsp.js sont calculés pour {FS_ATTENDU} Hz.")
    if info.subtype != "PCM_16":
        raise SystemExit(f"Format {info.subtype} : seul le PCM 16 bits est prévu.")
    n = n_total if max_s is None else min(n_total, int(max_s * fs))
    calibre = [txt["cal"].get(v) is not None for v in range(nch)]
    gains = np.array([PREF * 10 ** (txt["cal"][v] / 20) if calibre[v] else 1.0 for v in range(nch)])
    prefs = np.array([PREF if calibre[v] else 1.0 for v in range(nch)])

    nsec = n // fs
    ndix = n // (fs // 10)
    # Etats des filtres (axe 0 = temps, une colonne par voie)
    zi_hp = np.zeros((2, nch))
    zi_a = np.zeros((6, nch))
    zi_c = np.zeros((4, nch))
    alpha = 1 - math.exp(-1 / (TAU_FAST * fs))
    zi_f = np.zeros((1, nch))
    sos_bf = signal.butter(4, [20, 200], btype="bandpass", fs=fs, output="sos")
    zi_bf = np.zeros((sos_bf.shape[0], 2, nch))

    somme = {k: np.zeros(nch) for k in ("Z", "A", "C")}
    laf_max = np.zeros(nch)
    lc_pic = np.zeros(nch)
    sec = {k: np.zeros((nsec, nch)) for k in ("Z", "A", "C", "LAFmax", "LCpic")}
    dix = {k: np.zeros((ndix, nch)) for k in ("Z", "BF")}

    # Controles sur les echantillons bruts
    n_sat_pos = np.zeros(nch, np.int64)
    n_sat_neg = np.zeros(nch, np.int64)
    n_zero = np.zeros(nch, np.int64)
    somme_brut = np.zeros(nch)
    somme2_brut = np.zeros(nch)
    pic_brut = np.zeros(nch, np.int64)
    plus_long_palier = np.zeros(nch, np.int64)
    sauts_frontiere = np.zeros(nch, np.int64)
    sauts_temoin = np.zeros(nch, np.int64)

    # STFT (= calculerPsd/calculerStft de dsp.js, recouvrement 50 %)
    hop = NPERSEG_AUDIO // 2
    win = fenetre_hann(NPERSEG_AUDIO)
    echelle = 1.0 / (fs * (win**2).sum())
    freqs = np.fft.rfftfreq(NPERSEG_AUDIO, 1 / fs)
    df = fs / NPERSEG_AUDIO
    corr_lin = 10 ** (-correction_micro_db(freqs) / 10)
    bornes = bornes_tiers(freqs)
    bords_log = np.geomspace(20, fs / 2, 161)
    idx_log = np.searchsorted(freqs, bords_log)
    psd_somme = np.zeros((nch, len(freqs)))
    n_trames = 0
    sec_bandes = np.zeros((nsec, nch, len(FREQ_TIERS)))
    sec_spectro = np.zeros((nsec, nch, len(bords_log) - 1))
    sec_ntrames = np.zeros(nsec)
    tampon = np.zeros((0, nch))
    debut_tampon = 0
    k_suivante = 0

    taille_bloc = bloc_s * fs
    lus = 0
    prec_dernier = None
    for blk in sf.blocks(str(chemin_wav), blocksize=taille_bloc, dtype="int16", always_2d=True, frames=n):
        nb = blk.shape[0]
        # --- controles bruts
        n_sat_pos += (blk == 32767).sum(0)
        n_sat_neg += (blk == -32768).sum(0)
        n_zero += (blk == 0).sum(0)
        xb = blk.astype(np.float64)
        somme_brut += xb.sum(0)
        somme2_brut += (xb**2).sum(0)
        pic_brut = np.maximum(pic_brut, np.abs(blk.astype(np.int64)).max(0))
        for c in range(nch):
            ch = np.flatnonzero(np.diff(blk[:, c]) != 0)
            if len(ch):
                paliers = np.diff(np.concatenate(([-1], ch, [nb - 1])))
                plus_long_palier[c] = max(plus_long_palier[c], int(paliers.max()))
            else:
                plus_long_palier[c] = max(plus_long_palier[c], nb)
        # Sauts anormaux aux frontieres des blocs Teensy (128 echantillons) :
        # un bloc perdu laisse une discontinuite a une frontiere. Temoin : la
        # meme statistique au milieu des blocs (indice 64).
        x_ext = xb if prec_dernier is None else np.vstack([prec_dernier, xb])
        g0 = lus - (0 if prec_dernier is None else 1)
        d = np.abs(np.diff(x_ext, axis=0))
        noyau = np.ones(9) / 8.0
        noyau[4] = 0
        for c in range(nch):
            ref = np.convolve(d[:, c], noyau, mode="same") + 1.0
            ratio = d[:, c] / ref
            gidx = g0 + 1 + np.arange(len(d))   # indice global de l'echantillon d'arrivee
            fort = ratio > 12
            sauts_frontiere[c] += int((fort & (gidx % TAILLE_BLOC_TEENSY == 0)).sum())
            sauts_temoin[c] += int((fort & (gidx % TAILLE_BLOC_TEENSY == 64)).sum())
        prec_dernier = xb[-1:].copy()

        # --- pression et niveaux integres
        p = xb / 32768.0 * gains
        p_hp, zi_hp = signal.lfilter(B_HP20, A_HP20, p, axis=0, zi=zi_hp)
        p_a, zi_a = signal.lfilter(B_A, A_A, p_hp, axis=0, zi=zi_a)
        p_c, zi_c = signal.lfilter(B_C, A_C, p_hp, axis=0, zi=zi_c)
        p_bf, zi_bf = signal.sosfilt(sos_bf, p, axis=0, zi=zi_bf)
        e_z, e_a, e_c = p_hp**2, p_a**2, p_c**2
        laf, zi_f = signal.lfilter([alpha], [1, alpha - 1], e_a, axis=0, zi=zi_f)
        somme["Z"] += e_z.sum(0)
        somme["A"] += e_a.sum(0)
        somme["C"] += e_c.sum(0)
        laf_max = np.maximum(laf_max, laf.max(0))
        lc_pic = np.maximum(lc_pic, np.abs(p_c).max(0))
        s0 = lus // fs
        ns = min(nb // fs, nsec - s0)
        if ns > 0:
            m = ns * fs
            sec["Z"][s0:s0 + ns] = e_z[:m].reshape(ns, fs, nch).mean(1)
            sec["A"][s0:s0 + ns] = e_a[:m].reshape(ns, fs, nch).mean(1)
            sec["C"][s0:s0 + ns] = e_c[:m].reshape(ns, fs, nch).mean(1)
            sec["LAFmax"][s0:s0 + ns] = laf[:m].reshape(ns, fs, nch).max(1)
            sec["LCpic"][s0:s0 + ns] = np.abs(p_c[:m]).reshape(ns, fs, nch).max(1)
        f10 = fs // 10
        d0 = lus // f10
        nd = min(nb // f10, ndix - d0)
        if nd > 0:
            m = nd * f10
            dix["Z"][d0:d0 + nd] = e_z[:m].reshape(nd, f10, nch).mean(1)
            dix["BF"][d0:d0 + nd] = (p_bf[:m] ** 2).reshape(nd, f10, nch).mean(1)

        # --- STFT sur le signal NON filtre
        tampon = np.vstack([tampon, p])
        fin_tampon = debut_tampon + tampon.shape[0]
        k_der = (fin_tampon - NPERSEG_AUDIO) // hop
        if k_der >= k_suivante:
            ks = np.arange(k_suivante, k_der + 1)
            debuts = ks * hop - debut_tampon
            centres_s = ((ks * hop + NPERSEG_AUDIO / 2) / fs).astype(int)
            ok = centres_s < nsec
            np.add.at(sec_ntrames, centres_s[ok], 1)
            for c in range(nch):
                vues = np.lib.stride_tricks.sliding_window_view(tampon[:, c], NPERSEG_AUDIO)
                X = np.fft.rfft(vues[debuts] * win, axis=1)
                P = (X.real**2 + X.imag**2) * echelle
                P[:, 1:-1] *= 2
                psd_somme[c] += P.sum(0)
                Pc = P * corr_lin
                if ok.any():
                    np.add.at(sec_bandes[:, c], centres_s[ok], puissance_tiers(Pc[ok], df, bornes))
                    spec = np.stack([Pc[ok, a:max(b, a + 1)].mean(1) for a, b in zip(idx_log[:-1], idx_log[1:])], 1)
                    np.add.at(sec_spectro[:, c], centres_s[ok], spec)
            n_trames += len(ks)
            k_suivante = k_der + 1
            garde = k_suivante * hop - debut_tampon
            tampon = tampon[garde:]
            debut_tampon += garde
        lus += nb
        journal(f"  audio : {lus / fs:7.1f} s / {n / fs:.1f} s")

    psd = psd_somme / max(n_trames, 1)
    psd_corr = psd * corr_lin
    nt = np.maximum(sec_ntrames, 1)[:, None, None]
    sec_bandes /= nt
    sec_spectro /= nt
    poids_a = 10 ** (ponderation_db(freqs, "A") / 10)

    voies = []
    for v in range(nch):
        pr = prefs[v]
        la_1s = db(sec["A"][:, v], pr)
        voies.append(dict(
            voie=v, calibre=calibre[v], unite="dB SPL" if calibre[v] else "dBFS",
            LZeq=float(db(somme["Z"][v] / n, pr)), LAeq=float(db(somme["A"][v] / n, pr)),
            LCeq=float(db(somme["C"][v] / n, pr)),
            LAFmax=float(db(laf_max[v], pr)), LCpeak=float(db(lc_pic[v] ** 2, pr)),
            L10=float(np.percentile(la_1s, 90)), L50=float(np.percentile(la_1s, 50)), L90=float(np.percentile(la_1s, 10)),
            tiers_Z=db(puissance_tiers(psd_corr[v], df, bornes), pr),
            tiers_A=db(puissance_tiers(psd_corr[v] * poids_a, df, bornes), pr),
            sat_pos=int(n_sat_pos[v]), sat_neg=int(n_sat_neg[v]), zeros=int(n_zero[v]),
            dc_brut=float(somme_brut[v] / n), dc_dbfs=float(20 * math.log10(max(abs(somme_brut[v] / n), 1e-12) / 32768)),
            rms_dbfs=float(10 * math.log10(max(somme2_brut[v] / n, 1e-30) / 32768**2)),
            pic_dbfs=float(20 * math.log10(max(pic_brut[v], 1) / 32768)),
            plus_long_palier=int(plus_long_palier[v]),
            sauts_frontiere=int(sauts_frontiere[v]), sauts_temoin=int(sauts_temoin[v]),
        ))
    return dict(fs=fs, nch=nch, n=n, duree_s=n / fs, nsec=nsec, voies=voies, freqs=freqs, psd=psd, psd_corr=psd_corr,
                df=df, n_trames=n_trames, sec=sec, sec_bandes=sec_bandes, sec_spectro=sec_spectro, bords_log=bords_log,
                dix=dix, prefs=prefs, gains=gains)


# =====================================================================
# Telephones phyphox
# =====================================================================
def lire_csv_phyphox(texte: str):
    lignes = texte.splitlines()
    entetes = [c.strip().strip('"') for c in lignes[0].split(",")]
    if len(lignes) < 2:
        return entetes, np.zeros((0, len(entetes)))
    donnees = np.loadtxt(io.StringIO("\n".join(lignes[1:])), delimiter=",", ndmin=2)
    return entetes, donnees


def lire_time_csv(texte: str):
    evts = []
    for ligne in texte.splitlines()[1:]:
        c = [s.strip().strip('"') for s in ligne.split(",")]
        if len(c) >= 3 and c[0].upper() in ("START", "PAUSE"):
            evts.append(dict(evenement=c[0].upper(), t_exp=float(c[1]), t_sys=float(c[2]), texte=c[3] if len(c) > 3 else ""))
    return evts


def chronologie(evts):
    """Meme logique que chronologiePhyphox (phyphox.js v1.11)."""
    starts = [e for e in evts if e["evenement"] == "START"]
    if not starts:
        return None
    t0 = starts[0]["t_sys"]
    segs = [dict(t_exp=s["t_exp"], decalage=(s["t_sys"] - t0) - s["t_exp"]) for s in starts]
    pauses = [dict(t_reel=starts[k]["t_exp"] + segs[k - 1]["decalage"], duree_s=segs[k]["decalage"] - segs[k - 1]["decalage"])
              for k in range(1, len(segs))]
    return dict(t0_sys=t0, segments=segs, pauses=pauses)


def reinserer_pauses(temps, chrono):
    if not chrono or len(chrono["segments"]) < 2:
        return temps.copy()
    t_seg = np.array([s["t_exp"] for s in chrono["segments"]])
    dec = np.array([s["decalage"] for s in chrono["segments"]])
    # segment k : dernier START dont t_exp < t (un echantillon pile a la
    # reprise reste dans le segment precedent, comme reinsererPausesPhyphox)
    k = np.searchsorted(t_seg, temps, side="left") - 1
    k = np.clip(k, 0, len(dec) - 1)
    return temps + dec[k]


SOUS_DOSSIERS = ("audio", "accelero", "gps")


def inventaire(donnees: Path, wav: str | None = None) -> dict:
    """Fichiers d'une campagne.

    - Rangement en sous-dossiers (ranger_donnees.py) : audio/ (WAV + TXT),
      accelero/<appareil>/ et gps/<appareil>/ (ZIP phyphox). doublons/ (exports
      cumulatifs deja contenus dans un export plus recent) n'est jamais lu.
    - Ancien rangement a plat : WAV, TXT et ZIP directement dans le dossier.
    Les ZIP sont tries sur leur nom de fichier seul (et non sur le chemin) :
    l'ordre est le meme qu'avec l'ancien rangement a plat.
    `wav` : nom ou racine du WAV a traiter quand il y en a plusieurs."""
    range_ = any((donnees / d).is_dir() for d in SOUS_DOSSIERS)
    if range_:
        d_audio = donnees / "audio"
        wavs = sorted(p for p in d_audio.iterdir() if p.suffix.lower() == ".wav") if d_audio.is_dir() else []
        zips = [p for d in ("accelero", "gps") if (donnees / d).is_dir() for p in (donnees / d).glob("*/*.zip")]
    else:
        wavs = sorted(p for p in donnees.iterdir() if p.suffix.lower() == ".wav")
        zips = list(donnees.glob("*.zip"))
    zips = sorted(zips, key=lambda p: (p.name, str(p)))
    choisi = None
    if wav is not None:
        choisi = next((p for p in wavs if p.name.lower() == wav.lower() or p.stem.lower() == Path(wav).stem.lower()), None)
        if choisi is None:
            raise SystemExit(f"WAV {wav} absent de {donnees} ({', '.join(p.name for p in wavs) or 'aucun WAV'}).")
    elif len(wavs) == 1:
        choisi = wavs[0]
    txt = None
    if choisi is not None:
        txt = next((p for p in (choisi.with_suffix(".TXT"), choisi.with_suffix(".txt")) if p.exists()), None)
    return dict(range=range_, wavs=wavs, wav=choisi, txt=txt, zips=zips)


def lire_phyphox(chemin: Path) -> dict:
    with zipfile.ZipFile(chemin) as z:
        noms = z.namelist()
        lire = lambda nom: z.read(nom).decode("utf-8", errors="replace")
        nom_csv = next((n for n in noms if n.lower().endswith("raw data.csv")), None)
        nom_time = next((n for n in noms if n.lower().endswith("meta/time.csv")), None)
        nom_dev = next((n for n in noms if n.lower().endswith("meta/device.csv")), None)
        brut_csv = lire(nom_csv) if nom_csv else ""
        brut_time = lire(nom_time) if nom_time else ""
        device = {}
        if nom_dev:
            for ligne in lire(nom_dev).splitlines()[1:]:
                c = [s.strip().strip('"') for s in ligne.split('","')]
                if len(c) == 2:
                    device[c[0]] = c[1]
    entetes, donnees = lire_csv_phyphox(brut_csv)
    evts = lire_time_csv(brut_time)
    chrono = chronologie(evts)
    return dict(chemin=chemin, nom=chemin.name, noms=noms, entetes=entetes, donnees=donnees, evts=evts, chrono=chrono,
                device=device, modele=f"{device.get('deviceBrand', '?')} {device.get('deviceModel', '?')}",
                brut_csv=brut_csv, brut_time=brut_time)


def preparer_accel(ph: dict) -> dict:
    """Axes x, y, z en temps reel (pauses reinserees), zeros initiaux retires."""
    ent = [e.lower() for e in ph["entetes"]]
    i_t = next(i for i, e in enumerate(ent) if "time" in e or "temps" in e)
    i_ax = [next(i for i, e in enumerate(ent) if "acceleration" in e and re.search(rf"(^|[^a-z]){a}([^a-z]|$)", e)) for a in AXES]
    d = ph["donnees"]
    t_exp = d[:, i_t]
    acc = d[:, i_ax]
    nz = 0
    while nz < len(acc) and not acc[nz].any():
        nz += 1
    t_exp, acc = t_exp[nz:], acc[nz:]
    t = reinserer_pauses(t_exp, ph["chrono"])
    dt = np.diff(t)
    fs = 1 / np.median(dt[dt > 0])
    seuil = max(0.2, 10 / fs)
    coupures = np.flatnonzero(dt > seuil)
    return dict(ph=ph, t=t, t_exp=t_exp, acc=acc, fs=fs, zeros_initiaux=nz, coupures=coupures, seuil_trou=seuil,
                t0_abs=ph["chrono"]["t0_sys"] if ph["chrono"] else None)


def grille_reguliere(ac: dict, fs: float | None = None, t0: float | None = None, t1: float | None = None):
    """Reechantillonnage lineaire sur une grille reguliere (patReechantillonner),
    NaN dans les trous (pauses, interruptions) au lieu d'une interpolation."""
    fs = fs or ac["fs"]
    t = ac["t"]
    t0 = t[0] if t0 is None else t0
    t1 = t[-1] if t1 is None else t1
    tg = t0 + np.arange(int(math.floor((t1 - t0) * fs))) / fs
    out = np.full((len(tg), 3), np.nan)
    bords = np.concatenate(([0], ac["coupures"] + 1, [len(t)]))
    for a, b in zip(bords[:-1], bords[1:]):
        if b - a < 2:
            continue
        m = (tg >= t[a]) & (tg <= t[b - 1])
        for k in range(3):
            out[m, k] = np.interp(tg[m], t[a:b], ac["acc"][a:b, k])
    return tg, out


def segments_valides(x):
    v = ~np.isnan(x)
    bords = np.flatnonzero(np.diff(np.concatenate(([0], v.astype(int), [0]))))
    return list(zip(bords[::2], bords[1::2]))


def welch_trous(x, fs, nperseg):
    """patWelch par morceau continu (Hann symetrique, 50 %, moyenne retiree par
    segment), moyenne ponderee par le nombre de segments."""
    win = fenetre_hann(nperseg)
    tot, nseg = None, 0
    for a, b in segments_valides(x):
        if b - a < nperseg:
            continue
        f, p = signal.welch(x[a:b], fs, window=win, nperseg=nperseg, noverlap=nperseg // 2, detrend="constant", scaling="density")
        k = (b - a - nperseg) // (nperseg // 2) + 1
        tot = p * k if tot is None else tot + p * k
        nseg += k
    return f, tot / nseg, nseg


def reponse_iso(f, p):
    """patReponsePonderation (ISO 2631-1, annexe A), reponse complexe."""
    w = 2 * np.pi * np.asarray(f, float)
    s = 1j * w
    q1 = 1 / math.sqrt(2)
    w1, w2, w3, w4 = (2 * np.pi * p[k] for k in ("f1", "f2", "f3", "f4"))
    h = s**2 / (s**2 + s * w1 / q1 + w1**2)
    h = h * w2**2 / (s**2 + s * w2 / q1 + w2**2)
    h = h * (1 + s / w3) / (1 + s / (p["Q4"] * w4) + s**2 / w4**2)
    if "f5" in p:
        w5, w6 = 2 * np.pi * p["f5"], 2 * np.pi * p["f6"]
        h = h * (1 + s / (p["Q5"] * w5) + s**2 / w5**2) / (1 + s / (p["Q6"] * w6) + s**2 / w6**2) * (w5**2 / w6**2)
    return h


def ponderer_iso(x, fs, p):
    """patPonderer, applique a chaque morceau continu (les trous restent NaN)."""
    out = np.full_like(x, np.nan)
    for a, b in segments_valides(x):
        seg = x[a:b] - np.mean(x[a:b])
        m = pow2_au(len(seg) + math.ceil(20 * fs))
        X = np.fft.rfft(seg, m)
        X *= reponse_iso(np.maximum(np.fft.rfftfreq(m, 1 / fs), 1e-9), p)
        out[a:b] = np.fft.irfft(X, m)[: b - a]
    return out


def classe_confort(a):
    if a < CLASSES_CONFORT[0][0]:
        return CLASSES_CONFORT[0][1]
    for borne, nom in CLASSES_CONFORT[1:]:
        if a <= borne:
            return nom
    return CLASSES_CONFORT[-1][1]


def mtvv(x, fs):
    """patMtvv : max de la valeur efficace glissante lineaire sur 1 s (trous exclus)."""
    L = max(1, round(fs))
    mx = 0.0
    for a, b in segments_valides(x):
        seg = x[a:b] ** 2
        if len(seg) < L:
            continue
        c = np.convolve(seg, np.ones(L) / L, mode="valid")
        mx = max(mx, float(c.max()))
    return math.sqrt(mx)


def detecter_chocs(x, fs, t0, seuil):
    """patDetecterChocs : evenement = premier depassement, fin apres 1 s sans depassement."""
    evts, cour = [], None
    garde = round(fs)
    for i in np.flatnonzero(np.abs(np.nan_to_num(x)) > seuil):
        a = abs(x[i])
        if cour and i - cour["dernier"] <= garde:
            cour["dernier"] = i
            if a > cour["pic"]:
                cour.update(pic=a, i_pic=i)
        else:
            if cour:
                evts.append(cour)
            cour = dict(dernier=i, pic=a, i_pic=i)
    if cour:
        evts.append(cour)
    return [dict(t=t0 + e["i_pic"] / fs, pic=float(e["pic"])) for e in evts]


def analyser_accel(ac: dict, axe_vertical: int | None) -> dict:
    tg, x = grille_reguliere(ac)
    fs = ac["fs"]
    nperseg = pow2_au(fs)
    f_haut = min(80, 0.9 * fs / 2)
    res = dict(fs=fs, nperseg=nperseg, df=fs / nperseg, f_haut=f_haut, t0=tg[0], duree=tg[-1] - tg[0],
               duree_valide=float((~np.isnan(x[:, 0])).sum() / fs), tg=tg)
    res["rms_brut"] = [float(np.sqrt(np.nanmean((x[:, k] - np.nanmean(x[:, k])) ** 2))) for k in range(3)]
    welch = [welch_trous(x[:, k], fs, nperseg) for k in range(3)]
    res["welch"] = welch
    res["freqs"] = welch[0][0]

    def rms_bande(w, fb, fh):
        f, p, _ = w
        m = (f >= fb) & (f <= fh)
        return float(math.sqrt(p[m].sum() * (f[1] - f[0])))

    res["rms_1_20"] = [rms_bande(w, 1, 20) for w in welch]
    res["rms_large"] = [rms_bande(w, 1, f_haut) for w in welch]
    # RMS non pondere par minute (temps reel du telephone)
    L = int(round(60 * fs))
    res["minutes_rms"] = []
    for d in range(0, len(tg), L):
        bloc = x[d:d + L]
        if np.sum(~np.isnan(bloc[:, 0])) < 30 * fs:
            continue
        res["minutes_rms"].append((float(tg[min(d + L // 2, len(tg) - 1)]),
                                   [float(np.sqrt(np.nanmean((bloc[:, k] - np.nanmean(bloc[:, k])) ** 2))) for k in range(3)]))
    res["x"] = x
    if axe_vertical is None:
        return res
    # ISO 2631-1 (k = 1)
    pond = np.stack([ponderer_iso(x[:, k], fs, PAT_WK if k == axe_vertical else PAT_WD) for k in range(3)], 1)
    aw = [float(np.sqrt(np.nanmean(pond[:, k] ** 2))) for k in range(3)]
    av = math.sqrt(sum(a * a for a in aw))
    vdv = [float((np.nansum(pond[:, k] ** 4) / fs) ** 0.25) for k in range(3)]
    res.update(
        axe_vertical=axe_vertical, aw=aw, av=av, classe=classe_confort(av), vdv=vdv,
        vdv_total=float(sum(v**4 for v in vdv) ** 0.25),
        mtvv=[mtvv(pond[:, k], fs) for k in range(3)],
        crete=[float(np.nanmax(np.abs(pond[:, k])) / aw[k]) for k in range(3)],
    )
    res["minutes_av"] = []
    for d in range(0, len(tg), L):
        bloc = pond[d:d + L]
        nv = np.sum(~np.isnan(bloc[:, 0]))
        if nv < 30 * fs:
            continue
        a = float(np.sqrt(np.nansum(bloc**2) / nv))
        res["minutes_av"].append((float(tg[min(d + L // 2, len(tg) - 1)]), a, classe_confort(a)))
    seuil = FACTEUR_CHOC * aw[axe_vertical]
    res["seuil_choc"] = seuil
    res["chocs"] = detecter_chocs(pond[:, axe_vertical], fs, tg[0], seuil)
    res["pond"] = pond
    return res


# =====================================================================
# Synchronisation par correlation d'enveloppes
# =====================================================================
def correlation_masquee(x, y, lag_min, lag_max, n_min):
    """r de Pearson entre x[i] et y[i - lag] pour chaque decalage entier
    lag in [lag_min, lag_max], sur les seuls points valides des deux
    signaux (NaN = absent). Calcul par FFT (correlation normalisee masquee).
    Convention : r maximal au lag L <=> x(t) ~ y(t - L), soit
    temps_x = temps_y + L."""
    mx, my = ~np.isnan(x), ~np.isnan(y)
    x0, y0 = np.where(mx, x, 0.0), np.where(my, y, 0.0)
    fx, fy = mx.astype(float), my.astype(float)

    def cc(a, b):
        return signal.correlate(a, b, mode="full", method="fft")

    nn = cc(fx, fy)
    sx, sy = cc(x0, fy), cc(fx, y0)
    sxx, syy = cc(x0**2, fy), cc(fx, y0**2)
    sxy = cc(x0, y0)
    lags = np.arange(-(len(y) - 1), len(x))
    with np.errstate(divide="ignore", invalid="ignore"):
        cov = sxy - sx * sy / nn
        vx = sxx - sx**2 / nn
        vy = syy - sy**2 / nn
        r = cov / np.sqrt(vx * vy)
    r[(nn < n_min) | ~np.isfinite(r)] = np.nan
    m = (lags >= lag_min) & (lags <= lag_max)
    return lags[m], r[m], nn[m]


def enveloppe_accel(ac: dict, pas: float, t_ref0: float, n_pts: int, passe_haut: float = 1.0):
    """Valeur efficace de la norme de l'acceleration filtree > passe_haut Hz,
    par pas de `pas` secondes, sur la grille commune t_ref0 + k*pas (NaN hors
    enregistrement et dans les trous)."""
    tg, x = grille_reguliere(ac)
    fs = ac["fs"]
    sos = signal.butter(2, passe_haut, btype="highpass", fs=fs, output="sos")
    xf = np.full_like(x, np.nan)
    for a, b in segments_valides(x[:, 0]):
        if b - a > 3 * fs:
            xf[a:b] = signal.sosfiltfilt(sos, x[a:b], axis=0)
    e = np.nansum(xf**2, 1)
    e[np.isnan(xf[:, 0])] = np.nan
    k = np.floor((tg - t_ref0) / pas).astype(int)
    ok = (k >= 0) & (k < n_pts) & ~np.isnan(e)
    s = np.bincount(k[ok], weights=e[ok], minlength=n_pts)
    c = np.bincount(k[ok], minlength=n_pts).astype(float)
    with np.errstate(divide="ignore", invalid="ignore"):
        env = 10 * np.log10(s / c)
    env[c < 0.8 * pas * fs] = np.nan
    return env


def lisser_soustraire(env, fenetre):
    """Retire la tendance lente (mediane glissante) : garde les evenements."""
    from scipy.ndimage import median_filter
    v = np.where(np.isnan(env), np.nanmedian(env), env)
    tendance = median_filter(v, size=fenetre, mode="nearest")
    out = env - tendance
    return out


def pic_et_marge(lags, r, exclusion):
    i = int(np.nanargmax(r))
    autre = r.copy()
    autre[np.abs(lags - lags[i]) <= exclusion] = np.nan
    j = int(np.nanargmax(autre)) if np.isfinite(autre).any() else None
    return i, (j if j is not None else None)


# =====================================================================
# Extraits WAV
# =====================================================================
def ecrire_extrait(chemin_wav: Path, txt: dict, debut_s: float, duree_s: float, sortie: Path, nom: str, motif: str):
    fs = sf.info(str(chemin_wav)).samplerate
    a = int(round(debut_s * fs))
    b = a + int(round(duree_s * fs))
    x, _ = sf.read(str(chemin_wav), start=a, stop=b, dtype="int16", always_2d=True)
    sf.write(str(sortie / f"{nom}.WAV"), x, fs, subtype="PCM_16")
    lignes_cal = "\n".join(f"voie {v}, SPL_pleine_echelle (dB) = {'A_COMPLETER' if c is None else f'{c:.2f}'}"
                           for v, c in sorted(txt["cal"].items()))
    (sortie / f"{nom}.TXT").write_text(
        f"Extrait de {chemin_wav.name}, de {debut_s:.1f} s a {debut_s + duree_s:.1f} s (temps du WAV).\n"
        f"Motif : {motif}\n"
        f"Echantillons recopies sans modification (int16).\n"
        f"Frequence d'echantillonnage (Hz) : {fs}\n"
        f"Duree (ms) : {int(duree_s * 1000)}\n\n"
        f"Calibration recopiee de {txt['chemin'].name} :\n{lignes_cal}\n", encoding="utf-8")


# =====================================================================
# Figures
# =====================================================================
def style_axes(ax):
    ax.grid(True, color="#e6e6e6", linewidth=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color("#9c9c9c")
    ax.spines["bottom"].set_color("#9c9c9c")
    ax.tick_params(colors="#555555", labelsize=8)


def figures_audio(au: dict, roles_voies: dict, dossier: Path, t_wav_debut: datetime | None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    nom_v = lambda v: f"voie {v}" + (f" ({roles_voies[str(v)]})" if roles_voies.get(str(v)) else "")
    unite = au["voies"][0]["unite"]
    fichiers = []

    # 1. LAeq 1 s
    t_min = (np.arange(au["nsec"]) + 0.5) / 60
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=150)
    for v in range(au["nch"]):
        ax.plot(t_min, db(au["sec"]["A"][:, v], au["prefs"][v]), color=COULEURS_VOIES[v], lw=0.8, label=nom_v(v))
    style_axes(ax)
    ax.set_xlabel("temps depuis le début du WAV (min)", fontsize=9)
    ax.set_ylabel(f"LAeq 1 s ({unite})", fontsize=9)
    ax.set_title("Niveau LAeq sur 1 s, quatre voies", fontsize=10, loc="left")
    ax.legend(fontsize=8, frameon=False, ncol=4, loc="upper left", bbox_to_anchor=(0, -0.14))
    fig.tight_layout()
    f = dossier / "fig_laeq_1s.png"
    fig.savefig(f)
    plt.close(fig)
    fichiers.append(f)

    # 2. Spectrogrammes (memes bornes de couleur pour les 4 voies)
    bords = au["bords_log"]
    fig, axs = plt.subplots(au["nch"], 1, figsize=(10, 2.3 * au["nch"]), dpi=150, sharex=True)
    niv = [db(au["sec_spectro"][:, v, :].T, au["prefs"][v]) for v in range(au["nch"])]
    vmax = max(np.nanpercentile(n, 99.5) for n in niv)
    vmin = vmax - 70
    for v, ax in enumerate(np.atleast_1d(axs)):
        m = ax.pcolormesh(np.arange(au["nsec"] + 1) / 60, bords, niv[v], vmin=vmin, vmax=vmax, cmap="viridis", shading="flat",
                          rasterized=True)
        ax.set_yscale("log")
        ax.set_ylim(20, au["fs"] / 2)
        ax.set_ylabel("fréquence (Hz)", fontsize=8)
        ax.set_title(nom_v(v), fontsize=9, loc="left")
        ax.tick_params(labelsize=8)
    np.atleast_1d(axs)[-1].set_xlabel("temps depuis le début du WAV (min)", fontsize=9)
    cb = fig.colorbar(m, ax=axs, shrink=0.8, pad=0.01)
    cb.set_label(f"DSP ({unite} re 1 Hz), corrigée micro", fontsize=8)
    cb.ax.tick_params(labelsize=8)
    fig.suptitle("Spectrogramme (moyenne par seconde, 160 bandes logarithmiques)", fontsize=10, x=0.01, ha="left")
    f = dossier / "fig_spectrogrammes.png"
    fig.savefig(f)
    plt.close(fig)
    fichiers.append(f)

    # 3. Spectres compares : tiers d'octave + bande fine
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150)
    x = np.arange(len(FREQ_TIERS))
    for v in range(au["nch"]):
        a1.plot(x, au["voies"][v]["tiers_Z"], color=COULEURS_VOIES[v], lw=2, marker="o", ms=3.5, label=nom_v(v))
        fr = au["freqs"]
        m = (fr >= 10)
        a2.semilogx(fr[m], 10 * np.log10(au["psd_corr"][v][m] / au["prefs"][v] ** 2), color=COULEURS_VOIES[v], lw=0.7, label=nom_v(v))
    a1.set_xticks(x[::3])
    a1.set_xticklabels([f"{f:g}" for f in FREQ_TIERS[::3]], fontsize=8)
    a1.set_xlabel("fréquence centrale (Hz)", fontsize=9)
    a1.set_ylabel(f"Leq par tiers d'octave, non pondéré ({unite})", fontsize=9)
    a1.set_title("Leq par tiers d'octave (enregistrement entier)", fontsize=10, loc="left")
    a2.set_xlim(10, au["fs"] / 2)
    a2.set_xlabel("fréquence (Hz)", fontsize=9)
    a2.set_ylabel(f"DSP ({unite} re 1 Hz)", fontsize=9)
    a2.set_title(f"Spectre en bande fine (Welch, {NPERSEG_AUDIO} pts, Δf = {au['df']:.2f} Hz)", fontsize=10, loc="left")
    for a in (a1, a2):
        style_axes(a)
    a1.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    f = dossier / "fig_spectres_voies.png"
    fig.savefig(f)
    plt.close(fig)
    fichiers.append(f)
    return fichiers


def figures_accel(tels: list, dossier: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fichiers = []
    fig, axs = plt.subplots(1, len(tels), figsize=(5.5 * len(tels), 4), dpi=150, sharey=True)
    for i, (tel, ax) in enumerate(zip(tels, np.atleast_1d(axs))):
        r = tel["res"]
        for k in range(3):
            f, p, _ = r["welch"][k]
            ax.semilogy(f, p, color=COULEURS_VOIES[k], lw=1.2, label=f"axe {AXES[k]}")
        ax.set_xlim(0, r["fs"] / 2)
        ax.set_title(f"{tel['nom_court']} (fs ≈ {r['fs']:.0f} Hz, Δf = {r['df']:.2f} Hz)", fontsize=9, loc="left")
        ax.set_xlabel("fréquence (Hz)", fontsize=9)
        style_axes(ax)
    np.atleast_1d(axs)[0].set_ylabel("DSP ((m/s²)²/Hz)", fontsize=9)
    np.atleast_1d(axs)[0].legend(fontsize=8, frameon=False)
    fig.suptitle("Accélération linéaire : DSP de Welch par axe, non pondérée", fontsize=10, x=0.01, ha="left")
    fig.tight_layout()
    f = dossier / "fig_accel_dsp.png"
    fig.savefig(f)
    plt.close(fig)
    fichiers.append(f)
    return fichiers


# =====================================================================
# Programme principal
# =====================================================================
def fmt(v, d=1):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "—"
    return f"{v:.{d}f}".replace(".", ",")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--donnees", type=Path, required=True)
    ap.add_argument("--sortie", type=Path, required=True)
    ap.add_argument("--config", type=Path)
    ap.add_argument("--max-s", type=float, help="limiter l'audio aux N premières secondes (essai rapide)")
    ap.add_argument("--wav", help="WAV à traiter quand audio/ en contient plusieurs (nom ou racine, ex. 120307)")
    args = ap.parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf-8")) if args.config and args.config.exists() else {}
    out = args.sortie
    (out / "figures").mkdir(parents=True, exist_ok=True)
    (out / "extraits").mkdir(parents=True, exist_ok=True)
    resume = dict(attente=[])

    # ---------------------------------------------------------- inventaire
    inv = inventaire(args.donnees, args.wav)
    zips = inv["zips"]
    if inv["wav"] is None:
        raise SystemExit(f"{len(inv['wavs'])} WAV trouvés ({', '.join(p.name for p in inv['wavs'])}) : "
                         "ce script traite un enregistrement à la fois, choisir avec --wav.")
    wav = inv["wav"].resolve()
    if inv["txt"] is None:
        raise SystemExit(f"{wav.name} : pas de TXT à côté du WAV (calibration et heure inconnues).")
    txt = lire_txt(inv["txt"])
    print(f"Inventaire ({'sous-dossiers' if inv['range'] else 'à plat'}) : {wav.name}, {len(zips)} ZIP phyphox")
    phs = [lire_phyphox(z) for z in zips]
    accs = [p for p in phs if any("acceleration" in e.lower() for e in p["entetes"])]
    gpss = [p for p in phs if any("latitude" in e.lower() for e in p["entetes"])]

    # ---------------------------------------------------------- audio
    print(f"Audio : {wav.name}")
    au = analyser_audio(wav, txt, max_s=args.max_s)
    roles_v = cfg.get("voies", {})
    resume["audio"] = au
    np.savez_compressed(out / "audio_intermediaire.npz", sec_Z=au["sec"]["Z"], sec_A=au["sec"]["A"], sec_C=au["sec"]["C"],
                        sec_LAFmax=au["sec"]["LAFmax"], sec_LCpic=au["sec"]["LCpic"], sec_bandes=au["sec_bandes"],
                        dix_Z=au["dix"]["Z"], dix_BF=au["dix"]["BF"], psd=au["psd"], freqs=au["freqs"], prefs=au["prefs"])

    # CSV reduit par seconde
    t_debut = txt["debut"]
    entete = ["t_s", "heure_estimee"]
    for v in range(au["nch"]):
        entete += [f"v{v}_LZeq", f"v{v}_LAeq", f"v{v}_LCeq", f"v{v}_LAFmax", f"v{v}_LCpeak"]
        entete += [f"v{v}_T{f:g}Hz" for f in FREQ_TIERS]
    with open(out / "niveaux_par_seconde.csv", "w", encoding="utf-8", newline="") as fcsv:
        fcsv.write(";".join(entete) + "\n")
        for s in range(au["nsec"]):
            h = (t_debut + timedelta(seconds=s)).strftime("%H:%M:%S") if t_debut else ""
            ligne = [f"{s}", h]
            for v in range(au["nch"]):
                pr = au["prefs"][v]
                ligne += [f"{db(au['sec'][k][s, v], pr):.2f}" for k in ("Z", "A", "C")]
                ligne += [f"{db(au['sec']['LAFmax'][s, v], pr):.2f}", f"{db(au['sec']['LCpic'][s, v] ** 2, pr):.2f}"]
                ligne += [f"{x:.2f}" for x in db(au["sec_bandes"][s, v], pr)]
            fcsv.write(";".join(ligne) + "\n")
    with open(out / "tiers_octave_global.csv", "w", encoding="utf-8", newline="") as fcsv:
        fcsv.write("fc_Hz;" + ";".join(f"v{v}_Z;v{v}_A" for v in range(au["nch"])) + "\n")
        for k, f in enumerate(FREQ_TIERS):
            fcsv.write(f"{f:g};" + ";".join(f"{au['voies'][v]['tiers_Z'][k]:.2f};{au['voies'][v]['tiers_A'][k]:.2f}"
                                             for v in range(au["nch"])) + "\n")
    figs = figures_audio(au, roles_v, out / "figures", t_debut)

    # ---------------------------------------------------------- telephones
    tels = []
    roles_tel = cfg.get("telephones", {})
    for p in accs:
        ac = preparer_accel(p)
        modele = p["device"].get("deviceModel", "?")
        rt = roles_tel.get(modele, {})
        axe = AXES.index(rt["axe_vertical"]) if rt.get("axe_vertical") in AXES else None
        print(f"Accéléromètre : {p['modele']} ({p['nom']})")
        res = analyser_accel(ac, axe)
        tels.append(dict(ac=ac, res=res, modele=modele, nom_court=p["modele"], role=rt.get("role"), axe=axe))
    figs += figures_accel(tels, out / "figures")

    # ---------------------------------------------------------- synchronisation
    sync = {}
    if len(tels) >= 2:
        # telephone / telephone : temps reels (pauses reinserees), pas 0,1 s
        a, b = tels[0], tels[1]
        pas = 0.1
        ta0, tb0 = a["ac"]["t"][0], b["ac"]["t"][0]
        na = int((a["ac"]["t"][-1] - ta0) / pas) + 1
        nb_ = int((b["ac"]["t"][-1] - tb0) / pas) + 1
        ea = lisser_soustraire(enveloppe_accel(a["ac"], pas, ta0, na), 301)
        eb = lisser_soustraire(enveloppe_accel(b["ac"], pas, tb0, nb_), 301)
        lags, r, nn = correlation_masquee(ea, eb, -int(900 / pas), int(900 / pas), int(300 / pas))
        i, j = pic_et_marge(lags, r, int(5 / pas))
        # ea(t) ~ eb(t - L) : t_a = t_b + L*pas (temps propres, origine = 1er echantillon)
        dec_ab = lags[i] * pas + ta0 - tb0
        sync["tel"] = dict(a=a["nom_court"], b=b["nom_court"], decalage_s=float(dec_ab), r=float(r[i]),
                           r_second=float(r[j]) if j is not None else None, recouvrement_s=float(nn[i] * pas),
                           lags=lags * pas + ta0 - tb0, r_courbe=r)
        if a["ac"]["t0_abs"] and b["ac"]["t0_abs"]:
            sync["tel"]["horloges_s"] = float(b["ac"]["t0_abs"] - a["ac"]["t0_abs"])
    # audio / telephones : enveloppe 20-200 Hz du WAV (moyenne energetique des voies)
    if tels:
        pas = 0.1
        e_bf = au["dix"]["BF"].mean(1)
        env_audio = lisser_soustraire(10 * np.log10(np.maximum(e_bf, 1e-30)), 301)
        sync["audio"] = []
        for tel in tels:
            ac = tel["ac"]
            t0 = ac["t"][0]
            n_ = int((ac["t"][-1] - t0) / pas) + 1
            env_t = lisser_soustraire(enveloppe_accel(ac, pas, t0, n_), 301)
            lags, r, nn = correlation_masquee(env_audio, env_t, -int(5400 / pas), int(5400 / pas), int(300 / pas))
            i, j = pic_et_marge(lags, r, int(5 / pas))
            # env_audio[i] (t_wav = i*pas) ~ env_t[i - L] (t_tel = t0 + (i - L)*pas)
            # => t_wav = t_tel + L*pas - t0 (decalage au sens de vol.js)
            dec = lags[i] * pas - t0
            item = dict(tel=tel["nom_court"], decalage_s=float(dec), r=float(r[i]),
                        r_second=float(r[j]) if j is not None else None, recouvrement_s=float(nn[i] * pas),
                        lags=lags * pas - t0, r_courbe=r)
            if t_debut and ac["t0_abs"]:
                debut_wav_epoch = t_debut.timestamp()   # heure locale de la machine (RTC sans fuseau)
                item["horloges_s"] = float(ac["t0_abs"] - debut_wav_epoch)
            sync["audio"].append(item)
            tel["decalage_wav"] = dec
    resume["sync"] = sync
    if sync:
        figs += figure_sync(sync, out / "figures")

    # ---------------------------------------------------------- attenuation (roles)
    mi, me = cfg.get("micro_interieur"), cfg.get("micro_exterieur")
    att = None
    if mi is not None and me is not None and mi != me:
        att = dict(int=mi, ext=me, tiers=[au["voies"][me]["tiers_Z"][k] - au["voies"][mi]["tiers_Z"][k] for k in range(len(FREQ_TIERS))])
        la = db(au["sec"]["A"], 1.0)
        mins = []
        for m in range(au["nsec"] // 60 + 1):
            s = slice(m * 60, min((m + 1) * 60, au["nsec"]))
            if s.stop - s.start < 30:
                continue
            li = db(au["sec"]["A"][s, mi].mean(), au["prefs"][mi])
            le = db(au["sec"]["A"][s, me].mean(), au["prefs"][me])
            mins.append((m, float(le), float(li), float(le - li)))
        att["minutes"] = mins
    else:
        resume["attente"].append("Atténuation couveuse : voies intérieure et extérieure non renseignées.")

    # ---------------------------------------------------------- transmissibilite (roles)
    ct = cfg.get("transmissibilite", {})
    sup = next((t for t in tels if t["modele"] == ct.get("sortie")), None)
    pla = next((t for t in tels if t["modele"] == ct.get("entree")), None)
    trans = None
    if sup and pla and sup["axe"] is not None and pla["axe"] is not None and "tel" in sync:
        trans = transmissibilite(sup, pla, sync, tels)
    else:
        resume["attente"].append("Transmissibilité : téléphones d'entrée et de sortie (et axes verticaux) non renseignés.")
    if any(t["axe"] is None for t in tels):
        resume["attente"].append("ISO 2631-1, VDV, MTVV, facteur de crête, chocs : axe vertical des téléphones non renseigné.")

    # ---------------------------------------------------------- extraits
    extraits = choisir_extraits(au)
    for k, (deb, motif) in enumerate(extraits, 1):
        ecrire_extrait(wav, txt, deb, 30.0, out / "extraits", f"extrait_{k:02d}", motif)

    # ---------------------------------------------------------- resultats JSON + rapport
    gps_diag = [diagnostic_gps(g) for g in gpss]
    ecrire_resultats_json(out, txt, au, tels, sync, att, trans, extraits, gps_diag)
    ecrire_rapport(out, wav, txt, au, tels, sync, att, trans, extraits, gps_diag, resume["attente"], figs, cfg)
    print(f"Terminé : {out / 'synthese.md'}")


def transmissibilite(sup, pla, sync, tels):
    """patTransmissibilite : T(f) = DSP support / DSP plancher, grille commune a la
    plus basse frequence, periode commune apres recalage telephone/telephone."""
    fs = min(sup["ac"]["fs"], pla["ac"]["fs"])
    nperseg = pow2_au(fs)
    s = sync["tel"]
    # temps de b exprime dans le temps de a : t_a = t_b + decalage
    a_est_sup = s["a"] == sup["nom_court"]
    dec_sup = 0.0 if a_est_sup else s["decalage_s"]
    dec_pla = s["decalage_s"] if a_est_sup else 0.0
    t0 = max(sup["ac"]["t"][0] + dec_sup, pla["ac"]["t"][0] + dec_pla)
    t1 = min(sup["ac"]["t"][-1] + dec_sup, pla["ac"]["t"][-1] + dec_pla)
    _, xs = grille_reguliere(sup["ac"], fs, t0 - dec_sup, t1 - dec_sup)
    _, xp = grille_reguliere(pla["ac"], fs, t0 - dec_pla, t1 - dec_pla)
    n = min(len(xs), len(xp))
    xs, xp = xs[:n].copy(), xp[:n].copy()
    trou = np.isnan(xs[:, 0]) | np.isnan(xp[:, 0])
    xs[trou] = np.nan
    xp[trou] = np.nan
    ws = [welch_trous(xs[:, k], fs, nperseg) for k in range(3)]
    wp = [welch_trous(xp[:, k], fs, nperseg) for k in range(3)]
    f = ws[0][0]
    somme_s = sum(w[1] for w in ws)
    somme_p = sum(w[1] for w in wp)
    return dict(fs=fs, f=f, t0=t0, t1=t1, nseg=ws[0][2], somme=somme_s / somme_p,
                vertical=ws[sup["axe"]][1] / wp[pla["axe"]][1], f_haut=min(80, 0.9 * fs / 2))


def choisir_extraits(au):
    """3 ou 4 moments de 30 s : niveau max, niveau median, crete C max,
    plus forte montee brutale du LAeq 1 s (moyenne energetique des voies)."""
    e = au["sec"]["A"].mean(1)
    n = len(e)
    L = 30
    cum = np.concatenate(([0], np.cumsum(e)))
    leq30 = 10 * np.log10((cum[L:] - cum[:-L]) / L)
    choix = []

    def libre(d):
        return all(abs(d - c) >= L for c, _ in choix) and 0 <= d <= n - L

    d = int(np.argmax(leq30))
    choix.append((d, f"niveau maximal (LAeq 30 s le plus élevé, moyenne des voies)"))
    med = np.median(leq30)
    for d in np.argsort(np.abs(leq30 - med)):
        if libre(int(d)):
            choix.append((int(d), "niveau médian (LAeq 30 s le plus proche de la médiane)"))
            break
    pic = au["sec"]["LCpic"].max(1)
    for s in np.argsort(-pic):
        d = int(min(max(s - 15, 0), n - L))
        if libre(d):
            choix.append((d, f"crête pondérée C la plus forte (seconde {int(s)})"))
            break
    la = 10 * np.log10(e)
    fond = np.array([np.median(la[max(0, s - 10):s]) if s > 0 else la[0] for s in range(n)])
    saut = la - fond
    for s in np.argsort(-saut):
        d = int(min(max(s - 10, 0), n - L))
        if libre(d):
            choix.append((d, f"montée brutale du LAeq 1 s (+{saut[s]:.1f} dB sur 10 s, seconde {int(s)})"))
            break
    return [(float(d), m) for d, m in choix]


def diagnostic_gps(g):
    ev = g["evts"]
    actif = 0.0
    for k, e in enumerate(ev):
        if e["evenement"] == "START":
            fin = next((x["t_sys"] for x in ev[k + 1:] if x["evenement"] == "PAUSE"), None)
            actif += (fin - e["t_sys"]) if fin else 0.0
    dernier_start = max((e["t_sys"] for e in ev if e["evenement"] == "START"), default=None)
    en_cours = ev[-1]["evenement"] == "START" if ev else None
    return dict(nom=g["nom"], modele=g["modele"], n_points=int(g["donnees"].shape[0]), entetes=g["entetes"],
                taille_csv=len(g["brut_csv"].encode("utf-8")), evts=ev, actif_avant_derniere_pause_s=actif,
                en_cours_a_l_export=en_cours, dernier_start=dernier_start, brut_time=g["brut_time"], brut_csv=g["brut_csv"])


def figure_sync(sync, dossier):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    items = ([("tél. / tél. : " + sync["tel"]["a"] + " vs " + sync["tel"]["b"], sync["tel"])] if "tel" in sync else []) + \
            [("audio (20-200 Hz) / " + s["tel"], s) for s in sync.get("audio", [])]
    fig, axs = plt.subplots(len(items), 1, figsize=(10, 2.4 * len(items)), dpi=150)
    for (titre, s), ax in zip(items, np.atleast_1d(axs)):
        ax.plot(s["lags"], s["r_courbe"], color="#257de0", lw=0.7)
        ax.axvline(s["decalage_s"], color="#555555", lw=0.8, ls="--")
        ax.set_title(f"{titre} : pic à {s['decalage_s']:.1f} s, r = {s['r']:.2f}", fontsize=9, loc="left")
        ax.set_ylabel("r", fontsize=8)
        style_axes(ax)
    np.atleast_1d(axs)[-1].set_xlabel("décalage testé (s)", fontsize=9)
    fig.tight_layout()
    f = dossier / "fig_synchronisation.png"
    fig.savefig(f)
    plt.close(fig)
    return [f]


def ecrire_resultats_json(out, txt, au, tels, sync, att, trans, extraits, gps_diag):
    def nettoyer(o):
        if isinstance(o, dict):
            return {k: nettoyer(v) for k, v in o.items() if not isinstance(v, np.ndarray) or v.size < 64}
        if isinstance(o, (list, tuple)):
            return [nettoyer(v) for v in o]
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, (np.floating, np.integer)):
            return o.item()
        if isinstance(o, datetime):
            return o.isoformat()
        if isinstance(o, Path):
            return str(o)
        return o

    d = dict(
        txt={k: v for k, v in txt.items() if k != "texte"},
        audio=dict(duree_s=au["duree_s"], n_trames_welch=au["n_trames"], voies=au["voies"], freq_tiers=FREQ_TIERS),
        telephones=[dict(modele=t["nom_court"], role=t["role"], axe_vertical=t["axe"], fs=t["res"]["fs"],
                         zeros_initiaux=t["ac"]["zeros_initiaux"], coupures=len(t["ac"]["coupures"]),
                         pauses=t["ac"]["ph"]["chrono"]["pauses"] if t["ac"]["ph"]["chrono"] else [],
                         res={k: v for k, v in t["res"].items() if k not in ("welch", "x", "pond", "tg", "freqs")},
                         decalage_wav=t.get("decalage_wav")) for t in tels],
        synchronisation={k: ({kk: vv for kk, vv in v.items() if kk not in ("lags", "r_courbe")} if isinstance(v, dict)
                             else [{kk: vv for kk, vv in x.items() if kk not in ("lags", "r_courbe")} for x in v])
                         for k, v in sync.items()},
        attenuation=att, transmissibilite=None if trans is None else {k: v for k, v in trans.items()},
        extraits=extraits, gps=[{k: v for k, v in g.items() if k not in ("brut_csv",)} for g in gps_diag],
    )
    (out / "resultats.json").write_text(json.dumps(nettoyer(d), ensure_ascii=False, indent=1), encoding="utf-8")


def ecrire_rapport(out, wav, txt, au, tels, sync, att, trans, extraits, gps_diag, attente, figs, cfg):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from rapport import rediger
    rediger(out, wav, txt, au, tels, sync, att, trans, extraits, gps_diag, attente, figs, cfg)


if __name__ == "__main__":
    main()
