# -*- coding: utf-8 -*-
"""Document de resultats d'une campagne dont le WAV principal manque :
bilan des appareils, vibrations ISO 2631-1, GPS (controle qualite, recalage,
classes de vitesse, ralentissements, carte, KML), comparaison avec une
campagne de reference, controle des WAV courts. Lit les JSON produits par
vibrations_gps.py et controle_audio_court.py ; n'ecrit que dans --analyse.

Usage :
  python rediger_sans_son.py --analyse analyse/2026-12-04 --brut analyse/2026-12-04/brut
         --txt-principal analyse/2026-12-04/brut/120307.TXT [--wavs-courts 115616,123205]
         [--wav-principal Data/2026-12-04/audio/120307.WAV]
--wav-principal : WAV principal arrive apres le premier telechargement. S'il existe, le document
le dit (au lieu d'ecrire qu'il manque) ; les valeurs calculees ne changent pas : elles restent
celles « sans le son ».
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import depouillement as dp  # noqa: E402


def f_(v, d=1):
    return dp.fmt(v, d)


def sec_jour(h):
    h = h.split(",")[0]
    a, b, c = (int(x) for x in h.split(":"))
    return a * 3600 + b * 60 + c


def hms(s):
    s = s % 86400
    return f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:04.1f}".replace(".", ",")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyse", type=Path, required=True)
    ap.add_argument("--brut", type=Path, required=True)
    ap.add_argument("--txt-principal", type=Path)
    ap.add_argument("--wavs-courts", default="115616,123205")
    ap.add_argument("--wav-principal", type=Path, help="WAV principal arrive apres coup (ex. Data/2026-12-04/audio/120307.WAV)")
    a = ap.parse_args()
    out = a.analyse
    R = json.loads((out / "vibrations" / "resultats_vibrations.json").read_text(encoding="utf-8"))
    courts = {n: json.loads((out / f"audio_{n}" / "controle.json").read_text(encoding="utf-8")) for n in a.wavs_courts.split(",")}
    txt_p = dp.lire_txt(a.txt_principal) if a.txt_principal else None
    wav_arrive = bool(a.wav_principal and a.wav_principal.exists())
    nom_wav = a.wav_principal.name if a.wav_principal else (a.txt_principal.stem + ".WAV" if a.txt_principal else "WAV principal")
    ac, gp, rc, com = R["accel"], R["gps"], R["recalage"], R["commun"]
    d = rc["decalage_s"]
    exports_acc = sorted(p for p in a.brut.glob("*.zip") if "GPS" not in p.name)
    exports_gps = sorted(p for p in a.brut.glob("*.zip") if "GPS" in p.name)
    h_exp = lambda p: p.stem[-8:].replace("-", ":")  # noqa: E731
    # START des deux telephones sur l'horloge du GPS
    start_acc_gps = sec_jour(ac["start"]) + float("0." + ac["start"].split(",")[1]) - d
    start_gps = sec_jour(gp["start"]) + float("0." + gp["start"].split(",")[1])
    ecart_start = start_acc_gps - start_gps
    # vitesse mediane par minute (plage commune)
    sec = list(csv.DictReader(open(out / "vibrations" / "secondes_plage_commune.csv", encoding="utf-8"), delimiter=";"))
    vt = [(sec_jour(r["heure_tel_accel"]), float(r["v_kmh"])) for r in sec]

    L = []
    w = L.append
    w("# Campagne du 4/12/2026 : résultats sans le son\n")
    if wav_arrive:
        w(f"> Le WAV de la mesure principale, `{nom_wav}`, n'était pas dans le premier téléchargement ; il a été reçu ensuite "
          f"(`{a.wav_principal.as_posix()}`). Ce document réunit ce qui se calcule sans lui et n'a pas été refait avec le son : "
          "le recalage du WAV est dans `analyse/2026-12-04/recalage/`, les résultats avec le son dans `analyse/figures_these/` "
          "(`figures_these.py`). **[Mesure]** = valeur calculée à partir des fichiers ; **[Interprétation]** = hypothèse à confirmer.\n")
    else:
        w(f"> Le WAV de la mesure principale, `{nom_wav}`, n'est pas dans le téléchargement. Ce document réunit ce qui se calcule sans lui. "
          "Le rapport complet (`rapport.html`) sera écrit quand le WAV sera disponible. **[Mesure]** = valeur calculée à partir des fichiers ; "
          "**[Interprétation]** = hypothèse à confirmer.\n")
    w("**Configuration non renseignée** : position du Huawei, présence d'un brancard, mannequin, rôle des voies, fiche de trajet, clap. "
      "Le dossier du ZIP s'appelle « Mesure ambulance brancard - 4_12 ». Axe vertical retenu pour le Huawei : **z**, seule valeur indiquée "
      "(le contrôle du § 3.2 va dans le même sens).\n")

    # ------------------------------------------------------------ 1
    w("## 1. Bilan du fonctionnement des appareils\n")
    w("| Appareil (fiche) | A fonctionné ? | Preuve tirée des fichiers | Anomalies |")
    w("|---|---|---|---|")
    c1, c2 = courts.get("115616"), courts.get("123205")
    ecart_nom = (txt_p["debut"] - txt_p["debut_nom"]).total_seconds() if txt_p else None
    w(f"| **Teensy 4.1 + 2 PCM1808** | En partie | `115616.WAV` : 4 voies, 44 100 Hz, 16 bits, {f_(c1['duree_s'], 2)} s, **sans TXT** ; "
      f"`120307.TXT` : {f_(txt_p['duree_s'], 3) if txt_p else '—'} s annoncées, "
      f"{'WAV absent du premier téléchargement, reçu ensuite' if wav_arrive else '**WAV absent** du téléchargement'} ; "
      f"`123205.WAV` + TXT : {f_(c2['duree_s'], 2)} s | "
      f"Heure du TXT = heure de **fin** (ancien firmware). 120307 : nom {txt_p['debut_nom'].strftime('%H:%M:%S')}, fin − durée = "
      f"{txt_p['debut'].strftime('%H:%M:%S')},{txt_p['debut'].microsecond // 100000} → **{f_(ecart_nom)} s d'écart** (123205 : "
      f"{f_((datetime.fromisoformat(c2['txt_debut']) - datetime.fromisoformat(c2['txt_debut_nom'])).total_seconds())} s). "
      f"115616 : 1 saut à une frontière de bloc à {f_(c1['voies'][0]['sauts_frontiere_s'][0], 3)} s sur les 4 voies, aucun au milieu des blocs. "
      f"Les deux TXT déclarent 0 bloc perdu |")
    for k in range(4):
        v1, v2 = c1["voies"][k], c2["voies"][k]
        w(f"| Micro {k + 1} (voie {k}) : position non renseignée | Oui | 123205 : LAeq {f_(v2['LAeq'])} dB(A), crête {f_(v2['pic_dbfs'])} dBFS, "
          f"palier max {v2['plus_long_palier']} éch. ; 115616 : LAeq {f_(v1['LAeq'])} dB(A) (calibration empruntée), crête {f_(v1['pic_dbfs'])} dBFS | "
          f"0 saturation |")
    w(f"| **{ac['modele']}** : position non renseignée | Oui | ZIP : 195 602 échantillons à {f_(ac['fs'], 1)} Hz, axes x, y, z, "
      f"{f_(ac['duree_s'], 1)} s, {ac['pauses']} pause, {ac['coupures']} coupure | Exporté {len(exports_acc)} fois en cours d'acquisition "
      f"({', '.join(h_exp(p) for p in exports_acc)}, horloge Huawei) : chaque export contient les précédents ; dernier export utilisé. "
      f"Horloge en avance de {f_(d, 1)} ± {f_(rc['incertitude_s'], 1)} s sur celle du Xiaomi (§ 3.2) |")
    w("| **Redmi 22011119UY** | Non (aucun fichier) | Aucun ZIP | — |")
    w(f"| **Télécommande** | Indéterminé | Pas de fichier propre. Sur l'horloge du Xiaomi, le START du Huawei précède celui du GPS de "
      f"{f_(abs(ecart_start), 1)} s ; aucune pause | Exports successifs, pas simultanés : GPS à {', '.join(h_exp(p) for p in exports_gps)} ; "
      f"accéléromètre à {', '.join(hms(sec_jour(h_exp(p)) - d)[:8] for p in exports_acc)} (horloge Xiaomi) |")
    w(f"| **GPS ({gp['modele']})** | **Oui** | {gp['n_points']} points à {f_(gp['cadence_mediane_s'], 2)} s d'intervalle, {f_(gp['distance_km'], 1)} km, "
      f"aucun trou > 1,5 s ; {f_(gp['sat_mediane'], 0)} satellites et précision horizontale de {f_(gp['hacc_mediane'], 1)} m en médiane | "
      f"Premier point {f_(gp['premier_fix_s'], 1)} s après le START ; {gp['n_hacc_sup_30']} points moins précis que 30 m pendant les "
      f"{f_((gp['t_hacc_sup_30'][1] - gp['t_hacc_sup_30'][0]) / 60, 1)} premières minutes ; {len(gp['sauts'])} sauts aberrants ; "
      f"trace arrêtée à {gp['dernier_point'][:8]} pendant que le véhicule roule (export en cours d'acquisition) ; l'export ne contient pas l'heure des satellites |")

    # ------------------------------------------------------------ 2
    w("\n## 2. Vibrations ISO 2631-1 sur tout l'enregistrement\n")
    w(f"Huawei, dernier export, {f_(ac['duree_s'] / 60, 1)} min de {ac['start'][:8]} à {ac['fin'][:8]} (horloge Huawei). Pondérations Wk (z) et Wd (x, y), "
      "k = 1, mêmes fonctions que `patient.js`. Fréquence d'échantillonnage de 100 Hz : la pondération est appliquée jusqu'à 50 Hz.\n")
    w("| Grandeur | x | y | z | Total |")
    w("|---|---|---|---|---|")
    w(f"| a_w (m/s²) | {f_(ac['aw'][0], 3)} | {f_(ac['aw'][1], 3)} | {f_(ac['aw'][2], 3)} | a_v = **{f_(ac['av'], 3)}** ({ac['classe']}) |")
    w(f"| VDV (m/s^1,75) | {f_(ac['vdv'][0], 2)} | {f_(ac['vdv'][1], 2)} | {f_(ac['vdv'][2], 2)} | {f_(ac['vdv_total'], 2)} |")
    w(f"| MTVV (m/s²) | {f_(ac['mtvv'][0], 2)} | {f_(ac['mtvv'][1], 2)} | {f_(ac['mtvv'][2], 2)} | — |")
    w(f"| Facteur de crête | {f_(ac['crete'][0], 1)} | {f_(ac['crete'][1], 1)} | {f_(ac['crete'][2], 1)} | — |")
    w(f"| Chocs (pic z > 6 a_w,z = {f_(ac['seuil_choc'], 2)} m/s²) | — | — | {ac['n_chocs']} | {f_(ac['n_chocs'] / (ac['duree_s'] / 60), 2)} par min |\n")
    w("![ISO par minute](vibrations/figures/py_iso_minutes.png)\n")
    w("*Figure 1. a_v par minute (couleur = classe de confort ISO 2631-1) et sur 1 s, VDV par minute et par axe, chocs (pic pondéré z).*\n")
    w("| Min | Début (Huawei) | Début (Xiaomi) | a_v | a_w,z | VDV total | Chocs | Classe | Vitesse GPS médiane (km/h) |")
    w("|---|---|---|---|---|---|---|---|---|")
    for m in R["minutes"]:
        s0 = sec_jour(m["heure_debut"])
        vv = sorted(v for t, v in vt if s0 <= t < s0 + 60)
        vmed = f_(vv[len(vv) // 2], 0) + ("" if len(vv) >= 50 else f" ({len(vv)} s)") if vv else "—"
        w(f"| {m['minute']} | {m['heure_debut']} | {hms(s0 - d)[:8]} | {f_(m['a_v'], 2)} | {f_(m['aw_z'], 2)} | {f_(m['vdv_total'], 2)} | "
          f"{m['chocs']} | {m['classe']} | {vmed} |")
    mins = R["minutes"]
    w("")
    av_dep = [m["a_v"] for m in mins[:5]]
    w(f"- **[Mesure]** Minutes 1 à 5 ({mins[0]['heure_debut']} à {mins[5]['heure_debut']}), avant le départ détecté à "
      f"{rc['controle_depart']['saut_vibration_heure_accel']} (horloge Huawei, § 3.2) : a_v de {f_(min(av_dep), 2)} à {f_(max(av_dep), 2)} m/s², aucun choc.")
    mx = max(mins, key=lambda m: m["a_v"])
    w(f"- **[Mesure]** a_v par minute maximal : {f_(mx['a_v'], 2)} m/s² à la minute {mx['minute']} ({mx['heure_debut']}, horloge Huawei), avec "
      f"{mx['chocs']} chocs." + "".join(
          f" Le ralentissement de {f_(r['v_max_60s_avant_kmh'], 0)} à {f_(r['v_min_kmh'], 0)} km/h du § 4.2 atteint son minimum dans cette minute, à {r['heure_tel_accel']}."
          for r in R["ralentissements"] if 0 <= sec_jour(r["heure_tel_accel"]) - sec_jour(mx["heure_debut"]) < 60))
    ch = R["chocs"]
    big = max(ch, key=lambda c: c["pic"])
    w(f"- **[Mesure]** Plus fort choc : {f_(big['pic'], 2)} m/s² (pondéré z, {f_(big['rapport_aw'], 1)} a_w,z) à {big['heure']} (horloge Huawei). "
      "Liste complète : `vibrations/chocs.csv`.\n")

    # ------------------------------------------------------------ 3
    w("## 3. GPS\n")
    w("### 3.1 Contrôle qualité\n")
    w("| Contrôle | Valeur |")
    w("|---|---|")
    w(f"| Points | {gp['n_points']} (de {gp['premier_fix']} à {gp['dernier_point']}, horloge Xiaomi) ; cadence médiane {f_(gp['cadence_mediane_s'], 3)} s, "
      f"intervalle maximal {f_(gp['dt_max_s'], 2)} s, {gp['trous_sup_1_5s']} trou > 1,5 s |")
    w(f"| Acquisition sans position | START à {gp['start']}, premier point {f_(gp['premier_fix_s'], 1)} s plus tard |")
    w(f"| Précision horizontale | médiane {f_(gp['hacc_mediane'], 1)} m, 95e centile {f_(gp['hacc_p95'], 1)} m, max {f_(gp['hacc_max'], 1)} m ; "
      f"{gp['n_hacc_sup_30']} points > 30 m, tous entre {f_(gp['t_hacc_sup_30'][0], 1)} et {f_(gp['t_hacc_sup_30'][1], 1)} s |")
    w(f"| Précision verticale | médiane {f_(gp['vacc_mediane'], 1)} m |")
    w(f"| Satellites | médiane {f_(gp['sat_mediane'], 0)}, de {gp['sat_min']} à {gp['sat_max']} ; {gp['n_sat_0']} point à 0, {gp['n_sat_inf_6']} points < 6 |")
    w(f"| Vitesse absente | {gp['n_vitesse_absente']} points |")
    sauts = "; ".join(f"t = {f_(s['t'], 1)} s : {f_(s['distance_m'], 0)} m en 1 s ({f_(s['v_implicite'], 1)} m/s) contre {f_(s['v_gps'], 1)} m/s annoncés, "
                      f"précision {f_(s['hacc'], 0)} m, {s['sat']} satellites" for s in gp["sauts"])
    w(f"| Points aberrants (\\|vitesse entre deux positions − vitesse GPS\\| > 10 m/s) | {len(gp['sauts'])} : {sauts} |")
    w(f"| Vitesse | médiane {f_(gp['v_mediane_kmh'], 0)} km/h, max {f_(gp['v_max_kmh'], 0)} km/h ; distance {f_(gp['distance_km'], 2)} km |")
    w(f"| Exclusions | {gp['n_exclus_debut']} points des 3 premières minutes après le premier point (dont les {len(gp['sauts'])} sauts) ; "
      f"{gp['n_gardes']} points gardés, dont 4 encore moins précis que 30 m (384,6 à 390,6 s) |")
    w(f"| Heure | L'export phyphox ne contient pas l'heure des satellites : seule l'horloge système du Xiaomi est disponible, sans "
      "preuve de sa synchronisation. Les écarts ci-dessous sont donc donnés **par rapport au Xiaomi**, pas à une heure absolue |\n")
    w("### 3.2 Recalage du Huawei sur le Xiaomi\n")
    w(f"Méthode : l'accélération du véhicule tirée du GPS (longitudinale dv/dt, latérale v·dψ/dt, 1 Hz) est comparée à l'accélération du Huawei "
      f"filtrée sous 0,25 Hz sur les axes x et y, par une régression qui laisse libre l'orientation du téléphone dans le plan. Le décalage "
      f"retenu maximise R² (pas de 0,5 s sur ± 900 s, puis 0,1 s).\n")
    w(f"- **[Mesure]** t_Huawei = t_Xiaomi + **{f_(d, 1)} s**, R² = {f_(rc['r2'], 2)} sur {rc['n_points']} points. Lobes secondaires : 0,23 à +407,5 s, "
      f"{f_(rc['r2_second'], 2)} à {f_(rc['lag_second'], 1)} s. Chaque moitié du trajet traitée seule : {f_(rc['moities'][0], 1)} s et "
      f"{f_(rc['moities'][1], 1)} s. R² reste à moins de 0,01 du maximum entre {f_(rc['largeur_r2_moins_001'][0], 1)} et "
      f"{f_(rc['largeur_r2_moins_001'][1], 1)} s. **Incertitude retenue : ± {f_(rc['incertitude_s'], 1)} s.**")
    cd = rc["controle_depart"]
    w(f"- **[Mesure]** Contrôle indépendant : la vibration passe d'une médiane de {f_(cd['av_median_avant'], 2)} à {f_(cd['av_median_apres_10min'], 2)} m/s² "
      f"(a_v sur 1 s) à {cd['saut_vibration_heure_accel']} (Huawei), soit {cd['saut_vibration_en_horloge_gps']} sur l'horloge Xiaomi ; le dernier "
      f"point GPS à vitesse nulle est à {cd['fin_dernier_arret_gps']}, soit {f_(cd['ecart_s'], 1)} s plus tôt.")
    cz = rc["coefs_par_axe"]
    w(f"- **[Mesure]** Coefficients de la régression (m/s² par m/s²), dans l'ordre longitudinal puis latéral : x = {f_(cz[0][0], 2)} et {f_(cz[0][1], 2)} ; "
      f"y = {f_(cz[1][0], 2)} et {f_(cz[1][1], 2)} ; z = {f_(cz[2][0], 2)} et {f_(cz[2][1], 2)}. R² par axe : x {f_(rc['r2_par_axe'][0], 2)}, "
      f"y {f_(rc['r2_par_axe'][1], 2)}, z {f_(rc['r2_par_axe'][2], 2)}. Gains principaux du plan x-y : {f_(rc['gains_svd'][0], 2)} et {f_(rc['gains_svd'][1], 2)}.")
    w("- **[Interprétation]** Le téléphone était posé à plat, l'axe y dans l'axe du véhicule (haut du téléphone vers l'avant) et x vers la droite, "
      "comme au 26/11 : cela est compatible avec z vertical. Les gains inférieurs à 1 et la part de l'accélération latérale sur z "
      "peuvent venir du capteur « accélération linéaire » d'Android, qui estime et retire la gravité en continu, ou d'une inclinaison du support. "
      "Ces données ne permettent pas de trancher.")
    w(f"- **[Mesure]** Teensy : {'son écart n’est pas calculé dans ce document (il demande le son : voir `recalage/`)' if wav_arrive else 'son écart ne peut pas être calculé sans `120307.WAV`'}. Sur l'horloge du Xiaomi, les START des deux téléphones sont "
      f"séparés de {f_(abs(ecart_start), 1)} s.\n")
    w("![Recalage](vibrations/figures/py_recalage_gps.png)\n")
    w("*Figure 2. R² selon le décalage testé, puis accélérations longitudinale et latérale du GPS et axes y et x du Huawei recalé.*\n")

    # ------------------------------------------------------------ 4
    w("## 4. Plage commune accéléromètre et GPS\n")
    w(f"**[Mesure]** {com['n_s']} s ({f_(com['n_s'] / 60, 1)} min), de {com['debut_gps']} à {com['fin_gps']} (horloge Xiaomi), soit "
      f"{com['debut_accel']} à {com['fin_accel']} sur l'horloge Huawei ; {f_(com['distance_km'], 1)} km, vitesse médiane {f_(com['v_mediane_kmh'], 0)} km/h. "
      f"a_w : x {f_(com['aw'][0], 3)}, y {f_(com['aw'][1], 3)}, z {f_(com['aw'][2], 3)} ; **a_v = {f_(com['av'], 3)} m/s²**.\n")
    w("![Vitesse et a_v](vibrations/figures/py_vitesse_av.png)\n")
    w("*Figure 3. Vitesse GPS et a_v sur 1 s du Huawei recalé (horloge Xiaomi) ; tirets : ralentissements du § 4.2.*\n")
    w("### 4.1 Par classe de vitesse (20 km/h)\n")
    w("| Classe (km/h) | Durée (s) | a_w,x | a_w,y | a_w,z | a_v | a_v 1 s médian | a_v 1 s P90 | Chocs |")
    w("|---|---|---|---|---|---|---|---|---|")
    for c in R["classes_vitesse"]:
        note = " *" if c["duree_s"] < 60 else ""
        w(f"| {c['classe']}{note} | {c['duree_s']} | {f_(c['aw_x'], 3)} | {f_(c['aw_y'], 3)} | {f_(c['aw_z'], 3)} | **{f_(c['a_v'], 3)}** | "
          f"{f_(c['av_1s_mediane'], 2)} | {f_(c['av_1s_p90'], 2)} | {c['chocs']} |")
    w("\n\\* moins d'une minute dans la classe : valeur peu représentative. Aucune seconde sous 20 km/h dans la plage commune.\n")
    w("![Classes de vitesse](vibrations/figures/py_classes_vitesse.png)\n")
    w("*Figure 4. a_w par axe et a_v par classe de vitesse.*\n")
    w("### 4.2 Arrêts et ralentissements\n")
    arr = R["arrets_plage_commune"]
    w(f"- **[Mesure]** Arrêts (vitesse < 3,6 km/h pendant au moins 5 s) dans la plage commune : {len(arr) if arr else 'aucun'}. "
      f"Le seul arrêt vu par le GPS est avant la plage commune, dans les minutes exclues : vitesse nulle de {gp['premier_fix'][:8]} à "
      f"{cd['fin_dernier_arret_gps'][:8]} (horloge Xiaomi).")
    w("- **[Mesure]** Ralentissements, définis comme un minimum local de vitesse inférieur d'au moins 20 km/h au maximum des 60 s précédentes. "
      "a_v est comparé entre ± 10 s autour du minimum et les 60 s qui précèdent :\n")
    w("| Heure (Xiaomi) | Heure (Huawei) | Vitesse min (km/h) | Baisse (km/h) | a_v ± 10 s | a_v 60 s avant |")
    w("|---|---|---|---|---|---|")
    for r in R["ralentissements"]:
        w(f"| {r['heure_tel_gps']} | {r['heure_tel_accel']} | {f_(r['v_min_kmh'], 0)} | {f_(r['baisse_kmh'], 0)} | {f_(r['av_pm10s'], 2)} | {f_(r['av_60s_avant'], 2)} |")
    rmax = max(R["ralentissements"], key=lambda r: r["baisse_kmh"])
    tr = sec_jour(rmax["heure_tel_accel"])
    nch_ral = sum(1 for c in ch if abs(sec_jour(c["heure"]) - tr) <= 120)
    w(f"\n- **[Mesure]** À moins de 2 min du minimum de vitesse du plus fort ralentissement ({rmax['heure_tel_accel']} sur l'horloge Huawei, "
      f"{f_(rmax['v_max_60s_avant_kmh'], 0)} → {f_(rmax['v_min_kmh'], 0)} km/h) se trouvent {nch_ral} des {len(ch)} chocs de l'enregistrement.")
    w(f"- **[Interprétation]** Une baisse de {f_(rmax['baisse_kmh'], 0)} km/h jusqu'à {f_(rmax['v_min_kmh'], 0)} km/h suivie d'une reprise sur autoroute fait penser à une barrière de péage ou à "
      "un échangeur ; à confirmer par la fiche de trajet ou sur la carte KML.\n")
    w("### 4.3 Carte et KML\n")
    w("![Carte](vibrations/figures/py_carte_av.png)\n")
    w("*Figure 5. Trace GPS colorée par a_v sur 1 s, par classes de confort ISO 2631-1 (sans fond de carte).*\n")
    w("Le fichier `vibrations/trace_vibrations.kml` contient un segment toutes les 10 s, coloré par la classe de confort de a_v sur ce segment "
      "(vert < 0,315 ; vert clair < 0,63 ; jaune < 1,0 ; orange < 1,6 ; rouge < 2,5 ; bordeaux au-delà, en m/s²), avec l'heure et la vitesse. "
      "Il s'ouvre dans Google Earth ou Google My Maps.\n")

    # ------------------------------------------------------------ 5
    cp = R["comparaison"]
    w("## 5. Comparaison avec le 26/11\n")
    w("**Les supports et les téléphones diffèrent** : le 26/11, le Huawei était sur le matelas à gel dans la couveuse et le Redmi dans la couveuse "
      "sans matelas ; le 4/12, le Huawei était sur un support non renseigné, sans doute un brancard d'après le nom du dossier, et il n'y a pas de Redmi. "
      "La vitesse du 26/11 est inconnue (GPS vide). Les durées diffèrent, or le VDV augmente avec la durée (en T^1/4). "
      "Les valeurs du 26/11 ont été recalculées depuis les ZIP bruts avec le même code : elles retrouvent celles de `analyse/resultats.json` "
      f"(écart de a_v : {f_(cp['reference'][0]['ecart_av_resultats_json'], 4)} et {f_(cp['reference'][1]['ecart_av_resultats_json'], 4)} m/s²).\n")
    w("| Enregistrement | Support | fs (Hz) | Durée (min) | a_w,x | a_w,y | a_w,z | a_v | Classe | VDV total | MTVV z | Crête z | Chocs/min | a_v/min médiane | P90 | max |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for t in cp["reference"] + [cp["courant"]]:
        sup = t["support"].split(":")[-1].strip() if ":" in t["support"] else t["support"]
        w(f"| {t['nom']} | {sup} | {f_(t['fs'], 0)} | {f_(t['duree_valide_s'] / 60, 1)} | {f_(t['aw'][0], 3)} | {f_(t['aw'][1], 3)} | {f_(t['aw'][2], 3)} | "
          f"**{f_(t['av'], 3)}** | {t['classe']} | {f_(t['vdv_total'], 2)} | {f_(t['mtvv'][2], 2)} | {f_(t['crete'][2], 1)} | {f_(t['chocs_par_min'], 2)} | "
          f"{f_(t['av_minute_mediane'], 2)} | {f_(t['av_minute_p90'], 2)} | {f_(t['av_minute_max'], 2)} |")
    cc = cp["courant_plage_commune"]
    w(f"| 4/12 Huawei, plage commune GPS | idem | 100 | {f_(cc['duree_valide_s'] / 60, 1)} | {f_(cc['aw'][0], 3)} | {f_(cc['aw'][1], 3)} | {f_(cc['aw'][2], 3)} | "
      f"**{f_(cc['av'], 3)}** | {dp.classe_confort(cc['av'])} | — | — | — | — | — | — | — |")
    h26 = next(t for t in cp["reference"] if "EML" in t["nom"])
    r26 = next(t for t in cp["reference"] if "EML" not in t["nom"])
    h4 = cp["courant"]
    w("")
    w(f"- **[Mesure]** Huawei, 4/12 rapporté au 26/11 : a_v × {f_(h4['av'] / h26['av'], 2)}, a_w,z × {f_(h4['aw'][2] / h26['aw'][2], 2)}, "
      f"a_w,x × {f_(h4['aw'][0] / h26['aw'][0], 2)}, a_w,y × {f_(h4['aw'][1] / h26['aw'][1], 2)} ; médianes des a_v par minute "
      f"{f_(h4['av_minute_mediane'], 2)} et {f_(h26['av_minute_mediane'], 2)} m/s² ; chocs {f_(h4['chocs_par_min'], 2)} et "
      f"{f_(h26['chocs_par_min'], 2)} par minute.")
    w(f"- **[Mesure]** Redmi du 26/11 limité à 50 Hz comme le Huawei : a_v = {f_(r26['bande_limitee']['av'], 4)} m/s², contre "
      f"{f_(r26['av'], 4)} m/s² sur toute sa bande.")
    w("- **[Interprétation]** Avec un support, un véhicule et une vitesse différents (et peut-être des trajets différents), ces écarts ne s'attribuent "
      "à aucun facteur en particulier.\n")
    w("![Comparaison](vibrations/figures/py_comparaison_2611.png)\n")
    w("*Figure 6. DSP de l'accélération verticale pondérée Wk, puis distribution des a_v par minute, pour chaque enregistrement.*\n")

    # ------------------------------------------------------------ 6
    w("## 6. `115616.WAV` et `123205.WAV` : contrôle qualité et niveaux\n")
    w(f"`115616.WAV` n'a pas de TXT. La calibration est empruntée à `120307.TXT` (même enregistreur, même jour, mêmes valeurs que `123205.TXT`) : "
      "ses niveaux en dB SPL sont donc **conditionnels**. Les heures sont celles du Teensy, tirées du nom du fichier. Aucune interprétation n'est donnée ici.\n")
    for n, c in courts.items():
        w(f"### {c['wav']} : {f_(c['duree_s'], 2)} s, début {c['heure_nom_fichier']} (nom du fichier, horloge Teensy)\n")
        w("| Voie | LZeq | LAeq | LCeq | LAFmax | LCpeak | L10 | L50 | L90 | Crête (dBFS) | RMS (dBFS) | Continu (LSB) | Saturés | Palier max | Sauts frontière (s) | Bandes < 10 dB au-dessus du bruit propre (Hz) |")
        w("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for v in c["voies"]:
            sj = ", ".join(f_(s, 3) for s in v["sauts_frontiere_s"]) or "aucun"
            bd = ", ".join(f"{b:g}" for b in v["bandes_moins_10db_au_dessus_plancher"]) or "aucune"
            w(f"| {v['voie']} | {f_(v['LZeq'])} | {f_(v['LAeq'])} | {f_(v['LCeq'])} | {f_(v['LAFmax'])} | {f_(v['LCpeak'])} | {f_(v['L10'])} | {f_(v['L50'])} | "
              f"{f_(v['L90'])} | {f_(v['pic_dbfs'])} | {f_(v['rms_dbfs'])} | {f_(v['dc_lsb'], 2)} | {v['sat']} | {v['plus_long_palier']} | {sj} | {bd} |")
        w(f"\nÉcart maximal entre voies sur les tiers d'octave 20 à 31,5 Hz : {f_(c['ecart_entre_voies_20_315Hz_db'])} dB. "
          f"Témoins (sauts au milieu des blocs) : {sum(len(v['sauts_temoin']) for v in c['voies'])}.\n")
        w(f"![{n}](audio_{n}/figures/py_{n}_niveaux.png)\n")
        w(f"*Figure. {c['wav']} : LAeq par seconde et tiers d'octave par voie (niveaux en dB SPL).*\n")

    # ------------------------------------------------------------ 7
    w("## 7. Fichiers et reproduction\n")
    w("- `brut/` : contenu du ZIP du 4/12, décompressé sans modification (`Data/` n'est pas modifié).")
    w("- `vibrations/` : `resultats_vibrations.json`, `iso_par_minute.csv`, `chocs.csv`, `classes_vitesse.csv`, `secondes_plage_commune.csv`, "
      "`trace_vibrations.kml`, `figures/`.")
    w("- `audio_115616/`, `audio_123205/` : `controle.json`, `figures/`.")
    w(f"- Scripts : `outils/depouillement/vibrations_gps.py`, `controle_audio_court.py`, `rediger_sans_son.py` (commit `{dp.commit_courant()}`).\n")
    w("```\npython outils/depouillement/vibrations_gps.py --accel \"analyse/2026-12-04/brut/Accélération (sans g) 2026-12-04 11-36-59.zip\" "
      "--gps \"analyse/2026-12-04/brut/Localisation (GPS) 2026-12-04 11-29-13.zip\" --sortie analyse/2026-12-04/vibrations --axe-vertical z "
      "--exclure-gps-s 180 --ref-donnees Data/2026-11-26_ambulance --ref-analyse analyse --ref-roles outils/depouillement/roles/2026-11-26.json\n"
      "python outils/depouillement/controle_audio_court.py analyse/2026-12-04/brut/115616.WAV analyse/2026-12-04/audio_115616 --cal-de analyse/2026-12-04/brut/120307.TXT\n"
      "python outils/depouillement/controle_audio_court.py analyse/2026-12-04/brut/123205.WAV analyse/2026-12-04/audio_123205\n"
      "python outils/depouillement/rediger_sans_son.py --analyse analyse/2026-12-04 --brut analyse/2026-12-04/brut --txt-principal analyse/2026-12-04/brut/120307.TXT"
      + (f" --wav-principal {a.wav_principal.as_posix()}" if a.wav_principal else "") + "\n```")

    md = "\n".join(L) + "\n"
    (out / "resultats_sans_son.md").write_text(md, encoding="utf-8")
    import markdown
    corps = markdown.markdown(md, extensions=["tables", "sane_lists", "fenced_code"])

    def integrer(m):
        chemin = out / m.group(1)
        if not chemin.exists():
            return m.group(0)
        return f'src="data:image/png;base64,{base64.b64encode(chemin.read_bytes()).decode("ascii")}"'

    corps = re.sub(r'src="([^"]+\.png)"', integrer, corps)
    css = """
:root{ --bg:#f7f6f3; --panel:#fff; --ink:#20242b; --ink-soft:#5b6270; --line:#dfdcd4; --brand:#0f4c5c; --brand-soft:#e4eef0; }
*{box-sizing:border-box;} body{ margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,"Segoe UI",Roboto,Arial,sans-serif; line-height:1.55; }
main{ max-width:1180px; margin:0 auto; padding:2rem 1.5rem 4rem; }
h1{ color:var(--brand); font-size:1.6rem; } h2{ color:var(--brand); font-size:1.25rem; margin-top:2.4rem; border-bottom:2px solid var(--brand-soft); padding-bottom:.3rem; }
h3{ color:var(--brand); font-size:1.05rem; margin-top:1.6rem; }
table{ width:100%; border-collapse:collapse; font-size:.8rem; margin:.8rem 0 1.2rem; background:var(--panel); }
th,td{ text-align:left; padding:.35rem .45rem; border-bottom:1px solid var(--line); vertical-align:top; }
th{ background:var(--brand); color:#fff; font-weight:600; } tr:nth-child(even) td{ background:#fafafa; }
img{ max-width:100%; border:1px solid var(--line); border-radius:6px; background:#fff; display:block; margin:.6rem auto .2rem; }
p > em:only-child{ display:block; text-align:center; color:var(--ink-soft); font-size:.85rem; }
blockquote{ background:var(--brand-soft); border-left:4px solid var(--brand); margin:1rem 0; padding:.6rem 1rem; border-radius:4px; }
code{ background:#efece6; padding:.05rem .3rem; border-radius:3px; font-size:.88em; } pre{ background:#efece6; padding:.6rem; overflow-x:auto; font-size:.8rem; }
"""
    html = (f'<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>Campagne du 4/12/2026 : résultats sans le son</title><style>{css}</style></head><body><main>{corps}</main></body></html>\n")
    (out / "resultats_sans_son.html").write_text(html, encoding="utf-8")
    print(f"resultats_sans_son.md ({len(md)} car.) et .html ({len(html) / 1e6:.1f} Mo) écrits dans {out}")


if __name__ == "__main__":
    main()
