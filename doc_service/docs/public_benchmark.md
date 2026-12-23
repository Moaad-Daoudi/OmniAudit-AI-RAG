# Jeux publics : test gelé et entraînement

## Pourquoi
Nos factures de test et les règles qui les lisent viennent de la même équipe. FATURA est en
anglais. Aucun des deux ne dit si la plateforme lit une facture française qu'elle n'a jamais vue.

## Test gelé (22 décembre 2026, avant tout entraînement)
`data/public_benchmark/manifest.json` contient les noms et les empreintes SHA-256, pas les valeurs.

| Échantillon | Contenu | Valeurs notées |
| :--- | :--- | :---: |
| `fr` | 160 factures synthétiques, 20 pour chacune des 8 mises en page (propre, scan, photo, fax) | 1 413 |
| `pt` | 100 photos et scans de factures et reçus portugais | 474 |

## Première mesure : les règles, avant tout entraînement

| Champ (échantillon `fr`) | Juste |
| :--- | :---: |
| **Tous** | **58,5 %** |
| Numéro de commande | 91,9 % |
| Date de facture | 90,6 % |
| TVA (un seul taux) | 83,3 % |
| Total HT | 80,0 % |
| Total TTC | 75,6 % |
| Date d'échéance | 73,8 % |
| Acheteur | 52,5 % |
| Devise | 26,9 % |
| Fournisseur | 23,8 % |
| Numéro de facture | 21,9 % |

Par état de l'image : propre 67,1 %, scan 63,1 %, photo 49,9 %, fax 9,8 %.
108 valeurs sur 1 413 sont fausses sans être signalées : ce sont les plus gênantes pour un audit.

Une correction a été faite après une première mesure (55,9 %) et avant tout entraînement : la somme de
plusieurs taux de TVA n'est plus notée, car elle n'est presque jamais imprimée. Le défaut a été vu sur
des factures d'entraînement ; les documents gelés n'ont pas changé.

Sur `pt`, les règles lisent 0 % : aucun document n'est reconnu comme facture, car le portugais
n'est pas prévu. Ce chiffre sert de plancher pour mesurer ce qu'un modèle entraîné transfère.

## Après l'entraînement
La double lecture (règles et modèle LiLT) lit juste **93,5 %** des mêmes valeurs, avec 9 erreurs non signalées
au lieu de 108 : [layout_model.md](layout_model.md).

Pour un futur entraînement avec FATURA, les 100 documents de `data/fatura/manifest.json` devront être
retirés, sinon la mesure sur FATURA ne vaudrait plus rien.

## Limites
- Les factures `fr` sont synthétiques. Un bon score ne prouve pas la qualité sur de vraies factures.
- Aucun jeu public de vraies factures françaises annotées n'a été trouvé.
- Les jeux restent hors du dépôt. Les factures portugaises peuvent citer de vraies personnes.

## Refaire la mesure
```powershell
$env:TRIVIUM_DATASETS = 'D:\jeux'   # un dossier hors du dépôt
doc_service\.venv\Scripts\python.exe -m doc_service.tools.fetch_public_datasets pt fatura2 fr
doc_service\.venv\Scripts\python.exe -m doc_service.tools.public_benchmark run fr
```
