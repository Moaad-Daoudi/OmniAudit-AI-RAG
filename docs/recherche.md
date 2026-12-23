# Questions au contrat et recherche des clauses

L'écran « Questions au contrat » répond à une question libre sur un contrat déjà importé. Il montre
l'article, la phrase citée et sa place sur la page. Si aucun article ne répond, il le dit et ne rédige rien.

## Comment une réponse est produite

1. **Première recherche** (`rag_service`) : par le sens et par les mots, elle garde 12 passages.
2. **Relecture** ([`ia/rerank.py`](../ia/rerank.py)) : un second modèle compare chaque passage à la question et remet
   les passages dans l'ordre. Un passage long est lu par morceaux de 100 mots et garde sa meilleure note :
   lu d'un bloc, la phrase utile y est noyée.
3. **Réponse** : le modèle de langage local reçoit au plus quatre passages et doit citer l'un d'eux.
4. **Contrôle** : le code cherche la citation, mot pour mot, dans les passages donnés au modèle. Si elle n'y est pas, la
   réponse est refusée. Si elle y est, le code écrit lui-même l'article et la page ([`ia/quote_anchor.py`](../ia/quote_anchor.py)) :
   le modèle recopie souvent la bonne phrase avec une mauvaise étiquette.
   La note de la relecture sert à classer, pas à refuser : sur de vrais contrats, elle ne sépare pas les questions
   avec et sans réponse.
5. **Affichage** ([`ia/quote_position.py`](../ia/quote_position.py)) : la citation est retrouvée dans le PDF, ce qui
   corrige aussi un numéro de page faux.

La relecture ne sert qu'aux questions. L'audit garde la recherche avec laquelle [l'agent a été mesuré](agent.md).

## Installer le second modèle

`BAAI/bge-reranker-v2-m3`, version réduite de 0,57 Go, licence Apache-2.0. Il tourne sur le processeur.

```powershell
.venv\Scripts\python.exe scripts\setup_reranker.py
```

Sans ce modèle, l'écran fonctionne avec la première recherche seule.

## Mesure

Le 23 décembre 2026, avec `qwen2.5:7b`. Part des questions où le bon passage arrive en premier :

| Questions | Par le sens | Par les mots | Les deux | Avec relecture |
| :--- | ---: | ---: | ---: | ---: |
| 134 sur de vrais contrats, posées en anglais | 37,3 % | 35,8 % | 42,5 % | **65,7 %** |
| Les mêmes, posées en français | 30,6 % | 3,7 % | 27,6 % | **49,3 %** |
| 40 sur les contrats de l'équipe, en français | 87,5 % | 97,5 % | 95,0 % | **100 %** |

La relecture corrige 37 premiers passages et en abîme 8 sur les questions en français. Elle ajoute environ 3 secondes. Elle est gardée.
45 autres questions n'ont pas de réponse dans le contrat : elles servent à vérifier que l'écran sait refuser.

Réponses rédigées, questions en français, sans puis avec le rattachement de la citation (étape 4) :

| Mesure | Vrais contrats, sans | Vrais contrats, avec | Contrats de l'équipe, avec |
| :--- | ---: | ---: | ---: |
| Cite le bon passage | 27,6 % | **48,5 %** | 97,5 % |
| Cite un autre passage | 3,0 % | 13,4 % | 0 % |
| Refuse alors que le contrat répond | 69,4 % | 38,1 % | 2,5 % |
| Refuse à raison | 97,8 % | 77,8 % | 100 % |
| Temps médian | 9,9 s | 9,7 s | 6,1 s |

**D'où vient le changement.** Sur les contrats de réglage, le modèle recopiait souvent la bonne phrase, mais avec une mauvaise
étiquette : « 3.1(a) » pour un passage nommé « 3.1 ». Le contrôle refusait tout. Le code écrit maintenant l'étiquette.

**Ce que cela coûte.** L'IA répond plus souvent, donc elle se trompe aussi plus souvent. Une partie des anciens refus à raison
tenait à une étiquette fausse, pas à un vrai jugement. La citation existe toujours dans le contrat, mais rien ne vérifie encore
qu'elle répond à la question. C'est le prochain contrôle à ajouter, réglé sur les contrats de réglage seulement.
La mesure a été faite deux fois sur les mêmes 179 questions : il faudra de nouveaux contrats pour confirmer un prochain progrès.

**Données.** [CUAD](https://www.atticusprojectai.org/cuad) : 510 contrats commerciaux publics, en anglais, annotés par des
juristes (The Atticus Project, CC BY 4.0). Nous gardons les contrats de fourniture, distribution, fabrication, maintenance,
service et transport de 1 500 à 12 000 mots. Leur ordre vient d'une empreinte, pas d'un choix à la main.

**Méthode.** 15 contrats (57 questions) servent à choisir les réglages. 45 autres contrats (179 questions) servent à mesurer.
Les questions ont été figées avant la première mesure ([`cuad_questions.json`](../evaluation/cuad_questions.json)). Un passage est
juste s'il contient au moins huit mots de suite de la réponse des juristes.

**Refaire la mesure.** Placer `CUAD_v1.json` dans `<TRIVIUM_DATASETS>/cuad`, hors du dépôt, puis :

```powershell
.venv\Scripts\python.exe -m evaluation.search_real_contracts noter
.venv\Scripts\python.exe -m evaluation.search_real_contracts calculer
```
