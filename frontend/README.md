# Interface de VeriDoc AI

React 19, TypeScript, Vite et Three.js. L'interface parle seulement à `platform_api` : elle ne calcule ni écart ni verdict.

## Démarrer

`scripts\demarrer.ps1`, à la racine, lance toute la plateforme et l'interface sur <http://localhost:5173>.
Pour travailler sur l'interface seule, quand les services tournent déjà :

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

Vite transmet `/api` et `/auth` au port 8003. Ne jamais préfixer un secret par `VITE_` : il serait visible dans le navigateur.

## Où se trouve quoi

| Fichier | Rôle |
| :--- | :--- |
| `src/Connected.tsx` | Adresses, connexion, menus par rôle, tableau de bord, dossiers, journal |
| `src/Case.tsx`, `AuditTable.tsx`, `controls.ts` | Un dossier : la table d'audit, une ligne par contrôle, avec la preuve de la ligne choisie |
| `src/Parcours.tsx`, `Reading.tsx`, `ReviewPanel.tsx` | Étapes suivies, lecture d'une pièce, décision |
| `src/Assistant.tsx` | Questions sur les dossiers et les contrats, avec leurs preuves |
| `src/Quality.tsx` | Mesures de l'IA, lues dans `evaluation/results` |
| `src/Landing.tsx` | Présentation |
| `src/engraving.ts`, `Gravure.tsx` | La gravure 3D d'un dossier |
| `src/LiasseScene.tsx`, `LiasseViewer.tsx` | Les trois pièces en 3D, reliées par leurs valeurs |
| `src/style.css` | Toutes les couleurs et tous les styles |
| `src/api/http.ts` | Tous les appels à la plateforme |
| `src/api/schemas.ts`, `src/data/demo.json` | Générés par `scripts/build_demo_data.py` |

## La gravure

Elle montre l'état d'un dossier d'un coup d'œil, comme le motif d'un billet : une copie fausse se voit parce que le dessin est rompu.

- Un pétale par contrôle, dans l'ordre de la table d'audit. Au-delà de douze, des voisins partagent un pétale et le plus grave l'emporte.
- Trois familles de traits : commande, réception, facture.
- La taille de l'écart déforme le pétale. La réponse du contrat donne la couleur : rouge si l'écart est refusé, sans couleur s'il est admis.
- L'information n'est jamais portée par la gravure seule : la table et les textes la donnent aussi.

## Règles suivies

- Une valeur absente s'affiche « Non disponible ». Elle n'est jamais remplacée par zéro.
- Un total ne mélange pas deux devises.
- Les résultats de la présentation viennent des réponses enregistrées des services. Seules les trois réglettes recalculent, avec les seuils du contrat de démonstration.
- Sans WebGL, la gravure et les pièces sont montrées à plat. Avec « réduire les animations », les vues changent sans mouvement.
- Les polices sont embarquées : aucune requête ne part vers un autre site.

## Vérifier

```powershell
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend test
```

`npm run build` contrôle aussi les types. Refaire les données de la présentation, depuis la racine :

```powershell
doc_service\.venv\Scripts\python.exe -B frontend/scripts/build_demo_data.py
```
