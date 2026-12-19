# These_AC_Audio_analyzer
Audio analyzer modul to read and post process the audio file recorded by the Home-made audio recorder 

## Outils complémentaires

- `outils/cabine-3d/` : vue 3D d'une cabine de H145 avec quatre microphones et la carte des
  niveaux sonores interpolés (page autonome, voir `outils/cabine-3d/LISEZMOI.md`).

## Atténuation d'un casque antibruit

Vue « Atténuation d'un casque » de `index.html` (bouton en haut de page, ou `index.html#casque`).
Banc : enceinte fixe en bruit rose, un micro sous le casque, un micro de référence hors du casque.
Déposer un fichier sans casque, un fichier par pose avec casque (3 à 5 poses, casque retiré puis
remis) et, si possible, un fichier de bruit de fond (enceinte coupée).

- Atténuation par tiers d'octave : IL = [Lréf − Lmicro]avec − [Lréf − Lmicro]sans. La référence
  compense les variations de niveau de l'enceinte ; sensibilités et étalonnage s'annulent.
- Moyenne, écart-type et min/max entre poses ; bandes à moins de 10 dB du bruit de fond signalées
  (valeur minorée ou inexploitable).
- Atténuation globale en dB(A), valable pour le bruit rose de l'essai uniquement.
- Export PNG des figures, CSV du tableau, impression PDF.

## Trajet : horodatage du WAV et exports phyphox (v1.11)

- **Heure de début du WAV.** Le TXT du Teensy est écrit à l'arrêt. Depuis le firmware v1.11, il
  contient `Date et heure de debut` (heure RTC mémorisée au démarrage) et `Date et heure de fin`.
  Les anciens fichiers n'ont qu'une ligne `Date et heure`, qui est l'heure de **fin** : l'onglet
  Trajet en déduit le début (fin − `Duree (ms)`), à quelques secondes près, et affiche l'écart
  avec l'heure du nom de fichier (`HHMMSS.WAV`, heure de création). Jusqu'à la v1.10, cette heure
  de fin était prise pour le début : les recalages automatiques étaient décalés de la durée de
  l'enregistrement.
- **Exports ZIP phyphox.** Les zones de dépôt GPS et accéléromètre acceptent le ZIP d'export tel
  quel (`.csv` ou `.zip`). Le temps de `Raw Data.csv` exclut les pauses ; `meta/time.csv` donne
  l'heure système de chaque START / PAUSE : l'analyseur réinsère les pauses dans la chronologie
  et prend l'heure absolue du premier START pour le recalage automatique.
- **Garde-fou.** Un recalage automatique qui ne laisserait aucun recouvrement avec le WAV
  (horloge de téléphone ou du Teensy fausse) n'est pas appliqué : il est signalé sous la zone de
  dépôt et le décalage reste à régler à la main.
- **Recalage par corrélation.** Si les horloges ne concordent pas, le bouton « Recaler par corrélation avec le son »
  de chaque accéléromètre cherche le décalage qui aligne le LZeq 1 s du WAV et l'énergie d'accélération par seconde
  (tendance lente retirée, pic affiné). Le coefficient r et le second pic sont affichés ; un avertissement apparaît si
  le pic est peu marqué.
- **Contrôle de la qualité du signal.** Panneau sous la synthèse : échantillons à pleine échelle, crête et marge,
  RMS, composante continue, plus long palier, et discontinuités simultanées aux frontières des blocs audio de
  128 échantillons (blocs perdus par l'enregistreur, que le compteur du firmware ne voit pas toujours).
- **Exposition patient.** Les pauses et les trous des téléphones sont exclus des DSP, RMS, VDV, MTVV et valeurs
  par minute, au lieu d'être interpolés linéairement.
- **Dépouillement hors navigateur.** Scripts Python et Node dans `outils/depouillement/` (voir son `LISEZMOI.md`).
