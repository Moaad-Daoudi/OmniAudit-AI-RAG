# Feuille de route — VeriDoc AI

Période : 22 au 29 décembre 2026. Une règle pour choisir : un ajout doit améliorer l'audit
d'une facture **et** correspondre à une compétence demandée. Sinon, il n'entre pas.

## Ce que demandent les offres

33 offres lues le 22 décembre 2026 (« AI engineer » au Maroc, « stage IA générative » en France).
L'échantillon est petit et la moitié des textes sont courts : il donne une tendance, pas une statistique.

| Compétence citée | Offres sur 33 | Dans VeriDoc AI |
| :--- | :---: | :--- |
| LLM / IA générative | 25 | Présent, modèles locaux |
| Agents | 13 | Deux agents LangGraph qui choisissent leurs outils : l'audit et l'assistant, tous deux mesurés |
| Python | 12 | Présent |
| RAG | 9 | Présent, mesuré sur 47 questions de l'équipe et 399 sur de vrais contrats ; modèle de relecture affiné avec LoRA |
| Extraction de documents | 8 | OCR, règles et modèle LiLT entraîné, mesurés |
| Évaluation des modèles | 4 | Lecture, recherche, agent et réponses mesurés, affichés dans « Qualité de l’IA » |

## Étapes

### 1. De vrais modèles dans la plateforme — fait
- Démarrage en une commande, mode réel par défaut, mode affiché à l'écran.
- Synthèse refusée si elle contient un chiffre absent du dossier.
- Comparaison de modèles (`python -m evaluation.compare_llms`), 47 questions sur nos contrats synthétiques, le 22 décembre 2026 :

| Modèle | Bonne clause citée | Refus corrects | Échecs | Temps médian |
| :--- | :---: | :---: | :---: | :---: |
| **qwen2.5:7b** (retenu) | 97,5 % | 100 % | 0 | 5,3 s |
| phi3.5:3.8b | 97,5 % | 100 % | 0 | 5,5 s |
| qwen3:8b | 97,5 % | 100 % | 1 | 10,8 s |

Les trois sont à égalité : ces questions sont trop faciles pour les départager, d'où l'étape 4.
Les temps sont indicatifs, car des audits tournaient sur la même carte graphique pendant la mesure.

### 2. Données plus solides et modèle d'extraction entraîné — fait
- Modèle LiLT entraîné sur 1 912 factures françaises synthétiques, puis comparé aux règles sur 160 factures
  gelées avant l'entraînement ([détail](../doc_service/docs/layout_model.md)) :

| | Règles seules | Règles + modèle |
| :--- | :---: | :---: |
| Valeurs justes | 76,2 % | **93,5 %** |
| Fausses sans être signalées | 30 | **9** |
| Deux mises en page jamais vues par le modèle | 77,4 % | **94,2 %** |

- Dans l'interface, « Voir la lecture » montre la page, chaque valeur à sa place et les désaccords entre les
  deux lectures.
- Jeux publics retenus (hors du dépôt) :

| Jeu | Licence | Contenu | Rôle |
| :--- | :--- | :--- | :--- |
| `Sowmipriya/french-invoices-synthetic` | CC BY 4.0 | 13 000 factures, avoirs et reçus français, synthétiques (propres, scan, photo, fax) | Entraînement |
| `mathieu1256/FATURA2-invoices` | CC BY 4.0 | FATURA en version légère | Extension : étiquettes à convertir |
| `Francisco-Cruz/InvoicesReceiptsPT` | Apache-2.0 | 1 003 images de factures et reçus portugais | **Test**, jamais l'entraînement |
| `KhalfounMehdi/arabic-latin-invoices-synthetic` | CC BY 4.0 | Arabe, français, anglais, profil marocain | Extension |
| `theatticusproject/cuad` | CC BY 4.0 | 510 contrats commerciaux réels, en anglais | Questions difficiles pour le RAG |

- Limite connue : entraînement et test viennent du même générateur de factures synthétiques. Aucun jeu public de bons de réception ni de factures françaises réelles annotées n'a été trouvé.

### 3. Un agent d'audit qui choisit ses outils — fait
- LangGraph, avec quatre outils : relire une pièce, chercher une clause, recalculer un écart, comparer aux anciennes factures.
- L'agent vérifie sa conclusion et s'abstient si les preuves manquent. Les calculs restent dans le code.
- La plateforme transmet les factures déjà reçues du même fournisseur : une facture envoyée deux fois est signalée.
- Mesure sur 48 écarts de 8 contrats d'essai, le 23 décembre 2026 ([détail et limites](agent.md)) :

| Mesure | Étapes fixes | Agent |
| :--- | ---: | ---: |
| Verdicts justes | 30 sur 48 | **46 sur 48** |
| Écarts justifiés à tort | 3 | **1** |
| Bon article cité | 34 sur 42 | **40 sur 42** |
| Pénalités calculées sans erreur | 5 sur 9 | **9 sur 9** |
| Temps médian par écart | < 0,1 s | 4,3 s |

- L'écart justifié à tort a conduit à une règle de plus. Un second jeu, écrit ensuite, la juge : 26 verdicts justes sur 27 et aucun écart justifié à tort, contre 7 et 2 pour les étapes fixes.
- Étude de cinq versions de l'agent ([résultats](agent.md)) : sans les contrôles du code, chacune justifie au moins un écart à tort ; avec eux, aucune.

### 4. Questions au contrat — fait ([mesure et limites](recherche.md))
- Un écran où l'on pose une question et où la réponse cite l'article et la page.
- Relecture des clauses avec `BAAI/bge-reranker-v2-m3` (Apache-2.0). Gardée, car elle améliore la mesure : sur 134 questions en anglais
  posées à de vrais contrats, le bon passage arrive en premier dans 65,7 % des cas, contre 42,5 %.
- Question en français, contrat en anglais : la question est traduite et le modèle de relecture est affiné par nous (LoRA). Sur 57 contrats
  jamais vus, le bon passage arrive en premier dans 87,1 % des cas, contre 60,7 %. La réponse cite le bon passage dans 79,1 % des cas, contre 64,4 %.
- Limite : le gain n'est pas démontré sur les sujets que le modèle n'a pas appris, et une question sans réponse reçoit encore une réponse une fois sur trois.

### 5. Suivi de la qualité — page faite, avancée au 23 décembre
- « Qualité de l’IA » : lecture, entraînement, recherche, agent et réponses, avec la date et la limite de chaque mesure.
- « Parcours du dossier » : ce que chaque étape a produit sur un dossier, avec sa durée.
- Recherche mesurée avec le vrai modèle (`python -m evaluation.compare_search`), 47 questions dont 40 avec réponse, le 23 décembre 2026 :

| Recherche | Bonne clause en premier | Dans les 3 premières | Sait si le contrat répond |
| :--- | :---: | :---: | :---: |
| Par le sens | 87,5 % | 97,5 % | 85,1 % |
| Par les mots | **97,5 %** | 100 % | **93,6 %** |
| Les deux ensemble (utilisée) | 95,0 % | 100 % | 85,1 % |

  La recherche par les mots fait mieux ici, sur des questions proches du texte des contrats. Sur de vrais contrats, garder les deux recherches fait mieux que les mots seuls : 42,5 % contre 35,8 % ([étape 4](recherche.md)).
- Tous les tests passent sur GitHub à chaque envoi.

### 6. Assistant Trivium — fait ([fonctionnement et mesure](assistant.md))
- Il répond en français sur les dossiers, les contrats et les règles, avec huit outils et la preuve ouverte à côté.
- 52 réponses justes sur 61 questions figées, contre 31 pour sa première version. Six réponses restent fausses.
- Sur 24 autres questions, qui portent sur l'ensemble des dossiers : 20 justes et aucune fausse, contre 13 et 7 avant correction.
- Un connecteur MCP donne le même accès à un autre programme, sans aucun outil pour décider ([installation](connecteur-mcp.md)).

Le minimum prévu pour le 29 décembre (étapes 1, 2 et 3) est atteint, et les étapes 4 à 6 aussi.

## Écarté volontairement

GAN, VAE et réseaux liquides : aucun ne règle un problème de l'audit de factures.
Un réseau de graphes pour repérer des fournisseurs suspects serait utile, mais demande un historique que nous n'avons pas.
