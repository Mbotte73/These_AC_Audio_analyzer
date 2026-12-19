#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Verification de depouillement.py sur des signaux de synthese, avant tout
calcul sur des mesures (meme principe que la validation de js/dsp.js) :

  voie 0 : sinus 1 kHz a 94 dB SPL     -> LZ = LA = LC = 94,0 ; LCpeak = 97,0
  voie 1 : sinus 100 Hz a 94 dB SPL    -> LA = 94 + A(100 Hz) de la formule IEC
  voie 2 : bruit rose de spectre connu  -> niveaux et tiers d'octave theoriques
                                           calcules raie par raie
  voie 3 : silence                      -> voie morte detectee

Ecart attendu < 0,1 dB. Verifie aussi l'independance au decoupage en blocs
(etat des filtres conserve), les ponderations ISO 2631-1, la reinsertion des
pauses phyphox et la correlation masquee.

Usage : python verification.py [dossier_temporaire]
"""
import math
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parent))
import depouillement as dp  # noqa: E402

CAL = [134.4, 134.8, 134.3, 136.3]
FS = 44100
DUREE = 20
resultats = []
info = []


def verifier(nom, mesure, attendu, tol):
    ok = abs(mesure - attendu) <= tol
    resultats.append((nom, mesure, attendu, mesure - attendu, tol, ok))


def amplitude_pleine_echelle(niveau_db, cal):
    """Valeur efficace en fraction de pleine echelle pour un niveau SPL donne."""
    return 10 ** ((niveau_db - cal) / 20)


def main():
    dossier = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="verif_depouillement_"))
    dossier.mkdir(parents=True, exist_ok=True)
    n = FS * DUREE
    t = np.arange(n) / FS
    x = np.zeros((n, 4))
    x[:, 0] = math.sqrt(2) * amplitude_pleine_echelle(94, CAL[0]) * np.sin(2 * np.pi * 1000 * t)
    x[:, 1] = math.sqrt(2) * amplitude_pleine_echelle(94, CAL[1]) * np.sin(2 * np.pi * 100 * t)
    # Bruit rose periodique (periode = 20 s) : puissance exacte par raie connue
    f = np.fft.rfftfreq(n, 1 / FS)
    p_raie = np.where(f >= 10, 1 / np.maximum(f, 1e-9), 0.0)
    rng = np.random.default_rng(1)
    X = np.sqrt(p_raie) * np.exp(1j * rng.uniform(0, 2 * np.pi, len(f)))
    rose = np.fft.irfft(X, n)
    rose *= amplitude_pleine_echelle(80, CAL[2]) / rose.std()
    x[:, 2] = rose
    q = np.round(x * 32768).astype(np.int16)
    wav = dossier / "SYNTH.WAV"
    sf.write(str(wav), q, FS, subtype="PCM_16")
    (dossier / "SYNTH.TXT").write_text("".join(f"voie {v}, SPL_pleine_echelle (dB) = {CAL[v]:.2f}\n" for v in range(4)),
                                       encoding="utf-8")
    txt = dp.lire_txt(dossier / "SYNTH.TXT")

    au = dp.analyser_audio(wav, txt, bloc_s=3, journal=lambda *_: None)
    au30 = dp.analyser_audio(wav, txt, bloc_s=30, journal=lambda *_: None)
    v0, v1, v2, v3 = au["voies"]

    # --- sinus 1 kHz
    verifier("sinus 1 kHz : LZeq", v0["LZeq"], 94.0, 0.1)
    verifier("sinus 1 kHz : LAeq", v0["LAeq"], 94.0, 0.1)
    verifier("sinus 1 kHz : LCeq", v0["LCeq"], 94.0, 0.1)
    verifier("sinus 1 kHz : LAFmax", v0["LAFmax"], 94.0, 0.1)
    # Crete hors de la premiere seconde : le sinus demarre brutalement a t = 0
    # et les filtres (passe-haut, C) partent d'un etat nul -> transitoire
    # d'attaque, identique dans dsp.js. Ecart donne a titre d'information.
    lc_hors_attaque = float(dp.db(au["sec"]["LCpic"][1:, 0].max() ** 2, dp.PREF))
    verifier("sinus 1 kHz : LCpeak hors 1re seconde (efficace + 3,01 dB)", lc_hors_attaque, 94.0 + 20 * math.log10(math.sqrt(2)), 0.1)
    info.append(f"LCpeak du sinus 1 kHz en incluant l'attaque à t = 0 : {v0['LCpeak']:.2f} dB, soit "
                f"{v0['LCpeak'] - 94.0 - 3.0103:+.2f} dB de transitoire de démarrage des filtres (même comportement que dsp.js).")
    k1k = list(dp.FREQ_TIERS).index(1000)
    verifier("sinus 1 kHz : tiers d'octave 1 kHz (corr. micro +0,3 dB)", v0["tiers_Z"][k1k], 94.0 - dp.correction_micro_db(1000.0), 0.1)
    verifier("sinus 1 kHz : L50 (LAeq 1 s)", v0["L50"], 94.0, 0.1)
    # --- sinus 100 Hz : ponderation A (formule analytique) et filtre IIR
    a100 = float(dp.ponderation_db(100.0, "A"))
    verifier("sinus 100 Hz : LAeq = 94 + A(100 Hz)", v1["LAeq"], 94.0 + a100, 0.1)
    verifier("sinus 100 Hz : LCeq = 94 + C(100 Hz)", v1["LCeq"], 94.0 + float(dp.ponderation_db(100.0, "C")), 0.1)
    # --- bruit rose : valeurs theoriques raie par raie (reponse exacte des filtres IIR)
    p_raie_pa = np.abs(np.fft.rfft(q[:, 2] / 32768 * au["gains"][2])) ** 2 / n**2
    p_raie_pa[1:-1] *= 2
    _, h_hp = signal.freqz(dp.B_HP20, dp.A_HP20, worN=f, fs=FS)
    _, h_a = signal.freqz(dp.B_A, dp.A_A, worN=f, fs=FS)
    _, h_c = signal.freqz(dp.B_C, dp.A_C, worN=f, fs=FS)
    th = lambda h: 10 * math.log10((p_raie_pa * np.abs(h) ** 2).sum() / dp.PREF**2)
    verifier("bruit rose : LZeq (passe-haut 20 Hz)", v2["LZeq"], th(h_hp), 0.1)
    verifier("bruit rose : LAeq", v2["LAeq"], th(h_hp * h_a), 0.1)
    verifier("bruit rose : LCeq", v2["LCeq"], th(h_hp * h_c), 0.1)
    corr = 10 ** (-dp.correction_micro_db(f) / 10)
    for fc in (100, 250, 1000, 4000, 10000):
        m = (f >= fc / 2 ** (1 / 6)) & (f < fc * 2 ** (1 / 6))
        k = list(dp.FREQ_TIERS).index(fc)
        verifier(f"bruit rose : tiers d'octave {fc} Hz vs théorie", v2["tiers_Z"][k], 10 * math.log10((p_raie_pa[m] * corr[m]).sum() / dp.PREF**2), 0.1)
    # Bandes basses : peu de raies (8,6 raies de 1,35 Hz a 50 Hz), l'estimateur
    # de Welch (fuite de la fenetre de Hann sur un spectre en 1/f) s'ecarte de
    # la theorie raie par raie. On verifie l'implementation contre scipy.welch
    # (meme estimateur, code independant) et on donne l'ecart a la theorie.
    fw, pw = signal.welch(q[:, 2] / 32768 * au["gains"][2], FS, window=dp.fenetre_hann(dp.NPERSEG_AUDIO),
                          nperseg=dp.NPERSEG_AUDIO, noverlap=dp.NPERSEG_AUDIO // 2, detrend=False, scaling="density")
    pw = pw * 10 ** (-dp.correction_micro_db(fw) / 10)
    for fc in (20, 31.5, 50, 1000):
        m = (fw >= fc / 2 ** (1 / 6)) & (fw < fc * 2 ** (1 / 6))
        k = list(dp.FREQ_TIERS).index(fc)
        verifier(f"bruit rose : tiers d'octave {fc:g} Hz vs scipy.signal.welch", v2["tiers_Z"][k],
                 10 * math.log10(pw[m].sum() * (fw[1] - fw[0]) / dp.PREF**2), 0.01)
        mt = (f >= fc / 2 ** (1 / 6)) & (f < fc * 2 ** (1 / 6))
        info.append(f"Tiers d'octave {fc:g} Hz du bruit rose : écart à la théorie raie par raie "
                    f"{v2['tiers_Z'][k] - 10 * math.log10((p_raie_pa[mt] * corr[mt]).sum() / dp.PREF**2):+.3f} dB "
                    f"({m.sum()} raies de Welch dans la bande).")
    # --- voie morte, saturation, composante continue
    verifier("silence : voie morte détectée (RMS < -100 dBFS)", float(v3["rms_dbfs"] < -100), 1.0, 0.0)
    verifier("aucune saturation (voies 0 à 2)", float(sum(v["sat_pos"] + v["sat_neg"] for v in (v0, v1, v2))), 0.0, 0.0)
    # --- independance au decoupage en blocs
    for cle in ("LZeq", "LAeq", "LCeq", "LAFmax", "LCpeak"):
        ecart = max(abs(a[cle] - b[cle]) for a, b in zip(au["voies"][:3], au30["voies"][:3]))
        verifier(f"blocs 3 s vs 30 s : {cle} (écart max)", ecart, 0.0, 1e-6)
    ecart = float(np.nanmax(np.abs(np.array([v["tiers_Z"] for v in au["voies"][:3]]) - np.array([v["tiers_Z"] for v in au30["voies"][:3]]))))
    verifier("blocs 3 s vs 30 s : tiers d'octave (écart max)", ecart, 0.0, 1e-6)

    # --- ISO 2631-1 (valeurs citees dans patient.js, tableaux de la norme)
    verifier("ISO 2631-1 : |Wk(1 Hz)|", float(abs(dp.reponse_iso(1.0, dp.PAT_WK))), 0.482, 0.005)
    verifier("ISO 2631-1 : |Wk(6,3 Hz)|", float(abs(dp.reponse_iso(6.3, dp.PAT_WK))), 1.054, 0.005)
    verifier("ISO 2631-1 : |Wd(1 Hz)|", float(abs(dp.reponse_iso(1.0, dp.PAT_WD))), 1.011, 0.005)
    fs_a = 100.0
    ta = np.arange(int(120 * fs_a)) / fs_a
    s5 = np.sin(2 * np.pi * 5 * ta)
    y = dp.ponderer_iso(s5, fs_a, dp.PAT_WK)
    verifier("ponderer_iso : sinus 5 Hz, rapport des RMS = |Wk(5 Hz)|",
             float(np.sqrt(np.mean(y[1000:-1000] ** 2)) / np.sqrt(np.mean(s5**2))), float(abs(dp.reponse_iso(5.0, dp.PAT_WK))), 0.002)

    # --- pauses phyphox (time.csv reel du Huawei, cf. test Playwright)
    evts = dp.lire_time_csv('"event","experiment time","system time","system time text"\n'
                            '"START",0.000000000E0,1795682571.686,"x"\n"PAUSE",3.289811729E2,1795682900.667,"x"\n'
                            '"START",3.289811729E2,1795682921.124,"x"\n')
    ch = dp.chronologie(evts)
    tt = dp.reinserer_pauses(np.array([0, 328.98, 328.9811729, 328.982, 1257.759]), ch)
    verifier("pauses : durée de la pause", ch["pauses"][0]["duree_s"], 20.457, 0.001)
    verifier("pauses : échantillon juste après la reprise", float(tt[3]), 328.982 + 20.457, 0.001)
    verifier("pauses : échantillon à l'instant de la pause", float(tt[2]), 328.9811729, 1e-9)

    # --- correlation masquee : retard connu, trous NaN
    rng = np.random.default_rng(2)
    base = rng.normal(size=6000)
    xa = base[1000:5000].copy()
    xb = base[1123:4500].copy()
    xa[700:900] = np.nan
    xb[2000:2300] = np.nan
    lags, r, _ = dp.correlation_masquee(xa, xb, -500, 500, 500)
    # xa[i] = base[1000 + i], xb[j] = base[1123 + j] : xa[i] = xb[i - 123]
    verifier("corrélation masquée : retard retrouvé (échantillons)", float(lags[np.nanargmax(r)]), 123.0, 0.0)

    largeur = max(len(r[0]) for r in resultats)
    print(f"{'contrôle':<{largeur}}  {'mesuré':>10} {'attendu':>10} {'écart':>9}  résultat")
    for nom, m, a, e, tol, ok in resultats:
        print(f"{nom:<{largeur}}  {m:10.3f} {a:10.3f} {e:9.4f}  {'OK' if ok else 'ÉCHEC (tol. ' + str(tol) + ')'}")
    print("\nInformations :")
    for i in info:
        print("  - " + i)
    n_ko = sum(not r[-1] for r in resultats)
    print(f"\n{len(resultats) - n_ko} / {len(resultats)} contrôles réussis.")
    return 1 if n_ko else 0


if __name__ == "__main__":
    sys.exit(main())
