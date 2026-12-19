# -*- coding: utf-8 -*-
"""Redaction de synthese.md a partir des resultats de depouillement.py.
Ne contient que des valeurs calculees ; les commentaires d'interpretation
viennent d'un fichier optionnel notes.md place dans le dossier de sortie
(insere tel quel en tete du rapport)."""
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

import depouillement as dp

fmt = dp.fmt


def heure(dt):
    return dt.strftime("%d/%m/%Y %H:%M:%S") if dt else "—"


def mmss(s):
    s = int(round(s))
    return f"{s // 60}:{s % 60:02d}"


def heure_epoch(t):
    """Heure systeme d'un telephone (UTC) en heure de Paris (UTC+1 en novembre)."""
    return datetime.fromtimestamp(t, timezone(timedelta(hours=1))).strftime("%d/%m/%Y %H:%M:%S,%f")[:-3]


def rediger(out, wav, txt, au, tels, sync, att, trans, extraits, gps_diag, attente, figs, cfg):
    L = []
    w = L.append
    rel = lambda p: Path(p).relative_to(out).as_posix()
    w(f"# Synthèse du dépouillement : {wav.name}\n")
    w(f"Généré par `outils/depouillement/depouillement.py` le {datetime.now().strftime('%d/%m/%Y %H:%M')}. "
      "Toutes les valeurs ci-dessous sont calculées ; rien n'est estimé à la main.\n")
    notes = out / "notes.md"
    if notes.exists():
        w(notes.read_text(encoding="utf-8").strip() + "\n")
    if attente:
        w("## Analyses en attente d'informations\n")
        for a in attente:
            w(f"- {a}")
        w("\nCompléter `roles.json` (modèle : `outils/depouillement/roles_exemple.json`) puis relancer le script.\n")

    # ------------------------------------------------------------ inventaire
    w("## 1. Inventaire\n")
    w("| Fichier | Contenu | Durée |")
    w("|---|---|---|")
    w(f"| `{wav.name}` ({wav.stat().st_size / 1e6:.0f} Mo) | {au['nch']} voies, {au['fs']} Hz, 16 bits | "
      f"{fmt(au['duree_s'], 2)} s ({mmss(au['duree_s'])}) |")
    w(f"| `{txt['chemin'].name}` | calibration : " + ", ".join(
        f"v{v} = {fmt(c, 2) if c is not None else 'A_COMPLETER'} dB" for v, c in sorted(txt['cal'].items())) +
      f" ; blocs perdus déclarés : {txt['pertes']} ; échantillons saturés déclarés : {txt['satures']} | — |")
    for t in tels:
        ac = t["ac"]
        w(f"| `{ac['ph']['nom']}` | {t['nom_court']}, accélération linéaire x/y/z, ≈ {fmt(ac['fs'], 1)} Hz, "
          f"{len(ac['t'])} échantillons ({ac['zeros_initiaux']} zéros initiaux retirés), "
          f"{len(ac['ph']['chrono']['pauses']) if ac['ph']['chrono'] else 0} pause(s) réinsérée(s) | "
          f"{fmt(ac['t'][-1] - ac['t'][0], 1)} s ({mmss(ac['t'][-1] - ac['t'][0])}) |")
    for g in gps_diag:
        w(f"| `{g['nom']}` | GPS, {g['modele']}, **{g['n_points']} point** | — |")
    w("")

    # ------------------------------------------------------------ horodatage
    w("## 2. Horodatage et synchronisation\n")
    w(f"- Début du WAV (horloge du Teensy) : **{heure(txt['debut'])}**, par {txt['methode']}. "
      f"Fin lue dans le TXT : {heure(txt['fin'])}. Heure portée par le nom du fichier : {heure(txt['debut_nom'])}"
      + (f" (écart {fmt((txt['debut'] - txt['debut_nom']).total_seconds(), 1)} s)." if txt['debut'] and txt['debut_nom'] else "."))
    for t in tels:
        ac = t["ac"]
        ch = ac["ph"]["chrono"]
        if ch:
            fin = ch["t0_sys"] + ac["t"][-1]
            w(f"- {t['nom_court']} (horloge du téléphone) : premier START {heure_epoch(ch['t0_sys'])}, "
              f"fin ≈ {heure_epoch(fin)}" + "".join(
                f" ; pause de {fmt(p['duree_s'], 3)} s à {fmt(p['t_reel'], 2)} s" for p in ch["pauses"]) + ".")
    if "tel" in sync:
        s = sync["tel"]
        w(f"\n**Téléphone / téléphone** (corrélation des enveloppes d'accélération > 1 Hz, pas de 0,1 s, tendance lente retirée) : "
          f"t({s['a']}) = t({s['b']}) + **{fmt(s['decalage_s'], 1)} s**, r = {fmt(s['r'], 2)} "
          f"(second pic hors ±5 s : r = {fmt(s['r_second'], 2)}), recouvrement {fmt(s['recouvrement_s'], 0)} s.")
        if "horloges_s" in s:
            w(f"D'après les horloges des téléphones, ce décalage serait de {fmt(s['horloges_s'], 1)} s "
              f"(écart {fmt(s['decalage_s'] - s['horloges_s'], 1)} s avec la corrélation).")
    for s in sync.get("audio", []):
        w(f"\n**Audio / {s['tel']}** (enveloppe 20-200 Hz du WAV, moyenne des 4 voies, contre enveloppe d'accélération) : "
          f"t_WAV = t_téléphone + **{fmt(s['decalage_s'], 1)} s**, r = {fmt(s['r'], 2)} "
          f"(second pic : r = {fmt(s['r_second'], 2)}), recouvrement {fmt(s['recouvrement_s'], 0)} s.")
        if "horloges_s" in s:
            w(f"D'après les horloges (Teensy et téléphone), ce décalage serait de {fmt(s['horloges_s'], 1)} s : "
              f"écart de **{fmt(s['decalage_s'] - s['horloges_s'], 1)} s** entre les deux horloges.")
    w("\nConvention : décalage à saisir dans l'onglet Trajet de l'analyseur (secondes ajoutées au temps du fichier phyphox, "
      "pauses réinsérées, pour rejoindre le temps du WAV).\n")
    for f in figs:
        if "synchronisation" in f.name:
            w(f"![Synchronisation]({rel(f)})\n")

    # ------------------------------------------------------------ audio
    w("## 3. Audio\n")
    roles = cfg.get("voies", {})
    w("| Voie | Rôle | Unité | LZeq | LAeq | LCeq | LAFmax (instant) | LCpeak (instant) | L10 | L50 | L90 |")
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for v in au["voies"]:
        k = v["voie"]
        t_laf = int(np.argmax(au["sec"]["LAFmax"][:, k]))
        t_lc = int(np.argmax(au["sec"]["LCpic"][:, k]))
        w(f"| {k} | {roles.get(str(k), 'non renseigné')} | {v['unite']} | {fmt(v['LZeq'])} | {fmt(v['LAeq'])} | {fmt(v['LCeq'])} | "
          f"{fmt(v['LAFmax'])} ({mmss(t_laf)}) | {fmt(v['LCpeak'])} ({mmss(t_lc)}) | {fmt(v['L10'])} | {fmt(v['L50'])} | {fmt(v['L90'])} |")
    w("\nLZeq, LAeq, LCeq, LAFmax et LCpeak : passe-haut 20 Hz puis pondération (comme l'analyseur). "
      "L10, L50, L90 : centiles des LAeq 1 s (L10 = niveau dépassé 10 % du temps). Instants en min:s depuis le début du WAV.\n")
    w("### Contrôles du signal brut\n")
    w("| Voie | Crête (dBFS) / TXT | RMS (dBFS) | Composante continue | Saturés (+32767 / −32768) | Zéros exacts | Plus long palier | Sauts aux frontières de bloc / témoin |")
    w("|---|---|---|---|---|---|---|---|")
    for v in au["voies"]:
        k = v["voie"]
        w(f"| {k} | {fmt(v['pic_dbfs'])} / {fmt(txt['cretes'].get(k))} | {fmt(v['rms_dbfs'])} | {fmt(v['dc_brut'], 1)} LSB "
          f"({fmt(v['dc_dbfs'])} dBFS) | {v['sat_pos']} / {v['sat_neg']} | {v['zeros']} | {v['plus_long_palier']} éch. | "
          f"{v['sauts_frontiere']} / {v['sauts_temoin']} |")
    w("\nSauts aux frontières de bloc : discontinuités > 12 fois l'écart local moyen tombant sur une frontière de bloc Teensy "
      "(multiple de 128 échantillons), comparées au même comptage au milieu des blocs (témoin). Un excès net aux frontières "
      "signalerait des blocs audio perdus, que le firmware actuel ne compte pas.\n")
    w("### Spectre Leq par tiers d'octave (non pondéré, corrigé de la courbe micro)\n")
    w("| fc (Hz) | " + " | ".join(f"voie {v['voie']}" for v in au["voies"]) + " |")
    w("|---|" + "---|" * len(au["voies"]))
    for k, f in enumerate(dp.FREQ_TIERS):
        w(f"| {f:g} | " + " | ".join(fmt(v["tiers_Z"][k]) for v in au["voies"]) + " |")
    w("\nLa bande 20 kHz dépasse fs/2 (22,05 kHz) : bande incomplète. Les bandes 20 à 40 Hz ne comptent que 3 à 6 raies "
      "de Welch (Δf = 1,35 Hz) : ±0,5 dB d'incertitude de méthode (voir vérification).\n")
    for f in figs:
        if any(s in f.name for s in ("laeq", "spectro", "spectres")):
            w(f"![{f.stem}]({rel(f)})\n")
    w("Fichiers : `niveaux_par_seconde.csv` (LZeq, LAeq, LCeq, LAFmax, LCpeak et tiers d'octave par seconde, toutes voies, "
      "séparateur « ; »), `tiers_octave_global.csv`, `resultats.json`.\n")

    # ------------------------------------------------------------ attenuation
    w("## 4. Atténuation couveuse\n")
    if att:
        w(f"Extérieur = voie {att['ext']}, intérieur = voie {att['int']}. Atténuation = Lext − Lint.\n")
        w("| fc (Hz) | " + " | ".join(f"{f:g}" for f in dp.FREQ_TIERS[:-1]) + " |")
        w("|---|" + "---|" * (len(dp.FREQ_TIERS) - 1))
        w("| dB | " + " | ".join(fmt(a) for a in att["tiers"][:-1]) + " |\n")
        w("| Minute | LAeq ext. | LAeq int. | Différence |")
        w("|---|---|---|---|")
        for m, le, li, d in att["minutes"]:
            w(f"| {m} | {fmt(le)} | {fmt(li)} | {fmt(d)} |")
    else:
        w("En attente : voies intérieure et extérieure non renseignées.\n")

    # ------------------------------------------------------------ accelerometres
    w("## 5. Accéléromètres\n")
    w("| Téléphone | Rôle | Axe | RMS brut (m/s²) | RMS 1-20 Hz | RMS 1-f_haut | f_haut (Hz) |")
    w("|---|---|---|---|---|---|---|")
    for t in tels:
        r = t["res"]
        for k in range(3):
            w(f"| {t['nom_court']} | {t['role'] or 'non renseigné'} | {dp.AXES[k]} | {fmt(r['rms_brut'][k], 3)} | "
              f"{fmt(r['rms_1_20'][k], 3)} | {fmt(r['rms_large'][k], 3)} | {fmt(r['f_haut'], 0)} |")
    w("\nRMS 1-20 Hz et 1-f_haut : intégration de la DSP de Welch (Hann, 50 %, nperseg = puissance de 2 ≥ fs, "
      "Δf ≈ 0,8 Hz), comme patient.js. Les pauses sont exclues (pas d'interpolation à travers les trous).\n")
    for t in tels:
        r = t["res"]
        if "av" not in r:
            continue
        w(f"### ISO 2631-1 : {t['nom_court']} (axe vertical {dp.AXES[t['axe']]})\n")
        w(f"- Valeur totale pondérée a_v = {fmt(r['av'], 3)} m/s² : « {r['classe']} » (échelle de l'annexe C, établie sur l'adulte).")
        w(f"- a_w par axe (x, y, z) : " + ", ".join(fmt(a, 3) for a in r["aw"]) + " m/s².")
        w(f"- VDV (x, y, z) : " + ", ".join(fmt(a, 2) for a in r["vdv"]) + f" m/s^1,75 ; total {fmt(r['vdv_total'], 2)}.")
        w(f"- MTVV (x, y, z) : " + ", ".join(fmt(a, 3) for a in r["mtvv"]) + " m/s² ; facteur de crête : " + ", ".join(fmt(a, 1) for a in r["crete"]) + ".")
        w(f"- Chocs (|a_w vertical| > {dp.FACTEUR_CHOC} × RMS = {fmt(r['seuil_choc'], 2)} m/s²) : {len(r['chocs'])}.\n")
    if trans:
        w(f"### Transmissibilité plancher → matelas\n\nPériode commune {fmt(trans['t1'] - trans['t0'], 0)} s, fs = {fmt(trans['fs'], 0)} Hz, "
          f"{trans['nseg']} segments de Welch. Voir `resultats.json` pour T(f).\n")
    for f in figs:
        if "accel" in f.name:
            w(f"![{f.stem}]({rel(f)})\n")

    # ------------------------------------------------------------ GPS
    w("## 6. GPS\n")
    for g in gps_diag:
        w(f"**`{g['nom']}`** : {g['modele']}. `Raw Data.csv` = {g['taille_csv']} octets, en-têtes présents "
          f"({len(g['entetes'])} colonnes : {', '.join(g['entetes'][:4])}…), **{g['n_points']} ligne de données**.")
        w("Événements de `meta/time.csv` (heure du téléphone) : " + " ; ".join(
            f"{e['evenement']} {heure_epoch(e['t_sys'])[11:19]}" for e in g["evts"]) +
          (". L'acquisition tournait encore au moment de l'export (dernier événement = START)." if g["en_cours_a_l_export"] else "."))
        w("")
    if len(gps_diag) >= 2:
        memes = all(a["brut_time"] == gps_diag[0]["brut_time"] and a["brut_csv"] == gps_diag[0]["brut_csv"] for a in gps_diag[1:])
        w(f"Les {len(gps_diag)} archives GPS ont un contenu {'identique (même session exportée plusieurs fois)' if memes else 'différent'}.\n")

    # ------------------------------------------------------------ extraits
    w("## 7. Extraits WAV (30 s, échantillons recopiés sans modification)\n")
    w("| Fichier | Début (min:s du WAV) | Heure (Teensy) | Motif |")
    w("|---|---|---|---|")
    for k, (d, m) in enumerate(extraits, 1):
        h = (txt["debut"] + timedelta(seconds=d)).strftime("%H:%M:%S") if txt["debut"] else "—"
        w(f"| `extraits/extrait_{k:02d}.WAV` | {mmss(d)} | {h} | {m} |")
    w("\nChaque extrait a son TXT (calibration recopiée) : il s'ouvre directement dans l'analyseur.\n")

    # ------------------------------------------------------------ limites
    w("## 8. Limites\n")
    w("- Calibration : étalonnage du 21/09/2026 à 94 dB (valeurs du TXT) ; correction de la courbe **typique** du MP23ABS1 "
      "sur les spectres et tiers d'octave seulement, pas sur les niveaux globaux.")
    w("- Synchronisation : à environ 1 s près au mieux (comparaison de spectres moyennés, pas de fonction de transfert complexe). "
      "Les heures du Teensy et des téléphones ne concordent pas : les décalages retenus sont ceux de la corrélation.")
    w("- ISO 2631-1 est établie sur l'adulte assis : pour un nouveau-né, les valeurs servent à comparer des phases, véhicules "
      "ou supports, pas à juger un risque.")
    w("- Téléphones : accéléromètres MEMS non étalonnés, fréquence d'échantillonnage irrégulière (rééchantillonnage linéaire), "
      "« accélération linéaire » calculée par le téléphone (gravité retirée par fusion de capteurs).")
    w("- Tiers d'octave basses fréquences : 3 à 6 raies de Welch entre 20 et 40 Hz (±0,5 dB de méthode).")
    (out / "synthese.md").write_text("\n".join(L) + "\n", encoding="utf-8")
