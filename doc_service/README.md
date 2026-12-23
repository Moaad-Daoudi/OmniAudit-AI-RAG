# doc_service — Extraction de documents pour Trivium AI

Le service lit les factures, bons de commande et bons de réception en français et en anglais.
Il restitue les valeurs normalisées, leur statut, leur niveau de confiance et leur preuve
(page et zone du PDF). Le rapprochement consomme ce JSON. Pour les contrats numérisés,
`rag_service` peut demander le texte masqué page par page.

**L’objectif de 95 % de champs obligatoires correctement extraits reste hors d’atteinte
sur les jeux évalués.** Le [jeu 6](docs/evaluation_run_set6_changed.txt) atteint **84,2 %**.
Le [contrôle externe FATURA](docs/fatura_run.txt) atteint **77,0 %** sur un périmètre
plus restreint. Ces mesures historiques ne certifient pas la version actuelle.

## Parcours d’un document

```mermaid
flowchart LR
    A["PDF / Image Input"] --> B["OCR Engine (CPU)"]
    B --> C["Layout & Column Parser"]
    C --> D["Field & Label Extractor"]
    D --> E["Privacy / PII Detector"]
    E --> F["Schema Validator"]
    F --> G["Structured JSON Output"]
```

Le diagramme résume les fonctions du service. Un PDF natif fournit directement son texte.
Seules les pages qui le nécessitent passent par l’OCR. Le masquage concerne le texte
destiné à la consultation. Le PDF original et les valeurs métier restent sensibles.

## État par étape

| Étape | Fonction et documentation | État et limites |
|---|---|---|
| 0 | Service HTTP, contrôle de disponibilité, conventions d’erreur | Opérationnel sur le port 8001 |
| 1 | [Contrat JSON](docs/document_contract.md), [schéma publié](docs/document_schema.json), [exemples](docs/examples/) | Modèles Pydantic disponibles, montants sérialisés en chaînes |
| 2 | [Exemples annotés](docs/samples.md), [choix des corpus](docs/decisions/datasets.md), [stratégie de données](docs/dataset_strategy.md) | Documents synthétiques pour les trois types, FATURA externe pour les factures |
| 3 | [Lecture PDF](docs/extraction.md) avec PyMuPDF | Pages, mots, coordonnées et distinction entre texte natif et scan |
| 4 | Redressement et [OCR local](docs/decisions/ocr_engine.md) | RapidOCR sur CPU avec les modèles PaddleOCR PP-OCRv6 |
| 5 | [Classification](docs/classification.md) par titre puis par libellés | Le type peut rester `unknown` |
| 6 | [Champs et colonnes](docs/fields.md), [assistance locale](docs/assist.md) | Règles actives. Les colonnes déduites de leur seule position restent incertaines. Ollama est facultatif et désactivé par défaut |
| 7 | [Validation](docs/validation.md) et contrôles de cohérence | Calculs en `Decimal`, statuts et anomalies documentés. Aucune décision financière automatique |
| 8 | [API](docs/api.md) et [file de traitement](docs/queue.md) | Extraction synchrone par défaut. Clé de service et traitement différé avec Celery et Redis en option |
| 9a | [Évaluation synthétique](docs/evaluation.md) et [contrôle FATURA](docs/fatura.md) | Mesures historiques détaillées ci-dessous. Objectif non atteint |
| 9b | [Stockage et suppression](docs/storage.md) | Mémoire par défaut, MinIO en option pour le PDF, le résultat et le texte masqué |
| 9c | [Masquage](docs/privacy.md) et [choix techniques](docs/decisions/pii_masking.md) | Presidio, spaCy et règles dédiées. Certaines données personnelles restent visibles |
| 10 | [Intégration](docs/integration.md) et [décisions d’interface](docs/decisions/integration_points.md) | Démonstration alignée sur le contrat `CTR-FR-001`. Vérifier côté rapprochement la prise en charge des objets `issues` et de `document: null` |

## Résultats des évaluations gelées

### Extraction sur documents synthétiques

Chaque jeu comporte 38 documents. Le score rapporte les champs obligatoires corrects,
y compris les valeurs correctes signalées à vérifier, au nombre de champs obligatoires.
Une erreur silencieuse est une valeur fausse déclarée correcte. Les liens renvoient aux
sorties brutes de chaque configuration. Le [protocole](docs/evaluation.md) détaille les causes
d’erreur et les changements de règles entre les gels.

| Jeu | Résultat par configuration | Limites et interprétation |
|---|---|---|
| 1 | [72,0 % au premier passage](docs/evaluation_run1.txt), puis [72,2 % après correction des annotations](docs/evaluation.md) | Deux totaux de TVA étaient mal annotés. Le calcul corrigé conserve les prédictions initiales. Jeu ensuite utilisé en développement |
| 2 | [66,8 %](docs/evaluation_run_set2.txt) | 20 erreurs silencieuses et 12 valeurs inventées. Jeu ensuite utilisé en développement |
| 3 | [46,2 %](docs/evaluation_run_set3.txt) | 21 erreurs silencieuses et 9 valeurs inventées. Le vocabulaire recoupe désormais les règles |
| 4 | [35,0 % avec les règles](docs/evaluation_run_set4_rules.txt) et [37,4 % avec assistance locale](docs/evaluation_run_set4_model.txt) | Gain de 36 champs obligatoires corrects. Les 9 erreurs silencieuses persistent dans les deux configurations. Jeu ensuite utilisé en développement |
| 5 | [58,4 % au gel](docs/evaluation_run_set5_freeze.txt) et [84,5 % avec lecture géométrique](docs/evaluation_run_set5_columns.txt) | Les lignes représentent 1 118 des 1 444 champs. Leur score passe de 54,8 % à 88,6 %. Les en-têtes et totaux restent à 70,6 %, avec 17 erreurs silencieuses après modification |
| 6 | [70,9 % au gel](docs/evaluation_run_set6_freeze.txt) et [84,2 % après modification](docs/evaluation_run_set6_changed.txt) | Types corrects sur 26 puis 33 documents. Les erreurs silencieuses passent de 7 à 6 et les valeurs inventées de 3 à 0. Quatre factures deviennent de type inconnu. [Empreintes du gel](docs/evaluation_set6_freeze.sha256) |

### Factures externes FATURA

Le [protocole FATURA](docs/fatura.md) porte sur 100 factures de 50 modèles, sous licence
CC BY 4.0. Les images restent hors du dépôt. Le [premier passage interrompu](docs/fatura_run_aborted.txt)
a révélé une erreur de lecture des tableaux. Après correction, le [passage complet](docs/fatura_run.txt)
donne **449 valeurs correctes sur 583 (77,0 %)**. Les 14 erreurs silencieuses concernent le nom
du fournisseur. Seuls les en-têtes et totaux sont évalués, ce qui limite la comparaison avec
les jeux synthétiques incluant les lignes.

Depuis `580aab7`, la règle « Invoice ID » recoupe le **jeu 3** et **FATURA gelé**.
Ces jeux ne permettent plus de tester indépendamment les règles actuelles.
Le [rapport de développement FATURA](docs/fatura_dev_latest.md) affiche **92,0 %**
sur 500 factures utilisées pour ajuster les règles. Une partie de ces factures figure
aussi dans l’échantillon gelé. Ce score ne peut donc pas servir à valider le service.

### Masquage des données personnelles

| Jeu | Rappel du masquage | Limites |
|---|---|---|
| [Premier jeu](docs/privacy_run_test.txt) | 85,8 % | Jeu ensuite utilisé pour corriger les règles |
| [Second jeu](docs/privacy_run_test2.txt) | 92,2 % | Précision de 92,8 %. Rappel de 88,1 % sur les noms et de 88,9 % sur les comptes bancaires |

Une relecture humaine reste nécessaire avant de partager le texte masqué.

## Arborescence

```text
doc_service/
├── app/
│   ├── api/              Routes HTTP
│   ├── schemas/          Contrat Pydantic
│   ├── extraction/       Lecture PDF et OCR
│   ├── classification/   Identification du type
│   ├── fields/            Libellés, mise en page et colonnes
│   ├── assist/            Assistance locale facultative
│   ├── validation/        Conversion et contrôles métier
│   ├── privacy/           Détection et masquage
│   ├── evaluation/        Métriques
│   └── pipeline.py        Enchaînement des traitements
├── data/
│   ├── samples/           Exemples de développement
│   ├── demo/              PDF, annotations et résultats de démonstration
│   ├── eval/ … eval6/     Six jeux synthétiques historiques
│   ├── pii_dev/           Développement du masquage
│   ├── pii_test/          Premier jeu de masquage
│   ├── pii_test2/         Second jeu de masquage
│   └── fatura/            Manifeste du contrôle externe, sans images
├── docs/                  Guides, décisions, exemples et sorties brutes
├── scripts/               Commandes PowerShell
├── tests/                 Tests unitaires et d’intégration
└── tools/                 Générateurs et outils de mesure
```

## Démarrage local sous Windows

Exécuter les commandes PowerShell depuis la racine du dépôt. Le service utilise Python 3.11.
Pour une première installation, créer l’environnement virtuel et installer les dépendances
de développement. Si l’environnement existe déjà, passer directement au lancement.

```powershell
py -3.11 -m venv doc_service\.venv
doc_service\.venv\Scripts\python.exe -m pip install -r doc_service\requirements-dev.txt
```

L’installation fournit les modèles OCR et les modèles spaCy français et anglais.
Le service fonctionne ensuite localement. Le modèle facultatif doit déjà être disponible
dans Ollama avant d’activer l’assistance.

```powershell
doc_service\.venv\Scripts\python.exe -m uvicorn doc_service.app.main:app --port 8001
```

Consulter [l’état du service](http://127.0.0.1:8001/health) et
[la documentation interactive](http://127.0.0.1:8001/docs).
Depuis un second terminal, envoyer un PDF synthétique.

```powershell
curl.exe -F "file=@doc_service\data\samples\invoice_001.pdf" http://127.0.0.1:8001/documents/extract
```

- `POST /documents/extract` renvoie le résultat de l’extraction.
- `GET /documents/{id}` et `GET /documents/{id}/pages` permettent de relire le résultat et les pages.
- Avec la file activée, `POST /documents/extract/async` lance la tâche et
  `GET /documents/{id}/status` indique son avancement.

Les pages sont numérotées à partir de 1. Les erreurs suivent la convention
`error_code`, `message`, `detail`. Configurer les secrets uniquement par variables
d’environnement. Le [guide d’intégration](docs/integration.md) décrit aussi
[le lancement par script](scripts/run-doc-service.ps1), [le worker](scripts/run-doc-worker.ps1)
et [la vérification du service](scripts/smoke-doc-service.ps1).

## Tests et maintenance

```powershell
$env:PYTHONIOENCODING = "utf-8"
doc_service\.venv\Scripts\python.exe -m pytest doc_service\tests -q -p no:cacheprovider
doc_service\.venv\Scripts\python.exe -m ruff check doc_service
```

Par défaut, [pytest.ini](pytest.ini) écarte les tests d’intégration nécessitant des modèles
lourds ou des services externes. Les contrôles d’intégrité des jeux ne relancent pas
les évaluations gelées. Conserver les jeux et les sorties historiques sans les modifier.

Le schéma publié suit la sérialisation de Pydantic 2.14.4. Après une modification des
modèles ou de cette dépendance, régénérer le fichier et examiner le diff du contrat.

```powershell
doc_service\.venv\Scripts\python.exe -m doc_service.docs.export_schema
```

Les générateurs [make_samples.py](tools/make_samples.py) et [make_examples.py](tools/make_examples.py)
servent respectivement aux exemples de développement et aux réponses JSON documentées.

### Outils de développement de Moaad

| Script | Utilisation |
|---|---|
| [run-doc-tests.ps1](scripts/run-doc-tests.ps1) | Lance pytest et actualise le [rapport de tests](docs/doc_tests_latest.md) |
| [run-ocr-benchmark.ps1](scripts/run-ocr-benchmark.ps1) | Pilote [benchmark_ocr.py](tools/benchmark_ocr.py). L’option `-List` affiche les modèles sans lancer de mesure. Voir le [comparatif OCR](docs/ocr_benchmark_latest.md) |
| [run-fatura-dev.ps1](scripts/run-fatura-dev.ps1) | Pilote [fatura_dev.py](tools/fatura_dev.py) pour inspecter les données, exporter des exemples ou produire un rapport de développement |

Pour les deux outils utilisant FATURA, définir `DOC_SERVICE_FATURA_ROOT` dans
l’environnement avec le chemin de `invoices_dataset_final` ou de son parent, hors dépôt.
Ne versionner ni données externes ni chemins personnels. Réserver les mesures de
développement à des données distinctes des échantillons gelés.
