# -*- coding: utf-8 -*-
"""Recalage d'un WAV Teensy long sur un telephone accelerometre, segment par
segment entre les blocs perdus, puis raccord d'un second WAV court (trajet
unique) et report d'un troisieme appareil (GPS) par un ecart d'horloge connu.

Methode (identique a depouillement.py / qualite.recalage_par_segments) :
enveloppe 20-200 Hz du son par 0,1 s (moyenne energetique des voies) et
energie de l'acceleration > 1 Hz, tendance de 30 s retiree, correlation de
Pearson masquee. Le pic est affine par interpolation parabolique.
Convention (vol.js) : t_wav = t_tel + decalage ; t_tel = temps phyphox depuis START.

Usage :
  python recalage_trajet.py --npz analyse/2026-12-04/audio_120307/audio_intermediaire.npz
     --sauts analyse/2026-12-04/sauts_120307.json --accel ZIP --txt 120307.TXT
     --wav2 123205.WAV --txt2 123205.TXT --gps-decalage 391.3 --gps-incertitude 0.6
     --ref-resultats analyse/resultats.json --ref-qualite analyse/rapport/qualite.json
     --sortie analyse/2026-12-04/recalage"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import depouillement as dp  # noqa: E402
import style_analyseur as st  # noqa: E402

PAS = 0.1


def env_audio(dix_bf):
    return dp.lisser_soustraire(10 * np.log10(np.maximum(dix_bf.mean(1), 1e-30)), 301)


def env_tel(ac):
    t0 = ac["t"][0]
    return dp.lisser_soustraire(dp.enveloppe_accel(ac, PAS, t0, int((ac["t"][-1] - t0) / PAS) + 1), 301)


def pic(ea, et, t0, a, b, centre, demi, n_min):
    """Decalage (t_wav = t_tel + d) sur [a, b] du WAV, recherche a +/- demi autour de centre."""
    e = ea.copy()
    e[:max(0, int(a / PAS))] = np.nan
    e[int(b / PAS):] = np.nan
    lmin = int(round((centre + t0 - demi) / PAS))
    lmax = int(round((centre + t0 + demi) / PAS))
    lags, r, nn = dp.correlation_masquee(e, et, lmin, lmax, int(n_min / PAS))
    if not np.isfinite(r).any():
        return None
    i = int(np.nanargmax(r))
    # interpolation parabolique
    di = 0.0
    if 0 < i < len(r) - 1 and np.isfinite(r[i - 1]) and np.isfinite(r[i + 1]):
        den = r[i - 1] - 2 * r[i] + r[i + 1]
        if den < 0:
            di = 0.5 * (r[i - 1] - r[i + 1]) / den
    # second pic hors +/- 1 s
    r2 = r.copy()
    r2[max(0, i - 10):i + 11] = np.nan
    j = int(np.nanargmax(r2)) if np.isfinite(r2).any() else None
    return dict(decalage_s=float((lags[i] + di) * PAS - t0), r=float(r[i]), recouvrement_s=float(nn[i] * PAS),
                second_decalage_s=None if j is None else float(lags[j] * PAS - t0),
                r_second=None if j is None else float(r2[j]))


def fenetres(ea, et, t0, a, b, centre, larg=240, pas_f=60):
    out = []
    x = a
    while x + 120 <= b:
        y = min(x + larg, b)
        p = pic(ea, et, t0, x, y, centre, 2.0, 60)
        if p:
            out.append(dict(debut=x, fin=y, decalage_s=p["decalage_s"], r=p["r"]))
        x += pas_f
    return out


def hms(dt):
    return dt.strftime("%H:%M:%S.") + f"{dt.microsecond // 100000}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--npz", type=Path, required=True)
    ap.add_argument("--sauts", type=Path, required=True)
    ap.add_argument("--accel", type=Path, required=True)
    ap.add_argument("--txt", type=Path, required=True)
    ap.add_argument("--wav2", type=Path)
    ap.add_argument("--txt2", type=Path)
    ap.add_argument("--gps-decalage", type=float, help="t_horloge_tel = t_horloge_gps + D (s)")
    ap.add_argument("--gps-incertitude", type=float, default=0.0)
    ap.add_argument("--gps-start", help="heure START du GPS, horloge GPS (HH:MM:SS.sss)")
    ap.add_argument("--ref-resultats", type=Path)
    ap.add_argument("--ref-qualite", type=Path)
    ap.add_argument("--sortie", type=Path, required=True)
    a = ap.parse_args()
    out_dir = a.sortie
    (out_dir / "figures").mkdir(parents=True, exist_ok=True)
    npz = np.load(a.npz)
    txt = dp.lire_txt(a.txt)
    sauts = json.loads(a.sauts.read_text(encoding="utf-8"))
    ph = dp.lire_phyphox(a.accel)
    ac = dp.preparer_accel(ph)
    t0 = ac["t"][0]
    h_start = datetime.fromtimestamp(ac["t0_abs"])       # horloge du telephone (heure locale)
    ea, et = env_audio(npz["dix_BF"]), env_tel(ac)
    duree = sauts["duree_s"]

    # ------------------------------------------------ coupures et segments
    coup = []
    for c in sauts["communes_s"]:
        if not coup or c - coup[-1] > 1:
            coup.append(c)
    bornes = [0.0] + coup + [duree]
    glob = pic(ea, et, t0, 0, duree, 0.0, 900.0, 300)
    segs = []
    for x, y in zip(bornes[:-1], bornes[1:]):
        p = pic(ea, et, t0, x + 0.2, y - 0.2, glob["decalage_s"], 10.0, min(30.0, 0.8 * (y - x)))
        w = fenetres(ea, et, t0, x + 0.2, y - 0.2, p["decalage_s"]) if p else []
        ds = [f["decalage_s"] for f in w]
        segs.append(dict(debut_s=x, fin_s=y, duree_s=y - x, **(p or {}), fenetres=w,
                         fenetres_min=min(ds) if ds else None, fenetres_max=max(ds) if ds else None))
    pertes = [dict(position_s=c, duree_perdue_s=segs[k]["decalage_s"] - segs[k + 1]["decalage_s"])
              for k, c in enumerate(coup)]

    # ------------------------------------------------ horloge du Teensy / telephone
    fin_txt = txt["fin"]
    nom = txt.get("debut_nom")
    d_fin = segs[-1]["decalage_s"]
    h_fin_wav = h_start + timedelta(seconds=duree - d_fin)          # horloge tel a la fin du WAV
    ecart_fin = (fin_txt - h_fin_wav).total_seconds()
    d_deb = segs[0]["decalage_s"]
    h_deb_wav = h_start + timedelta(seconds=-d_deb)
    ecart_deb = (nom - h_deb_wav).total_seconds() if nom else None
    pertes_txt = ((fin_txt - nom).total_seconds() - duree) if nom else None
    horloge = dict(
        definition="ecart = horloge Teensy - horloge telephone au meme instant",
        ancre_fin=dict(heure_txt=fin_txt.isoformat(), heure_tel=hms(h_fin_wav), ecart_s=ecart_fin,
                       note="heure de fin du TXT (resolution 1 s)"),
        ancre_debut=dict(heure_nom=nom.isoformat() if nom else None, heure_tel=hms(h_deb_wav), ecart_s=ecart_deb,
                         note="heure du nom de fichier (resolution 1 s), decalage du 1er segment"),
        pertes_mesurees_s=float(sum(p["duree_perdue_s"] for p in pertes)),
        pertes_selon_txt_et_nom_s=pertes_txt,
    )

    # ------------------------------------------------ reference (26/11), meme definition
    ref = None
    if a.ref_resultats and a.ref_qualite:
        rr = json.loads(a.ref_resultats.read_text(encoding="utf-8"))
        rq = json.loads(a.ref_qualite.read_text(encoding="utf-8"))
        tel_ref = next(s for s in rr["synchronisation"]["audio"] if "HUAWEI" in s["tel"])
        segs_ref = next(t for t in rq["recalage_segments"]["telephones"] if "HUAWEI" in t["tel"])["segments"]
        deb_naif = datetime.fromisoformat(rr["txt"]["debut"])
        fin_ref = datetime.fromisoformat(rr["txt"]["fin"])
        h0_ref = deb_naif + timedelta(seconds=tel_ref["horloges_s"])
        d_ref = segs_ref[-1]["decalage_s"]
        h_fin_ref = h0_ref + timedelta(seconds=rr["txt"]["duree_s"] - d_ref)
        ref = dict(date=fin_ref.date().isoformat(), start_huawei=hms(h0_ref), decalage_dernier_segment_s=d_ref,
                   ecart_fin_s=(fin_ref - h_fin_ref).total_seconds(),
                   pertes_selon_txt_et_nom_s=(fin_ref - datetime.fromisoformat(rr["txt"]["debut_nom"])).total_seconds() - rr["txt"]["duree_s"])
        horloge["reference"] = ref
        horloge["variation_ecart_fin_s"] = ecart_fin - ref["ecart_fin_s"]
        horloge["jours_entre"] = (fin_txt - fin_ref).total_seconds() / 86400

    # ------------------------------------------------ GPS (horloge du telephone GPS)
    gps = None
    if a.gps_decalage is not None:
        gps = dict(definition="horloge telephone accelerometre = horloge GPS + D", D_s=a.gps_decalage, incertitude_s=a.gps_incertitude,
                   ecart_teensy_moins_gps_s=ecart_fin + a.gps_decalage)
        if a.gps_start:
            g = datetime.combine(h_start.date(), datetime.strptime(a.gps_start, "%H:%M:%S.%f").time())
            gps["start_gps_en_temps_tel_s"] = (g + timedelta(seconds=a.gps_decalage) - h_start).total_seconds()

    # ------------------------------------------------ demarrages, temps du telephone
    demarrages = dict(teensy_s=-d_deb, telephone_s=0.0)
    if gps and "start_gps_en_temps_tel_s" in gps:
        demarrages["gps_s"] = gps["start_gps_en_temps_tel_s"]
    demarrages["etendue_s"] = max(demarrages.values()) - min(demarrages.values())

    # ------------------------------------------------ second WAV (raccord)
    raccord = None
    sec2 = None
    if a.wav2 and a.txt2:
        txt2 = dp.lire_txt(a.txt2)
        au2 = dp.analyser_audio(a.wav2, txt2, journal=lambda *_: None)
        trou_txt = (txt2["debut"] - fin_txt).total_seconds()      # debut2 = fin2 - duree2
        t_tel_debut2_txt = duree - d_fin + trou_txt               # en temps du telephone
        ea2 = env_audio(au2["dix"]["BF"])
        # correlation sur le WAV court : 301 points de lissage > duree -> tendance retiree sur 51 points
        ea2 = dp.lisser_soustraire(10 * np.log10(np.maximum(au2["dix"]["BF"].mean(1), 1e-30)), 51)
        et51 = dp.lisser_soustraire(dp.enveloppe_accel(ac, PAS, t0, int((ac["t"][-1] - t0) / PAS) + 1), 51)
        p2 = pic(ea2, et51, t0, 0, au2["duree_s"], -t_tel_debut2_txt, 10.0, 10.0)
        raccord = dict(fichier=a.wav2.name, duree_s=au2["duree_s"], debut_txt=txt2["debut"].isoformat(), fin_txt=txt2["fin"].isoformat(),
                       trou_selon_txt_s=trou_txt, t_tel_debut_selon_txt_s=t_tel_debut2_txt,
                       correlation=p2, t_tel_debut_selon_correlation_s=None if not p2 else -p2["decalage_s"],
                       sauts_frontiere=[v["sauts_frontiere"] for v in au2["voies"]])
        sec2 = au2

    # ------------------------------------------------ niveaux par seconde, temps du telephone
    lignes = []
    prefs = npz["prefs"]
    n1 = npz["sec_A"].shape[0]
    for s in range(n1):
        k = int(np.searchsorted(bornes, s + 0.5) - 1)
        k = min(max(k, 0), len(segs) - 1)
        if any(abs(s + 0.5 - c) < 0.5 for c in coup):
            continue                                       # seconde a cheval sur une coupure
        th = s + 0.5 - segs[k]["decalage_s"]
        lignes.append(dict(fichier="120307", t_wav=s + 0.5, segment=k, t_tel=th,
                           la=[float(dp.db(npz["sec_A"][s, v], prefs[v])) for v in range(npz["sec_A"].shape[1])]))
    if sec2 is not None:
        t_d2 = raccord["t_tel_debut_selon_txt_s"]
        for s in range(sec2["nsec"]):
            lignes.append(dict(fichier=a.wav2.stem, t_wav=s + 0.5, segment=len(segs), t_tel=t_d2 + s + 0.5,
                               la=[float(dp.db(sec2["sec"]["A"][s, v], sec2["prefs"][v])) for v in range(sec2["nch"])]))
    with open(out_dir / "trajet_par_seconde.csv", "w", encoding="utf-8", newline="") as f:
        cols = ["fichier", "t_wav_s", "segment", "t_tel_s", "heure_tel"] + (["heure_gps"] if gps else []) + [f"v{v}_LAeq_1s" for v in range(4)]
        f.write(";".join(cols) + "\n")
        for l in lignes:
            h = h_start + timedelta(seconds=l["t_tel"])
            row = [l["fichier"], f"{l['t_wav']:.1f}", str(l["segment"]), f"{l['t_tel']:.2f}", hms(h)]
            if gps:
                row.append(hms(h - timedelta(seconds=a.gps_decalage)))
            row += [f"{x:.2f}" for x in l["la"]]
            f.write(";".join(row) + "\n")

    res = dict(wav=dict(duree_s=duree, coupures_s=coup, sauts=sauts["communes_s"]), global_=glob, segments=segs, pertes=pertes,
               horloge=horloge, gps=gps, demarrages_temps_tel_s=demarrages, raccord=raccord,
               telephone=dict(modele=ph["modele"], start=hms(h_start), fin_s=float(ac["t"][-1])))
    (out_dir / "recalage.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    figure_controle(ea, et, t0, segs, coup, duree, lignes, raccord, out_dir / "figures")
    print(json.dumps(dict(segments=[(round(s["debut_s"], 3), round(s["decalage_s"], 3), round(s["r"], 3), s.get("r_second") and round(s["r_second"], 3),
                                     s["fenetres_min"] and round(s["fenetres_min"], 2), s["fenetres_max"] and round(s["fenetres_max"], 2)) for s in segs],
                          pertes=pertes, horloge=horloge, gps=gps, demarrages=demarrages, raccord=raccord), indent=1, default=str, ensure_ascii=False))


def figure_controle(ea, et, t0, segs, coup, duree, lignes, raccord, dossier):
    st.appliquer()
    fig, axs = st.figure(1180, 250, n=3)
    # 1) trajet entier : LAeq moyen (energetique) et enveloppe accel, temps du telephone
    ax = axs[0]
    tt = np.array([l["t_tel"] for l in lignes])
    la = np.array([10 * np.log10(np.mean(10 ** (np.array(l["la"]) / 10))) for l in lignes])
    f2 = np.array([l["fichier"] != "120307" for l in lignes])
    ax.plot(tt[~f2] / 60, la[~f2], lw=0.7, color=st.PALETTE_VOIES[0], label="120307, LAeq 1 s (moyenne des 4 voies)")
    if f2.any():
        ax.plot(tt[f2] / 60, la[f2], lw=0.9, color=st.PALETTE_VOIES[1], label=f"{raccord['fichier']}, LAeq 1 s")
    for c, s in zip(coup, segs[1:]):
        ax.axvline((c - s["decalage_s"]) / 60, color=st.GRIS_REF, ls=(0, (5, 4)), lw=1)
    ax.set_xlabel("temps depuis START du Huawei (min)")
    ax.set_ylabel("dB(A)")
    ax.set_title("Trajet raccordé dans le temps du Huawei (traits : blocs perdus du WAV)", loc="left")
    ax.legend(fontsize=8, loc="lower center")
    # 2) et 3) zooms de 60 s autour de chaque coupure : enveloppes apres recalage par segment
    for ax, c, k in zip(axs[1:], coup[-2:], range(len(coup) - 2, len(coup))):
        k = coup.index(c)
        for kk in (k, k + 1):
            d = segs[kk]["decalage_s"]
            a_, b_ = (c - 40, c) if kk == k else (c, c + 40)
            i0, i1 = int(max(a_, 0) / PAS), int(min(b_, duree) / PAS)
            tw = np.arange(i0, i1) * PAS
            ax.plot((tw - d), ea[i0:i1], color=st.PALETTE_VOIES[0], lw=0.9, label="son 20-200 Hz" if kk == k else None)
            j0 = int((tw[0] - d - t0) / PAS)
            jj = np.clip(np.arange(j0, j0 + len(tw)), 0, len(et) - 1)
            ax.plot((tw - d), et[jj] * np.nanstd(ea[i0:i1]) / max(np.nanstd(et[jj]), 1e-9), color=st.PALETTE_VOIES[2], lw=0.9,
                    label="accélération (échelle ajustée)" if kk == k else None)
        ax.axvline(c - segs[k + 1]["decalage_s"], color=st.GRIS_REF, ls=(0, (5, 4)), lw=1)
        ax.set_title(f"Coupure à {c:.3f} s du WAV : décalage {segs[k]['decalage_s']:.2f} s avant, {segs[k + 1]['decalage_s']:.2f} s après"
                     .replace(".", ","), loc="left")
        ax.set_xlabel("temps du Huawei (s)")
        ax.legend(fontsize=8)
    st.enregistrer(fig, dossier / "py_recalage_trajet.png")


if __name__ == "__main__":
    main()
