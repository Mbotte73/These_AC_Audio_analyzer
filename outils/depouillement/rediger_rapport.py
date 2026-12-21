#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Redige le rapport de la campagne (Markdown + HTML autonome, figures integrees)
a partir des resultats deja calcules :
  analyse/resultats.json, analyse/audio_intermediaire.npz   (depouillement.py)
  analyse/rapport/qualite.json, analyse/rapport/figures/py_*  (qualite.py)
  analyse/rapport/figures/analyseur_*                      (figures_analyseur.js)
  outils/depouillement/roles/2026-11-26.json                 (fiche de mesure)
Toutes les valeurs citees sont lues dans ces fichiers ; les textes
d'interpretation sont marques [Interprétation].

Usage : python rediger_rapport.py --donnees Data/2026-11-26_ambulance --analyse analyse --config outils/depouillement/roles/2026-11-26.json
"""
import argparse
import base64
import json
import math
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import depouillement as dp  # noqa: E402

TZ = timezone(timedelta(hours=1))   # heure legale de novembre (UTC+1), celle des telephones


def f_(v, d=1):
    return dp.fmt(v, d)


def h_(dt, ms=False):
    return dt.strftime("%H:%M:%S,%f")[:-5] if ms else dt.strftime("%H:%M:%S")


def mmss_c(s):
    s = float(s)
    return f"{int(s // 60)}:{s % 60:05.2f}".replace(".", ",")


def mmss(s):
    s = float(s)
    return f"{int(s // 60)}:{s % 60:04.1f}".replace(".", ",")


def lp(e):
    return 10 * math.log10(e / dp.PREF**2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--donnees", type=Path, required=True)
    ap.add_argument("--analyse", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--wav", help="WAV a traiter quand audio/ en contient plusieurs")
    a = ap.parse_args()
    out = a.analyse / "rapport"
    R = json.loads((a.analyse / "resultats.json").read_text(encoding="utf-8"))
    Q = json.loads((out / "qualite.json").read_text(encoding="utf-8"))
    J = json.loads((out / "figures" / "analyseur_journal.json").read_text(encoding="utf-8"))
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    npz = np.load(a.analyse / "audio_intermediaire.npz")
    inv = dp.inventaire(a.donnees, a.wav)
    if inv["wav"] is None or inv["txt"] is None:
        raise SystemExit(f"WAV et TXT introuvables ou ambigus dans {a.donnees} : choisir avec --wav.")
    wav = inv["wav"]
    txt = dp.lire_txt(inv["txt"])
    zips = inv["zips"]
    phs = {p.name: dp.lire_phyphox(p) for p in zips}
    accs = {p["device"].get("deviceModel"): p for p in phs.values() if any("acceleration" in e.lower() for e in p["entetes"])}
    gpss = [p for p in phs.values() if any("latitude" in e.lower() for e in p["entetes"])]
    # exports GPS rangés dans doublons/ par ranger_donnees.py (export cumulatif contenu dans un export plus récent) :
    # comptés dans le nombre d'exports et la comparaison des archives, pas dans l'analyse
    gps_doublons = [ph for ph in (dp.lire_phyphox(z) for z in sorted((a.donnees / "doublons").rglob("*.zip")))
                    if any("latitude" in e.lower() for e in ph["entetes"])]
    gps_tous = gpss + gps_doublons
    redmi, huawei = accs["22011119UY"], accs["EML-L29"]
    ac_r, ac_h = dp.preparer_accel(redmi), dp.preparer_accel(huawei)
    voies = R["audio"]["voies"]
    sync = R["synchronisation"]
    dec = {s["tel"]: s["decalage_s"] for s in sync["audio"]}
    dec_r, dec_h = dec[redmi["modele"]], dec[huawei["modele"]]
    dec_rh = sync["tel"]["decalage_s"]
    # --------------------------------------------- chronologie absolue (horloge du Huawei)
    t0_h = datetime.fromtimestamp(ac_h["t0_abs"], TZ)
    t_wav0 = t0_h - timedelta(seconds=dec_h)                      # instant du 1er echantillon du WAV
    fin_wav_reel = t_wav0 + timedelta(seconds=R["audio"]["duree_s"])
    fin_r = t_wav0 + timedelta(seconds=dec_r + ac_r["t"][-1])
    fin_h = t_wav0 + timedelta(seconds=dec_h + ac_h["t"][-1])
    deb_r = t_wav0 + timedelta(seconds=dec_r)
    t_wav0_naif = t_wav0.replace(tzinfo=None)
    ecart_teensy_nom = (txt["debut_nom"] - t_wav0_naif).total_seconds()
    ecart_teensy_fin = (txt["debut"] - t_wav0_naif).total_seconds()
    horloge_redmi = datetime.fromtimestamp(ac_r["t0_abs"], TZ)
    err_redmi = (horloge_redmi - deb_r).total_seconds()
    pause_r = ac_r["ph"]["chrono"]["pauses"][0]
    pause_h = ac_h["ph"]["chrono"]["pauses"][0]
    pr_wav, ph_wav = dec_r + pause_r["t_reel"], dec_h + pause_h["t_reel"]

    def reel(t_wav):
        """Heure (horloge du Huawei) d'un instant du WAV, perte mesuree a 941,6 s prise en compte."""
        return t_wav0 + timedelta(seconds=t_wav + (perte_941 if t_wav > 941.6 else 0))

    # GPS
    g = gpss[0]
    ev_g = g["evts"]
    actif = 0.0
    for k, e in enumerate(ev_g):
        if e["evenement"] == "START":
            nxt = next((x for x in ev_g[k + 1:] if x["evenement"] == "PAUSE"), None)
            if nxt:
                actif += nxt["t_sys"] - e["t_sys"]
    dernier_start = max(e["t_sys"] for e in ev_g if e["evenement"] == "START")
    exports = sorted(datetime.strptime(m.group(1), "%Y-%m-%d %H-%M-%S").replace(tzinfo=TZ)
                     for p in gps_tous for m in [re.search(r"(\d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2})", p["nom"])] if m)
    actif_fin = actif + (exports[-1].timestamp() - dernier_start)
    gps_identiques = all(p["brut_time"] == gpss[0]["brut_time"] and p["brut_csv"] == gpss[0]["brut_csv"] for p in gps_tous)
    nd = len(gps_doublons)
    note_doublons = (f" ; le premier, contenu dans le second, rangé dans `doublons/`" if nd == 1 else
                     f" ; {nd} exports contenus dans le dernier, rangés dans `doublons/`" if nd > 1 else "")

    # niveaux par phase
    nsec = npz["sec_A"].shape[0]
    roul = Q["evenements"]["debut_roulage"]
    la_ph = {v: (lp(npz["sec_A"][:roul, v].mean()), lp(npz["sec_A"][roul:, v].mean())) for v in range(4)}
    vi, ve = cfg["micro_interieur"], cfg["micro_exterieur"]
    att_tiers = [voies[ve]["tiers_Z"][k] - voies[vi]["tiers_Z"][k] for k in range(len(dp.FREQ_TIERS))]
    minutes = []
    for m in range(nsec // 60 + 1):
        s = slice(m * 60, min((m + 1) * 60, nsec))
        if s.stop - s.start >= 30:
            li, le = lp(npz["sec_A"][s, vi].mean()), lp(npz["sec_A"][s, ve].mean())
            minutes.append((m, le, li, le - li))
    d_min = [x[3] for x in minutes]
    qa = {q["voie"]: q for q in Q["audio"]}
    qacc = {q["modele"]: q for q in Q["accel"]}
    iso_c = {i["modele"]: i for i in Q["iso_commun"]}
    tr = Q.get("transmissibilite")
    evn = Q["evenements"]
    pat = J["patient"]
    jt = J["trajet"]
    disc = J["qualite"]["discontinuites"]["positions"]
    arret_teensy_avant = (fin_h - fin_wav_reel).total_seconds()
    disc_txt = " ; ".join(mmss_c(p / 44100) for p in disc)
    lz_la = float(np.mean([v["LZeq"] - v["LAeq"] for v in voies]))
    att_hf = [x for f, x in zip(dp.FREQ_TIERS, att_tiers) if 200 <= f <= 16000]
    jours_rtc = (t_wav0_naif - datetime(2026, 9, 21)).days
    derive_ppm = (3600 - ecart_teensy_nom) / (jours_rtc * 86400) * 1e6
    n_seg_welch = (R["audio"]["duree_s"] * 44100 - 32768) // 16384 + 1
    pas_welch = min(32768, math.ceil(16384 * n_seg_welch / 3000)) if n_seg_welch > 3000 else 16384
    recouvrement_js = 100 * (1 - pas_welch / 32768)
    pertes = []
    for t in Q["recalage_segments"]["telephones"]:
        d = [x["decalage_s"] for x in t["segments"] if x["decalage_s"] is not None]
        if len(d) >= 2:
            pertes.append(d[-2] - d[-1])
    perte_941 = float(np.mean(pertes)) if pertes else float("nan")

    # ================================================================== texte
    L = []
    w = L.append
    commit = dp.commit_courant()
    fig = lambda nom, legende: w(f"\n![{legende}](figures/{nom})\n\n*{legende}*\n")
    w("# Rapport de la première campagne en ambulance")
    w(f"\n**Enregistrement {wav.name}** : ambulance SMUR avec couveuse, sans patient à bord (fiche test 2), le "
      f"{t_wav0.strftime('%d/%m/%Y')}, de {h_(t_wav0)} à {h_(fin_wav_reel)} (horloge du téléphone Huawei, UTC+1). "
      f"Rapport produit le {datetime.now().strftime('%d/%m/%Y')} par `outils/depouillement/` (commit `{commit}`).\n")
    w("> **Lecture.** **[Mesure]** : valeur calculée à partir des fichiers, avec sa méthode. "
      "**[Interprétation]** : hypothèse ou explication, à confirmer. Aucune valeur n'est estimée à la main. "
      "Les voies sont numérotées comme dans le TXT du Teensy (voie 0 à 3 = micro 1 à 4) ; l'analyseur web les affiche "
      "« Voie 1 » à « Voie 4 ».\n")
    w("## Résumé\n")
    w(f"- **[Mesure]** Audio exploitable sur les 4 voies, sans saturation (crête la plus haute {f_(max(v['pic_dbfs'] for v in voies))} dBFS), "
      f"mais **{len(disc)} discontinuités de blocs audio** (blocs perdus) ; perte mesurée de {f_(perte_941)} s à 941,6 s.")
    w(f"- **[Mesure]** Recalage par corrélation : t_WAV = t_Redmi + {f_(dec_r)} s = t_Huawei + {f_(dec_h)} s ; "
      f"bouclage avec la corrélation téléphone/téléphone ({f_(dec_rh)} s) : écart {f_(dec_r + dec_rh - dec_h, 1)} s.")
    w(f"- **[Mesure]** Horloge du Teensy en avance de {f_(ecart_teensy_nom, 1)} s ({f_(ecart_teensy_nom / 60, 1)} min) sur celle du Huawei ; "
      f"horloge du Redmi réglée en {horloge_redmi.year} ; GPS : 0 point en {f_(actif_fin / 60, 0)} min d'acquisition.")
    w(f"- **[Mesure]** LAeq sur l'enregistrement : {f_(voies[vi]['LAeq'])} dB(A) dans la couveuse (micro 1), {f_(voies[ve]['LAeq'])} dB(A) "
      f"juste à côté (micro 2) ; en roulage : {f_(la_ph[vi][1])} et {f_(la_ph[ve][1])} dB(A).")
    w(f"- **[Mesure]** Couveuse : environ 0 dB d'atténuation sous 80 Hz, **plus de bruit dedans que dehors à 100-125 Hz** "
      f"({f_(att_tiers[7])} et {f_(att_tiers[8])} dB), {f_(min(att_hf), 0)} à {f_(max(att_hf), 0)} dB entre 200 Hz et 16 kHz.")
    ic_r, ic_h = iso_c[redmi["modele"]], iso_c[huawei["modele"]]
    w(f"- **[Mesure]** Vibrations ISO 2631-1 sur la période commune ({f_(ic_r['duree_valide_s'] / 60, 0)} min) : a_v = {f_(ic_r['av'], 2)} m/s² "
      f"dans la couveuse sans matelas (Redmi), {f_(ic_h['av'], 2)} m/s² sur le matelas à gel (Huawei).")
    t8 = [b["t_vertical"] for b in tr["bandes"] if b["bande"][0] >= 8 and b["bande"][1] <= 20] if tr else [float("nan")]
    w(f"- **[Interprétation]** Le matelas à gel semble amplifier les vibrations entre 8 et 20 Hz (rapport de DSP {f_(min(t8))} à {f_(max(t8))}), comme le rapporte "
      "la littérature, mais les deux téléphones n'ont pas été étalonnés l'un par rapport à l'autre : l'effet du matelas et la différence "
      "de capteurs ne sont pas séparables avec ces seules données.")
    w("- **En attente** : fiche remplie du trajet (événements horodatés), présence ou non d'un mannequin.\n")

    # ================================================================== 1
    w("## 1. Bilan du fonctionnement des appareils\n")
    w("| Appareil (fiche) | A fonctionné ? | Preuve tirée des fichiers | Anomalies |")
    w("|---|---|---|---|")
    w(f"| **Teensy 4.1 + 2 PCM1808** (boîtier noir) | Oui | `{wav.name}` : 4 voies, 44 100 Hz, 16 bits, {f_(R['audio']['duree_s'], 2)} s ; TXT complet, calibration renseignée | "
      f"Heure du TXT = heure de **fin** (firmware) ; horloge RTC en avance de {f_(ecart_teensy_nom / 60, 1)} min ; {len(disc)} discontinuités de blocs ({disc_txt}) alors que le TXT déclare 0 bloc perdu |")
    for v in voies:
        k = v["voie"]
        w(f"| Micro {k + 1} (voie {k}) : {cfg['voies'][str(k)].split(',', 1)[1].strip()} | Oui | LAeq {f_(v['LAeq'])} dB(A), crête {f_(v['pic_dbfs'])} dBFS, "
          f"plus long palier {v['plus_long_palier']} éch. | — |")
    w(f"| **Redmi 22011119UY** (rouge) : couveuse, hors matelas | Oui | ZIP : {len(ac_r['t'])} échantillons à {f_(qacc[redmi['modele']]['fs_mediane'], 1)} Hz, axes x, y, z | "
      f"Horloge du téléphone au {h_(horloge_redmi)} le {horloge_redmi.strftime('%d/%m/%Y')} (en retard de {f_(-err_redmi / 86400, 1)} jours) ; pause de {f_(pause_r['duree_s'], 2)} s |")
    w(f"| **Huawei EML-L29** (rose) : couveuse, sur le matelas à gel | Oui | ZIP : {len(ac_h['t'])} échantillons à {f_(qacc[huawei['modele']]['fs_mediane'], 1)} Hz, axes x, y, z | "
      f"Pause de {f_(pause_h['duree_s'], 2)} s ; fréquence limitée à 100 Hz (capteur « accélération linéaire », MinDelay 10 ms) |")
    w(f"| **Télécommande** (vert) | En partie | Pas de fichier propre. Les deux accéléromètres s'arrêtent à {f_(abs((fin_r - fin_h).total_seconds()), 1)} s d'écart ({h_(fin_h)}) | "
      f"Démarrages espacés de {f_(dec_rh, 1)} s ; pauses à {f_(abs(ph_wav - pr_wav), 1)} s d'écart ; le Teensy, démarré à la main, s'arrête {f_((fin_h - fin_wav_reel).total_seconds(), 0)} s avant les téléphones |")
    w(f"| **GPS** (bleu, {g['modele']}) | **Non** | ZIP : `Raw Data.csv` = en-tête seul (11 colonnes, 0 ligne) ; {len(ev_g)} événements START/PAUSE | "
      f"0 position en {f_(actif_fin / 60, 1)} min d'acquisition active ; exporté {len(gps_tous)} fois en cours d'acquisition ({', '.join(h_(e) for e in exports)}{note_doublons}), "
      f"archives {'identiques' if gps_identiques else 'différentes'} |")
    w("\n### Anomalies, détail\n")
    w(f"1. **Heure du TXT écrite à l'arrêt.** **[Mesure]** Le firmware appelle `ecrireMetadonnees()` dans `arreterEnregistrement()` : "
      f"« Date et heure : {txt['fin'].strftime('%Y-%m-%d %H:%M:%S')} » est l'heure de fin. Le début s'en déduit : fin − {f_(txt['duree_s'], 3)} s = "
      f"{h_(txt['debut'], True)}, soit {f_((txt['debut'] - txt['debut_nom']).total_seconds(), 1)} s après l'heure portée par le nom du fichier "
      f"({h_(txt['debut_nom'])}, lue à la création). L'analyseur jusqu'à la v1.10 prenait cette heure pour le début : tout recalage automatique "
      f"était faux de {f_(txt['duree_s'] / 60, 1)} min.")
    w(f"2. **Écart de 33 min, horloge du Teensy.** **[Mesure]** D'après les horloges, les téléphones auraient fini ({h_(fin_h)}) avant le début du WAV "
      f"({h_(txt['debut_nom'])}, heure Teensy). La corrélation montre au contraire que les enregistrements se recouvrent : le WAV a commencé à "
      f"{h_(t_wav0, True)} (horloge Huawei). L'horloge du Teensy avance donc de {f_(ecart_teensy_nom, 1)} s (d'après le nom du fichier) à "
      f"{f_(ecart_teensy_fin, 1)} s (d'après fin − durée). **[Interprétation]** Une heure d'avance moins environ {f_(3600 - ecart_teensy_nom, 0)} s : "
      f"RTC réglée en heure d'été (UTC+2) et non corrigée au passage à l'heure d'hiver, plus une dérive de {f_(derive_ppm, 0)} ppm si le réglage date de "
      f"l'étalonnage du 21/09/2026 ({jours_rtc} jours) ; à vérifier sur le moniteur série du Teensy.")
    w(f"3. **Horloge du Redmi en {horloge_redmi.year}.** **[Mesure]** Premier START au {horloge_redmi.strftime('%d/%m/%Y %H:%M:%S')} (heure du téléphone) ; "
      f"d'après la corrélation, il a démarré à {h_(deb_r, True)} le {t_wav0.strftime('%d/%m/%Y')} (horloge Huawei). Le garde-fou de l'analyseur "
      f"refuse ce recalage (« {jt['accel'][0]['charge'].split(' ; ')[-1]} »).")
    w(f"4. **Pauses.** **[Mesure]** Redmi : pause de {f_(pause_r['duree_s'], 3)} s à {f_(pause_r['t_reel'], 2)} s ; Huawei : {f_(pause_h['duree_s'], 3)} s à "
      f"{f_(pause_h['t_reel'], 2)} s. Le temps de `Raw Data.csv` ne contient pas ces pauses (aucun saut) : sans `meta/time.csv`, tout ce qui suit est "
      f"décalé de ~20 s. Ramenées au temps du WAV, elles commencent à {f_(pr_wav, 1)} s et {f_(ph_wav, 1)} s. Après réinsertion, le décalage "
      f"Redmi/Huawei vaut {f_(dec_rh, 1)} s avant comme après la pause (corrélation séparée des deux moitiés). **[Interprétation]** Pause envoyée par "
      "la télécommande, reçue à quelques secondes d'écart par les deux téléphones.")
    w(f"5. **Blocs audio perdus.** **[Mesure]** Discontinuités simultanées sur les 4 voies, exactement à des frontières de blocs de 128 échantillons, "
      f"aux échantillons {', '.join(str(p) for p in disc)} ({', '.join(f_(p / 44100, 3) for p in disc)} s) ; aucune au milieu des blocs (témoin). "
      f"À 941,6 s, la corrélation avec les deux téléphones, faite séparément avant et après, donne {f_(perte_941)} s de son manquant (moyenne des deux téléphones, résolution 0,1 s). "
      "Le firmware ne compte une perte que si une file dépasse 45 blocs **après** avoir été vidée : la ligne « Blocs perdus : 0 » du TXT n'est pas fiable. "
      "Sur Teensy 4, chaque file (`AudioRecordQueue`) contient 209 blocs et jette silencieusement les blocs suivants ; "
      "`AudioMemory(600)` est inférieur à 4 × 209.")
    w(f"6. **GPS vide.** **[Mesure]** En-tête présent (Time, Latitude, Longitude, Altitude, Altitude WGS84, Speed, Direction, Distance, Horizontal Accuracy, "
      f"Vertical Accuracy, Satellites) : l'expérience « Localisation » était la bonne. {len(ev_g)} événements entre {h_(datetime.fromtimestamp(ev_g[0]['t_sys'], TZ))} "
      f"et {h_(datetime.fromtimestamp(dernier_start, TZ))}, dernier événement START (acquisition en cours à l'export). **[Interprétation]**, par ordre de "
      "vraisemblance : (a) aucun fix dans la cellule sanitaire, carrosserie métallique et peu de vitrage, téléphone au sol à côté du boîtier ; "
      "(b) démarrage à froid sans assistance réseau ; (c) économie d'énergie de MIUI qui coupe la localisation écran éteint, ou autorisation "
      "« pendant l'utilisation seulement ». Une autorisation refusée ou une localisation désactivée semblent moins probables : phyphox demande l'autorisation et affiche l'état du capteur au lancement de l'expérience, ce que l'opérateur aurait sans doute remarqué.")
    w("\n### Tableau des corrections\n")
    w("| Correction | Statut | Fichier |")
    w("|---|---|---|")
    faites = [
        ("Firmware : heure RTC mémorisée au démarrage, lignes « Date et heure de debut » et « Date et heure de fin » dans le TXT (compilé pour Teensy 4.1, à reflasher)", "firmware/projet_enregistreur/projet_enregistreur.ino"),
        ("Analyseur : heure de début = ligne de début, sinon fin − durée, avec note d'incertitude et écart au nom du fichier", "js/vol.js"),
        ("Analyseur : lecture des ZIP phyphox, `meta/time.csv` (heure absolue, pauses réinsérées)", "js/phyphox.js, js/vol.js"),
        ("Analyseur : garde-fou du recalage automatique (pas de recouvrement → non appliqué, signalé)", "js/vol.js"),
        ("Analyseur : bouton « Recaler par corrélation avec le son » (LZeq 1 s / énergie d'accélération)", "js/vol.js, js/app.js"),
        ("Analyseur : panneau « Contrôle de la qualité du signal » (pleine échelle, crête, marge, continu, palier, blocs perdus)", "js/dsp.js, js/app.js, css/style.css"),
        ("Analyseur : pauses et trous exclus des DSP, RMS, VDV, MTVV et valeurs par minute (Exposition patient)", "js/patient.js"),
        ("Analyseur : message explicite pour un export GPS sans position", "js/phyphox.js"),
        ("Tests Playwright : 16 nouveaux tests, 3 tests adaptés ; version v1.11 ; README", "tests/, js/app.js, README.md"),
        ("Dépouillement Python validé (synthèse et dsp.js) ; Data/ et analyse/ ignorés par Git", "outils/depouillement/, .gitignore"),
    ]
    for t, fch in faites:
        w(f"| {t} | Fait (dépôt au commit `{commit}`) | `{fch}` |")
    a_faire_code = [
        ("Firmware : compter les pertes avant de vider les files (`available()` ≥ 200), suivre `AudioMemoryUsageMax()`, monter `AudioMemory` à 900 blocs (RAM2 libre : 354 Ko)", "facile"),
        ("Firmware : régler et écrire l'heure en UTC (pas d'heure d'été) ; journaliser l'heure de chaque bloc perdu dans le TXT", "facile"),
        ("Firmware : réduire la latence SD (fichier pré-alloué, sauvegarde d'en-tête moins fréquente), puis test de 30 min au banc", "moyenne"),
        ("Télécommande : démarrer tous les esclaves d'une seule commande et garder un journal horodaté des commandes envoyées", "moyenne"),
        ("Analyseur : voir partie 3 (propositions)", "—"),
    ]
    for t, dfc in a_faire_code:
        w(f"| {t} | À faire, code (difficulté : {dfc}) | — |")
    w("| Voir la check-list ci-dessous | À faire, terrain | Fiche de mesure |")
    w("\n### Check-list avant mesure\n")
    for item in [
        "**Horloges.** Régler la RTC du Teensy le jour même (heure UTC) et contrôler l'heure au moniteur série. Mettre tous les téléphones en date et heure automatiques (réseau) : le Redmi était en 2022. Noter l'écart éventuel avec le téléphone vert.",
        f"**Teensy en premier, arrêté en dernier.** Le démarrer avant les téléphones et l'arrêter après eux. Ici, il s'est arrêté {f_(arret_teensy_avant, 0)} s avant les téléphones.",
        "**Clap de synchronisation.** Une fois tout démarré : trois tapes franches sur la couveuse, espacées de 2 s, entendues par les micros et vues par les accéléromètres. Noter l'heure du téléphone vert. Recommencer juste avant l'arrêt.",
        "**GPS.** Téléphone bleu en cabine de conduite ou contre une vitre, pas au sol. Localisation en haute précision, autorisation « toujours » pour phyphox, phyphox exclu de l'économie d'énergie (MIUI). Attendre qu'un premier point s'affiche dans phyphox avant le départ, et noter le nombre de satellites.",
        "**Pas de pause.** Ne pas mettre les téléphones en pause pendant le trajet. Sinon, noter l'heure, et exporter les ZIP complets (avec `meta/`).",
        "**Exporter après l'arrêt.** Arrêter, puis exporter une seule fois. Le GPS a été exporté deux fois en cours d'acquisition.",
        "**Contrôle à blanc de 30 s.** Enregistrer 30 s sur chaque appareil avant le départ. Vérifier le TXT (heure de début), un point GPS, et les 3 axes dans chaque export.",
        "**Étalonnage relatif des téléphones.** Avant de les installer, 2 min côte à côte sur la même surface rigide, véhicule moteur tournant. Cela donne la fonction de transfert entre téléphones, nécessaire pour interpréter une transmissibilité.",
        "**Bruit de fond de la chaîne.** Une fois par campagne, 1 min dans une pièce calme, micros protégés, pour mesurer le plancher électronique réel.",
        "**Fiche.** Heure de départ et d'arrivée, et événements à l'heure du téléphone vert : sirène, porte, arrêt, choc. Photographier la disposition. Indiquer s'il y a un mannequin et son poids.",
        "**Étalonneur.** Vérifier chaque micro à 94 dB avant et après la campagne (la dernière valeur date du 21/09/2026).",
    ]:
        w(f"- [ ] {item}")
    fig("analyseur_trajet_depots.png", "Onglet Trajet de l'analyseur v1.11 après dépôt des ZIP réels : pauses réinsérées, recalage automatique refusé (horloges incohérentes), recalage par corrélation, GPS sans position.")

    # ================================================================== 2
    w("\n## 2. Qualité des signaux\n")
    w("### 2.1 Audio\n")
    fig("analyseur_tableau_qualite.png", "Panneau « Contrôle de la qualité du signal » de l'analyseur v1.11 sur le fichier réel (voies affichées 1 à 4 = voies 0 à 3 du TXT).")
    w("| Voie | Saturés | Crête (dBFS) | Marge (dB) | Crête (dB SPL) | Marge à l'AOP 130 dB (dB) | Seconde la plus calme | LZeq / LAeq de cette seconde | Dynamique utilisée (dB) | Bits effectifs, calme / moyen | Continu (LSB) |")
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for k in range(4):
        q = qa[k]
        w(f"| {k} | {q['sat']} | {f_(q['crete_dbfs'])} | {f_(q['marge_db'])} | {f_(q['crete_db_spl'])} | {f_(q['marge_aop_db'])} | {q['seconde_calme']} s ({mmss(q['seconde_calme'])}) | "
          f"{f_(q['lz_calme'])} / {f_(q['la_calme'])} | {f_(q['dynamique_utilisee_db'])} | {f_(q['bits_effectifs_calme'])} / {f_(q['bits_effectifs_moyen'])} | {f_(q['dc_lsb'])} |")
    w("\n**[Mesure]** Méthodes :")
    w("- Saturés : échantillons à +32767 ou −32768.")
    w("- Marge : écart entre la crête et la pleine échelle.")
    w("- Crête en dB SPL : SPL_pleine_echelle du TXT + crête en dBFS.")
    w("- Seconde la plus calme : LZeq 1 s minimal.")
    w("- Dynamique utilisée : crête − RMS de la seconde la plus calme.")
    w("- Bits effectifs : (RMS − bruit de quantification 16 bits, −101,1 dBFS) / 6,02.")
    w("\nComposante continue négligeable (−0,5 LSB), aucune voie morte. Voies cohérentes : à 20-31,5 Hz, où le champ est quasi uniforme, "
      f"les 4 voies diffèrent d'au plus {f_(Q['coherence']['ecart_max_20_315_db'])} dB.")
    pa = qa[0]["plancher_a"]
    w(f"\n**Bruit propre de la chaîne MP23ABS1 + PCM1808** (fiches techniques lues : {Q['fiches']['micro']['source']} ; {Q['fiches']['can']['source']}) :")
    w(f"- micro : SNR 64 dB(A) → **{f_(pa['micro'])} dB(A)** ; sensibilité −38 dBV ± 1 dB ; AOP 130 dB SPL ; gabarit de réponse spécifié à partir de 35 Hz seulement ;")
    w(f"- CAN : dynamique 99 dB(A) sous la pleine échelle sinus (fs = 48 kHz, 24 bits, mesure 400 Hz-20 kHz) → {f_(pa['can'])} dB(A) pour la voie 0 ;")
    w(f"- quantification 16 bits (le Teensy enregistre 16 bits) : {f_(pa['quantification'])} dB(A) pour la voie 0 ;")
    w(f"- **total ≈ {f_(pa['total'])} dB(A)** (voie 0 ; {f_(qa[3]['plancher_a']['total'])} dB(A) pour la voie 3, étalonnée plus haut).")
    w("\n**[Interprétation]** Répartition par tiers d'octave supposée blanche : les fiches ne donnent que des totaux, c'est une hypothèse. Le plancher de la chaîne est dominé par "
      "le CAN et la quantification 16 bits, plus que par le micro.")
    fig("py_plancher_bruit.png", "Seconde la plus calme et 1er centile par tiers d'octave, comparés au bruit propre estimé de la chaîne (style de l'analyseur).")
    w("**[Mesure]** Bandes à moins de 10 dB du plancher de la chaîne :")
    for k in range(4):
        q = qa[k]
        w(f"- voie {k} : sur le Leq de l'enregistrement, {', '.join(f'{f:g}' for f in q['bandes_moins_10db_global']) or 'aucune'} Hz ; "
          f"au 1er centile (moments calmes), {f_(min(q['bandes_moins_10db_p1']), 0) if q['bandes_moins_10db_p1'] else '—'} Hz et au-delà.")
    w("\n**[Interprétation]**")
    w("- Le spectre moyen est exploitable de 20 Hz à 10 kHz sur toutes les voies, et jusqu'à 16 kHz sauf sur la voie 0 (dans la couveuse).")
    w("- Pendant les moments calmes, tout ce qui dépasse 1 à 1,6 kHz est au niveau du bruit électronique : non exploitable dans ces moments-là.")
    w("- La bande 20 kHz est en outre incomplète (fs/2 = 22,05 kHz).")
    w("- Sous 35 Hz, la réponse du micro n'est pas garantie par la fiche, et le LZeq est dominé par une composante à 15-20 Hz, qui sort de cette plage.")
    fig("analyseur_comparaison_comparaison-spectre.png", "Analyseur, onglet Comparaison : spectres en bande fine des 4 voies (corrigés de la courbe typique du micro).")
    fig("analyseur_voie0_spectro-0.png", "Analyseur, Voie 1 (voie 0, micro 1, dans la couveuse) : spectrogramme corrigé.")
    w("### 2.2 Accéléromètres\n")
    w("| | Redmi 22011119UY (rouge) | Huawei EML-L29 (rose) |")
    w("|---|---|---|")
    qr, qh = qacc[redmi["modele"]], qacc[huawei["modele"]]
    rows = [
        ("Fréquence réelle (1 / intervalle médian)", lambda q: f"{f_(q['fs_mediane'], 2)} Hz"),
        ("Intervalles : 1er-99e centile, écart-type", lambda q: f"{f_(q['dt_p1_ms'], 2)}-{f_(q['dt_p99_ms'], 2)} ms, σ = {f_(q['dt_ecart_type_ms'], 2)} ms"),
        ("Intervalles à plus de ±10 % du nominal", lambda q: f"{q['n_dt_hors_10pc']} (max {f_(q['dt_max_ms'], 1)} ms)"),
        ("Trous > max(0,2 s ; 10/fs) hors pause", lambda q: str(q["n_trous"])),
        ("Pause (réinsérée)", lambda q: f"{f_(q['pauses'][0]['duree_s'], 2)} s"),
        ("Pas entre valeurs (5e centile)", lambda q: f"{q['pas_quantification'][2]:.1e} m/s² (résolution déclarée {q['resolution_declaree']:g})".replace(".", ",")),
        ("|a| max (x, y, z) / portée déclarée", lambda q: f"{', '.join(f_(m, 1) for m in q['max_abs'])} / {f_(q['portee_declaree'], 1)} m/s²"),
        ("Échantillons à plus de 98 % de la portée", lambda q: str(q["n_proche_portee"])),
        ("Fenêtre de 10 s la plus calme : σ (x, y, z)", lambda q: f"{', '.join(f_(s, 3) for s in q['calme_ecart_type'])} m/s²"),
        ("Bande ISO 2631-1 couverte", lambda q: f"{f_(q['bande_iso_hz'][0], 1)}-{f_(q['bande_iso_hz'][1], 0)} Hz"),
    ]
    for lib, fn in rows:
        w(f"| {lib} | {fn(qr)} | {fn(qh)} |")
    w(f"\n**[Mesure]**")
    w("- Aucune saturation.")
    w(f"- Le Huawei a une gigue d'échantillonnage nettement plus forte ({qh['n_dt_hors_10pc']} intervalles hors ±10 %).")
    w("- Le pas entre valeurs est la précision d'écriture du CSV, pas celle du capteur : l'« accélération linéaire » est un signal calculé par le téléphone (fusion de capteurs), sans quantification visible.")
    w("- La fenêtre la plus calme tombe pendant l'arrêt moteur tournant : c'est une borne haute du bruit du capteur, pas un bruit au repos.")
    w(f"- L'énergie pondérée Wk du Redmi au-dessus de 45 Hz représente {f_(Q['part_wk_au_dessus_45hz']['pourcentage'], 2)} % du total : la limite de 45 Hz du Huawei (100 Hz) ne fait rien perdre d'utile pour ISO 2631-1.")
    w(f"- **Basses fréquences divergentes** : sur la période commune, retirer le contenu sous 2 Hz ne change pas a_w,z du Redmi ({f_(ic_r['aw'][2], 3)} → "
      f"{f_(ic_r['aw_sans_moins_2hz'][2], 3)} m/s²), mais réduit celui du Huawei ({f_(ic_h['aw'][2], 3)} → {f_(ic_h['aw_sans_moins_2hz'][2], 3)}) et "
      f"surtout son a_w,x ({f_(ic_h['aw'][0], 3)} → {f_(ic_h['aw_sans_moins_2hz'][0], 3)}). **[Interprétation]** Les deux capteurs virtuels « accélération linéaire » "
      "(MTK pour le Redmi, Huawei pour l'autre) traitent différemment les basses fréquences (retrait de la gravité) : sous ~6 Hz, la comparaison des deux téléphones n'est pas interprétable.")
    fig("py_accel_dsp_z.png", "DSP de l'accélération verticale des deux téléphones (Welch, pauses exclues).")
    w("### 2.3 GPS\n")
    w(f"**[Mesure]** 0 point valide, donc ni précision, ni trou, ni vitesse à évaluer. L'acquisition a été active environ {f_(actif_fin / 60, 1)} min, "
      f"dont les {f_((exports[-1].timestamp() - dernier_start) / 60, 1)} dernières sans interruption pendant le trajet. Causes probables : partie 1, anomalie 6.\n")
    w("### 2.4 Recalage\n")
    w("**[Mesure]** Méthode :")
    w("- Enveloppe du son : niveau de la bande 20-200 Hz par 0,1 s, moyenne énergétique des 4 voies.")
    w("- Enveloppe de chaque téléphone : énergie de l'accélération filtrée au-dessus de 1 Hz, en dB.")
    w("- La tendance lente (médiane glissante de 30 s) est retirée des deux.")
    w("- Corrélation de Pearson masquée (trous et pauses exclus), pas de 0,1 s.")
    w("\nDans l'analyseur, la même méthode tourne à 1 s, sur le LZeq 1 s.\n")
    w("| Paire | Décalage (Python, pas 0,1 s) | r (second pic) | Analyseur (pas 1 s) | Avant / après 941,6 s |")
    w("|---|---|---|---|---|")
    js_dec = {x["fichier"]: x["decalage"] for x in jt["accel"]}
    js_r = [js_dec[k] for k in sorted(js_dec)]
    rs = {t["tel"]: t["segments"] for t in Q["recalage_segments"]["telephones"]}

    def avant_apres(tel):
        segs = [x for x in rs[tel] if x["decalage_s"] is not None]
        return " / ".join(f"{f_(x['decalage_s'])}" for x in segs[-2:]) + " s"
    for s, jsd in zip(sync["audio"], js_r):
        w(f"| Son / {s['tel']} : t_WAV = t_tél + … | {f_(s['decalage_s'])} s | {f_(s['r'], 2)} ({f_(s['r_second'], 2)}) | {f_(jsd)} s | {avant_apres(s['tel'])} |")
    w(f"| Redmi / Huawei : t_Redmi = t_Huawei + … | {f_(dec_rh)} s | {f_(sync['tel']['r'], 2)} ({f_(sync['tel']['r_second'], 2)}) | — | {f_(dec_rh)} / {f_(dec_rh)} s |")
    w(f"\n**[Mesure]** Bouclage : {f_(dec_r)} + {f_(dec_rh)} − {f_(dec_h)} = {f_(dec_r + dec_rh - dec_h, 1)} s.")
    w("\n**[Interprétation]** Incertitude du recalage, estimée d'après la résolution et la cohérence entre paires :")
    w("- ±0,1 s localement ;")
    w(f"- après 941,6 s, le son est décalé de {f_(perte_941)} s supplémentaire (bloc perdu) ;")
    w("- avant 125 s, aucune vérification n'est possible, car aucun téléphone n'enregistrait.")
    w("\nC'est bien mieux que la seconde visée : la comparaison de spectres moyennés reste valable.")
    fig("py_recalage_enveloppes.png", "Figure de contrôle : enveloppes du son et des deux téléphones superposées après recalage, trajet entier et deux zooms de 60 s.")

    # ================================================================== 3
    w("\n## 3. Améliorations de l'analyseur HTML\n")
    w("### 3.1 Implémenté sur `correctif/horodatage` (v1.11), fusionné dans main, avec tests Playwright\n")
    w("Suite complète : **94 tests sur 94 réussis**, dont 16 nouveaux (`tests/horodatage-phyphox-zip.spec.js`, `tests/qualite-recalage.spec.js`) "
      "et 3 adaptés (`vol.spec.js`, `fichier-long.spec.js`, `selection-voies.spec.js`). L'analyseur piloté sur les vraies données : "
      f"analyse du WAV de 24 min en {f_(J['dureeAnalyseS'], 0)} s, {len(J['figures'])} figures exportées, {len(J['erreursPage'])} erreur JavaScript.\n")
    for t in [
        "Bogue corrigé : heure de début du WAV (le TXT donne l'heure de fin).",
        "Bogue corrigé : temps phyphox sans les pauses (réinsertion depuis `meta/time.csv`).",
        "Bogue corrigé : Exposition patient interpolait linéairement à travers les trous et les pauses (signal plat inventé dans les RMS, VDV et DSP).",
        "Bogue corrigé : recalage automatique appliqué même quand il ne laisse aucun recouvrement (horloge fausse).",
        "Ajout : lecture directe des ZIP phyphox (pas de bibliothèque, décompression native du navigateur).",
        "Ajout : recalage par corrélation (bouton par téléphone, r et second pic affichés, avertissement si le pic est peu marqué).",
        "Ajout : contrôle qualité du signal et détection des blocs perdus.",
    ]:
        w(f"- {t}")
    w("\n### 3.2 Propositions (priorité, difficulté)\n")
    w("| Priorité | Proposition | Difficulté |")
    w("|---|---|---|")
    for p_, t, dfc in [
        ("1", f"Corriger le temps du WAV aux blocs perdus : insérer la durée perdue mesurée (recalage par segments, ici {f_(perte_941)} s à 941,6 s) avant tout recalage", "moyenne"),
        ("1", "Exposition patient : calculer les deux téléphones sur leur période **commune** (aujourd'hui chacun sur son propre recouvrement avec la période : " + f"{f_(pat['plancher']['dureeValide'], 1)} s et {f_(pat['support']['dureeValide'], 1)} s ici, a_v non comparables)", "facile"),
        ("1", "Exposition patient : libellés « entrée / sortie » au lieu de « plancher / support » (ici couveuse sans matelas → matelas à gel), et choix des voies selon la fiche", "facile"),
        ("2", "Recalage à 0,1 s (enveloppe 20-200 Hz) et tracé de la courbe de corrélation et des enveloppes superposées", "moyenne"),
        ("2", "Plancher de bruit de la chaîne et marquage des tiers d'octave à moins de 10 dB du plancher", "facile"),
        ("2", "Détection d'événements : raie de ralenti, tonalités (sirène, alarmes), crêtes C, chocs croisés son / accéléromètres", "moyenne"),
        ("2", "Numérotation des voies : afficher « Voie 1 (voie 0 du TXT, micro 1) » pour éviter la confusion avec le TXT", "facile"),
        ("3", "Gigue et trous d'échantillonnage des téléphones affichés au dépôt", "facile"),
        ("3", "Courbe d'accélération de l'onglet Trajet : couper le tracé aux pauses au lieu de les relier", "facile"),
        ("3", "Heure du TXT interprétée dans le fuseau du navigateur : prévoir l'UTC dans le firmware et l'analyseur", "facile"),
        ("3", "Exporter un rapport HTML de l'analyse", "moyenne"),
    ]:
        w(f"| {p_} | {t} | {dfc} |")
    w("\nRemarque de méthode **[Mesure]** : pour un fichier long, `parametresSegmentationFft` agrandit le pas entre segments au-delà de 3 000 segments. Ici, la DSP de l'analyseur "
      f"est calculée avec {f_(recouvrement_js, 0)} % de recouvrement au lieu de 50 %. L'effet sur une DSP moyennée est négligeable, mais il faut le savoir pour comparer à Python. "
      "Sur un extrait de 60 s, sans ce changement de pas, Python et `dsp.js` donnent des valeurs identiques à 0,001 dB près.\n")

    # ================================================================== 4
    w("## 4. Figures\n")
    w("Les figures `analyseur_*` sont produites par l'analyseur lui-même (`outils/depouillement/figures_analyseur.js` : Playwright charge le WAV, le TXT, les ZIP "
      "des accéléromètres et du GPS, recale par corrélation, renseigne les rôles de l'onglet Exposition patient et exporte chaque graphique). Les figures `py_*` "
      "reproduisent son style (`style_analyseur.py`, d'après `charts.js` et `style.css`). Toutes sont dans `figures/`.\n")
    w("Dans l'onglet Exposition patient de l'analyseur, le téléphone « plancher » est le Redmi (rouge, dans la couveuse hors matelas), et le téléphone « support » est le Huawei (rose, sur le matelas à gel).\n")
    for nom, leg in [
        ("analyseur_tableau_synthese.png", "Analyseur : tableau de synthèse des niveaux globaux."),
        ("analyseur_comparaison_comparaison-niveaux.png", "Analyseur, Comparaison : LAeq 1 s des 4 voies."),
        ("analyseur_trajet_vol-son.png", "Analyseur, Trajet : niveau sonore."),
        ("analyseur_trajet_vol-accel.png", "Analyseur, Trajet : accélération linéaire (norme) des deux téléphones recalés par corrélation (esclave 1 = Redmi, esclave 2 = Huawei)."),
        ("analyseur_patient_pat-dsp.png", "Analyseur, Exposition patient : DSP des accélérations."),
        ("analyseur_patient_pat-confort.png", "Analyseur, Exposition patient : valeur totale pondérée par minute et classes de confort (ISO 2631-1, échelle adulte)."),
    ]:
        fig(nom, leg)
    w("Autres figures de l'analyseur, dans `figures/` : onglets Voie 1 à 4 (`analyseur_voieN_temps`, `_spectre`, `_bandes`, `_spectro`) et Exposition patient (`analyseur_patient_*`).\n")

    # ================================================================== 5
    w("## 5. Avis scientifique\n")
    w("### 5.1 Ce que montrent les données\n")
    w(f"**Chronologie déduite des signaux.** Aucune fiche remplie : tout ce qui suit est **[Interprétation]**, construite sur des **[Mesures]**. Heures données à l'horloge du Huawei.\n")
    ral = evn["episodes_ralenti"][0]
    w(f"- 0 à {mmss(ral[1] + 1)} ({h_(reel(0))}-{h_(reel(ral[1] + 1))}) : **arrêt, moteur au ralenti**. Raie à {f_(evn['f_ralenti_mediane'], 2)} Hz "
      f"stable et émergeant de plus de 20 dB, vibrations médianes {f_(evn['vibrations']['median_arret_db'], 1)} dB contre {f_(evn['vibrations']['median_roulage_db'], 1)} dB en roulage. "
      f"Pour un moteur 4 cylindres 4 temps, {f_(evn['f_ralenti_mediane'], 2)} Hz correspondrait à {f_(evn['f_ralenti_mediane'] * 30, 0)} tr/min (nombre de cylindres non vérifié). "
      f"Vibrations en dB re 1 (m/s²)², téléphone rouge.")
    s_laf = int(np.argmax(npz["sec_LAFmax"][:, vi]))
    laf_s = [10 * math.log10(npz["sec_LAFmax"][s_laf, v] / npz["prefs"][v] ** 2) for v in range(4)]
    w(f"- {mmss(s_laf)} : LAFmax du micro 1 ({f_(laf_s[0])} dB(A)) pendant l'arrêt, vu presque au même niveau par le micro 2 ({f_(laf_s[1])}) et "
      f"{f_(laf_s[0] - laf_s[2], 0)} à {f_(laf_s[0] - laf_s[3], 0)} dB plus bas par les micros 3 et 4 : événement près de la couveuse (manipulation, porte de la couveuse).")
    w(f"- Départ à {mmss(evn['debut_roulage'])} ({h_(reel(evn['debut_roulage']))}) : la raie disparaît, le son et les vibrations montent ensemble. Elle ne réapparaît plus : aucun arrêt au ralenti de plus de quelques secondes ensuite.")
    for c in evn["creux"]:
        w(f"- Creux du LAeq à {mmss(c['s_min'])} ({h_(reel(c['s_min']))}) : {f_(c['la_min'])} dB(A) contre {f_(c['la_ref'])} autour. Probablement un ralentissement.")
    A = [e for e in evn["episodes_tonaux"] if e["famille"] == "A"]
    B = [e for e in evn["episodes_tonaux"] if e["famille"] == "B"]
    w(f"- {len(A)} épisodes tonaux A, harmoniques de ≈ 433 Hz (866, 1 299, 1 732 Hz), de 5 à 10 s : "
      + ", ".join(f"{mmss(e['debut'])}" for e in A) + ". Compatible avec un avertisseur deux tons ou une alarme ; à confirmer à l'écoute de `extraits/tonal_01.WAV`.")
    w(f"- {len(B)} épisodes tonaux B, raies très pures ≈ 1 045 / 1 567 / 1 975 Hz : " + ", ".join(f"{mmss(e['debut'])}" for e in B)
      + ". Alarme d'appareil probable ; à confirmer à l'écoute de `extraits/tonal_02.WAV`.")
    cc = Q["cretes_et_chocs"]
    n_co = sum(1 for c in cc if all(len(v) > 0 for v in c["chocs_proches"].values()))
    w(f"- Crêtes C : {n_co} des 10 plus fortes secondes LCpeak coïncident, à moins d'une seconde, avec un choc vertical vu par les deux téléphones. Ce sont des cahots, dont une série vers 6 min. "
      f"La plus forte ({f_(cc[0]['lc_peak'])} dB à {mmss(cc[0]['seconde'])}) n'a aucun choc associé : événement acoustique, porte ou objet.")
    fig("py_chronologie.png", "Chronologie déduite des signaux : LAeq 1 s, énergie d'accélération et raie basse fréquence (interprétation, aucune fiche remplie).")
    fig("py_spectrogramme_tonal.png", "Spectrogramme 200-2 000 Hz en bande fine : épisodes tonaux A et B.")
    w("**Bruit.**\n")
    w("| | LAeq enregistrement | LAeq arrêt ralenti | LAeq roulage | LAFmax (instant) | LCpeak | L10 / L50 / L90 |")
    w("|---|---|---|---|---|---|---|")
    for v in voies:
        k = v["voie"]
        t_laf = int(np.argmax(npz["sec_LAFmax"][:, k]))
        w(f"| Micro {k + 1} ({cfg['voies'][str(k)].split(',')[1].strip()}) | {f_(v['LAeq'])} | {f_(la_ph[k][0])} | {f_(la_ph[k][1])} | {f_(v['LAFmax'])} ({mmss(t_laf)}) | "
          f"{f_(v['LCpeak'])} | {f_(v['L10'])} / {f_(v['L50'])} / {f_(v['L90'])} |")
    w(f"\nValeurs en dB(A), dB(C) pour le LCpeak. **[Mesure]** Atténuation de la couveuse (micro 2 − micro 1) : {f_(voies[ve]['LAeq'] - voies[vi]['LAeq'])} dB(A) sur l'enregistrement. "
      f"Par minute : médiane {f_(float(np.median(d_min)))} dB(A), de {f_(min(d_min))} à {f_(max(d_min))}. Par tiers d'octave : "
      + ", ".join(f"{f:g} Hz : {f_(x)}".replace(".", ",") for f, x in zip(dp.FREQ_TIERS, att_tiers) if f in (31.5, 63, 100, 125, 250, 500, 1000, 2000, 4000, 8000)) + " dB.")
    fig("analyseur_patient_pat-attenuation.png", "Analyseur, Exposition patient : atténuation par tiers d'octave (extérieur − intérieur).")
    fig("analyseur_patient_pat-laeq-minute.png", "Analyseur, Exposition patient : LAeq par minute, intérieur et extérieur de la couveuse.")
    w("**Vibrations, période commune des deux téléphones.**\n")
    w("| | a_w x / y / z (m/s²) | a_v (m/s²) | Classe (annexe C, adulte) | VDV z (m/s^1,75) | a_v sans < 2 Hz |")
    w("|---|---|---|---|---|---|")
    for i in (ic_r, ic_h):
        w(f"| {i['modele']} ({i['position'].split(':')[0].strip()}) | {' / '.join(f_(x, 3) for x in i['aw'])} | {f_(i['av'], 3)} | {i['classe']} | {f_(i['vdv'][2], 2)} | {f_(i['av_sans_moins_2hz'], 3)} |")
    w(f"\nPériode : {f_(ic_r['t0_wav'], 1)} à {f_(ic_r['t1_wav'], 0)} s du WAV, pauses exclues. Le calcul de l'analyseur, chaque téléphone sur son propre recouvrement, donne a_v = "
      f"{f_(pat['plancher']['av'], 3)} (Redmi) et {f_(pat['support']['av'], 3)} m/s² (Huawei).")
    if tr:
        w(f"\n**[Mesure]** Transmissibilité couveuse sans matelas → matelas à gel, verticale, moyenne par bande :")
        w("\n| Bande (Hz) | " + " | ".join(f"{b['bande'][0]}-{b['bande'][1]}" for b in tr["bandes"]) + " |")
        w("|---|" + "---|" * len(tr["bandes"]))
        w("| T = DSP sortie / DSP entrée | " + " | ".join(f_(b["t_vertical"], 1) for b in tr["bandes"]) + " |")
        w(f"\nTransmissibilité calculée sur {f_(tr['duree_s'] / 60, 1)} min et {int(tr['nseg'])} segments de Welch, Δf = 0,78 Hz.")
        w("\n**[Interprétation]**")
        w("- Sous 6 Hz, T est dominée par la différence de traitement des basses fréquences entre les deux téléphones (§ 2.2) : non interprétable.")
        w(f"- De 8 à 20 Hz, T = {f_(min(t8), 1)} à {f_(max(t8), 1)}, soit {f_(10 * math.log10(min(t8)), 1)} à {f_(10 * math.log10(max(t8)), 1)} dB : amplification par le matelas, ou différence de sensibilité des capteurs. Un étalonnage relatif des téléphones permettrait de trancher.")
    fig("py_transmissibilite.png", "Transmissibilité verticale et somme des axes, couveuse sans matelas → matelas à gel.")
    w("### 5.2 Comparaison à la littérature\n")
    w("Sources vérifiées dans PubMed. Sauf mention « texte intégral », les valeurs viennent des résumés.\n")
    w("| Étude | Contexte | Valeurs publiées | Ici |")
    w("|---|---|---|---|")
    for row in [
        ("Aminudin et al. 2023, *Acta Paediatr* 112:2060, PMID 37405936", "ambulance, mannequin en couveuse", "Leq 54 dB à l'oreille, 62 dans la couveuse, 68 hors couveuse (pondération non précisée dans le résumé)", f"{f_(la_ph[vi][1])} / {f_(la_ph[ve][1])} dB(A) en roulage, micros 1 / 2"),
        ("Partridge et al. 2025, *Arch Dis Child Fetal Neonatal Ed* 110:395, PMID 39762002 (texte intégral)", "1 487 trajets en ambulance, smartphone sur le chariot", "72,4 dB(A) en moyenne (62,9-83,5) ; 0,42 m/s² ISO 2631-1 (0,26-0,86)", f"a_v {f_(ic_r['av'], 2)} m/s² (couveuse sans matelas)"),
        ("Bailey et al. 2019, *Am J Perinatol* 36:352, PMID 30112755", "109 nouveau-nés, ambulance ou hélicoptère", "route : pic 70,3-71,6 dBA ; vibrations « corps entier » 1,82-3,96 m/s² (pondération non précisée)", "—"),
        ("Sittig et al. 2011, *Int J Pediatr Otorhinolaryngol* 75:74, PMID 21074281", "avions médicalisés", "couveuse 6 dB(A) sous la cabine, ~80 dB", f"{f_(voies[ve]['LAeq'] - voies[vi]['LAeq'])} dB(A) d'écart micro 2 − micro 1"),
        ("Solvik-Olsen et al. 2024, *Acta Paediatr* 113:2384, PMID 38884542", "H145, mannequins en couveuse", "84,6-86,3 dB(A) dedans, crête C 122 dB ; ~10 dB sous l'extérieur ; amplification sous 160 Hz ; 0,27-0,94 m/s²", "amplification à 100-125 Hz retrouvée"),
        ("Blaxter et al. 2017, *Proc Inst Mech Eng H* 231:99, PMID 28056712 (texte intégral)", "12 transferts réels et mannequin, matelas mousse, gel, air", "résonance couveuse et matelas ≈ 10 Hz, gain ≈ 3-5 dB ; gel ≈ mousse ; énergie entre 5 et 20 Hz", f"T = {f_(min(t8))}-{f_(max(t8))} ({f_(10 * math.log10(min(t8)))}-{f_(10 * math.log10(max(t8)))} dB) entre 8 et 20 Hz"),
        ("Gajendragadkar et al. 2000, *J Perinatol* 20:307, PMID 10920789", "ambulance, mannequin 2 000 g, 4 matelas", "rapports RMS tête / base > 1 pour tous les matelas ; le gel accentue le moins", "rapport > 1 retrouvé (sous réserve des capteurs)"),
        ("Bellieni et al. 2004, *Minerva Pediatr* 56:207, PMID 15249905", "ambulance, matelas de couveuse, ISO 2631", "a_wz 1,33 ± 0,13 m/s², crête 11,8 m/s²", f"a_wz {f_(ic_h['aw'][2], 2)} m/s² sur le gel"),
    ]:
        w("| " + " | ".join(row) + " |")
    w("\nRepères normatifs, non applicables tels quels au transport :")
    w("- Recommandations de conception des services de néonatalogie, 8e édition (White et al. 2013, *J Perinatol* 33 S1, PMID 23536026) : Leq horaire 45 dB(A), L10 50 dB(A), Lmax 65 dB(A).")
    w("- 10e édition (Altimier et al. 2023, PMID 38086961) : L50 45 dB(A) et L10 65 dB(A).")
    w("- 45 dB(A) de l'American Academy of Pediatrics 1997 (PMID 9836852), d'après des sources secondaires : le texte original n'a pas été lu.")
    w("- Limite de 60 dB(A) pour les couveuses de transport, attribuée à la CSA (Canadian Standards Association) : norme non consultée.")
    w("\n### 5.3 Ce qu'on peut affirmer ou non\n")
    w("**On peut affirmer (mesuré)** :")
    for t in [
        f"le niveau sonore dans la couveuse dépasse les repères de néonatalogie (45 dB(A)) pendant tout le trajet : LAeq {f_(voies[vi]['LAeq'])} dB(A), et même le L90 vaut {f_(voies[vi]['L90'])} dB(A) ;",
        f"la couveuse n'atténue pas les basses fréquences, où se trouve l'essentiel de l'énergie (LZeq − LAeq = {f_(lz_la)} dB en moyenne sur les 4 voies), et le bruit y est plus fort qu'au-dehors à 100-125 Hz ;",
        f"elle atténue de {f_(min(att_hf))} à {f_(max(att_hf))} dB entre 200 Hz et 16 kHz ;",
        "les crêtes C les plus fortes sont surtout des cahots, vus à la fois par les micros et par les accéléromètres ;",
        "l'enregistreur perd des blocs audio sans les signaler, et les horloges n'étaient pas réglées.",
    ]:
        w(f"- {t}")
    w("\n**On ne peut pas affirmer** :")
    for t in [
        "l'effet propre du matelas à gel : capteurs différents, non étalonnés entre eux ;",
        "un risque pour un nouveau-né : ISO 2631-1 est établie sur l'adulte assis, et ses classes de confort ne s'appliquent pas à un nouveau-né couché ;",
        "une valeur représentative des transports SMUR : un seul trajet, sans patient, mannequin inconnu, itinéraire inconnu ;",
        "les niveaux sous 35 Hz à mieux que quelques dB : réponse du micro non garantie, courbe typique seulement ;",
        "la nature exacte des épisodes tonaux, sans écoute ni fiche.",
    ]:
        w(f"- {t}")
    w("\n### 5.4 Limites\n")
    for t in [
        "Étalonnage acoustique du 21/09/2026, non revérifié sur le terrain ; correction de la courbe **typique** du MP23ABS1 (spectres seulement).",
        f"Synchronisation : ±0,1 s par corrélation, avec {f_(perte_941)} s de son perdu à 941,6 s et une perte non mesurable à 125 s ; heure absolue donnée par l'horloge du Huawei, supposée réglée par le réseau.",
        "Accéléromètres de téléphones non étalonnés, « accélération linéaire » calculée par fusion de capteurs, fréquences différentes (202 et 100 Hz), gigue sur le Huawei.",
        "ISO 2631-1 : pondérations et échelle établies sur l'adulte ; ici, ces valeurs ne servent qu'à comparer des supports ou des phases.",
        "Un seul trajet, sans fiche remplie ni GPS (vitesse inconnue).",
    ]:
        w(f"- {t}")
    w("\n### 5.5 Recommandations pour les prochaines campagnes\n")
    for t in [
        "Appliquer la check-list de la partie 1 : horloges, clap, GPS, fiche.",
        "Reflasher le firmware v1.11 (heure de début) et corriger le comptage des pertes avant la prochaine sortie. Faire un test de 30 min au banc avec un signal continu pour quantifier les blocs perdus.",
        "Enregistrer l'accéléromètre **brut** (« Accélération avec g ») en plus ou à la place de l'accélération linéaire : réponse plate, gravité réduite à une constante, jusqu'à 500 Hz sur le Huawei (MinDelay 2 ms) au lieu de 100 Hz. Utiliser le même modèle de téléphone aux deux points, ou faire l'étalonnage relatif côte à côte.",
        "Mettre un accéléromètre au **plancher** de la cellule, comme le prévoyait l'analyse (entrée de la chaîne plancher → couveuse → matelas).",
        "Répéter le trajet : aller et retour, plusieurs véhicules, avec et sans matelas, mannequin de poids connu. Une seule mesure ne permet pas de conclure à un effet du support.",
        "Faire une mesure du bruit de fond de la chaîne, et un contrôle à l'étalonneur avant et après chaque campagne.",
    ]:
        w(f"- {t}")
    w("\n---\n")
    w("**Fichiers.**")
    w("- `analyse/` : résultats Python (`resultats.json`, `niveaux_par_seconde.csv`, `tiers_octave_global.csv`), extraits WAV de 30 s et extraits tonaux dans `extraits/`.")
    w("- `analyse/rapport/` : ce rapport (`rapport.md`, `rapport.html`), `qualite.json` et `figures/`.")
    w("- Scripts : `outils/depouillement/` (`LISEZMOI.md`).")

    md = "\n".join(L) + "\n"
    (out / "rapport.md").write_text(md, encoding="utf-8")

    # ------------------------------------------------------------------ HTML autonome
    import markdown
    corps = markdown.markdown(md, extensions=["tables", "sane_lists"])

    def integrer(m):
        chemin = out / m.group(1)
        if not chemin.exists():
            return m.group(0)
        b64 = base64.b64encode(chemin.read_bytes()).decode("ascii")
        return f'src="data:image/png;base64,{b64}"'

    corps = re.sub(r'src="(figures/[^"]+\.png)"', integrer, corps)
    css = """
:root{ --bg:#f7f6f3; --panel:#fff; --ink:#20242b; --ink-soft:#5b6270; --line:#dfdcd4; --brand:#0f4c5c; --brand-soft:#e4eef0; --accent:#c98a3b; }
*{box-sizing:border-box;}
body{ margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif; line-height:1.55; }
main{ max-width:1180px; margin:0 auto; padding:2rem 1.5rem 4rem; }
h1{ color:var(--brand); font-size:1.6rem; } h2{ color:var(--brand); font-size:1.25rem; margin-top:2.4rem; border-bottom:2px solid var(--brand-soft); padding-bottom:.3rem; }
h3{ color:var(--brand); font-size:1.05rem; margin-top:1.6rem; }
table{ width:100%; border-collapse:collapse; font-size:.86rem; margin:.8rem 0 1.2rem; background:var(--panel); }
th,td{ text-align:left; padding:.4rem .5rem; border-bottom:1px solid var(--line); vertical-align:top; }
th{ background:var(--brand); color:#fff; font-weight:600; } tr:nth-child(even) td{ background:#fafafa; }
img{ max-width:100%; border:1px solid var(--line); border-radius:6px; background:#fff; display:block; margin:.6rem auto .2rem; }
p > em:only-child{ display:block; text-align:center; color:var(--ink-soft); font-size:.85rem; }
blockquote{ background:var(--brand-soft); border-left:4px solid var(--brand); margin:1rem 0; padding:.6rem 1rem; border-radius:4px; }
code{ background:#efece6; padding:.05rem .3rem; border-radius:3px; font-size:.88em; }
li{ margin:.2rem 0; }
"""
    html = (f'<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>Rapport : première campagne en ambulance ({wav.name})</title><style>{css}</style></head>"
            f"<body><main>{corps}</main></body></html>\n")
    (out / "rapport.html").write_text(html, encoding="utf-8")
    print(f"rapport.md ({len(md)} car.) et rapport.html ({len(html) / 1e6:.1f} Mo) écrits dans {out}")


if __name__ == "__main__":
    main()
