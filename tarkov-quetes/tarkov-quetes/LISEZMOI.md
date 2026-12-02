# Quêtes en commun (Tarkov)

Petite application Windows pour jouer à deux (ou plus) même si vous n'êtes pas
rendus au même endroit dans les quêtes. Chacun voit ses quêtes **par trader**,
puis l'onglet **En commun** montre les quêtes que vous pouvez faire ensemble,
avec la map de chacune.

## Comment ça marche

1. **Tes quêtes viennent des logs de Tarkov.** Chaque fois qu'une quête est
   démarrée, terminée ou échouée, le jeu l'écrit dans
   `Logs\log_...\... push-notifications_000.log` (dans le dossier d'installation
   de Tarkov). L'application relit ces fichiers toutes les 10 secondes, en
   lecture seule.
2. **Ce qui manque est déduit.** Si une quête est commencée, toutes celles qui
   la débloquent sont forcément terminées. Le reste (disponible ou verrouillée)
   est calculé avec les prérequis, ton niveau et ta faction.
3. **Tu corriges à la main ce qui reste.** Clic droit sur une quête dans
   « Mes quêtes » : *Marquer terminée* (termine aussi ses prérequis),
   *Marquer active*, *Remettre à faire*. Le crayon ✎ indique une correction.
4. **Vous échangez vos codes.** Onglet « Amis » : *Copier mon code*, colle-le
   dans Discord. Ton ami colle le sien dans « Colle le code de ton ami ».
   Recommencez quand votre progression change (ça prend 5 secondes).
5. **Onglet « En commun ».** Les quêtes actives ou disponibles pour tout le
   monde, regroupées par trader (ou par map, pratique pour choisir le raid).
   Celles déjà actives pour tous sont en haut de chaque groupe.

### Couleurs

- Jaune : **Active** (commencée, pas finie)
- Bleu : **Disponible** (tu peux la prendre chez le trader)
- Vert : Terminée · Rouge : Échouée · Gris : Verrouillée

## Première utilisation

1. Entre ton **nom**, ton **niveau** et ta **faction** en haut de « Mes quêtes »
   (le niveau et la faction ne sont pas dans les logs).
2. Si un nouveau wipe a eu lieu depuis tes plus vieux logs, va dans
   **Réglages** et coche « Ignorer les logs d'avant le dernier wipe » avec la
   date du wipe.
3. Regarde la liste « Actives et disponibles » par trader. S'il manque des
   quêtes terminées avant tes plus vieux logs, corrige-les par clic droit sur
   la quête la plus avancée de chaque trader : ses prérequis suivent.
4. Choisis **PvP** ou **PvE** en haut à droite : les progressions sont séparées.

## Vie privée

- Lecture seule des logs de Tarkov. Rien ne touche au jeu, à sa mémoire ou à
  ses fichiers : aucun risque de ban lié à l'application.
- Aucune connexion internet pendant l'utilisation. La seule connexion sert à
  télécharger la liste publique des quêtes depuis tarkov.dev (à l'installation,
  ou quand tu cliques « Mettre à jour » dans Réglages, par exemple après un
  patch).
- Aucun compte, aucun serveur : ton code contient seulement ton nom, ton
  niveau, ta faction, le mode (PvP/PvE), le nombre de quêtes terminées et la
  liste de tes quêtes actives et disponibles. Tu choisis à qui tu l'envoies.

## Installation (Windows)

> Le plus simple pour ton ami : fais `build_exe.bat` une fois, puis envoie-lui
> le dossier `dist\QuetesEnCommun` en zip. Il n'a rien à installer, juste à
> lancer `QuetesEnCommun.exe`.

1. Double-clique `installer.bat`. Il installe Python au besoin, PySide6, puis
   télécharge la liste des quêtes (quelques minutes).
2. Double-clique `lancer.bat`.

Si Windows SmartScreen affiche « Windows a protégé votre ordinateur » pour le
.exe (non signé) : « Informations complémentaires » puis « Exécuter quand même ».

## Si quelque chose cloche

- **« Dossier Logs introuvable »** : Réglages > « Parcourir… » et choisis le
  dossier `Logs` de ton installation de Tarkov (par exemple
  `C:\Battlestate Games\EFT\Logs`).
- **Une quête active n'apparaît pas** : elle a peut-être été prise avant tes
  plus vieux logs, ou le launcher a nettoyé les logs. Corrige-la par clic
  droit.
- **Le code ne passe pas dans Discord (trop long)** : utilise « Enregistrer en
  fichier… » et envoie le fichier ; ton ami fait « Ouvrir un fichier… ».
- **Vous ne voyez pas les mêmes noms de quêtes** : mettez tous les deux à jour
  la liste des quêtes (Réglages).

## Fichiers

- `quetes\app.py` : l'application (PySide6)
- `quetes\quests_core.py` : lecture des logs, calcul des statuts, codes de partage
- `quetes\setup_quests.py` : téléchargement de la liste des quêtes (tarkov.dev)
- `quetes\data\quests.json` : la liste téléchargée
- `quetes\config.json` : ton profil, tes corrections et les codes de tes amis
- `quetes\tests\` : tests (`python -m unittest discover -s quetes\tests`)

Données de quêtes : [tarkov.dev](https://tarkov.dev) (API publique et open source).
