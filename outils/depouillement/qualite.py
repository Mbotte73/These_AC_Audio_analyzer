#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Partie 2 du rapport : qualite des signaux, plancher de bruit compare a la
chaine MP23ABS1 + PCM1808 (fiches techniques), recalage (enveloppes
superposees), evenements deduits des signaux. Figures dans le style de
l'analyseur (style_analyseur.py). Sorties : <sortie>/qualite.json et
<sortie>/figures/py_*.png.

Prerequis : depouillement.py (audio_intermediaire.npz, resultats.json) et
bande_fine.py (bande_fine.npz) deja executes dans le dossier d'analyse.

Usage : python qualite.py --donnees Data/2026-11-26_ambulance --analyse analyse --sortie analyse/rapport --config outils/depouillement/roles/2026-11-26.json
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal
from scipy.ndimage import median_filter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import depouillement as dp  # noqa: E402
import style_analyseur as st  # noqa: E402

# ------------------------------------------------ fiches techniques (lues)
# MP23ABS1 : ST DocID031167 Rev 6 (octobre 2020), tableau 3 et tableau 4.
MIC = dict(sensibilite_dbv=-38.0, tolerance_db=1.0, snr_dba=64.0, aop_db_spl=130.0, masque_f_min_hz=35.0,
           source="STMicroelectronics, MP23ABS1, datasheet DocID031167 Rev 6, octobre 2020 (tableaux 3 et 4)")
# PCM1808 : TI SLES177B (avril 2006, revisee aout 2015), section 6.5.
ADC = dict(dynamique_dba=99.0, pleine_echelle_vpp_5v=3.0, passe_haut_hz_48k=0.91, bande_mesure="400 Hz - 20 kHz, pondéré A",
           source="Texas Instruments, PCM1808, datasheet SLES177B (rév. août 2015), section 6.5 ; fs = 48 kHz, sortie 24 bits")
QUANT16_DBFS = 20 * math.log10(1 / (32768 * math.sqrt(12)))   # -101,1 dBFS re 1,0 (LSB / racine de 12)


def a2(f):
    return 10 ** (dp.ponderation_db(np.maximum(f, 1e-3), "A") / 10)


def plancher_chaine(cal_db):
    """Bruit propre estime par tiers d'octave (dB SPL) : micro, CAN, quantification 16 bits.
    Hypothese : spectres blancs (densite constante) ; les fiches ne donnent que des totaux."""
    f = np.linspace(1, 22050, 200000)
    df = f[1] - f[0]
    p0 = dp.PREF**2
    # micro : 30 dB(A) = 94 - SNR, integre 20 Hz - 20 kHz (convention usuelle des fiches MEMS)
    m = (f >= 20) & (f <= 20000)
    k_mic = p0 * 10 ** ((94 - MIC["snr_dba"]) / 10) / (a2(f[m]).sum() * df)
    # CAN : dynamique 99 dB(A) sous la pleine echelle sinus (= cal - 3,01 dB SPL), mesure 400 Hz - 20 kHz
    m = (f >= 400) & (f <= 20000)
    k_adc = p0 * 10 ** ((cal_db - 3.01 - ADC["dynamique_dba"]) / 10) / (a2(f[m]).sum() * df)
    # quantification 16 bits : blanche de 0 a fs/2
    k_q = p0 * 10 ** ((cal_db + QUANT16_DBFS) / 10) / 22050
    bornes = [(fc / 2 ** (1 / 6), min(fc * 2 ** (1 / 6), 22050)) for fc in dp.FREQ_TIERS]
    bw = np.array([h - b for b, h in bornes])
    res = {nom: 10 * np.log10(k * bw / p0) for nom, k in (("micro", k_mic), ("can", k_adc), ("quantification", k_q))}
    res["total"] = 10 * np.log10(sum(10 ** (res[k] / 10) for k in ("micro", "can", "quantification")))
    tot_a = {}
    for nom, k in (("micro", k_mic), ("can", k_adc), ("quantification", k_q)):
        m = (f >= 20) & (f <= 20000)
        tot_a[nom] = 10 * math.log10(k * (a2(f[m]).sum() * df) / p0)
    tot_a["total"] = 10 * math.log10(sum(10 ** (v / 10) for v in tot_a.values()))
    return res, tot_a


def qualite_audio(res, npz, txt):
    voies = res["audio"]["voies"]
    sec_Z, sec_A, sec_b = npz["sec_Z"], npz["sec_A"], npz["sec_bandes"]
    out = []
    for v in voies:
        k = v["voie"]
        cal = txt["cal"][k]
        floor, floor_a = plancher_chaine(cal)
        s_calme = int(np.argmin(sec_Z[:, k]))
        lz_calme = float(dp.db(sec_Z[s_calme, k], dp.PREF))
        la_calme = float(dp.db(sec_A[s_calme, k], dp.PREF))
        bandes_calme = dp.db(sec_b[s_calme, k], dp.PREF)
        p1_bandes = np.percentile(dp.db(sec_b[:, k], dp.PREF), 1, axis=0)
        tiers = np.array(v["tiers_Z"], float)
        rms_calme_dbfs = lz_calme - cal
        crete_spl = cal + v["pic_dbfs"]
        out.append(dict(
            voie=k, cal=cal, sat=v["sat_pos"] + v["sat_neg"], crete_dbfs=v["pic_dbfs"], marge_db=-v["pic_dbfs"],
            crete_db_spl=crete_spl, marge_aop_db=MIC["aop_db_spl"] - crete_spl,
            seconde_calme=s_calme, lz_calme=lz_calme, la_calme=la_calme, bandes_calme=bandes_calme.tolist(),
            p1_bandes=p1_bandes.tolist(), plancher_bandes=floor["total"].tolist(), plancher_detail={kk: vv.tolist() for kk, vv in floor.items()},
            plancher_a=floor_a,
            dynamique_utilisee_db=v["pic_dbfs"] - rms_calme_dbfs,
            bits_effectifs_calme=(rms_calme_dbfs - QUANT16_DBFS) / 6.02, bits_effectifs_moyen=(v["rms_dbfs"] - QUANT16_DBFS) / 6.02,
            dc_lsb=v["dc_brut"], rms_dbfs=v["rms_dbfs"], palier=v["plus_long_palier"],
            bandes_moins_10db_global=[float(f) for f, L, F in zip(dp.FREQ_TIERS, tiers, floor["total"]) if L - F < 10],
            bandes_moins_10db_p1=[float(f) for f, L, F in zip(dp.FREQ_TIERS, p1_bandes, floor["total"]) if L - F < 10],
            marge_bandes_global=(tiers - floor["total"]).tolist(),
        ))
    # coherence entre voies : basses frequences (champ quasi uniforme)
    lf = np.array([[v["tiers_Z"][i] for i in range(3)] for v in voies])
    coherence = dict(ecart_max_20_315_db=float(np.max(lf.max(0) - lf.min(0))))
    return out, coherence


def qualite_accel(ph, ac):
    d = ph["donnees"]
    ent = [e.lower() for e in ph["entetes"]]
    i_ax = [next(i for i, e in enumerate(ent) if "acceleration" in e and f" {a} " in e.replace("(", " (") + " ") for a in dp.AXES]
    t_exp = d[ac["zeros_initiaux"]:, 0]
    dt = np.diff(t_exp)
    fs = 1 / np.median(dt)
    seuil = max(0.2, 10 / fs)
    acc = d[ac["zeros_initiaux"]:, i_ax]
    pas = []
    for k in range(3):
        u = np.unique(acc[:, k])
        du = np.diff(u)
        du = du[du > 0]
        pas.append(float(np.percentile(du, 5)) if len(du) else float("nan"))
    portee = float(ph["device"].get("linear_acceleration Range", "nan"))
    resolution = float(ph["device"].get("linear_acceleration Resolution", "nan"))
    # fenetre de 10 s la plus calme (ecart-type moyen sur les 3 axes)
    n10 = int(10 * fs)
    ecart = np.array([acc[i:i + n10].std(0).mean() for i in range(0, len(acc) - n10, n10 // 2)])
    i_calme = int(np.argmin(ecart)) * (n10 // 2)
    return dict(
        modele=ph["modele"], fs_mediane=float(fs), fs_nominale=float(len(t_exp) / (t_exp[-1] - t_exp[0])),
        dt_p1_ms=float(np.percentile(dt, 1) * 1e3), dt_p99_ms=float(np.percentile(dt, 99) * 1e3),
        dt_ecart_type_ms=float(dt.std() * 1e3), dt_max_ms=float(dt.max() * 1e3),
        n_dt_hors_10pc=int(np.sum(np.abs(dt * fs - 1) > 0.1)), n_trous=int(np.sum(dt > seuil)), seuil_trou_s=seuil,
        pauses=ac["ph"]["chrono"]["pauses"] if ac["ph"]["chrono"] else [],
        pas_quantification=pas, resolution_declaree=resolution, portee_declaree=portee,
        max_abs=[float(np.abs(acc[:, k]).max()) for k in range(3)],
        n_proche_portee=int(np.sum(np.abs(acc) >= 0.98 * portee)) if math.isfinite(portee) else None,
        calme_t_exp=float(t_exp[i_calme]), calme_ecart_type=[float(acc[i_calme:i_calme + n10, k].std()) for k in range(3)],
        bruit_quantification=[p / math.sqrt(12) for p in pas],
        bande_iso_hz=(0.5, min(80.0, 0.45 * fs)), f_haut_patient=min(80.0, 0.9 * fs / 2),
    )


def energie_seconde_accel(ac, t0_wav, n_s):
    """Energie de l'acceleration (variance par seconde, somme des axes) sur la grille des secondes du WAV."""
    tw = ac["t"] + t0_wav
    k = np.floor(tw).astype(int)
    ok = (k >= 0) & (k < n_s)
    cpt = np.bincount(k[ok], minlength=n_s).astype(float)
    v = np.zeros(n_s)
    for j in range(3):
        x = ac["acc"][ok, j]
        s1 = np.bincount(k[ok], weights=x, minlength=n_s)
        s2 = np.bincount(k[ok], weights=x * x, minlength=n_s)
        with np.errstate(divide="ignore", invalid="ignore"):
            v += s2 / cpt - (s1 / cpt) ** 2
    v[cpt < 0.5 * ac["fs"]] = np.nan
    return v


def episodes(masque, duree_min=1, fusion=2):
    eps, cur = [], None
    for s in np.flatnonzero(masque):
        if cur and s - cur[1] <= fusion:
            cur[1] = s
        else:
            if cur:
                eps.append(cur)
            cur = [s, s]
    if cur:
        eps.append(cur)
    return [(int(a), int(b)) for a, b in eps if b - a + 1 >= duree_min]


def evenements(npz, bf, tels_e, decalages):
    """Evenements deduits des signaux (interpretations a confirmer)."""
    n = npz["sec_A"].shape[0]
    la = dp.db(npz["sec_A"].mean(1), dp.PREF)
    lc_pic = dp.db(npz["sec_LCpic"].max(1) ** 2, dp.PREF)
    f, P = bf["freqs"], bf["psd"]
    # raie du ralenti : pic 18-40 Hz, voie 2
    m = (f >= 18) & (f <= 40)
    Lb = 10 * np.log10(P[:, 1, :][:, m] / dp.PREF**2)
    f_pic = f[m][np.argmax(Lb, 1)]
    emer = Lb.max(1) - np.median(Lb, 1)
    ralenti = median_filter((emer > 20).astype(int), 5) > 0
    eps_ralenti = episodes(ralenti, 10, 3)
    # tonalites 300-2000 Hz (voies 1 et 2), emergence > 15 dB
    m2 = (f >= 300) & (f <= 2000)
    tons = []
    for j in range(P.shape[1]):
        Ld = 10 * np.log10(P[:, j, :][:, m2] / dp.PREF**2)
        em = Ld - median_filter(Ld, size=(1, 61))
        tons.append(em)
    em = np.maximum(tons[0], tons[1])
    fm = f[m2]

    def proche(raies, cible, tol=10):
        return any(abs(r - cible) <= tol for r in raies)

    eps_ton = []
    for a, b in episodes(em.max(1) > 15, 3, 2):
        ks = np.flatnonzero((em[a:b + 1] > 15).any(0))
        fr = fm[ks]
        emax = float(em[a:b + 1].max())
        raies = sorted({int(round(x / 5) * 5) for x in fr[np.argsort(-em[a:b + 1, ks].max(0))][:6]})
        # famille A : 866 Hz et (1 299 ou 1 732 Hz), harmoniques 2, 3, 4 de ~433 Hz
        if proche(raies, 866) and (proche(raies, 1299) or proche(raies, 1732)):
            famille = "A"
        # famille B : 1 045, 1 567 ou 1 975 Hz, raies tres pures (emergence >= 20 dB)
        elif emax >= 20 and any(proche(raies, c) for c in (1045, 1567, 1975)):
            famille = "B"
        else:
            famille = None
        if famille:
            eps_ton.append(dict(debut=a, fin=b, emergence_max=emax, famille=famille, raies=raies,
                                nature="harmoniques de ≈ 433 Hz (866, 1 299, 1 732 Hz)" if famille == "A" else "raies ≈ 1 045 / 1 567 / 1 975 Hz"))
    # fin du ralenti = debut du roulage ; creux du LAeq apres le depart
    debut_roulage = eps_ralenti[0][1] + 1 if eps_ralenti else None
    la_lisse = median_filter(la, 5)
    ref = median_filter(la, 121)
    creux = []
    if debut_roulage is not None:
        m_creux = (la_lisse < ref - 8)
        m_creux[:debut_roulage + 30] = False
        for a, b in episodes(m_creux, 3, 3):
            s = a + int(np.argmin(la[a:b + 1]))
            creux.append(dict(debut=a, fin=b, s_min=s, la_min=float(la[s]), la_ref=float(ref[s]),
                              raie_ralenti=bool(ralenti[a:b + 1].any())))
    # vibrations par seconde (telephone sans matelas) : rapport arret / roulage
    vib = {}
    if tels_e is not None and debut_roulage is not None:
        e = 10 * np.log10(tels_e)
        v_arret = e[:debut_roulage][np.isfinite(e[:debut_roulage])]
        v_roul = e[debut_roulage:][np.isfinite(e[debut_roulage:])]
        if len(v_arret) and len(v_roul):
            vib = dict(median_arret_db=float(np.median(v_arret)), median_roulage_db=float(np.median(v_roul)),
                       n_arret_s=int(len(v_arret)))
    # cretes : les 10 secondes au LCpeak le plus fort (max des voies)
    lc50 = float(np.median(lc_pic))
    ordre = np.argsort(-lc_pic)
    impulsions = []
    for s in ordre:
        if all(abs(int(s) - i[0]) > 3 for i in impulsions):
            impulsions.append((int(s), float(lc_pic[s])))
        if len(impulsions) == 10:
            break
    phases, seuil = [], None
    return dict(f_pic_ralenti=f_pic.tolist(), emergence_ralenti=emer.tolist(), episodes_ralenti=eps_ralenti,
                debut_roulage=debut_roulage, creux=creux, vibrations=vib,
                f_ralenti_mediane=float(np.median(f_pic[ralenti])) if ralenti.any() else None,
                episodes_tonaux=eps_ton, arrets=phases, seuil_arret_db=seuil, lc_pic=lc_pic.tolist(), la=la.tolist(),
                impulsions=impulsions, lc_pic_mediane=lc50)


def recalage_par_segments(npz, tels, coupures, pas=0.1):
    """Decalage son / telephone calcule separement sur chaque segment du WAV
    delimite par les blocs perdus : la difference entre segments mesure la
    duree de son manquante (resolution `pas`)."""
    env_a = dp.lisser_soustraire(10 * np.log10(np.maximum(npz["dix_BF"].mean(1), 1e-30)), 301)
    bornes = [0.0] + list(coupures) + [len(env_a) * pas]
    res = []
    for tel in tels:
        t0 = tel["ac"]["t"][0]
        env_t = dp.lisser_soustraire(dp.enveloppe_accel(tel["ac"], pas, t0, int((tel["ac"]["t"][-1] - t0) / pas) + 1), 301)
        segs = []
        for a, b in zip(bornes[:-1], bornes[1:]):
            e = env_a.copy()
            e[:int(a / pas)] = np.nan
            e[int(b / pas):] = np.nan
            lags, r, nn = dp.correlation_masquee(e, env_t, -int(600 / pas), int(600 / pas), int(60 / pas))
            # recouvrement reel du segment avec le telephone (au moins 120 s) sinon non mesurable
            if not np.isfinite(r).any():
                segs.append(dict(debut=a, fin=b, decalage_s=None))
                continue
            i = int(np.nanargmax(r))
            ok = nn[i] * pas >= 120
            segs.append(dict(debut=a, fin=b, decalage_s=float(lags[i] * pas - t0) if ok else None, r=float(r[i]) if ok else None,
                             recouvrement_s=float(nn[i] * pas)))
        res.append(dict(tel=tel["nom_court"], segments=segs))
    return res


def iso_periode_commune(tels, decs, t0_wav, t1_wav):
    """ISO 2631-1 sur une meme periode (temps du WAV) pour tous les telephones,
    et part du resultat due au contenu sous 2 Hz (domaine ou l'acceleration
    lineaire d'un telephone est la moins fiable : retrait de la gravite par
    fusion de capteurs)."""
    out = []
    for tel in tels:
        dec = decs[tel["nom_court"]]
        fs = tel["ac"]["fs"]
        _, x = dp.grille_reguliere(tel["ac"], fs, t0_wav - dec, t1_wav - dec)
        pond = np.stack([dp.ponderer_iso(x[:, k], fs, dp.PAT_WK if k == 2 else dp.PAT_WD) for k in range(3)], 1)
        aw = [float(np.sqrt(np.nanmean(pond[:, k] ** 2))) for k in range(3)]
        # meme ponderation, contenu < 2 Hz retire (passe-haut ideal par FFT)
        aw2 = []
        for k in range(3):
            y = np.full_like(x[:, k], np.nan)
            for a, b in dp.segments_valides(x[:, k]):
                seg = x[a:b, k] - np.mean(x[a:b, k])
                m = dp.pow2_au(len(seg) + math.ceil(20 * fs))
                X = np.fft.rfft(seg, m)
                fr = np.fft.rfftfreq(m, 1 / fs)
                X *= dp.reponse_iso(np.maximum(fr, 1e-9), dp.PAT_WK if k == 2 else dp.PAT_WD) * (fr >= 2)
                y[a:b] = np.fft.irfft(X, m)[: b - a]
            aw2.append(float(np.sqrt(np.nanmean(y ** 2))))
        vdv = [float((np.nansum(pond[:, k] ** 4) / fs) ** 0.25) for k in range(3)]
        av = math.sqrt(sum(v * v for v in aw))
        out.append(dict(modele=tel["nom_court"], position=tel["position"], t0_wav=t0_wav, t1_wav=t1_wav,
                        duree_valide_s=float(np.sum(np.isfinite(pond[:, 2])) / fs), aw=aw, av=av, classe=dp.classe_confort(av),
                        aw_sans_moins_2hz=aw2, av_sans_moins_2hz=math.sqrt(sum(v * v for v in aw2)),
                        vdv=vdv, vdv_total=float(sum(v ** 4 for v in vdv) ** 0.25)))
    return out


def chocs_et_cretes(tels, decs, impulsions):
    """Chocs (|a_w vertical| > 6 x RMS) en temps du WAV, et coincidence avec les plus fortes cretes C."""
    res = {}
    for tel in tels:
        dec = decs[tel["nom_court"]]
        res[tel["nom_court"]] = [dict(t_wav=c["t"] + dec, pic=c["pic"]) for c in tel["res"]["chocs"]]
    coinc = []
    for s, lc in impulsions:
        proches = {m: [round(c["t_wav"] - s, 1) for c in cs if abs(c["t_wav"] - (s + 0.5)) <= 1.5] for m, cs in res.items()}
        coinc.append(dict(seconde=s, lc_peak=lc, chocs_proches=proches))
    return res, coinc


# ------------------------------------------------------------------ figures
def fig_plancher(qa, dossier):
    st.appliquer()
    fig, axs = st.figure(1180, 300, n=2, sharex=True)
    x = np.arange(len(dp.FREQ_TIERS))
    for ax, q_list, titre in ((axs[0], qa[:2], ""), (axs[1], qa[2:], "")):
        for q in q_list:
            c = st.PALETTE_VOIES[q["voie"]]
            ax.plot(x, q["bandes_calme"], color=c, marker="o", ms=3, label=f"voie {q['voie']} : seconde la plus calme ({q['seconde_calme']} s)")
            ax.plot(x, q["p1_bandes"], color=c, ls=(0, (4, 3)), lw=1, label=f"voie {q['voie']} : 1er centile par bande")
        ax.plot(x, qa[0]["plancher_bandes"], color=st.GRIS_REF, lw=2, label="bruit propre estimé de la chaîne (fiches techniques)")
        ax.set_ylabel("niveau par tiers d'octave (dB SPL)")
        ax.legend(ncol=3, loc="upper right")
    axs[0].set_title("Plancher de bruit : seconde la plus calme et 1er centile par bande, comparés au bruit propre de la chaîne")
    axs[1].set_xticks(x[::2])
    axs[1].set_xticklabels([dp.fmt(f, 0) if f < 1000 else f"{f / 1000:g}k" for f in dp.FREQ_TIERS[::2]])
    axs[1].set_xlabel("fréquence centrale (Hz)")
    return st.enregistrer(fig, dossier / "py_plancher_bruit.png")


def fig_recalage(npz, tels, sync, dossier):
    st.appliquer()
    pas = 0.1
    env_a = dp.lisser_soustraire(10 * np.log10(np.maximum(npz["dix_BF"].mean(1), 1e-30)), 301)
    t_a = (np.arange(len(env_a)) + 0.5) * pas
    fig, axs = st.figure(1180, 230, n=3, sharex=False, hauteurs=[1, 1, 1])
    fen = [(0, t_a[-1]), (585, 645), (1060, 1120)]
    for ax, (a, b) in zip(axs, fen):
        m = (t_a >= a) & (t_a <= b)
        ax.plot(t_a[m] / (60 if b - a > 200 else 1), env_a[m], color=st.PALETTE_VOIES[0], lw=0.8 if b - a > 200 else 1.2, label="son 20-200 Hz (moyenne des 4 voies)")
        for k, tel in enumerate(tels):
            dec = next(s["decalage_s"] for s in sync["audio"] if s["tel"] == tel["nom_court"])
            t0 = tel["ac"]["t"][0]
            e = dp.lisser_soustraire(dp.enveloppe_accel(tel["ac"], pas, t0, int((tel["ac"]["t"][-1] - t0) / pas) + 1), 301)
            tt = t0 + (np.arange(len(e)) + 0.5) * pas + dec
            mm = (tt >= a) & (tt <= b)
            ax.plot(tt[mm] / (60 if b - a > 200 else 1), e[mm] - 12 * (k + 1), color=st.PALETTE_VOIES[k + 1],
                    lw=0.8 if b - a > 200 else 1.2, label=f"{tel['nom_court']} (décalé de {dp.fmt(dec, 1)} s, tracé −{12 * (k + 1)} dB)")
        ax.set_ylabel("écart à la tendance (dB)")
        ax.set_xlabel("temps du WAV (min)" if b - a > 200 else "temps du WAV (s)")
    axs[0].set_title("Recalage : enveloppes superposées après décalage (tendance lente retirée)")
    axs[1].set_title("Zoom 585-645 s")
    axs[2].set_title("Zoom 1 060-1 120 s")
    axs[0].legend(ncol=3, loc="lower right")
    return st.enregistrer(fig, dossier / "py_recalage_enveloppes.png")


def fig_chronologie(ev, npz, tels_e, dossier, t_fin_tel):
    st.appliquer()
    n = len(ev["la"])
    t = (np.arange(n) + 0.5) / 60
    fig, axs = st.figure(1180, 210, n=3, sharex=True, hauteurs=[1.3, 1, 1])
    ax = axs[0]
    ax.plot(t, ev["la"], color=st.PALETTE_VOIES[0], lw=0.9, label="LAeq 1 s, moyenne énergétique des 4 voies")
    if ev["debut_roulage"]:
        ax.axvspan(0, ev["debut_roulage"] / 60, color="#e4eef0", zorder=0)
    for e in ev["episodes_tonaux"]:
        c = st.PALETTE_VOIES[1] if e["famille"] == "A" else st.PALETTE_VOIES[2]
        ax.axvspan(e["debut"] / 60, (e["fin"] + 1) / 60, color=c, alpha=0.45, zorder=0)
    for c in ev["creux"]:
        ax.annotate("", xy=(c["s_min"] / 60, c["la_min"]), xytext=(c["s_min"] / 60, c["la_min"] - 6),
                    arrowprops=dict(arrowstyle="->", color=st.ENCRE_DOUCE, lw=0.8))
    for s, l in ev["impulsions"][:5]:
        ax.plot(s / 60, ev["la"][s], marker="v", color=st.PALETTE_VOIES[3], ms=5, lw=0)
    ax.set_ylabel("LAeq 1 s (dB SPL)")
    ax.set_title("Chronologie déduite des signaux : ralenti à l'arrêt (bleu pâle), tonalités A ≈ 433 Hz (ocre) et B ≈ 1 045 Hz (violet), "
                 "creux (flèches), 5 plus fortes crêtes C (triangles)")
    ax.legend(loc="lower right")
    ax = axs[1]
    if tels_e is not None:
        ax.plot(t, 10 * np.log10(tels_e), color=st.PALETTE_VOIES[3], lw=0.9, label="énergie d'accélération par seconde, Redmi (dB re 1 (m/s²)²)")
        ax.legend(loc="lower right")
    ax.set_ylabel("dB")
    ax = axs[2]
    ax.plot(t, ev["f_pic_ralenti"], color=st.PALETTE_VOIES[1], lw=0, marker=".", ms=2, label="fréquence du pic 18-40 Hz (voie 2)")
    em = np.array(ev["emergence_ralenti"])
    ax.plot(t[em > 20], np.array(ev["f_pic_ralenti"])[em > 20], color=st.PALETTE_VOIES[0], lw=0, marker="o", ms=2.5,
            label="pic émergeant de plus de 20 dB")
    ax.set_ylabel("fréquence (Hz)")
    ax.set_xlabel("temps depuis le début du WAV (min)")
    ax.legend(loc="upper right")
    return st.enregistrer(fig, dossier / "py_chronologie.png")


def fig_spectro_tonal(bf, dossier):
    st.appliquer()
    f, P = bf["freqs"], bf["psd"]
    m = (f >= 200) & (f <= 2000)
    L = 10 * np.log10(P[:, 1, :][:, m] / dp.PREF**2).T
    fig, axs = st.figure(1180, 360, n=1)
    ax = axs[0]
    ax.grid(False)
    vmax = np.percentile(L, 99.7)
    im = ax.pcolormesh(np.arange(L.shape[1] + 1) / 60, np.concatenate((f[m], [f[m][-1] + (f[1] - f[0])])), L, cmap=st.CMAP_DB,
                       vmin=vmax - 45, vmax=vmax, shading="flat", rasterized=True)
    ax.set_ylabel("fréquence (Hz)")
    ax.set_xlabel("temps depuis le début du WAV (min)")
    ax.set_title("Spectrogramme 200-2 000 Hz, voie 2 (milieu de cabine, au sol) : Δf = 1,35 Hz, 1 colonne par seconde")
    cb = fig.colorbar(im, ax=ax, pad=0.01)
    cb.set_label("DSP (dB SPL re 1 Hz)")
    return st.enregistrer(fig, dossier / "py_spectrogramme_tonal.png")


def fig_accel_dsp(tels, dossier):
    st.appliquer()
    fig, axs = st.figure(1180, 300, n=1)
    ax = axs[0]
    for k, tel in enumerate(tels):
        f, p, _ = tel["res"]["welch"][2]
        ax.semilogy(f, p, color=st.PALETTE_VOIES[k], label=f"{tel['nom_court']} — {tel['position']}, axe z")
    ax.set_xlim(0, 100)
    ax.set_xlabel("fréquence (Hz)")
    ax.set_ylabel("DSP ((m/s²)²/Hz)")
    ax.set_title("Accélération verticale : DSP de Welch (Δf ≈ 0,8 Hz), trajet entier, pauses exclues")
    ax.legend()
    return st.enregistrer(fig, dossier / "py_accel_dsp_z.png")


def fig_transmissibilite(tr, dossier, libelle):
    st.appliquer()
    fig, axs = st.figure(1180, 300, n=1)
    ax = axs[0]
    m = (tr["f"] >= 0.5) & (tr["f"] <= tr["f_haut"])
    ax.semilogy(tr["f"][m], tr["vertical"][m], color=st.PALETTE_VOIES[0], label="axe vertical (z / z)")
    ax.semilogy(tr["f"][m], tr["somme"][m], color=st.PALETTE_VOIES[1], label="somme des trois axes")
    ax.axhline(1, color=st.GRIS_REF, ls=(0, (5, 4)), lw=1, label="T = 1")
    ax.set_xlabel("fréquence (Hz)")
    ax.set_ylabel("T(f) = DSP sortie / DSP entrée")
    ax.set_title(f"Transmissibilité {libelle} (Welch, Δf = {dp.fmt(tr['fs'] / dp.pow2_au(tr['fs']), 2)} Hz)")
    ax.legend()
    return st.enregistrer(fig, dossier / "py_transmissibilite.png")


def _positions_discontinuites(dossier_analyse):
    """Positions des blocs perdus : relues dans le journal de l'analyseur si
    present, sinon recalculees sur le WAV (meme critere que dsp.js)."""
    j = dossier_analyse / "rapport" / "figures" / "analyseur_journal.json"
    if j.exists():
        return json.loads(j.read_text(encoding="utf-8"))["qualite"]["discontinuites"]["positions"]
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--donnees", type=Path, required=True)
    ap.add_argument("--analyse", type=Path, required=True)
    ap.add_argument("--sortie", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--wav", help="WAV a traiter quand audio/ en contient plusieurs")
    a = ap.parse_args()
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    figdir = a.sortie / "figures"
    figdir.mkdir(parents=True, exist_ok=True)
    res = json.loads((a.analyse / "resultats.json").read_text(encoding="utf-8"))
    npz = np.load(a.analyse / "audio_intermediaire.npz")
    bf = np.load(a.analyse / "bande_fine.npz")
    inv = dp.inventaire(a.donnees, a.wav)
    if inv["wav"] is None or inv["txt"] is None:
        raise SystemExit(f"WAV et TXT introuvables ou ambigus dans {a.donnees} : choisir avec --wav.")
    wav = inv["wav"]
    txt = dp.lire_txt(inv["txt"])
    out = {}

    qa, coh = qualite_audio(res, npz, txt)
    out["audio"] = qa
    out["coherence"] = coh
    out["fiches"] = dict(micro=MIC, can=ADC, quantification_16_bits_dbfs=QUANT16_DBFS)
    figs = [fig_plancher(qa, figdir)]

    zips = inv["zips"]
    phs = [dp.lire_phyphox(z) for z in zips]
    accs = [p for p in phs if any("acceleration" in e.lower() for e in p["entetes"])]
    tels = []
    for p in accs:
        ac = dp.preparer_accel(p)
        modele = p["device"].get("deviceModel")
        rt = cfg["telephones"].get(modele, {})
        tels.append(dict(ac=ac, res=dp.analyser_accel(ac, dp.AXES.index(rt.get("axe_vertical", "z"))), modele=modele,
                         nom_court=p["modele"], position=rt.get("role", "?"), q=qualite_accel(p, ac)))
    out["accel"] = [t["q"] for t in tels]
    out["iso"] = [dict(modele=t["nom_court"], position=t["position"], **{k: t["res"][k] for k in
                  ("aw", "av", "classe", "vdv", "vdv_total", "mtvv", "crete", "seuil_choc", "rms_1_20", "rms_large", "rms_brut", "duree_valide", "f_haut")},
                       n_chocs=len(t["res"]["chocs"]), chocs=t["res"]["chocs"][:50], minutes_av=t["res"]["minutes_av"]) for t in tels]
    # part de l'energie ponderee verticale au-dessus de 45 Hz (telephone a 200 Hz) : ce que manque le telephone a 100 Hz
    for t in tels:
        if t["res"]["fs"] > 150:
            z = t["res"]["pond"][:, 2]
            zz = z[np.isfinite(z)]
            f, p = signal.welch(zz, t["res"]["fs"], nperseg=1024)
            out["part_wk_au_dessus_45hz"] = dict(modele=t["nom_court"], pourcentage=float(100 * p[f > 45].sum() / p.sum()))
    figs.append(fig_accel_dsp(tels, figdir))

    # recalage (valeurs de depouillement.py)
    sync = res["synchronisation"]
    # reconstitution des enveloppes pour la figure
    sync_full = dict(audio=[dict(tel=s["tel"], decalage_s=s["decalage_s"]) for s in sync["audio"]])
    figs.append(fig_recalage(npz, tels, sync_full, figdir))

    # transmissibilite entree -> sortie
    ct = cfg.get("transmissibilite", {})
    ent = next((t for t in tels if t["modele"] == ct.get("entree")), None)
    sor = next((t for t in tels if t["modele"] == ct.get("sortie")), None)
    if ent and sor:
        for t in (ent, sor):
            t["axe"] = 2
        s = sync["tel"]
        sync_t = {"tel": dict(a=s["a"], b=s["b"], decalage_s=s["decalage_s"])}
        tr = dp.transmissibilite(sor, ent, sync_t, tels)
        f = tr["f"]
        bandes = [(1, 4), (4, 8), (8, 12), (12, 20), (20, 30), (30, 45)]
        out["transmissibilite"] = dict(libelle=ct.get("libelle"), fs=tr["fs"], duree_s=tr["t1"] - tr["t0"], nseg=tr["nseg"],
                                       f_pic=float(f[(f > 1) & (f < 45)][np.argmax(tr["vertical"][(f > 1) & (f < 45)])]),
                                       t_pic=float(tr["vertical"][(f > 1) & (f < 45)].max()),
                                       bandes=[dict(bande=b, t_vertical=float(np.mean(tr["vertical"][(f >= b[0]) & (f < b[1])])),
                                                    t_somme=float(np.mean(tr["somme"][(f >= b[0]) & (f < b[1])]))) for b in bandes])
        figs.append(fig_transmissibilite(tr, figdir, ct.get("libelle", "")))

    # evenements
    redmi = next((t for t in tels if t["modele"] == ct.get("entree")), tels[0] if tels else None)
    dec_r = next(s["decalage_s"] for s in sync["audio"] if s["tel"] == redmi["nom_court"]) if redmi else None
    tels_e = energie_seconde_accel(redmi["ac"], dec_r, npz["sec_A"].shape[0]) if redmi else None
    ev = evenements(npz, bf, tels_e, sync)
    out["evenements"] = {k: v for k, v in ev.items() if k not in ("f_pic_ralenti", "emergence_ralenti", "lc_pic", "la")}
    decs = {s["tel"]: s["decalage_s"] for s in sync["audio"]}
    t0c = max(t["ac"]["t"][0] + decs[t["nom_court"]] for t in tels)
    t1c = min(min(t["ac"]["t"][-1] + decs[t["nom_court"]] for t in tels), npz["sec_A"].shape[0])
    out["iso_commun"] = iso_periode_commune(tels, decs, t0c, t1c)
    coupures = [p / 44100 for p in sorted({int(x) for x in _positions_discontinuites(a.analyse)})]
    # deux discontinuites a moins de 1 s d'ecart forment un seul evenement
    fusion = []
    for c in coupures:
        if not fusion or c - fusion[-1] > 1:
            fusion.append(c)
    out["recalage_segments"] = dict(coupures_s=fusion, telephones=recalage_par_segments(npz, tels, fusion))
    out["chocs_wav"], out["cretes_et_chocs"] = chocs_et_cretes(tels, decs, ev["impulsions"])
    figs.append(fig_chronologie(ev, npz, tels_e, figdir, None))
    figs.append(fig_spectro_tonal(bf, figdir))

    # extraits sonores des episodes tonaux (ecoute de confirmation)
    exdir = a.analyse / "extraits"
    out["extraits_tonaux"] = []
    choix = [max((e for e in ev["episodes_tonaux"] if e["famille"] == f), key=lambda e: e["emergence_max"], default=None) for f in ("A", "B")]
    for k, e in enumerate([c for c in choix if c], 1):
        d0 = max(0, e["debut"] - 5)
        dur = min(20, e["fin"] - e["debut"] + 10)
        dp.ecrire_extrait(wav, txt, d0, dur, exdir, f"tonal_{k:02d}", f"épisode tonal {e['debut']}-{e['fin']} s : {e['nature']}")
        out["extraits_tonaux"].append(dict(fichier=f"extraits/tonal_{k:02d}.WAV", debut=d0, duree=dur, nature=e["nature"]))

    out["figures"] = [p.name for p in figs]
    (a.sortie / "qualite.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print("figures :", ", ".join(p.name for p in figs))


if __name__ == "__main__":
    main()
