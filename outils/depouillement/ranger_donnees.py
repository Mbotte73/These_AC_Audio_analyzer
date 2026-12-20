# -*- coding: utf-8 -*-
"""Rangement d'un dossier de campagne : audio\\ (WAV + TXT), accelero\\<appareil>\\,
gps\\<appareil>\\ (appareil = deviceBrand + deviceModel de meta/device.csv) et
doublons\\ pour les exports phyphox cumulatifs contenus dans un export plus recent
du meme appareil et de la meme experience (meme START).

Rien n'est supprime ni ecrase : les fichiers deja presents dans le dossier sont
deplaces (renommage, les liens physiques restent valides), les fichiers contenus
dans une archive (--archive) sont extraits en copie et verifies (taille, SHA-256).

Usage :
  python ranger_donnees.py DOSSIER [--archive ZIP_DRIVE] [--appliquer]
Sans --appliquer : affiche seulement le plan."""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import sys
import time
import zipfile
from pathlib import Path


def nom_zip(info):
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("utf-8")
    except UnicodeError:
        return info.filename


def lire_phyphox_brut(octets):
    z = zipfile.ZipFile(io.BytesIO(octets))
    dev = {}
    for l in z.read("meta/device.csv").decode("utf-8").strip().splitlines()[1:]:
        k, _, v = l.partition(",")
        dev[k.strip('"')] = v.strip('"')
    temps = z.read("meta/time.csv").decode("utf-8").strip().splitlines()[1:]
    start = next((l.split(",")[2] for l in temps if l.startswith('"START"')), None)
    raw = next(n for n in z.namelist() if n.endswith("Raw Data.csv"))
    lignes = z.read(raw).decode("utf-8").strip().splitlines()
    gps = "latitude" in lignes[0].lower()
    return dict(appareil=f"{dev.get('deviceBrand', '?')} {dev.get('deviceModel', '?')}".strip(), start=start,
                type="gps" if gps else "accelero", lignes=lignes, temps="\n".join(temps))


def contenu_dans(a, b):
    """a contenu dans b : toutes les lignes de a en tete de b, la derniere pouvant
    differer par des champs NaN completes ensuite (distance GPS)."""
    la, lb = a["lignes"], b["lignes"]
    if a.get("temps") != b.get("temps") and not str(b.get("temps", "")).startswith(str(a.get("temps", ""))):
        return False, -1      # chronologies START/PAUSE incompatibles
    if len(la) > len(lb):
        return False, 0
    diff = [k for k, (x, y) in enumerate(zip(la, lb)) if x != y]
    if not diff:
        return True, 0
    if diff == [len(la) - 1]:
        xa, xb = la[-1].split(","), lb[len(la) - 1].split(",")
        if len(xa) == len(xb) and all(u == v or u == "NaN" for u, v in zip(xa, xb)):
            return True, 1
    return False, len(diff)


def sha(octets_ou_chemin):
    h = hashlib.sha256()
    if isinstance(octets_ou_chemin, (bytes, bytearray)):
        h.update(octets_ou_chemin)
    else:
        with open(octets_ou_chemin, "rb") as f:
            for blk in iter(lambda: f.read(1 << 20), b""):
                h.update(blk)
    return h.hexdigest()


def plan(dossier: Path, archive: Path | None):
    """Liste de (source, destination, mode, note) ; mode = 'deplacer' ou 'extraire'."""
    elements = []   # (nom, lecteur d'octets, source, mode)
    for p in sorted(dossier.iterdir()):
        if p.is_file() and archive and p.resolve() == archive.resolve():
            continue
        if p.is_file() and p.suffix.lower() in (".wav", ".txt", ".zip"):
            elements.append((p.name, (lambda q=p: q.read_bytes()), p, "deplacer"))
    if archive:
        za = zipfile.ZipFile(archive)
        for info in za.infolist():
            if info.is_dir():
                continue
            n = Path(nom_zip(info)).name
            if Path(n).suffix.lower() in (".wav", ".txt", ".zip"):
                elements.append((n, (lambda i=info: za.read(i)), info, "extraire"))
    noms = [e[0] for e in elements]
    if len(noms) != len(set(noms)):
        raise SystemExit(f"Noms en double entre le dossier et l'archive : {sorted({n for n in noms if noms.count(n) > 1})}")
    actions = []
    phy = {}
    for nom, lire, src, mode in elements:
        suf = Path(nom).suffix.lower()
        if suf in (".wav", ".txt"):
            actions.append([src, Path("audio") / nom, mode, ""])
        else:
            info = lire_phyphox_brut(lire())
            phy[nom] = info
            actions.append([src, Path(info["type"]) / info["appareil"] / nom, mode, f"{info['appareil']}, START {info['start']}, {len(info['lignes']) - 1} lignes"])
    # doublons : export contenu dans un export plus recent (meme appareil, meme START)
    for nom, info in phy.items():
        # plus recent = plus de lignes, ou autant de lignes et nom d'export posterieur (heure d'export dans le nom)
        autres = [m for m, j in phy.items() if m != nom and j["appareil"] == info["appareil"] and j["start"] == info["start"]
                  and (len(j["lignes"]) > len(info["lignes"]) or (len(j["lignes"]) == len(info["lignes"]) and m > nom))]
        for m in autres:
            ok, nd = contenu_dans(info, phy[m])
            if ok:
                a = next(x for x in actions if x[1].name == nom)
                a[1] = Path("doublons") / a[1]
                a[3] += f" ; contenu dans {m}" + (" (derniere ligne : champ NaN complete)" if nd else "")
                break
    # WAV sans TXT
    stems_txt = {Path(n).stem for n in noms if n.lower().endswith(".txt")}
    for a in actions:
        if a[1].suffix.lower() == ".wav" and a[1].stem not in stems_txt:
            a[3] += "sans TXT"
    return actions, (za if archive else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dossier", type=Path)
    ap.add_argument("--archive", type=Path)
    ap.add_argument("--appliquer", action="store_true")
    a = ap.parse_args()
    actions, za = plan(a.dossier, a.archive)
    for src, dst, mode, note in actions:
        print(f"{mode:9s} {getattr(src, 'name', None) or Path(nom_zip(src)).name}  ->  {dst}   {note}")
    conflits = [dst for _, dst, _, _ in actions if (a.dossier / dst).exists()]
    if conflits:
        raise SystemExit(f"Destinations deja presentes, rien n'est fait : {conflits}")
    if not a.appliquer:
        return
    for src, dst, mode, _ in actions:
        cible = a.dossier / dst
        cible.parent.mkdir(parents=True, exist_ok=True)
        if mode == "deplacer":
            taille, empreinte = src.stat().st_size, sha(src)
            os.rename(src, cible)
            assert cible.stat().st_size == taille and sha(cible) == empreinte
        else:
            octets = za.read(src)
            with open(cible, "xb") as f:      # 'x' : jamais d'ecrasement
                f.write(octets)
            assert cible.stat().st_size == src.file_size and sha(cible) == sha(octets), cible
            t = time.mktime(src.date_time + (0, 0, -1))
            os.utime(cible, (t, t))
        print(f"OK {dst}")


if __name__ == "__main__":
    main()
