# Modèle de lecture entraîné (LiLT) et double lecture

## Principe
Les règles cherchent des libellés connus (« Facture N° », « Total TTC »). Une facture présentée
autrement leur échappe. Le modèle, lui, a appris sur des factures où se trouve chaque valeur, à
partir du texte **et** de sa position sur la page.

Il ne remplace pas les règles : les deux lisent chaque facture, puis on compare.

| Les règles et le modèle | Décision |
| :--- | :--- |
| lisent la même valeur | gardée, avec la meilleure des deux confiances |
| un seul la lit | gardée avec sa propre confiance |
| lisent deux valeurs différentes | une est gardée, le champ est **toujours** à vérifier (`readings_disagree`) |

Le modèle n'écrit rien : il désigne des mots imprimés. Chaque valeur garde donc sa page et sa position,
et passe ensuite par les mêmes contrôles (formats, additions, dates) que celles des règles.
Il lit neuf champs : numéro, dates de facture et d'échéance, bon de commande, fournisseur, acheteur,
HT, TVA et TTC. Les lignes, les adresses et la devise restent aux règles, comme les bons de commande et
les bons de réception.

Quand les règles n'ont rien lu, le modèle doit être très sûr : en dessous de 0,95 de confiance, la
valeur est affichée mais à vérifier.

## Le modèle
- LiLT (`nielsr/lilt-xlm-roberta-base`, licence MIT), un Transformer : une branche lit le texte, l'autre
  la position des mots, et les deux échangent à chaque couche.
- Entraîné à étiqueter chaque mot (début ou suite d'un champ, ou rien) sur 1 912 factures françaises
  synthétiques du jeu public `Sowmipriya/french-invoices-synthetic` (CC BY 4.0).
- Dans le service, il tourne sur le processeur, en 8 bits (285 Mo), sans carte graphique ni PyTorch.

## Ce qui rend la mesure honnête
- **Deux mises en page cachées.** `artisan` et `banner` ne sont jamais montrées au modèle. Le jeu gelé
  en contient : elles disent s'il a appris à lire une facture ou retenu des modèles de page.
- **Factures jumelles retirées.** Le jeu public reprend chaque facture de test dans sa partie
  entraînement, avec d'autres noms mais les mêmes lignes et le même numéro. `prepare_fr` les écarte ;
  sans cela, une partie du score mesurerait la mémoire du modèle.
- **Réglages faits ailleurs.** La règle des désaccords et le seuil de 0,95 viennent de 120 factures de
  développement, lues par un premier modèle à qui deux autres mises en page étaient cachées
  (`dense`, `software`).
- **Même lecture partout.** Le découpage des mots est le même code à l'entraînement et dans le service.
  L'export est refusé s'il ne désigne pas exactement les mêmes mots que le modèle entraîné.

## Séparation des données
| Partie | Factures | Rôle |
| :--- | :---: | :--- |
| Entraînement | 1 912 | Le modèle apprend |
| Validation | 247 | Choisir la meilleure époque et vérifier l'export |
| Développement (120 factures de la validation) | 120 | Régler la double lecture |
| **Test gelé** | **160** | Mesurer seulement |

Contrôle du 23 décembre 2026 : aucune image, aucun numéro et aucune liste de lignes en commun entre
l'entraînement et le test. Deux factures de test ont le même numéro qu'une facture de validation, avec
d'autres sociétés et d'autres lignes : un hasard du générateur. 5 noms de fournisseurs sur 160 et la
plupart des désignations d'articles se retrouvent dans l'entraînement ; le modèle ne lit pas les articles.

## Résultats sur le jeu gelé
160 factures françaises, 1 413 valeurs, le 23 décembre 2026
(`evaluation/results/extraction_layout_fr.json`).

| | Première version des règles | Règles corrigées | Modèle seul | **Double lecture** |
| :--- | :---: | :---: | :---: | :---: |
| Valeurs justes | 58,5 % | 76,2 % | 81,5 % (91,9 % sur ses neuf champs) | **93,5 %** |
| Fausses sans être signalées | 108 | 30 | 8 | **9** |
| Non lues | 438 | 276 | 233 | **60** |
| Mises en page cachées (`artisan`, `banner`) | – | 77,4 % | 81,1 % | **94,2 %** |

| Champ | Première version des règles | Règles corrigées | Double lecture |
| :--- | :---: | :---: | :---: |
| Numéro de facture | 21,9 % | 87,5 % | 95,0 % |
| Fournisseur | 23,8 % | 30,0 % | 91,2 % |
| Devise | 26,9 % | 95,0 % | 95,0 % |
| Acheteur | 52,5 % | 57,5 % | 92,5 % |
| Date d'échéance | 73,8 % | 74,4 % | 93,1 % |
| Total TTC | 75,6 % | 78,8 % | 90,0 % |
| Total HT | 80,0 % | 83,1 % | 94,4 % |
| TVA (un seul taux) | 83,3 % | 86,5 % | 95,8 % |
| Date de facture | 90,6 % | 93,1 % | 95,6 % |
| Numéro de commande | 91,9 % | 91,9 % | 91,9 % |

Par état de l'image, en double lecture : scan 98,3 %, propre 97,8 %, photo 92,5 %, fax 26,2 %.

| Mesure | Règles corrigées | Double lecture |
| :--- | :---: | :---: |
| Précision (valeurs données qui sont justes) | 94,6 % | **97,6 %** |
| Rappel (valeurs imprimées lues justes) | 76,2 % | **93,5 %** |
| F1 [intervalle à 95 %] | 84,4 % [81,6 – 86,8] | **95,5 %** [93,4 – 97,4] |
| Factures dont tous les champs notés sont justes | 11,2 % [6,9 – 16,9] | **79,4 %** [73,1 – 85,0] |
| Valeurs inventées (123 champs non imprimés) | 0 | 0 |
| Valeurs fausses, dont signalées | 61, dont 31 | 32, dont 23 |

Le rappel gagne 17,3 points sur les règles corrigées [15,3 – 19,3]. Les intervalles viennent de 1 000
tirages de factures entières. Le jeu ne contient que 7 fax : leur score est très incertain.
128 valeurs sont signalées « à vérifier » et 23 seulement sont fausses : le tri des alertes reste à
améliorer. Un seul entraînement a été mesuré ; sa variation d'un tirage à l'autre n'est pas connue.
Le modèle ajoute environ 0,1 seconde par facture ; l'OCR en prend plusieurs.

**Règles corrigées** : en regardant des factures d'entraînement et de développement, quatre défauts ont été
réparés sans modèle : `€` à côté des totaux donne la devise, `Réf. FAC002558` sous « FACTURE N° » perd son
libellé, un titre coupé par l'OCR (`FA CTURE`) est reconnu, `El` en fin de nom redevient `EI`.
Sur les mesures plus anciennes, rien n'a bougé : 30 factures FATURA de développement (93,0 %) et notre jeu
de test 6 donnent les mêmes scores avant et après.

**Deux mesures ont été faites.** La première (93,6 %, modèle entraîné avec les factures jumelles) a fait
découvrir ces jumelles. Elles ont été retirées et le modèle entraîné à nouveau ; les règles du numéro de
facture et le seuil de 0,95 ont été ajoutés entre les deux, d'après les factures de développement.

## Limites
- Les factures d'entraînement et de test viennent du même générateur. Ces chiffres ne prouvent pas la
  qualité sur de vraies factures ; aucun jeu public de factures françaises réelles annotées n'a été trouvé.
- Français seulement. Une facture que le classement ne reconnaît pas n'est pas lue du tout.
- Sur un fax très dégradé, l'OCR se trompe avant le modèle : la lecture reste faible.
- FATURA n'a pas servi à l'entraînement : ses étiquettes entourent des blocs entiers (libellé et valeur),
  en anglais.

## Activer le modèle
`scripts/demarrer.ps1` l'active si le dossier `.model-cache/lilt-factures` existe et si `tokenizers` est
installé dans l'environnement du service. Sinon, les règles lisent seules et l'écran « État du système »
le dit. À la main : `DOC_SERVICE_LAYOUT_MODEL` = le dossier du modèle.

## Refaire l'entraînement
Une carte graphique NVIDIA de 8 Go suffit (6 Go utilisés, environ 9 minutes pour 2 000 factures).
Les bibliothèques sont dans un environnement à part : `training/requirements.txt`.

```powershell
$env:TRIVIUM_DATASETS = 'D:\jeux'   # un dossier hors du dépôt
doc_service\.venv\Scripts\python.exe -m doc_service.tools.fetch_public_datasets fr
doc_service\.venv\Scripts\python.exe -m doc_service.training.prepare_fr validation
doc_service\.venv\Scripts\python.exe -m doc_service.training.prepare_fr train --limit 2000
doc_service\training\.venv\Scripts\python.exe -m doc_service.training.train_lilt train --name lilt-fr --epochs 6
doc_service\training\.venv\Scripts\python.exe -m doc_service.training.train_lilt export --name lilt-fr
doc_service\.venv\Scripts\python.exe -m doc_service.tools.compare_readings frozen --model D:\jeux\runs\lilt-fr\onnx
```

Puis copier `D:\jeux\runs\lilt-fr\onnx` vers `.model-cache\lilt-factures`.
