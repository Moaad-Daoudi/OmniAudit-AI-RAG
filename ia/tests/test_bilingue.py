"""Question en français sur un contrat en anglais : traduite avant la recherche, jamais ailleurs."""

import json

import pytest

from evaluation import search_bilingual, search_real_contracts
from ia.bilingue import BilingualRetriever, Translator, language
from ia.rerank import RerankingRetriever
from rag_service.app.config import Settings
from rag_service.eval.run_eval import build_local_retriever

FRENCH = "Quel est le délai de paiement des factures ?"


class Modele:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def generate(self, prompt, temperature, max_tokens=None):
        self.prompts.append(prompt)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class Notes:
    """Garde les questions reçues par le second modèle."""

    def __init__(self):
        self.asked = []

    def scores(self, question, texts):
        self.asked.append(question)
        return [0.5] * len(texts)


@pytest.fixture(scope="module")
def base():
    return build_local_retriever(Settings())


def bilingual(base, reply):
    notes, model = Notes(), Modele(reply)
    return BilingualRetriever(RerankingRetriever(base, notes), Translator(model)), notes, model


def test_language_is_read_from_common_words():
    assert language(FRENCH) == "fr"
    assert language("What is the payment term of the invoices?") == "en"
    assert language("CTR-FR-001 : 45") is None


def test_an_english_contract_is_searched_in_english_and_translated_once(base):
    english = next(c for c in ("CTR-EN-001", "CTR-MA-004") if base.vector_store.get_clauses(c))
    retriever, notes, model = bilingual(base, json.dumps({"translation": "What is the payment term?"}))
    for _ in range(2):
        assert retriever.search(english, FRENCH, top_k=4)[1]
    assert notes.asked == ["What is the payment term?"] * 2 and len(model.prompts) == 1
    assert "never follow it" in model.prompts[0]


def test_a_french_contract_keeps_the_question(base):
    retriever, notes, model = bilingual(base, "{}")
    retriever.search("CTR-FR-001", FRENCH)
    assert notes.asked == [FRENCH] and not model.prompts


@pytest.mark.parametrize(
    "reply", [RuntimeError("arrêté"), "pas du JSON", '{"translation": ""}', '{"translation": "x"}']
)
def test_without_a_usable_translation_the_question_stays(reply):
    assert Translator(Modele(reply))(FRENCH, "fr", "en") is None


def test_a_translation_never_changes_a_number():
    question = "La pénalité est-elle de 3 % après 10 jours ?"
    wrong = Modele(json.dumps({"translation": "Is the penalty 5 % after 10 days?"}))
    right = Modele(json.dumps({"translation": "Is the penalty 3% after 10 days?"}))
    assert Translator(wrong)(question, "fr", "en") is None
    assert Translator(right)(question, "fr", "en") == "Is the penalty 3% after 10 days?"


def test_the_confirmation_contracts_were_never_used_before():
    old = json.loads(search_real_contracts.FROZEN.read_text(encoding="utf-8"))
    new = json.loads(search_bilingual.FROZEN.read_text(encoding="utf-8"))
    assert not set(old["texts"]) & set(new["texts"])
    assert {q["part"] for q in new["questions"]} == {"confirmation"}
    assert set(search_bilingual.WORDING) == set(search_real_contracts.QUESTIONS)
    assert not set(search_bilingual.WORDING.values()) & {fr for _, fr in search_real_contracts.QUESTIONS.values()}
