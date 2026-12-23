# Trivium AI · API locale

L’API orchestre l’import des pièces, le rapprochement, la consultation des preuves et la revue humaine.
Toutes les commandes PowerShell se lancent depuis la racine du dépôt. Les secrets locaux vivent dans le
fichier racine `.env`, ignoré par Git ; copier `.env.example` et le compléter une seule fois.

## Installation

```powershell
$env:PYTHONIOENCODING = "utf-8"
py -3.11 -m venv platform_api\.venv
$python = "platform_api\.venv\Scripts\python.exe"
& $python -m pip install -r platform_api\requirements.txt
```

Les versions sont figées pour Python 3.11 sous Windows. Le téléchargement est limité à la préparation de l’environnement.

## Configuration et lancement

Dans chaque terminal de service ou de migration, charger les paramètres locaux depuis `.env` avant les
commandes ci-dessous :

```powershell
. .\scripts\load-env.ps1
```

Le chargeur dérive l’URL PostgreSQL et génère un secret JWT de processus si celui-ci est vide.
Ne jamais préfixer de secret par `VITE_`.

| Variable | Usage |
| --- | --- |
| `PLATFORM_DATABASE_URL` | URL PostgreSQL au format `postgresql` ou `postgresql+psycopg`, base `omniaudit` sur `127.0.0.1:5433`. Le pilote est psycopg 3. |
| `PLATFORM_JWT_SECRET` | Secret aléatoire indépendant de 32 octets au minimum. L’API refuse de démarrer sans ce secret. |
| `PLATFORM_SEED_PASSWORD` | Mot de passe des comptes de démonstration, requis uniquement par le seed. Maximum de 1 024 caractères. |

Une fois PostgreSQL démarré et les variables chargées, exécuter chaque commande après réussite de la précédente.

```powershell
& $python -m alembic -c platform_api\alembic.ini upgrade head
& $python -m platform_api.seed
& $python -m uvicorn platform_api.main:create_app --factory --host 127.0.0.1 --port 8003 --no-access-log
```

Le seed crée uniquement les comptes absents. Les adresses sont
`analyste@omniaudit.local`, `approbateur@omniaudit.local` et `admin@omniaudit.local`.
Chaque compte reçoit un hachage Argon2id avec son propre sel. Relancer le seed ne réinitialise aucun compte.
Réserver ces identifiants partagés à la démonstration et retirer la variable de seed avant le lancement de l’API.

## Authentification et droits

| Route | Accès |
| --- | --- |
| `POST /auth/login` ou `POST /api/v1/auth/login` | Corps JSON avec `email` et `password`. Retour de `access_token`, `token_type` et `expires_in` en secondes. |
| `GET /api/v1/utilisateurs/me` | Compte actif, identité et permissions. |
| `GET /api/v1/utilisateurs?page=1&page_size=20` | Administration, maximum 100 comptes par page. |
| `PATCH /api/v1/utilisateurs/{id}/roles` | Administration, corps JSON avec un champ `role`. Changement de son propre rôle interdit. |

Transmettre le JWT HS256 dans l’en-tête `Authorization` avec le préfixe `Bearer`. Il expire après 15 minutes.
L’API relit le compte à chaque requête. Le jeton contient uniquement l’identifiant et les dates d’émission et d’expiration.
Les erreurs renvoient `code` et `message`.

Les routes métier donnent accès aux dossiers créés ou affectés à l’utilisateur.
L’analyste crée et traite les dossiers, l’approbateur prend les décisions. L’admin voit tous les dossiers,
peut les traiter et gère les utilisateurs. Seul le rôle approbateur dispose de la permission de décision.

## Données et limites

SQLAlchemy et Alembic utilisent le schéma PostgreSQL `platform`, y compris pour `alembic_version`.
La migration requiert le droit de créer ce schéma ou un schéma préalablement créé avec les droits nécessaires.
Les tables `users` et `dossiers` portent les comptes, auteurs, affectations et six statuts du cahier.
Les tables `documents`, `reports` et `decisions` référencent le dossier. Une décision référence aussi une version
de rapport du même dossier et impose un motif et une clé d’idempotence unique par dossier.
Les changements de rôle et leur trace dans `audit_log` partagent une transaction.
Un déclencheur PostgreSQL interdit UPDATE, DELETE et TRUNCATE sur le journal.
Séparer les droits de migration et d’exécution en déploiement pour empêcher le compte applicatif de retirer le déclencheur.

L’écoute HTTP est limitée à la boucle locale. TLS, chiffrement disque, sauvegardes et conservation relèvent du déploiement.

## Services et stockage

| Variable | Valeur par défaut ou usage |
| --- | --- |
| `PLATFORM_STORAGE_DIR` | `platform_api/storage` ignoré par Git. Choisir un répertoire privé hors dépôt pour toute autre valeur. |
| `DOC_SERVICE_URL`, `DOC_SERVICE_API_KEY` | `http://127.0.0.1:8001`, clé facultative transmise dans X-API-Key. |
| `RAG_SERVICE_URL` | `http://127.0.0.1:8000`. |
| `RECONCILIATION_URL`, `RECON_API_KEY` | `http://127.0.0.1:8002`, clé facultative transmise dans X-API-Key. |
| `MINIO_ENDPOINT`, `MINIO_BUCKET`, `MINIO_REGION`, `MINIO_SECURE` | Hôte et port sans protocole, bucket existant, région et TLS. Défauts `localhost:9000`, `contracts`, `us-east-1`, `false`. |
| `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY` | Paire d’identifiants facultative. Aligner la configuration MinIO avec celle du RAG. |

Utiliser exclusivement des adresses locales de confiance. Les appels HTTP sont synchrones.
Le verrou PostgreSQL du dossier sérialise ses mutations. Un incident technique enregistre
« Erreur de traitement » et son motif. Une panne de la base elle-même empêche cette écriture.
Les appels externes et le système de fichiers ne participent pas à la transaction SQL.

### Ingestion du contrat

1. Avec les deux identifiants MinIO, la plateforme dépose le PDF par PUT S3 signé puis demande au RAG une ingestion `minio`. Une configuration partielle ou une panne déclenche une erreur explicite.
2. Sans identifiants, la référence du manifeste RAG et les octets du PDF doivent correspondre à l’échantillon. Pour `CTR-FR-001`, le PDF reste consultable et le RAG indexe `contract_fr_001.txt` via `sample`. Les pages des citations proviennent de cette source texte.
3. Sans correspondance ou référence, la pièce est conservée et le dossier passe à « À vérifier » avec motif. Créer un dossier avec la bonne référence si celle-ci manque.

Le RAG remplace l’index par référence. La plateforme refuse de réutiliser une référence déjà indexée pour un autre PDF.
L’API RAG n’expose pas de suivi individuel des tâches. Une réponse encore en attente ne confirme pas l’indexation et entraîne une erreur à relancer. En profil local, utiliser Celery en mode immédiat dans le processus API. Son index en mémoire disparaît au redémarrage. Réimporter alors le contrat.

## Parcours sous `/api/v1`

| Route | Contrat |
| --- | --- |
| `POST /dossiers` | JSON avec `fournisseur`, `contrat` et éventuellement `affectation_id`. L’unique approbateur actif est choisi par défaut. Sinon préciser son identifiant. |
| `GET /dossiers` | `page`, `page_size`, `debut`, `fin` inclusifs en UTC, `statut`, `fournisseur`, `risque`, `origine` (import ou sim). Les dossiers créés par l’API sont des imports. |
| `GET /dossiers/{id}`, `GET /dossiers/{id}/statut` | Pièces courantes, version et indicateur `obsolete`, progression, avertissements bloquants et erreur. `lecture` donne par pièce les valeurs lues, celles à vérifier et la durée. |
| `GET /contrats` | Contrats importés et indexés, que l'on peut interroger. |
| `POST /contrats/{contrat}/questions` | Corps JSON avec `question` (3 à 500 caractères). Retourne la réponse, l'article, la citation, sa page et ses zones sur la page. `trouve` vaut `false` si le contrat ne répond pas. |
| `GET /qualite` | Mesures enregistrées dans `evaluation/results`, sans recalcul. Une mesure absente vaut `null`. |
| `POST /dossiers/{id}/documents` | Multipart `file` et `type_document` parmi `invoice`, `purchase_order`, `goods_received_note`, `contract`. Une pièce par appel, maximum 20 Mio. Le dernier import de chaque type devient actif. |
| `GET /documents/{id}/extraction`, `GET /documents/{id}/pdf` | Extraction originale et PDF protégé contrôlé par SHA-256. Le frontend assure le rendu des pages. |
| `POST /dossiers/{id}/rapprochements` | Sans corps. Retour de l’identifiant, du statut et de la version. Si une pièce manque ou est incompatible, retour sans rapport avec avertissements. |
| `GET /dossiers/{id}/rapport`, `GET /dossiers/{id}/export` | Dernier rapport ou paramètre `version`. Export complet `format=json` ou tableau des constats `format=csv` en UTF-8, séparateur point-virgule. |
| `POST /dossiers/{id}/decisions` | Approbateur affecté, motif obligatoire et version courante. Un rejeu identique restitue la décision. Une clé réutilisée avec un autre contenu produit HTTP 409. |
| `GET /dossiers/{id}/historique` | Versions et décisions horodatées avec corrections. |
| `GET /journal` | Pagination et filtres `dossier_id`, `categorie` (action), `acteur` (identifiant), `debut`, `fin`. |
| `GET /fournisseurs`, `GET /contrats/{id}` | Références accessibles et clauses indexées avec pages, paramètres disponibles et empreinte du PDF. Préciser `dossier_id` pour cibler le dossier. |

Exemple de revue à adapter aux valeurs extraites.

```json
{
  "decision": "demander_verification",
  "motif": "Référence à confirmer sur la facture",
  "version": 1,
  "idempotency_key": "revue-001",
  "corrections": [
    {"document_id": "identifiant-de-la-piece", "field_path": "invoice_number", "ancienne": "A", "nouvelle": "B"}
  ]
}
```

Les autres choix sont `approuver` et `rejeter`. Les chemins partent de `document` et ciblent un champ avec une valeur, par exemple `lines.0.unit_price`.
Les corrections restent dans la revue avec l’ancienne valeur vérifiée. Elles ne réécrivent aucune extraction et ne sont pas automatiquement réinjectées dans un calcul. Le statut métier reste distinct de la décision. Aucun paiement ni courrier n’est déclenché.

### Erreurs, protection et suivi

| Situation | Réponse |
| --- | --- |
| Saisie invalide | HTTP 422 `requete_invalide`, avec dans `champs` le nom des champs à corriger. La valeur reçue n’est jamais renvoyée. |
| Deux actions en même temps sur un dossier | HTTP 409 `dossier_occupe` après 3 secondes d’attente, au lieu d’une page bloquée. |
| Cinq mots de passe faux en cinq minutes pour un compte | HTTP 429 `trop_d_essais`, avec le délai dans `Retry-After`. |
| Base injoignable | HTTP 503 `erreur_base`. |
| Erreur imprévue | HTTP 500 `erreur_interne` avec une référence. La même référence se trouve dans le journal du serveur et dans l’en-tête `X-Request-ID`. |

Chaque réponse porte `X-Request-ID` et `Server-Timing`. Le journal du serveur note la route, le code et la durée, jamais le contenu.
`GET /sante` donne aussi l’état de la base et la place libre pour les fichiers. Le schéma de l’API est publié sur `/api/v1/openapi.json`.
Le mode sans mot de passe n’accepte que les appels venant du poste lui-même.

### Compatibilité et limites

- B1 et B2 sont traités dans `services.adapt`. Seule la copie envoyée au rapprochement transforme les problèmes en `code: message`. Une pièce métier inconnue bloque l’envoi. Les contrats sont traités séparément par le RAG.
- Le rapprochement déduit la référence contractuelle du fournisseur. Une différence avec le dossier force « À vérifier ». La plateforme conserve le rapport brut et ne corrige pas la logique métier de tolérance de quantité (B3).
- Le tableau de bord exprime le HT en centimes et la pénalité maximale en points de base avec Decimal. Les données absentes restent nulles, notamment le risque avant audit. Le frontend doit gérer ces valeurs. Les synthèses sont calculées en mémoire avant pagination pour le prototype.
- Les versions antérieures restent lisibles. Après remplacement d’une pièce, relancer le rapprochement avant toute décision.

## Démonstration locale

Après migration, depuis la racine avec les deux environnements Python présents, lancer

```powershell
& .\platform_api\scripts\smoke.ps1
```

Le script vérifie les ports 8000 à 8003, démarre au besoin les services et arrête uniquement les processus qu’il a lancés.
Il ouvre une session analyste, importe les quatre PDF, relit les originaux, vérifie les clauses et les trois types d’écarts, puis demande une vérification comme approbateur et contrôle le journal.
Il utilise les comptes déjà initialisés si `PLATFORM_SEED_PASSWORD` est fourni. Dans ce cas le dossier est conservé.
Sans cette variable, sur une base migrée sans comptes de démo, il lance une instance temporaire mono-utilisateur avec le seed et le dossier dans une transaction annulée à la fermeture. Les PDF temporaires sont retirés. Les effets sur le RAG ou MinIO ne sont pas annulés. Le script génère un secret JWT éphémère pour son instance si nécessaire.

Pour les services qu’il lance, le script branche le client HTTP du rapprochement sur le RAG local via `scripts/local.py`.
Le profil standard de rapprochement local utilise un client simulé. Arrêter ce processus avant le script pour exercer la liaison réelle.
Les modèles du RAG local et le générateur de synthèse restent simulés. Ce scénario ne mesure pas la qualité des modèles.

## Vérification

```powershell
& $python -m pytest platform_api -q -p no:cacheprovider -rs
& $python -m ruff check --no-cache platform_api
```

Les tests locaux appliquent la migration sur SQLite en mémoire et compilent séparément le SQL PostgreSQL.
Le test marqué `integration` est ignoré si `PLATFORM_DATABASE_URL` est absente. Si elle est définie,
il exécute la migration et les écritures de test dans une transaction PostgreSQL annulée à la sortie.
Utiliser une base de développement disponible pour éviter les conflits de verrouillage.
