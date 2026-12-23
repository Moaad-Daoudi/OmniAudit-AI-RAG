# Questions au contrat et recherche des clauses

L'écran « Questions au contrat » répond à une question libre sur un contrat déjà importé. Il montre
l'article, la phrase citée et sa place sur la page. Si aucun article ne répond, il le dit et ne rédige rien.

## Comment une réponse est produite

1. **Traduction** ([`ia/bilingue.py`](../ia/bilingue.py)) : si la question n'est pas dans la langue du contrat, le modèle local
   la traduit. Le contrat n'est jamais traduit. Une traduction qui change un nombre est refusée.
2. **Première recherche** (`rag_service`) : par le sens et par les mots, elle garde 12 passages.
3. **Relecture** ([`ia/rerank.py`](../ia/rerank.py)) : un second modèle compare chaque passage à la question et remet
   les passages dans l'ordre. Un passage long est lu par morceaux de 100 mots et garde sa meilleure note :
   lu d'un bloc, la phrase utile y est noyée.
4. **Réponse** : le modèle de langage local reçoit au plus quatre passages et doit citer l'un d'eux.
5. **Contrôle** : le code cherche la citation, mot pour mot, dans les passages donnés au modèle. Si elle n'y est pas, la
   réponse est refusée. Si elle y est, le code écrit lui-même l'article et la page ([`ia/quote_anchor.py`](../ia/quote_anchor.py)) :
   le modèle recopie souvent la bonne phrase avec une mauvaise étiquette.
   La note de la relecture sert à classer, pas à refuser : sur de vrais contrats, elle ne sépare pas les questions
   avec et sans réponse.
6. **Affichage** ([`ia/quote_position.py`](../ia/quote_position.py)) : la citation est retrouvée dans le PDF, ce qui
   corrige aussi un numéro de page faux.

La relecture ne sert qu'aux questions. L'audit garde la recherche avec laquelle [l'agent a été mesuré](agent.md).

## Installer le second modèle

`BAAI/bge-reranker-v2-m3`, version réduite de 0,57 Go, licence Apache-2.0. Il tourne sur le processeur.

```powershell
.venv\Scripts\python.exe scripts\setup_reranker.py
```

Sans ce modèle, l'écran fonctionne avec la première recherche seule.

La version que nous avons affinée passe devant si elle est installée. Elle n'est pas dans le dépôt : elle pèse 0,56 Go et se
refait sur une carte graphique de 8 Go, avec `CUAD_v1.json` dans `<TRIVIUM_DATASETS>/cuad`.

```powershell
doc_service\training\.venv\Scripts\python.exe -m ia.training.train_reranker train
doc_service\training\.venv\Scripts\python.exe -m ia.training.train_reranker export
doc_service\training\.venv\Scripts\python.exe -m ia.training.train_reranker install
```

Supprimer `.model-cache/trivium-reranker` rend le modèle d'origine.

## Mesure

Le 23 décembre 2026, avec `qwen2.5:7b`. Part des questions où le bon passage arrive en premier :

| Questions | Par le sens | Par les mots | Les deux | Avec relecture |
| :--- | ---: | ---: | ---: | ---: |
| 134 sur de vrais contrats, posées en anglais | 37,3 % | 35,8 % | 42,5 % | **65,7 %** |
| Les mêmes, posées en français | 30,6 % | 3,7 % | 27,6 % | **49,3 %** |
| 40 sur les contrats de l'équipe, en français | 87,5 % | 97,5 % | 95,0 % | **100 %** |

La relecture corrige 37 premiers passages et en abîme 8 sur les questions en français. Elle ajoute environ 3 secondes. Elle est gardée.
45 autres questions n'ont pas de réponse dans le contrat : elles servent à vérifier que l'écran sait refuser.

Réponses rédigées, questions en français, sans puis avec le rattachement de la citation (étape 5) :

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
La mesure a été faite deux fois sur les mêmes 179 questions. Le progrès suivant a donc été jugé sur de nouveaux contrats.
Les deux tableaux ci-dessus datent d'avant la traduction et l'affinage.

## Traduire la question et affiner le modèle

Une question en français sur un contrat en anglais trouvait bien moins souvent le bon passage. Deux idées ont été testées :
traduire la question, et affiner le second modèle avec LoRA sur 2 694 questions tirées de 314 contrats réels
([`ia/training`](../ia/training)). Faire les deux l'a emporté sur les 15 contrats de réglage. Cette méthode a ensuite été jugée
une seule fois, sur 220 nouvelles questions et 57 contrats qui n'avaient jamais servi, le 23 décembre 2026.
Le contrat répond à 163 de ces questions :

| Méthode | Bon passage en premier | Parmi les 4 premiers | Corrigés / abîmés | Sujets jamais appris (38 questions) |
| :--- | ---: | ---: | ---: | ---: |
| Question telle quelle | 60,7 % | 83,4 % | – | 68,4 % |
| Question traduite | 76,7 % | 91,4 % | 33 / 7 | 71,1 % |
| Modèle affiné | 79,1 % | 87,1 % | 36 / 6 | 73,7 % |
| **Les deux** (utilisée) | **87,1 %** | **95,1 %** | 50 / 7 | 73,7 % |

| Réponse rédigée | Avant | Après |
| :--- | ---: | ---: |
| Cite le bon passage | 64,4 % | **79,1 %** |
| Cite un autre passage | 8,6 % | **3,1 %** |
| Refuse alors que le contrat répond | 27,0 % | **17,8 %** |
| Refuse à raison (57 questions) | 63,2 % | 66,7 % |

**Limites.** Cinq sujets n'ont jamais été montrés au modèle. Le gain y est de deux questions sur 38 : il n'est pas démontré.
Le modèle a surtout progressé sur les sujets appris. Et une question sans réponse reçoit encore une réponse une fois sur trois :
la phrase citée existe, mais il faut la lire avant de s'y fier. Ces 220 questions ne se comparent pas aux 179 précédentes,
car les contrats et les formulations sont différents.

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

Pour la traduction et l'affinage : `python -m evaluation.search_bilingual` (`noter`, puis `calculer`).
