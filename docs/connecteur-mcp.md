# Le connecteur MCP

MCP (Model Context Protocol) est une norme ouverte qui relie un modèle de langage à des outils. Avec ce
connecteur, un logiciel qui parle MCP, comme VS Code, consulte les dossiers de VeriDoc AI et cite leurs preuves,
sans que l'on ouvre la plateforme.

Code : [`connecteur_mcp/serveur.py`](../connecteur_mcp/serveur.py). Il utilise la bibliothèque officielle `mcp`.

## Ce qu'il propose

| Outil | Ce qu'il rend |
| :--- | :--- |
| `lister_dossiers` | Les dossiers visibles, avec statut, risque et montant |
| `lire_audit` | Les écarts mesurés, la réponse du contrat, l'article et la page, le calcul et les réserves |
| `decisions_semblables` | Ce que des personnes ont décidé sur des dossiers proches, et leur motif |
| `lister_contrats` | Les contrats que l'on peut interroger |
| `interroger` | La réponse de l'assistant de la plateforme, avec ses preuves et les outils utilisés |

Il propose aussi une ressource, `trivium://qualite` (les mesures du dépôt), et une consigne prête à l'emploi,
`preparer_revue`, qui rassemble les faits d'un dossier pour l'approbateur.

## Ce qu'il ne peut pas faire

- **Décider, importer ou relancer un audit.** Aucun outil ne le propose. La décision reste à une personne, dans la plateforme.
- **Voir plus que son compte.** Il passe par l'API, avec les droits d'un compte. Il ne lit jamais la base.
- **Montrer un audit dépassé.** Si une pièce a changé, il le dit au lieu de rendre l'ancien résultat.
- **Sortir du poste sans jeton.** Sans jeton, seule l'adresse locale est acceptée. Ailleurs, il exige `https` et `TRIVIUM_JETON`.

Une question posée avec `interroger` laisse une ligne au journal, comme depuis l'écran. C'est la seule écriture.

Attention : si le logiciel client utilise un modèle dans le cloud, ce que rendent les outils part vers ce modèle.
Pour garder les données sur le poste, choisir un client qui utilise un modèle local.

## Le brancher

```powershell
py -3.11 -m venv connecteur_mcp\.venv
```
```powershell
connecteur_mcp\.venv\Scripts\python.exe -m pip install -r connecteur_mcp\requirements.txt
```

La plateforme doit être ouverte (`scripts\demarrer.ps1`). Dans VS Code, créer `.vscode/mcp.json` :

```json
{
  "servers": {
    "trivium-ai": {
      "command": "${workspaceFolder}/connecteur_mcp/.venv/Scripts/python.exe",
      "args": ["${workspaceFolder}/connecteur_mcp/serveur.py"],
      "env": { "TRIVIUM_ROLE": "analyste" }
    }
  }
}
```

## Tests

```powershell
connecteur_mcp\.venv\Scripts\python.exe -m pytest connecteur_mcp
```

Les tests passent par un vrai client MCP, face à une fausse plateforme HTTP : liste des outils, article exact rendu,
audit dépassé refusé, identifiant piégé, adresse extérieure sans jeton, plateforme arrêtée.
