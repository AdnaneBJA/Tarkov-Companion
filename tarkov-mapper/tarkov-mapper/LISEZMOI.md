# Tarkov Mapper local (sans Overwolf)

Petite application Windows (une fenêtre normale, comme Tarkov Mapper) qui place
ta position sur la carte chaque fois que tu prends un screenshot dans Escape
from Tarkov. Tu peux la glisser sur ton deuxième écran : le jeu reste en plein
écran, rien à changer dans Tarkov.

## Comment ça marche

1. Quand tu prends un screenshot, Tarkov écrit ta position dans le **nom du
   fichier** : `2024-01-02[13-37]_-118.46, 1.03, 132.39_0.00, -0.47, 0.00, 0.88_19.81 (0).png`
   (x, hauteur, z, puis l'orientation de la caméra).
2. L'application surveille `Documents\Escape from Tarkov\Screenshots` et lit
   seulement le nom des nouveaux fichiers. L'image elle-même n'est jamais ouverte.
3. Pour savoir **sur quelle map** tu es, il lit la fin du dernier
   `application.log` de Tarkov (ligne `Location: bigmap`, etc.).
   Si les logs sont introuvables, il devine la map d'après les coordonnées,
   et tu peux toujours la choisir à la main (menu ☰ > Choisir la map).
4. Il choisit l'étage à afficher selon ta hauteur (bâtiments, sous-sols),
   pose une flèche orientée dans la direction de ton regard, et garde une
   petite trace de tes dernières positions.

## Vie privée

- **Aucune connexion réseau pendant le jeu.** Le seul accès internet est
  pendant `installer.bat`, pour télécharger une fois les cartes depuis les
  projets open source de tarkov.dev (GitHub et assets.tarkov.dev).
  Ensuite, tout est lu en local dans `tarkov_mapper\maps_cache`.
- Aucune télémétrie, aucun compte, aucune donnée envoyée nulle part.
- Le programme ne touche pas au jeu, ni à sa mémoire, ni à ses fichiers
  (lecture seule des noms de screenshots et des logs).

## Installation (Windows)

1. Installe **Python 3.10 ou plus récent** depuis python.org (coche « Add
   python.exe to PATH »).
2. Double-clique `installer.bat` (installe PySide6 et télécharge les cartes,
   quelques minutes).
3. Double-clique `lancer.bat`. La fenêtre s'ouvre à droite de l'écran
   principal ; glisse-la où tu veux (ex. ton 2e écran).

Aucun réglage requis dans Tarkov : le plein écran fonctionne, puisque la
fenêtre est sur un autre écran.

### Si l'installation échoue

- Erreur `ensurepip ... exit status 101` : l'installeur se rabat maintenant
  tout seul sur une installation sans `.venv`. Si ça échoue encore, désinstalle
  le Python du Microsoft Store et installe celui de python.org (coche
  « Add python.exe to PATH »), puis relance `installer.bat`.

### Créer le .exe (plus besoin de Python ensuite)

Après `installer.bat`, double-clique `build_exe.bat` (1 à 3 minutes). Il crée
le dossier `dist\TarkovMapperLocal` avec `TarkovMapperLocal.exe`, tes cartes et
tes réglages. Tu peux déplacer ce dossier où tu veux et faire un raccourci vers
le .exe. Si le .exe est lancé sans cartes, il propose de les télécharger lui-même.

Windows SmartScreen peut afficher « Windows a protégé votre ordinateur » la
première fois, parce que le .exe n'est pas signé : clique « Informations
complémentaires » puis « Exécuter quand même ».

## Utilisation

- **Pastille d'état en haut** : verte « Surveillance de … » = prêt à recevoir
  tes screenshots ; orange « En attente de Tarkov… » = le jeu n'est pas lancé ;
  rouge = dossier Screenshots introuvable (corrige-le dans Réglages).
- **Barre d'outils** (en haut à gauche de la carte) : choix de la map
  (« Auto » = détection automatique), −, +, Ajuster (toute la carte),
  ◎ (centrer sur moi), case Trace, Effacer, et le carré de couleur de la flèche
  (jaune par défaut).
- **Extracts / Transits** (cases dans la barre d'outils) : épingles avec le nom
  de chaque sortie. Vert = PMC, orange = Scav, bleu = partagée/co-op,
  blanc = PMC et Scav, violet = transit vers une autre map. Survole une épingle
  pour le détail. Un instantané des données de tarkov.dev est inclus ; l'appli
  tente aussi de le mettre à jour toute seule (au plus une fois par semaine).
  La ligne « Extracts » du panneau STATUT indique combien de sorties sont
  connues pour la map affichée.
- **Panneau STATUT** (en bas à gauche, repliable) : map, source de la détection,
  étage, position, orientation, **état du raid** (chargement, recherche de
  partie, en cours, terminé) et **durée du raid**, lus dans les logs du jeu.
- **La trace repart à zéro à chaque nouveau raid** (détecté dans les logs).
- **En bas à droite** : coordonnées du jeu sous la souris.
- **Réglages** (barre de gauche) : dossiers, longueur de la trace, correction
  de la flèche, couleur, toujours au-dessus, etc.
- La carte reste **immobile** quand tu prends un screenshot : seule la flèche bouge.
- Molette = zoom, clic-glisser = déplacer la carte.

Les réglages sont dans `tarkov_mapper\config.json` (créé au premier lancement) :
`screenshots_dir`, `logs_dir` (si tes logs ne sont pas trouvés automatiquement),
`heading_offset_deg` (si la flèche pointe dans le mauvais sens, mets 180),
`delete_screenshots_after_read` (supprime les screenshots une fois lus, désactivé
par défaut), `trail_length`.

Mettre à jour les cartes après une mise à jour du jeu : relance
`python tarkov_mapper\setup_maps.py` (ou seulement certaines : `... setup_maps.py customs woods`).

## Sources et licences

- Calibrations (`maps.json`) : projet tarkov.dev, licence MIT.
- Cartes SVG : the-hideout/tarkov-dev-svg-maps, **CC BY-NC-SA 4.0** : usage
  perso non commercial, en créditant les auteurs. Leur licence interdit
  l'usage dans un logiciel de triche (radar, ESP). Cet outil affiche seulement
  ta propre position, fournie par le jeu, comme le fait tarkov.dev.
  **Ne le vends pas et ne le rends pas public avec les cartes incluses.**
- Tuiles (Labs, Labyrinth, Icebreaker, étages de Reserve) : assets.tarkov.dev.
- Aucun code d'Overwolf ni de Tarkov Mapper n'a été utilisé ; le fonctionnement
  a été réimplémenté à partir d'informations publiques.

## Limites connues

- Les tuiles de Labs, Labyrinth et Icebreaker n'ont pas pu être testées avec
  les vraies images (seulement avec un serveur de test). Si une de ces cartes
  est décalée, dis-le-moi.
- La flèche d'orientation suit la convention Unity ; si elle est inversée,
  ajuste `heading_offset_deg`.
- Si les logs ne sont pas trouvés et que tes coordonnées tombent dans les
  bornes de plusieurs maps, choisis la map à la main.
