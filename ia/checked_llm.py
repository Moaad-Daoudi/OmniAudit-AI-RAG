"""Modèle local pour la synthèse d'audit, avec contrôle des chiffres.

La synthèse est lue par une personne qui décide d'un paiement : un montant inventé par le
modèle y serait grave. Chaque nombre du texte généré doit donc déjà figurer dans les données
calculées par les règles, et un article ne peut pas être attribué à l'écart d'un autre.
Sinon on redemande une fois, puis on revient à un résumé sans modèle.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from decimal import Decimal

from reconciliation_service.app.agents.llm_client import OllamaClient

logger = logging.getLogger(__name__)

FRENCH = (
    " Write the summary in French, in at most six sentences, without headings or lists. "
    "Copy every number exactly as it is written in the data; never compute, convert or round one. "
    "Say 'écart', not 'discrepancy'. Do not repeat the dossier identifier. "
    "A late delivery concerns the whole order: never name an article for it."
)
RETRY = (
    "\nYour previous summary contained numbers that are not in the data, or an article attached to the "
    "wrong finding. Use only numbers from the data and keep each article with its own finding."
)

_THOUSANDS_SPACE = re.compile(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))")
_THOUSANDS_COMMA = re.compile(r"\d{1,3}(?:,\d{3})+\.\d+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def numbers(text: str) -> set[Decimal]:
    """Every number of the text, whatever its format: 1 234,50 = 1,234.50 = 1234.5."""
    text = _THOUSANDS_SPACE.sub("", text)
    text = _THOUSANDS_COMMA.sub(lambda m: m.group().replace(",", ""), text)
    return {Decimal(n.replace(",", ".")).normalize() for n in _NUMBER.findall(text)}


def _findings(prompt: str) -> list[str]:
    """The explanations written by the rules, one per finding line of the A4 prompt."""
    lines = [line[2:].split(" | deltas=")[0] for line in prompt.splitlines() if line.startswith("- ")]
    return [line.split("] ", 1)[-1] for line in lines]


def unsupported_numbers(summary: str, prompt: str) -> set[Decimal]:
    """Numbers of the summary that the data does not contain (counting the findings is allowed)."""
    counts = {Decimal(n) for n in range(len(_findings(prompt)) + 1)}
    return numbers(summary) - numbers(prompt) - {c.normalize() for c in counts}


_ARTICLE = re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b")
_FINDING_ID = re.compile(r"\bD-\d+\b")


def misplaced_articles(summary: str, prompt: str) -> set[str]:
    """Articles named in a sentence about a finding whose data does not mention them."""
    data = {m.group(): line for line in prompt.splitlines() if line.startswith("- ") and (m := _FINDING_ID.search(line))}
    known = {a for line in data.values() for a in _ARTICLE.findall(line)}
    wrong: set[str] = set()
    for sentence in re.split(r"(?<=[.;!?])\s+", summary):
        ids = [i for i in _FINDING_ID.findall(sentence) if i in data]
        if ids:
            allowed = " ".join(data[i] for i in ids)
            wrong |= {a for a in _ARTICLE.findall(sentence) if a in known and a not in allowed}
    return wrong


def plain_summary(prompt: str, cause: str) -> str:
    found = _findings(prompt)
    body = f"{len(found)} écart(s) relevé(s) : " + " ".join(found) if found else "Aucun écart relevé par les contrôles."
    return f"Résumé établi sans modèle ({cause}). {body} Une validation humaine est requise avant toute action."


class CheckedOllamaClient(OllamaClient):
    """Drop-in replacement for the A4 client: same interface, checked output."""

    def _chat(self, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": self.temperature, "num_predict": 500},
            "messages": [
                {"role": "system", "content": self._bound_prompt(system_prompt)},
                {"role": "user", "content": self._bound_prompt(user_prompt)},
            ],
        }
        if self.model.startswith("qwen3"):
            payload["think"] = False  # the summary needs no hidden reasoning, only time
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))["message"]["content"].strip()

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        try:
            for extra in ("", RETRY):
                summary = self._chat(system_prompt + FRENCH, user_prompt + extra)
                invented = unsupported_numbers(summary, user_prompt)
                misplaced = misplaced_articles(summary, user_prompt)
                if summary and not invented and not misplaced:
                    return summary
                logger.warning(
                    "summary rejected: %d unsupported number(s), %d misplaced article(s)", len(invented), len(misplaced)
                )
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as exc:
            logger.warning("summary model unavailable: %s", type(exc).__name__)
            return plain_summary(user_prompt, "modèle local indisponible")
        return plain_summary(user_prompt, "le texte du modèle ne correspondait pas aux données du dossier")
