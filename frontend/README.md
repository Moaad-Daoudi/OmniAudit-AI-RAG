# VeriDoc AI · Interface React

Par défaut, l’interface utilise le mode connecté et les dossiers enregistrés dans la [plateforme locale](../platform_api/README.md). Ce sont les analystes qui créent les dossiers et importent les pièces ; l’extraction, l’indexation du contrat et le rapprochement appellent les services locaux. Pour explorer les huit maquettes sans serveur métier, démarrer explicitement en mode démo avec `VITE_API_MODE=mock`. Les données de démonstration sont synthétiques.

À la racine du dépôt, copier `.env.example` en `.env` si nécessaire et remplir les valeurs locales requises. Docker Compose lit automatiquement ce fichier. Dans chaque terminal PowerShell qui lance un service Python, une migration ou le seed, charger les variables avec `. .\scripts\load-env.ps1`. Le fichier `.env` est ignoré par Git.

## Lancement

Depuis la racine du dépôt, avec Node et npm installés, lancer les commandes PowerShell suivantes. Le premier téléchargement des dépendances nécessite l’accès au registre npm. Les versions sont verrouillées par `package-lock.json`.

```powershell
Push-Location frontend
npm install
npm run dev
```

Ouvrir le serveur local sur le port 5173. Après arrêt du serveur avec Ctrl+C, revenir à la racine avec `Pop-Location`. Le dossier `dist/` se reconstruit avec `npm run build`. Pour le consulter, utiliser `npm run preview` dans `frontend/`. Le routage nécessite un serveur qui renvoie `index.html` sur les chemins de l’application.

## Mode connecté

Prévoir Docker avec PostgreSQL démarré sur `127.0.0.1:5433`, la base `omniaudit`, les environnements Python existants et les dépendances npm déjà installées. Lancer les commandes PowerShell depuis la racine du dépôt. Le compte de migration doit pouvoir créer le schéma `platform`. Le script `load-env.ps1` construit `PLATFORM_DATABASE_URL` depuis les valeurs PostgreSQL du `.env` et génère un `PLATFORM_JWT_SECRET` local si aucun n’est configuré. Ne jamais préfixer de secret par `VITE_`.

### Initialisation

Appliquer les migrations si nécessaire. Pour une première initialisation, choisir un mot de passe de démonstration dans l’invite masquée. Si les trois comptes existent déjà, conserver leur mot de passe et omettre la commande de seed. Le seed crée uniquement les comptes absents et ne réinitialise aucun mot de passe.

```powershell
$env:PYTHONIOENCODING = "utf-8"
. .\scripts\load-env.ps1
$python = "platform_api\.venv\Scripts\python.exe"
& $python -B -m alembic -c platform_api\alembic.ini upgrade head
if ($LASTEXITCODE) { throw "Migration impossible" }
$env:PLATFORM_SEED_PASSWORD = [Net.NetworkCredential]::new("", (Read-Host "Mot de passe local" -AsSecureString)).Password
try { & $python -B -m platform_api.seed } finally { Remove-Item Env:PLATFORM_SEED_PASSWORD }
```

### Lancement manuel

Ouvrir quatre terminaux à la racine, un par service. Utiliser le profil RAG local dans le premier et le client de rapprochement HTTP du script de démonstration dans le troisième. Seul le quatrième terminal requiert les variables de base et de signature.

```powershell
# 1 · RAG
. .\scripts\load-env.ps1
$env:RAG_PROFILE = "local"
$env:CELERY_TASK_ALWAYS_EAGER = "true"
$env:CELERY_BROKER_URL = "memory://"
$env:CELERY_RESULT_BACKEND = "cache+memory://"
doc_service\.venv\Scripts\python.exe -B -m uvicorn rag_service.app.main:app --host 127.0.0.1 --port 8000 --no-access-log

# 2 · Extraction
. .\scripts\load-env.ps1
doc_service\.venv\Scripts\python.exe -B -m uvicorn doc_service.app.main:app --host 127.0.0.1 --port 8001 --no-access-log

# 3 · Rapprochement
. .\scripts\load-env.ps1
doc_service\.venv\Scripts\python.exe -B -m uvicorn platform_api.scripts.local:reconciliation --factory --host 127.0.0.1 --port 8002 --no-access-log

# 4 · Plateforme
. .\scripts\load-env.ps1
platform_api\.venv\Scripts\python.exe -B -m uvicorn platform_api.main:create_app --factory --host 127.0.0.1 --port 8003 --no-access-log
```

Dans un cinquième terminal sans secrets, lancer Vite et ouvrir `http://127.0.0.1:5173`.

```powershell
$env:VITE_API_MODE = "http"
npm.cmd --prefix frontend run dev -- --host 127.0.0.1
```

Le proxy de développement transmet `/api` et `/auth` au port 8003. En déploiement, prévoir le même routage sur l’origine du site. Le JWT reste en mémoire. Un rechargement, une déconnexion, une réponse 401 ou l’expiration de la session après 15 minutes impose une nouvelle connexion. Le tableau de bord affiche les dossiers présents dans la base de la plateforme ; il ne crée pas de dossiers de démonstration automatiquement. Pour ouvrir les maquettes, relancer Vite avec `$env:VITE_API_MODE = "mock"`.

### Parcours et limites

- Avec `analyste@omniaudit.local`, créer un dossier pour `SUP-001` et le contrat `CTR-FR-001`. Si plusieurs approbateurs sont actifs, renseigner l’identifiant de celui qui doit recevoir le dossier. Importer les trois PDF de `doc_service/data/demo/` et `rag_service/data/samples/pdf/contract_fr_001.pdf`, puis lancer l’audit. Chaque sélection importe immédiatement une pièce de 20 Mio maximum. Les traitements sont synchrones.
- Les filtres de dates portent sur la création UTC. Le tableau de bord compte les dossiers visibles par statut. Les montants restent dans leur devise. Une information absente s’affiche « Non disponible ».
- Le lecteur natif du navigateur ouvre les PDF sans surlignage. Les liens indiquent la page de preuve. Sans MinIO, l’indexation requiert le PDF de référence exact. Les pages des citations proviennent du texte échantillon et peuvent différer du PDF. Après redémarrage du RAG local, réimporter le contrat. Les modèles du profil local sont simulés.
- Avec `approbateur@omniaudit.local`, ouvrir le dossier affecté, choisir une décision et saisir un motif. Les corrections sont consignées dans l’historique sans modifier l’extraction. Le remplacement d’une pièce impose un nouvel audit. Le journal et les exports respectent le périmètre du compte. `admin@omniaudit.local` peut traiter tous les dossiers. Seul l’approbateur affecté peut décider. Aucun paiement ni envoi de courrier.

### Contrôle Chrome connecté

Après initialisation, fournir dans le même processus `PLATFORM_DATABASE_URL` et `PLATFORM_SEED_PASSWORD` correspondant aux comptes existants, puis lancer la commande suivante. Si besoin, réutiliser l’invite masquée ci-dessus sans relancer le seed.

```powershell
. .\scripts\load-env.ps1
platform_api\.venv\Scripts\python.exe -B -m frontend.scripts.run_http
```

Le script utilise le démarrage de `smoke.ps1`, génère un secret JWT temporaire si nécessaire et lance Vite sur le port 5174. Chrome utilise un profil isolé sous `frontend/.browser-http-*`. Le contrôle crée un dossier persistant, demande une vérification, consulte le journal et télécharge les deux exports. Les captures sont écrites dans `frontend/docs/captures/http-*.png`. Le script arrête ses propres processus et laisse PostgreSQL et les services préexistants actifs.

## Parcours conseillé en mode démo

Depuis l’accueil `/`, sélectionner une pièce du jumeau numérique ou un écart pour ouvrir sa preuve. Les boutons sous la scène donnent les mêmes accès au clavier. Le sceau ouvre les clauses. En mode Admin, une demande de preuve ouvre la vue Analyste. Le bouton **Entrer dans le cockpit** mène à la page principale du rôle actif, par défaut `/ensemble`.

1. Dans **Vue d’ensemble**, choisir **Démo seule** pour isoler Atlas Composants SA. La sélection initiale inclut aussi les simulations.
2. Ouvrir le dossier démo, comparer commande, réception et facture, puis choisir un écart de prix, de quantité ou de délai.
3. Changer de pièce et agrandir la page. Le surlignage utilise les coordonnées en points de l’extraction. Pour la quantité, la commande complète les deux références du rapport.
4. Consulter le rapport et le projet de courrier. Le texte français est recomposé depuis les valeurs et citations du rapport dont le brouillon brut contient aussi de l’anglais.
5. Passer à **Approbateur** dans **Mode démo**. Ouvrir le dossier, puis **Décision et journal**. Un motif est obligatoire. Vérifier ensuite le journal financier.

Le rôle reste dans la session de l’onglet. Les décisions de démonstration restent dans le stockage local de cette origine sous la clé `omniaudit.demo.decisions.v1`. Effacer cette clé réinitialise le journal. Utiliser uniquement des motifs fictifs. Il n’y a ni authentification, ni paiement, ni envoi, ni modification du constat d’origine.

## Données et limites

- **Sorties des services** — `src/data/demo.json` contient les trois résultats d’extraction de la démo et la réponse à `POST /reconcile` obtenue avec TestClient en profil local. Les pages PNG de `public/evidence/` proviennent des PDF. Le générateur vérifie chaque citation dans le contrat local. Ce parcours est conçu pour le scénario Atlas et ses trois écarts.
- **Simulations** — Les douze autres dossiers déterministes ont `simulated: true`. Seules leurs synthèses sont disponibles. Aucun document ou justificatif ne leur est attribué.
- **Indicateurs** — Les montants HT sont additionnés en centimes. Le risque retient les dossiers élevés ou critiques. Les taux de pénalité sont en points de base. Le maximum est affiché car une somme des taux ne représenterait pas une pénalité. Le montant de la pénalité Atlas en euros reste à confirmer. Les champs incertains portent le statut `uncertain`. La date de référence est la date de facture. La comparaison utilise le mois précédent disponible avec les mêmes filtres. Les périodes partielles ne sont pas extrapolées.
- **Administration** — Consultation des rôles et du contrat de démo. Le schéma animé de `/sante` montre les ports prévus et des statuts simulés. Il n’envoie aucune requête aux services. Aucun compte réel ni événement de sécurité n’est créé.
- **Digitalisation** — Le récit `/digitalisation` reprend les sections 1, 5 et 6 du [dossier Innovation](../docs/innovation/innovation_digitalisation.md). Les trois écarts retrouvés sont documentés dans le [rapport brut](../docs/innovation/preuves/reconcile_local_2026-12-20.json). Le profil local simule la recherche contractuelle et le modèle de langage. Le coût de licence et la durée indicative de l’OCR sont des estimations. Le gain de temps et le coût total restent non mesurés.
- **Vision** — Le bandeau orange « VISION — non implémenté » identifie les simulations. Les écrans restent distincts du dossier de démo et du journal financier.

## Commandes et apparence

Ouvrir la loupe, appuyer sur **Ctrl+K** ou **⌘ K**. Chercher une page, un fournisseur ou un numéro de dossier. La recherche ignore les accents. Les flèches déplacent la sélection, Entrée ouvre le résultat et Échap ferme la palette. Les commandes métier dépendent du rôle actif. Les huit maquettes sont consultables par les trois rôles.

L’accueil utilise le thème sombre par défaut et les espaces de travail le thème clair. La bascule lune/soleil ou la commande « thème » remplace ce choix pour toutes les pages. Le navigateur conserve la préférence sous `omniaudit.theme`.

## Parcours Vision

Choisir **Vision** à l’accueil ou **Vision · parcours futurs** dans la barre latérale.

| Route | Interaction et limite |
| --- | --- |
| `/vision/import` | Déposer jusqu’à quatre PDF ou charger les noms d’exemple. Réordonner les entrées selon les pièces attendues. Seuls les noms et les extensions sont utilisés. Aucun contenu n’est analysé. |
| `/vision/revue` | Choisir une pièce de la démo puis un champ pour voir sa zone. Une validation conserve les corrections en mémoire et crée des suggestions. Le rapport et les calculs du service ne changent pas. |
| `/vision/contrat` | Interroger les extraits par mots-clés sur le prix, la quantité et le retard. Les réponses reprennent les citations du rapport. |
| `/vision/confidentialite` | Tester le masquage sur des exemples fictifs et parcourir les contrôles envisagés. Aucun changement dans les PDF. |
| `/vision/apprentissage` | Proposer un libellé puis passer au rôle Admin pour accepter ou refuser la suggestion. Aucune règle modifiée et aucun entraînement. |
| `/vision/mobile` | Simuler la prise de vue du bon de réception puis ouvrir sa revue. Aucun accès à la caméra. |
| `/vision/erp` | Prévisualiser des champs Factur-X ou UBL pour Odoo ou Sage. Aucun XML ni transfert réel. |
| `/vision/roi` | Saisir cinq hypothèses pour obtenir une estimation de première année. Les champs sont initialement vides. Les montants des captures sont des exemples de saisie. |

Les modifications validées en revue et les suggestions disparaissent au rechargement de l’application. Les autres simulations sont réinitialisées en quittant leur page.

Le simulateur valorise le temps annuel libéré au coût horaire indiqué. Il utilise des entiers en centièmes et arrondit la valorisation au centime. Le gain net soustrait le service annuel et le déploiement initial. Le ROI est le rapport du gain net aux deux coûts cumulés, exprimé en pourcentage. Un coût cumulé nul donne un ROI non défini. La projection ne mesure aucune économie réelle.

## Architecture

`Landing.tsx` affiche le schéma SVG en attendant le chargement de `Scene.tsx`, ou si WebGL 2 manque. Les plaques, le sceau et les faisceaux sont des géométries locales. Les libellés utilisent Html et les polices embarquées. `twin.ts` relie chaque pièce et chaque écart au rapport via les données transmises par la couche API.

Sur ordinateur avec WebGL 2, un pointeur précis et une fenêtre d’au moins 881 × 620 px, l’accueil occupe trois hauteurs d’écran, dont deux à parcourir. « Passer » rejoint directement le jumeau. Le bouton du cockpit reste accessible dès l’ouverture. La pause commande le mouvement ambiant. Le défilement reste piloté par l’utilisateur.

`PaperFlow.tsx` synchronise ScrollTrigger, la caméra et les libellés. `Paper.tsx` utilise les images locales des trois pièces. Le cadrage de présentation conserve les 51 % supérieurs de la page et projette la zone de preuve dans ce repère. La pièce complète reste consultable par clic ou au clavier. Sur petit écran, avec un pointeur tactile principal, en mouvement réduit ou sans WebGL, les documents sont présentés sans voyage de caméra ni épinglage.

Le rendu à la demande limite le ratio de pixels à 1,5. La minuterie du mouvement ambiant s’arrête après huit secondes, sur pause ou hors écran. En mouvement réduit, le jumeau reste fixe et les transitions du récit sont désactivées. Vite signale la taille du module 3D différé. Débit réel en images par seconde — NON MESURÉ.

`src/App.tsx` porte le routage et les menus. `Dashboard.tsx` partage les filtres avec `model.ts` et charge `Charts.tsx` à la demande. `Audit.tsx` présente les pièces, le rapport et la revue humaine. Les polices Inter, Bricolage Grotesque et JetBrains Mono sont embarquées via Fontsource.

Seule la couche de démonstration `src/api/` lit le JSON statique. `Connected.tsx` utilise `src/api/http.ts` pour charger et modifier les dossiers via les routes réelles de la plateforme. Le mode connecté est sélectionné par défaut ; `VITE_API_MODE=mock` active les maquettes. Les types des réponses complètes sont générés depuis le schéma publié de doc_service et le modèle de sérialisation AuditReport.

## Régénération facultative

Depuis la racine du dépôt, avec le venv existant, sans lancer d’évaluation gelée ni installer de dépendance Python supplémentaire.

```powershell
$env:PYTHONIOENCODING = "utf-8"
doc_service\.venv\Scripts\python.exe -B frontend/scripts/build_demo_data.py
doc_service\.venv\Scripts\python.exe -B -m ruff check --no-cache frontend/scripts
```

La génération remplace les données, les types et les images du frontend. L’horodatage du rapport varie. Starlette émet un avertissement de dépréciation sur l’utilisation de httpx par TestClient dans le venv existant.

## Vérification

```powershell
Push-Location frontend
npx tsc --noEmit
npm run test
npm run build
node scripts/check_browser.mjs
Pop-Location
```

Le dernier script lance la prévisualisation sur le port 4173 et Chrome sans fenêtre avec un profil dédié ignoré par Git. Définir `CHROME_PATH` si Chrome se trouve ailleurs. Le script vide uniquement les données de cette origine dans le profil de contrôle. Il surveille les requêtes et la console de la page, ouvre les routes des trois rôles, vérifie les preuves et la décision, puis teste les vues mobiles avec mouvement réduit. Voir [le relevé brut](docs/verification.json), [la revue de qualité](docs/revue-phase3.md) et [les captures](docs/captures/).

Les captures de la phase 3 portent le préfixe `p3-`. Les captures antérieures sont conservées. Le contrôle inclut le clic sur la facture en WebGL, la pause, la reprise, la sortie de l’écran, le récit, le pipeline et le repli SVG. Il parcourt aussi les maquettes sur ordinateur en clair et en sombre, puis sur écran étroit avec mouvement réduit. Il teste la palette, le transfert des corrections vers la file de propositions et la préférence de thème. Le relevé de contraste porte sur un échantillon de textes sur fonds unis opaques. Il exclut notamment les dégradés, images et transparences. La vérification ne constitue pas une certification d’accessibilité. La lecture avec un lecteur d’écran et la couverture exhaustive des tailles d’écran restent à vérifier.
