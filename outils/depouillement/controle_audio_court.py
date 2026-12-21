# -*- coding: utf-8 -*-
"""Controle qualite et niveaux d'un WAV Teensy court (lu en entier), sans
interpretation : memes calculs que depouillement.analyser_audio, plus la
position des sauts aux frontieres de blocs de 128 echantillons et la marge
au bruit propre de la chaine (qualite.plancher_chaine).

Usage :
  python controle_audio_court.py WAV SORTIE [--txt TXT] [--cal-de TXT_AUTRE]
--cal-de : si le WAV n'a pas de TXT, calibration empruntee a un autre TXT
(signale comme hypothese dans les resultats)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parent))
import depouillement as dp  # noqa: E402
import qualite as qu  # noqa: E402
import style_analyseur as st  # noqa: E402

st.appliquer()


def positions_sauts(x, seuil=12):
    """Indices des sauts anormaux (meme critere que analyser_audio) : frontiere et temoin."""
    d = np.abs(np.diff(x.astype(np.float64), axis=0))
    noyau = np.ones(9) / 8.0
    noyau[4] = 0
    out = []
    for c in range(x.shape[1]):
        ref = np.convolve(d[:, c], noyau, mode="same") + 1.0
        idx = np.flatnonzero(d[:, c] / ref > seuil) + 1
        out.append(dict(frontiere=[int(i) for i in idx if i % dp.TAILLE_BLOC_TEENSY == 0],
                        temoin=[int(i) for i in idx if i % dp.TAILLE_BLOC_TEENSY == 64]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", type=Path)
    ap.add_argument("sortie", type=Path)
    ap.add_argument("--txt", type=Path)
    ap.add_argument("--cal-de", type=Path)
    a = ap.parse_args()
    out = a.sortie
    (out / "figures").mkdir(parents=True, exist_ok=True)
    txt_path = a.txt or next((p for p in (a.wav.with_suffix(".TXT"), a.wav.with_suffix(".txt")) if p.exists()), None)
    hyp = None
    if txt_path:
        txt = dp.lire_txt(txt_path)
    else:
        if not a.cal_de:
            raise SystemExit("Pas de TXT : donner --cal-de")
        txt = dict(dp.lire_txt(a.cal_de))
        txt.update(debut=None, fin=None, duree_s=None, pertes=None, satures=None, debut_nom=None)
        hyp = f"pas de TXT ; calibration empruntée à {a.cal_de.name} (même enregistreur, même jour)"
    au = dp.analyser_audio(a.wav, txt, journal=lambda *_: None)
    x, fs = sf.read(str(a.wav), dtype="int16")
    sauts = positions_sauts(x)
    s_ = a.wav.stem
    R = dict(wav=a.wav.name, txt=txt_path.name if txt_path else None, hypothese_calibration=hyp,
             heure_nom_fichier=f"{s_[0:2]}:{s_[2:4]}:{s_[4:6]}" if len(s_) == 6 and s_.isdigit() else None,
             duree_s=au["duree_s"], fs=au["fs"], nch=au["nch"],
             txt_debut=str(txt.get("debut")) if txt.get("debut") else None, txt_fin=str(txt.get("fin")) if txt.get("fin") else None,
             txt_debut_nom=str(txt.get("debut_nom")) if txt.get("debut_nom") else None,
             txt_duree_s=txt.get("duree_s"), txt_pertes=txt.get("pertes"), txt_satures=txt.get("satures"), voies=[])
    for v in au["voies"]:
        k = v["voie"]
        la1 = dp.db(au["sec"]["A"][:, k], au["prefs"][k])
        floor, floor_a = qu.plancher_chaine(txt["cal"][k])
        tiers = np.array(v["tiers_Z"], float)
        R["voies"].append(dict(
            voie=k, cal_db=txt["cal"][k], LZeq=v["LZeq"], LAeq=v["LAeq"], LCeq=v["LCeq"], LAFmax=v["LAFmax"], LCpeak=v["LCpeak"],
            L10=v["L10"], L50=v["L50"], L90=v["L90"], LAeq_1s_min=float(la1.min()), LAeq_1s_max=float(la1.max()),
            pic_dbfs=v["pic_dbfs"], rms_dbfs=v["rms_dbfs"], dc_lsb=v["dc_brut"], sat=v["sat_pos"] + v["sat_neg"],
            zeros=v["zeros"], plus_long_palier=v["plus_long_palier"],
            sauts_frontiere=sauts[k]["frontiere"], sauts_temoin=sauts[k]["temoin"],
            sauts_frontiere_s=[i / fs for i in sauts[k]["frontiere"]],
            plancher_chaine_dBA=floor_a["total"],
            bandes_moins_10db_au_dessus_plancher=[float(f) for f, L, F in zip(dp.FREQ_TIERS, tiers, floor["total"]) if L - F < 10],
            tiers_Z=tiers.tolist()))
    lf = np.array([[v["tiers_Z"][i] for i in range(3)] for v in au["voies"]])
    R["ecart_entre_voies_20_315Hz_db"] = float(np.max(lf.max(0) - lf.min(0)))
    (out / "controle.json").write_text(json.dumps(R, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

    nom = a.wav.stem
    fig, axs = st.figure(1180, 280, n=2)
    t = np.arange(au["nsec"]) + 0.5
    for v in au["voies"]:
        k = v["voie"]
        axs[0].plot(t, dp.db(au["sec"]["A"][:, k], au["prefs"][k]), color=st.PALETTE_VOIES[k], lw=1.5, label=f"voie {k}")
        axs[1].semilogx(dp.FREQ_TIERS, v["tiers_Z"], "o-", color=st.PALETTE_VOIES[k], ms=3, lw=1.5, label=f"voie {k}")
        for s_ in R["voies"][k]["sauts_frontiere_s"]:
            axs[0].axvline(s_, color=st.PALETTE_VOIES[k], ls=":", lw=1)
    unite = "dB SPL" if au["voies"][0]["calibre"] else "dBFS"
    axs[0].set_ylabel(f"LAeq 1 s (dB(A), {unite})")
    axs[0].set_xlabel("temps depuis le début du WAV (s) ; pointillés : sauts aux frontières de blocs")
    axs[0].legend(frameon=False, ncol=4)
    axs[0].set_title(f"{a.wav.name} : niveau A par seconde" + (" (calibration empruntée)" if hyp else ""))
    axs[1].set_xlabel("fréquence centrale (Hz)")
    axs[1].set_ylabel(f"Leq par tiers d'octave ({unite})")
    axs[1].set_title("Tiers d'octave, non pondérés, sur toute la durée")
    st.enregistrer(fig, out / "figures" / f"py_{nom}_niveaux.png")
    print(json.dumps({k: v for k, v in R.items() if k != "voies"}, ensure_ascii=False, default=float))
    for v in R["voies"]:
        print({k: (round(x, 2) if isinstance(x, float) else x) for k, x in v.items() if k != "tiers_Z"})


if __name__ == "__main__":
    main()
