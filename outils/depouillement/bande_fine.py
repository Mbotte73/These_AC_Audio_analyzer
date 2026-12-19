#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DSP en bande fine par seconde (Welch, Hann 32768 points, 50 %, comme
dsp.js), limitee a 0-fmax Hz, pour quelques voies : suivi des raies (moteur)
et recherche de sons tonaux (sirene). Lecture du WAV par blocs.
Usage : python bande_fine.py Data/2026-11-26_ambulance/103711.WAV sortie.npz [voies=1,2] [fmax=2000]"""
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import depouillement as dp  # noqa: E402


def main():
    wav, sortie = Path(sys.argv[1]), Path(sys.argv[2])
    voies = [int(v) for v in (sys.argv[3] if len(sys.argv) > 3 else "1,2").split(",")]
    fmax = float(sys.argv[4]) if len(sys.argv) > 4 else 2000.0
    txt = dp.lire_txt(wav.with_suffix(".TXT"))
    info = sf.info(str(wav))
    fs, n = info.samplerate, info.frames
    N, hop = dp.NPERSEG_AUDIO, dp.NPERSEG_AUDIO // 2
    win = dp.fenetre_hann(N)
    echelle = 1 / (fs * (win**2).sum())
    freqs = np.fft.rfftfreq(N, 1 / fs)
    kmax = int(np.searchsorted(freqs, fmax)) + 1
    corr = 10 ** (-dp.correction_micro_db(freqs[:kmax]) / 10)
    gains = np.array([dp.PREF * 10 ** (txt["cal"][v] / 20) for v in voies])
    nsec = n // fs
    acc = np.zeros((nsec, len(voies), kmax), np.float64)
    cpt = np.zeros(nsec)
    tampon = np.zeros((0, len(voies)))
    debut, k_suiv = 0, 0
    for blk in sf.blocks(str(wav), blocksize=30 * fs, dtype="int16", always_2d=True):
        tampon = np.vstack([tampon, blk[:, voies] / 32768.0 * gains])
        k_der = (debut + len(tampon) - N) // hop
        if k_der >= k_suiv:
            ks = np.arange(k_suiv, k_der + 1)
            sec = ((ks * hop + N / 2) / fs).astype(int)
            ok = sec < nsec
            np.add.at(cpt, sec[ok], 1)
            for j in range(len(voies)):
                vues = np.lib.stride_tricks.sliding_window_view(tampon[:, j], N)[ks * hop - debut]
                X = np.fft.rfft(vues * win, axis=1)[:, :kmax]
                P = (X.real**2 + X.imag**2) * echelle
                P[:, 1:] *= 2
                np.add.at(acc[:, j], sec[ok], (P * corr)[ok])
            k_suiv = k_der + 1
            garde = k_suiv * hop - debut
            tampon, debut = tampon[garde:], debut + garde
    acc /= np.maximum(cpt, 1)[:, None, None]
    np.savez_compressed(sortie, psd=acc.astype(np.float32), freqs=freqs[:kmax], voies=np.array(voies), df=fs / N)
    print(f"{nsec} s x {len(voies)} voies x {kmax} raies -> {sortie}")


if __name__ == "__main__":
    main()
