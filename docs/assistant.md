# L'assistant Trivium

On lui pose une question sur un dossier, un contrat ou l'ensemble du portefeuille. Il cherche dans les documents,
répond en une à trois phrases et ouvre chaque preuve à sa place sur la page. S'il ne trouve pas de preuve, il le dit.

Code : [`ia/assistant.py`](../ia/assistant.py) (le graphe), [`ia/assistant_tools.py`](../ia/assistant_tools.py) (les outils),
[`ia/perimeter.py`](../ia/perimeter.py) (ce que la personne a le droit de voir).

## Comment il travaille

```mermaid
flowchart LR
    debut([Une question]) --> ouvrir[Ouvrir ce qu'elle nomme<br/>code]
    ouvrir --> choisir[Choisir<br/>modèle local]
    choisir -->|appel d'outil| agir[Agir<br/>code]
    agir --> choisir
    choisir -->|réponse| controler[Contrôler<br/>code]
    controler -->|nombre sans source| choisir
    controler -->|accepté| relire[Relire<br/>second appel au modèle]
    relire -->|aucune preuve| choisir
    relire -->|phrases désignées| fin([Réponse et preuves])
    controler -->|trois refus| abstenir[Dire que rien ne le prouve]
    relire -->|trois refus| abstenir
```

| Outil | Ce qu'il fait |
| :--- | :--- |
| Lire un dossier | Montants, dates, écarts, réponse du contrat, décision |
| Chercher une clause | Recherche dans un contrat, relue par un second modèle |
| Relire une pièce | Texte de la facture ou du bon, données personnelles masquées |
| Lister les dossiers | Comptes et totaux, par statut, fournisseur ou type d'écart |
| Historique d'un fournisseur | Prix déjà facturés et écarts qui reviennent |
| Expliquer une règle | Comment la plateforme contrôle |
| Calculer | Calcul décimal exact, sur des nombres déjà lus |
| Préparer un courrier | Brouillon pour le fournisseur, avec les seules valeurs calculées |

## Qui fait quoi

- **Le code** ouvre d'abord ce que la question désigne : un dossier, un contrat, un article, un fournisseur. Un petit modèle
  hésite sur le premier outil ; un numéro de facture, lui, ne laisse aucun doute.
- **Le modèle** choisit les outils et rédige.
- **Le code** calcule aussi, limite la recherche aux droits de la personne et refuse un nombre absent des sources.
- **Un relecteur**, le même modèle sans le fil de la conversation, désigne les phrases qui prouvent la réponse. S'il n'en
  désigne aucune, la réponse n'est pas donnée.

L'assistant lit et prépare. Aucun outil ne permet d'approuver, de modifier, de payer ou d'envoyer. Un texte trouvé dans un
document reste une donnée : une consigne cachée dans un contrat n'est pas suivie.

La plateforme lui donne seulement les dossiers que la personne peut ouvrir. Demander le dossier d'un autre revient à
demander un dossier qui n'existe pas. Chaque question laisse une ligne au journal.

## Mesure

Les questions sont écrites avec leur bonne réponse, puis figées avant la première exécution. La note vient de règles fixes :
nombres et mots attendus, mots interdits, bonne source ouverte. Aucun modèle ne note un autre modèle.

1. Une première mesure, sur 80 questions, a donné 56 réponses justes. Elle a montré qu'il fallait revoir l'assistant.
2. 61 nouvelles questions ont été écrites et figées. La première version y a été mesurée avant toute correction.
3. L'assistant a été corrigé sur 60 *autres* questions, de réglage. Puis il a été mesuré une fois sur les 61.

| 61 questions figées | Première version | Version actuelle |
| :--- | ---: | ---: |
| Réponses justes, refus compris | 31 | **52** |
| Affirmations fausses | 9 | **6** |
| Refus alors que la réponse existe | 21 | **3** |
| Refus justes quand rien ne répond | 7 sur 9 | **8 sur 9** |
| Bonne source ouverte, parmi les réponses données | 26 sur 31 | **44 sur 49** |
| Temps médian | 3,6 s | **3,4 s** |

**Stabilité.** Trois passages : 52, 51 et 51 réponses justes ; 6, 7 et 7 affirmations fausses. La première version a été mesurée une fois.

**Mesure refaite.** Les 61 questions ont été reposées à chaque changement important : 52 réponses justes d'abord, 53 avec le modèle de recherche
affiné ([recherche.md](recherche.md)), 52 après la correction décrite plus bas. Le tableau montre la dernière. Ces écarts sont trop petits
pour parler de progrès ou de recul.

**Ce que chaque garantie apporte.** On en retire une, une seule fois, sur les mêmes questions.

| Version | Réponses justes | Affirmations fausses | Refus à tort | Temps médian |
| :--- | ---: | ---: | ---: | ---: |
| Complète | **52** | **6** | **3** | 3,4 s |
| Sans ouvrir d'abord les sources | 38 | 14 | 9 | 3,9 s |
| Sans relecteur | 50 | 8 | 3 | 2,0 s |
| Sans aucune garantie | 37 | 9 | 15 | 1,9 s |

Ouvrir d'abord les sources est ce qui compte le plus. Le relecteur, lui, change deux réponses : c'est trop peu pour prouver
qu'il améliore le résultat, et il ajoute plus d'une seconde. Il reste, car il désigne la phrase que l'écran surligne comme preuve.

### Questions sur l'ensemble des dossiers

En essayant la plateforme, nous avons trouvé des réponses fausses : « à vérifier » confondu avec « en attente de décision », un total partiel
donné comme le total, deux monnaies additionnées. 24 questions ont été écrites et figées, puis les outils corrigés sur les dossiers de
démonstration. Les mêmes 24 questions, avant et après :

| 24 questions | Avant | Après (trois passages) |
| :--- | ---: | ---: |
| Réponses justes | 13 | **20** |
| Réponses fausses | 7 | **0** |
| Refus alors que la réponse existe | 4 | 4 |

Deux petites corrections ont suivi : un montant écrit « 104,187,00 » est remis en « 104187,00 », et l'assistant dit clairement qu'il n'y a
rien à contester au lieu de répondre qu'il n'a rien trouvé. Contrôle en un passage : 20 sur 24, sans réponse fausse, et 51 sur 61 avec
7 réponses fausses, comme deux des trois passages du tableau.

La correction est dans le code, pas dans la consigne. Une première version changeait la description des outils : elle faisait passer les
61 questions de 53 à 47 réponses justes. Elle a été abandonnée. Le jeu a été mesuré après chaque version, sans lire ses erreurs.

**Limites.**

- Six réponses sur 61 sont fausses. L'assistant aide à chercher ; il ne remplace pas la lecture de la preuve, toujours affichée.
- Questions, dossiers et réponses attendues sont écrits par l'équipe.
- Une bonne réponse dite d'une façon imprévue peut compter comme fausse. La règle qui reconnaît « le document ne le dit pas » a été élargie
  avant la première mesure.
- La mesure finale s'est arrêtée deux fois avant d'aboutir : une réponse du modèle trop lente, puis un filtre mal formé qui coupait la réponse.
  Ce second défaut a été corrigé, une panne compte maintenant comme un échec, et la mesure a été reprise du début.

## Refaire la mesure

```powershell
$env:AGENT_CASES = 'mesure'; .venv\Scripts\python.exe -m uvicorn evaluation.agent_contracts:app --port 8123
```

Dans une seconde fenêtre, avec Ollama ouvert (environ trente minutes) :

```powershell
reconciliation_service\.venv\Scripts\python.exe -m evaluation.assistant_measure --cas confirmation --passages 3 --configurations plateforme sans_lecture_anticipee sans_relecteur sans_controle --sortie evaluation\results\assistant.json
```
