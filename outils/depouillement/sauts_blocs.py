# -*- coding: utf-8 -*-
"""Positions des sauts anormaux d'un WAV Teensy long, lu par morceaux :
meme critere que depouillement.analyser_audio (|diff| > 12 x moyenne locale
des 8 voisins + 1), classe selon la position dans le bloc de 128 echantillons
(frontiere = indice multiple de 128, temoin = indice 64 modulo 128).

Usage :
  python sauts_blocs.py WAV SORTIE_JSON"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parent))
import depouillement as dp  # noqa: E402


def sauts(chemin, bloc_s=30):
    info = sf.info(str(chemin))
    fs, nch = info.samplerate, info.channels
    noyau = np.ones(9) / 8.0
    noyau[4] = 0
    res = [dict(frontiere=[], temoin=[], autres=0) for _ in range(nch)]
    lus = 0
    prec = None
    for blk in sf.blocks(str(chemin), blocksize=bloc_s * fs, dtype="int16", always_2d=True):
        xb = blk.astype(np.float64)
        x = xb if prec is None else np.vstack([prec, xb])
        g0 = lus - (0 if prec is None else 1)
        d = np.abs(np.diff(x, axis=0))
        gidx = g0 + 1 + np.arange(len(d))
        for c in range(nch):
            ref = np.convolve(d[:, c], noyau, mode="same") + 1.0
            fort = d[:, c] / ref > 12
            r = gidx % dp.TAILLE_BLOC_TEENSY
            res[c]["frontiere"] += [int(i) for i in gidx[fort & (r == 0)]]
            res[c]["temoin"] += [int(i) for i in gidx[fort & (r == 64)]]
            res[c]["autres"] += int((fort & (r != 0) & (r != 64)).sum())
        prec = xb[-1:].copy()
        lus += len(blk)
    # positions communes a au moins 3 voies : signature d'un bloc perdu (toutes les voies a la fois)
    toutes = {}
    for c in range(nch):
        for i in res[c]["frontiere"]:
            toutes[i] = toutes.get(i, 0) + 1
    communes = sorted(i for i, k in toutes.items() if k >= 3)
    return dict(fs=fs, n=int(info.frames), duree_s=info.frames / fs, voies=res, communes=communes,
                communes_s=[i / fs for i in communes])


if __name__ == "__main__":
    r = sauts(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(r, indent=1), encoding="utf-8")
    print(f"{len(r['communes'])} sauts communs a >= 3 voies :", [round(s, 3) for s in r["communes_s"]][:50])
    for c, v in enumerate(r["voies"]):
        print(f"voie {c} : frontiere {len(v['frontiere'])}, temoin {len(v['temoin'])}, autres positions {v['autres']}")
