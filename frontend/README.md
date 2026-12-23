# Interface de Trivium AI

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
| `src/Connected.tsx` | Adresses, menus par rôle, tableau de bord, dossiers, journal |
| `src/Case.tsx`, `Parcours.tsx`, `Reading.tsx`, `ReviewPanel.tsx` | Un dossier : pièces, preuves, rapport, lecture et décision |
| `src/Questions.tsx` | Questions au contrat |
| `src/Quality.tsx` | Mesures de l'IA, lues dans `evaluation/results` |
| `src/Landing.tsx`, `LiasseScene.tsx` | Présentation et dossier en 3D |
| `src/api/http.ts` | Tous les appels à la plateforme |
| `src/api/schemas.ts`, `src/data/demo.json` | Générés par `scripts/build_demo_data.py` |

## Règles suivies

- Une valeur absente s'affiche « Non disponible ». Elle n'est jamais remplacée par zéro.
- Un total ne mélange pas deux devises.
- Aucun nombre de la présentation n'est écrit à la main : il vient des réponses enregistrées des services.
- Sans WebGL 2, les pièces sont montrées à plat. Avec « réduire les animations », les vues changent sans mouvement.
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
