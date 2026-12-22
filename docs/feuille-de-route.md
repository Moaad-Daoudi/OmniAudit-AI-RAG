# Feuille de route — Trivium AI

Période : 22 au 29 décembre 2026. Une règle pour choisir : un ajout doit améliorer l'audit
d'une facture **et** correspondre à une compétence demandée. Sinon, il n'entre pas.

## Ce que demandent les offres

33 offres lues le 22 décembre 2026 (« AI engineer » au Maroc, « stage IA générative » en France).
L'échantillon est petit et la moitié des textes sont courts : il donne une tendance, pas une statistique.

| Compétence citée | Offres sur 33 | Dans Trivium AI |
| :--- | :---: | :--- |
| LLM / IA générative | 25 | Présent, modèles locaux |
| Agents | 13 | Quatre étapes fixes ; pas encore d'agent qui choisit ses outils |
| Python | 12 | Présent |
| RAG | 9 | Présent, mesuré sur 47 questions |
| Extraction de documents | 8 | Règles + OCR ; pas encore de modèle entraîné |
| Évaluation des modèles | 4 | Commencée |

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

### 2. Données plus solides et modèle d'extraction entraîné
- Jeux publics retenus (hors du dépôt) :

| Jeu | Licence | Contenu | Rôle |
| :--- | :--- | :--- | :--- |
| `Sowmipriya/french-invoices-synthetic` | CC BY 4.0 | 13 000 factures, avoirs et reçus français, synthétiques (propres, scan, photo, fax) | Entraînement |
| `mathieu1256/FATURA2-invoices` | CC BY 4.0 | FATURA en version légère | Entraînement |
| `Francisco-Cruz/InvoicesReceiptsPT` | Apache-2.0 | 1 003 images de factures et reçus portugais | **Test**, jamais l'entraînement |
| `KhalfounMehdi/arabic-latin-invoices-synthetic` | CC BY 4.0 | Arabe, français, anglais, profil marocain | Extension |
| `theatticusproject/cuad` | CC BY 4.0 | 510 contrats commerciaux réels, en anglais | Questions difficiles pour le RAG |

- Modèle : LiLT (`nielsr/lilt-xlm-roberta-base`, MIT), un Transformer qui lit le texte et sa position.
- Mesure : règles seules, modèle seul, puis les deux ensemble, sur un nouveau jeu gelé avant l'entraînement.
- Condition d'entrée dans la plateforme : faire mieux que les règles sur ce jeu. Sinon, les règles restent.
- Limite connue : aucun jeu public de bons de réception ni de factures françaises réelles annotées n'a été trouvé.

### 3. Un agent d'audit qui choisit ses outils
- LangGraph. Outils : relire une page, chercher une clause, recalculer un écart, comparer à d'anciens dossiers.
- L'agent vérifie sa conclusion et s'abstient si les preuves manquent. Les calculs restent dans le code.
- Mesure : même liste de dossiers avec les quatre étapes actuelles et avec l'agent.

### 4. Questions au contrat
- Un écran où l'on pose une question et où la réponse cite l'article et la page.
- Reclassement des clauses avec `BAAI/bge-reranker-v2-m3` (Apache-2.0), gardé seulement s'il améliore la mesure.

### 5. Suivi de la qualité
- Une page avec les mesures des modèles et leur date, et les tests lancés à chaque envoi sur GitHub.

Minimum pour le 29 décembre : étapes 1, 2 et 3. Les étapes 4 et 5 viennent si le temps le permet.

## Écarté volontairement

GAN, VAE et réseaux liquides : aucun ne règle un problème de l'audit de factures.
Un réseau de graphes pour repérer des fournisseurs suspects serait utile, mais demande un historique que nous n'avons pas.
