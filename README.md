# Fiches anesthésie-réanimation (app iPhone)

Site statique installable (PWA), lisible hors ligne, généré à partir du Word `word/fiches.docx`.

**Adresse de l'app : https://nicrolaville-dotcom.github.io/fiche-anesth/** (Safari › Partager › « Sur l'écran d'accueil »).

## Mettre à jour les fiches
1. Remplacer `word/fiches.docx` par la nouvelle version du Word (même nom, un seul .docx dans le dossier).
2. Commit + push sur `main` : l'action « Publier les fiches » régénère et publie le site (≈ 3 min).
3. Sur l'iPhone, rouvrir l'app : un bandeau « Nouvelle version » propose la mise à jour.

Le Word fait plus de 25 Mo : l'envoi par le site github.com ne marche pas, utiliser GitHub Desktop
(ou envoyer le fichier à Claude dans le projet).

## Structure attendue du Word
- **Titre 1** = domaine. Correspondance dans `build/build.py` (`H1_MAP`) :
  Anesthésie / Réanimation (ou Réanimation/USC) / Infectiologie → Adulte ; Anesthésie pédiatrique / Réanimation pédiatrique / Protocoles locaux Bicêtre → Pédiatrie.
  Un Titre 1 inconnu placé après un domaine devient un chapitre de ce domaine (ses Titre 2 deviennent des sections).
- **Titre 2** = chapitre (y compris un Titre 2 placé dans la 1re ligne d'un tableau).
- **Titre 3** = section dans le chapitre (raccourcis dans le sommaire, recherche par section).

## Partie Urgence (PDF tels quels)
Les fiches de la partie **Urgence** ne viennent pas du Word : ce sont des PDF rangés dans `urgence/`
(aides cognitives SFAR, antibioprophylaxie, intra-osseuse…). La liste est dans `urgence/urgence.json` :
pour chaque fiche un titre, le PDF et, en option, les pages à garder (`"pages": "41-42"`).
Un domaine peut être découpé en groupes (Adulte / Pédiatrie). Chaque fiche est affichée en images
(lisibles hors ligne, zoom au toucher) avec un bouton « Ouvrir le PDF ».

## Générer en local
```
python3 build/build.py word/fiches.docx site   # nécessite pandoc, Pillow, LibreOffice
cd site && python3 -m http.server
```
