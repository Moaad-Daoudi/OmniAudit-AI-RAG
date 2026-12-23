"""Rattache chaque citation du modèle au passage où elle est imprimée.

Le modèle recopie souvent la bonne phrase, mais se trompe d'étiquette : il écrit « 3.1(a) » quand le
passage s'appelle « 3.1 », ou la mauvaise page. Le contrôle de rag_service refuse alors une citation
juste. Ici, le code cherche la phrase dans les passages donnés au modèle et écrit lui-même l'article
et la page. La preuve reste la même : une phrase absente des passages n'est pas touchée, donc refusée.
"""

import json
import re

from rag_service.app.rag.citations import quote_in_chunk
from rag_service.app.rag.llm import LLMClient

_PASSAGE = re.compile(
    r"<<<CLAUSE chunk_id=(\S+) clause_number=(\S+) page=(\d+) [^\n]*>>>\n(.*?)\n<<<END CLAUSE>>>", re.DOTALL
)


def anchor(prompt: str, reply: str) -> str:
    """La réponse du modèle, avec l'article et la page du passage qui contient chaque citation."""
    try:
        data, _ = json.JSONDecoder().raw_decode(reply, reply.index("{"))
    except ValueError:  # pas de JSON : rag_service redemandera au modèle
        return reply
    citations = data.get("citations")
    if not isinstance(citations, list):
        return reply
    passages = _PASSAGE.findall(prompt)
    for citation in citations:
        if not isinstance(citation, dict) or not isinstance(citation.get("quote"), str):
            continue
        holders = [p for p in passages if quote_in_chunk(citation["quote"], p[3])]
        if holders:
            named = next((p for p in holders if p[0] == citation.get("chunk_id")), holders[0])
            citation.update(chunk_id=named[0], clause_number=named[1], page=int(named[2]))
    return json.dumps(data, ensure_ascii=False)


class Anchored(LLMClient):
    """Un modèle de langage dont les citations sont rattachées par le code."""

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    @property
    def model_name(self) -> str:
        return self.llm.model_name

    def _generate(self, prompt: str, temperature: float, max_tokens: int | None = None) -> str:
        # Appelé sous le verrou de rag_service : la méthode publique du modèle l'attendrait sans fin.
        return anchor(prompt, self.llm._generate(prompt, temperature, max_tokens))
