#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compare depouillement.py a js/dsp.js (l'analyseur, execute par Node) sur un
extrait d'un vrai enregistrement : memes niveaux globaux, LAeq 1 s et tiers
d'octave a 0,1 dB pres attendus.

Usage : python comparer_dsp_js.py Data/2026-11-26_ambulance/103711.WAV [duree_s=60] [dossier_tmp]
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import depouillement as dp  # noqa: E402


def main():
    wav = Path(sys.argv[1])
    duree = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
    tmp = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(tempfile.mkdtemp(prefix="cmp_dsp_"))
    tmp.mkdir(parents=True, exist_ok=True)
    txt = dp.lire_txt(wav.with_suffix(".TXT"))
    info = sf.info(str(wav))
    x, fs = sf.read(str(wav), frames=int(duree * info.samplerate), dtype="int16", always_2d=True)
    ext_wav, ext_txt = tmp / "EXTRAIT.WAV", tmp / "EXTRAIT.TXT"
    sf.write(str(ext_wav), x, fs, subtype="PCM_16")
    ext_txt.write_text(txt["texte"], encoding="utf-8")
    js = json.loads(subprocess.run(["node", str(Path(__file__).with_name("comparer_dsp_js.js")), str(ext_wav), str(ext_txt)],
                                   capture_output=True, text=True, check=True).stdout)
    py = dp.analyser_audio(ext_wav, dp.lire_txt(ext_txt), bloc_s=7, journal=lambda *_: None)
    ecart_max = 0.0
    print(f"Extrait : {duree:g} premières secondes de {wav.name} ; Python lu par blocs de 7 s, dsp.js en une fois.")
    print(f"{'voie':<5}{'indicateur':<26}{'dsp.js':>9}{'Python':>9}{'écart':>9}")
    for v, (j, p) in enumerate(zip(js["voies"], py["voies"])):
        for cle in ("LZeq", "LAeq", "LCeq", "LAFmax", "LCpeak"):
            e = p[cle] - j[cle]
            ecart_max = max(ecart_max, abs(e))
            print(f"{v:<5}{cle:<26}{j[cle]:9.2f}{p[cle]:9.2f}{e:9.3f}")
        la1 = dp.db(py["sec"]["A"][:, v], py["prefs"][v])
        e1 = float(np.max(np.abs(la1 - np.array(j["laeq1s"]))))
        ez = float(np.nanmax(np.abs(np.array(p["tiers_Z"]) - np.array(j["tiers_Z"], float))))
        ea = float(np.nanmax(np.abs(np.array(p["tiers_A"]) - np.array(j["tiers_A"], float))))
        ecart_max = max(ecart_max, e1, ez, ea)
        print(f"{v:<5}{'LAeq 1 s (écart max)':<26}{'':>9}{'':>9}{e1:9.3f}")
        print(f"{v:<5}{'tiers d’octave Z (max)':<26}{'':>9}{'':>9}{ez:9.3f}")
        print(f"{v:<5}{'tiers d’octave A (max)':<26}{'':>9}{'':>9}{ea:9.3f}")
    print(f"\nÉcart maximal : {ecart_max:.3f} dB -> {'OK (< 0,1 dB)' if ecart_max < 0.1 else 'ÉCHEC'}")
    return 0 if ecart_max < 0.1 else 1


if __name__ == "__main__":
    sys.exit(main())
