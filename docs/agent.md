# L'agent d'audit

Quand la facture ne correspond pas à la commande, il faut savoir si le contrat l'admet. L'agent cherche
cette réponse. Il remplace une seule des quatre étapes de l'audit, la lecture du contrat (A3). Le contrôle
des pièces (A1), les calculs (A2) et la synthèse (A4) ne changent pas.

Code : [`ia/agent.py`](../ia/agent.py) (le graphe) et [`ia/agent_tools.py`](../ia/agent_tools.py) (les outils).

## Comment il travaille

```mermaid
flowchart LR
    debut([Un écart]) --> choisir[Choisir<br/>modèle local]
    choisir -->|appel d'outil| agir[Agir<br/>code]
    agir --> choisir
    choisir -->|conclusion| verifier[Vérifier<br/>code]
    verifier -->|preuve manquante| choisir
    verifier -->|accepté| fin([Verdict et article cité])
    verifier -->|trois refus| abstenir[S'abstenir]
    choisir -->|huit tours| abstenir
    abstenir --> personne([À vérifier par une personne])
```

| Outil | Ce qu'il fait |
| :--- | :--- |
| Chercher une clause | Recherche dans le contrat du dossier, par le sens et par les mots |
| Relire une pièce | Texte complet de la facture ou du bon, données personnelles masquées : une remarque peut changer l'analyse |
| Recalculer un écart | Pénalité, hausse ou tolérance, en décimal exact |
| Comparer aux anciennes factures | Prix déjà facturés par ce fournisseur pour la même référence |

## Qui décide quoi

Le modèle choisit quoi chercher et comprend les textes. Le code garde la main sur le reste :

- Une valeur n'est acceptée que si elle est écrite dans un article trouvé. Sinon le calcul est refusé.
- Le modèle ne calcule jamais. Il recopie un taux, une période, un plafond ; le code fait le calcul.
- « Justifié » exige un calcul. Une consigne glissée dans un contrat ne peut donc pas l'obtenir seule.
- La pièce concernée doit être relue. Si son texte n'est plus disponible, le rapport le signale. Une remarque qui porte sur l'écart mène toujours à une personne.
- La phrase citée est prise dans le contrat, mot pour mot. Une explication qui contient un nombre jamais vu est remplacée.
- Au bout de trois refus ou de huit tours, l'agent s'abstient : l'écart passe « À vérifier ». Même règle pour les écarts restants après 100 secondes.
- Si le modèle local ne répond pas, les étapes fixes reprennent le dossier et la trace le dit.

Le rapport garde chaque appel d'outil. L'écran « Parcours du dossier » les affiche, refus compris.
Rien ne sort du poste : le modèle est local et l'envoi de traces de LangChain est coupé dans le code.

## Mesure

Mêmes dossiers, mêmes contrats et même recherche pour les deux méthodes. Seule la lecture du contrat change.

| Mesure | Étapes fixes | Agent |
| :--- | ---: | ---: |
| Verdicts justes | 30 sur 48 | **46 sur 48** |
| Écarts justifiés à tort | 3 | **1** |
| Bon article cité | 34 sur 42 | **40 sur 42** |
| Pénalités calculées sans erreur | 5 sur 9 | **9 sur 9** |
| Temps médian par écart | < 0,1 s | 4,3 s |

**Comment.** 8 contrats, 17 dossiers et 48 écarts, écrits avec leur bonne réponse avant la première exécution.
Un autre jeu (4 contrats, 19 écarts) a servi à mettre au point les consignes. Le code et le jeu de mesure
ont été figés avant de mesurer. Une erreur vue ici a ensuite conduit à une règle de plus : elle est jugée sur un second jeu, plus bas.

**Stabilité.** La mesure a été faite 3 fois, car un modèle sur carte graphique ne répond pas toujours au mot près. Verdicts justes de l'agent : 46, 46 et 46 sur 48. Écarts justifiés à tort : 1, 1 et 1. Le tableau montre le premier passage.

**Les erreurs de l'agent.**

- Il applique parfois une dérogation à une référence qu'elle ne vise pas (plafond des pièces détachées appliqué à une vitrine). Il est alors trop sévère.
- Face à un contrat qui ne dit rien des prix, il a justifié une hausse de 5 % avec le plafond de 5 % des intérêts de retard de paiement.
  Le nombre était bien imprimé dans le contrat, mais il parlait d'autre chose. C'est l'erreur la plus grave : un paiement accordé à tort.

### Une règle de plus, vérifiée sur un second jeu

Le code vérifie maintenant que la phrase citée parle de l'écart étudié. Le premier jeu a montré l'erreur : il ne peut plus juger
la correction. Un second jeu a donc été écrit, puis figé : 4 contrats, 12 dossiers, 27 écarts, dont ce même piège, placé exprès.

| Second jeu | Étapes fixes | Agent sans la règle | Agent actuel |
| :--- | ---: | ---: | ---: |
| Verdicts justes | 7 sur 27 | 25 sur 27 | **26 sur 27** |
| Écarts justifiés à tort | 2 | 1 | **0** |
| Bon article cité | 11 sur 23 | 22 sur 23 | **22 sur 23** |
| Pénalités calculées sans erreur | 0 sur 5 | 5 sur 5 | **5 sur 5** |

L'agent actuel a été mesuré trois fois, avec le même résultat ; les deux autres, une fois. Les étapes fixes ne reconnaissent que certaines tournures :
face à un contrat écrit autrement, elles renvoient surtout l'écart à une personne. C'est prudent, mais peu utile.

Refaite sur le premier jeu, la mesure donne 45 verdicts justes sur 48 au lieu de 46, et aucun écart justifié à tort au lieu d'un.
La règle rend donc l'agent plus prudent, pas meilleur partout.

Le test complet a ensuite montré une autre faute : l'agent prenait parfois une ligne du tableau des articles pour une remarque, et renvoyait
l'écart à une personne sans raison. Le code écarte maintenant ces lignes. Contrôle en un passage sur les deux jeux : 45 sur 48 et 26 sur 27,
sans écart justifié à tort, donc rien de changé ailleurs.

**Limites.**

- Le jeu est petit et écrit par la même équipe que l'agent. Il compare deux méthodes ; il ne prouve pas la qualité sur de vrais contrats.
- « À vérifier » et « aucune clause » comptent comme la même réponse, car les deux envoient l'écart à une personne.
- Les étapes fixes ne relisent pas les pièces : elles ne peuvent pas voir une remarque.
- La durée des étapes fixes est mesurée sans la reformulation par le modèle, qui ne change pas le verdict.

## Étude : qu'est-ce qui rend l'agent fiable ?

Une seule chose change à la fois : la consigne ou le modèle. Chaque version traite les 48 écarts du premier jeu avec le code actuel,
puis sans ses contrôles : le code ne vérifie plus que les valeurs viennent du contrat, ni que la conclusion a une preuve.

| Version | Verdicts justes, sans puis avec contrôle | Justifiés à tort, sans puis avec contrôle | Temps médian |
| :--- | ---: | ---: | ---: |
| **Plateforme** (`qwen2.5:7b`) | 38 → **46** | 7 → **0** | 4,2 s |
| Consigne courte | 38 → 42 | 1 → **0** | 11,8 s |
| Consigne avec deux exemples | 36 → 41 | 5 → **0** | 4,2 s |
| `qwen3:8b` | 36 → 43 | 8 → **0** | 5,0 s |
| `qwen3:8b` qui raisonne avant d'agir | 41 → 47 | 4 → **0** | 41,9 s |

- **Les contrôles comptent plus que le modèle.** Avec eux, aucune version n'accepte un écart à tort.
- **Le modèle qui raisonne** gagne un verdict, mais met dix fois plus de temps. La version rapide est gardée.
- **Limite.** Une seule mesure par version, le 23 décembre 2026 : un ou deux verdicts de différence ne prouvent rien. L'étude explique l'agent, elle n'a pas servi à le régler.

## Refaire la mesure

Dans une première fenêtre, le service contrats avec les contrats d'essai, en mémoire :

```powershell
$env:AGENT_CASES = 'mesure'; .venv\Scripts\python.exe -m uvicorn evaluation.agent_contracts:app --port 8123
```

Dans une seconde, avec Ollama ouvert (environ quinze minutes pour trois passages) :

```powershell
reconciliation_service\.venv\Scripts\python.exe -m evaluation.compare_agent --cas mesure --passages 3 --sortie evaluation\results\agent.json
```

`TRIVIUM_AGENT=0` revient aux étapes fixes. Un modèle qui ne sait pas appeler d'outils, comme phi3.5, y revient aussi.

Pour l'étude : `python -m evaluation.agent_study --sortie evaluation/results/agent_study.json`, avec le même service de contrats.
