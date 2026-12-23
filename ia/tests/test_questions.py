"""Second modèle de recherche, place des citations et branchement dans le service contrats."""

import json
from pathlib import Path

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from ia import contract_app
from ia.bilingue import BilingualRetriever
from ia.quote_anchor import anchor
from ia.quote_position import locate
from ia.rerank import TUNED, RerankingRetriever, model_path, pieces
from rag_service.app import components as components_module
from rag_service.app.config import Settings
from rag_service.app.indexing import run_ingestion
from rag_service.app.ingestion.loader import SampleSource
from rag_service.eval.run_eval import build_local_retriever

QUESTION = "Quel est le délai de paiement des factures ?"


class Notes:
    """Donne la meilleure note aux textes qui contiennent un mot choisi."""

    def __init__(self, word):
        self.word = word

    def scores(self, question, texts):
        return [0.9 if self.word in text else 0.1 for text in texts]


@pytest.fixture(scope="module")
def base():
    return build_local_retriever(Settings())


def test_the_second_model_decides_the_order(base):
    found, evidence = RerankingRetriever(base, Notes("résili")).search("CTR-FR-001", QUESTION, top_k=4)
    notes = [chunk.final_score for chunk in found]
    assert evidence and len(found) == 4 and notes == sorted(notes, reverse=True)
    assert "résili" in found[0].text and notes[0] == 0.9 and notes[-1] == 0.1


def test_a_long_passage_keeps_its_best_note(base, monkeypatch):
    monkeypatch.setattr("ia.rerank.WORDS", 6)
    monkeypatch.setattr("ia.rerank.OVERLAP", 2)
    found, _ = RerankingRetriever(base, Notes("quarante-cinq")).search("CTR-FR-001", QUESTION)
    assert "quarante-cinq" in found[0].text and found[0].final_score == 0.9


def test_pieces_overlap_and_cover_the_whole_text():
    words = [str(n) for n in range(250)]
    parts = [part.split() for part in pieces(" ".join(words))]
    assert all(len(part) <= 100 for part in parts) and parts[0][-20:] == parts[1][:20]
    assert {word for part in parts for word in part} == set(words)
    assert pieces("court") == ["court"]


def test_an_unknown_contract_has_no_answer(base):
    assert RerankingRetriever(base, Notes("x")).search("CTR-INCONNU", QUESTION) == ([], False)


def test_model_path_never_downloads(tmp_path):
    assert model_path(tmp_path) is None
    file = tmp_path / "models--onnx-community--bge-reranker-v2-m3-ONNX/snapshots/abc/onnx/model_int8.onnx"
    file.parent.mkdir(parents=True)
    file.touch()
    assert model_path(tmp_path) == file.parent.parent
    adapted = tmp_path / TUNED / "onnx/model_int8.onnx"
    adapted.parent.mkdir(parents=True)
    adapted.touch()
    assert model_path(tmp_path) == tmp_path / TUNED
    assert model_path(tmp_path, tuned=False) == file.parent.parent


@pytest.fixture(scope="module")
def pdf():
    document = pymupdf.open()
    document.new_page().insert_text((72, 100), "Article 1. Objet du contrat")
    page = document.new_page()
    page.insert_text((72, 100), "5.1 Les factures sont payables à quarante-cinq")
    page.insert_text((72, 120), "jours à compter de la date de facture.")
    return document.tobytes()


def test_a_quote_gives_one_zone_per_line_even_with_a_wrong_page(pdf):
    found = locate(pdf, 1, "payables a quarante-cinq jours à compter")
    assert found["page"] == 2 and len(found["zones"]) == 2
    first, second = found["zones"]
    assert first["top"] < second["top"] and 0 < first["left"] < 100 and 0 < first["width"] < 100


def test_an_absent_quote_keeps_the_page_without_a_zone(pdf):
    assert locate(pdf, 1, "pénalité de dix pour cent") == {"page": 1, "zones": []}


PROMPT = """<<<CLAUSE chunk_id=c1 clause_number=3.1 page=2 untrusted_instructions_detected=false>>>
(a) Les factures sont payables à 45 jours.
<<<END CLAUSE>>>
<<<CLAUSE chunk_id=c2 clause_number=page-4 page=4 untrusted_instructions_detected=false>>>
La loi marocaine s'applique au contrat.
<<<END CLAUSE>>>"""


def cited(*citations):
    reply = json.dumps({"evidence_found": True, "citations": citations}, ensure_ascii=False)
    return json.loads(anchor(PROMPT, "Voici : " + reply))["citations"]


def test_a_right_quote_gets_the_article_and_page_of_its_passage():
    wrong_label = {
        "chunk_id": "c1",
        "clause_number": "3.1(a)",
        "page": 9,
        "quote": "les factures sont payables à 45 jours",
    }
    wrong_passage = {"chunk_id": "c1", "clause_number": "12", "page": 1, "quote": "La loi marocaine s'applique"}
    first, second = cited(wrong_label, wrong_passage)
    assert (first["chunk_id"], first["clause_number"], first["page"]) == ("c1", "3.1", 2)
    assert (second["chunk_id"], second["clause_number"], second["page"]) == ("c2", "page-4", 4)


def test_an_invented_quote_is_never_repaired():
    invented = {"chunk_id": "c1", "clause_number": "3.1", "page": 2, "quote": "Les factures sont payables à 90 jours."}
    assert cited(invented, {"quote": None}, "texte") == [invented, {"quote": None}, "texte"]
    assert anchor(PROMPT, "pas de JSON") == "pas de JSON" and anchor(PROMPT, '{"citations": 3}') == '{"citations": 3}'


@pytest.fixture
def client():
    components_module.reset_components()
    yield TestClient(contract_app.app)
    components_module.reset_components()


def test_only_the_questions_use_the_second_model(client, monkeypatch, tmp_path):
    monkeypatch.setattr(contract_app, "reranker_path", lambda: tmp_path)
    found = contract_app.components()
    assert isinstance(found.pipeline.retriever, BilingualRetriever)
    assert isinstance(found.pipeline.retriever.inner, RerankingRetriever)
    assert found.analyzer.retriever is found.retriever and not isinstance(found.retriever, RerankingRetriever)
    llm = found.pipeline.llm
    again = contract_app.components().pipeline
    assert again.retriever is found.pipeline.retriever and again.llm is llm and llm.model_name == llm.llm.model_name


def test_warming_up_loads_the_second_model_once(client, monkeypatch, tmp_path):
    assert client.post("/prechauffer").json() == {"pret": True}  # sans second modèle non plus, rien ne casse
    loaded = []
    monkeypatch.setattr(contract_app, "reranker_path", lambda: tmp_path)
    monkeypatch.setattr(contract_app.Reranker, "scores", lambda self, question, texts: loaded.append(texts) or [0.5])
    assert client.post("/prechauffer").json() == {"pret": True} and loaded == [["prix"]]


def test_the_service_works_without_the_second_model(client):
    assert client.get("/ia").json()["reclassement"] is False
    c = contract_app.components()
    source = SampleSource(c.settings.SAMPLES_DIR, "contract_fr_001.txt")
    run_ingestion("CTR-FR-001", None, source, c.embedder, c.vector_store, c.fulltext_index, c.settings)
    answer = client.post("/contracts/CTR-FR-001/ask", json={"question": QUESTION}).json()
    assert answer["contract_id"] == "CTR-FR-001" and "citations" in answer


def test_position_route(client, pdf):
    send = lambda content: client.post(
        "/position", files={"file": ("c.pdf", content)}, data={"page": 2, "quote": "les factures sont payables"}
    )
    assert send(pdf).json()["zones"] and send(b"pas un pdf").status_code == 422


def test_the_two_services_ask_for_the_same_context(monkeypatch):
    from ia import same_context

    sent = {}

    def post(url, json, timeout):
        sent.update(json)
        return httpx.Response(200, json={"response": "{}"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(same_context.httpx, "post", post)
    llm = same_context.SameContext("http://127.0.0.1:11434", "qwen2.5:7b", settings=Settings())
    assert llm.generate("question", temperature=0, max_tokens=5) == "{}"
    assert sent["options"] == {"temperature": 0, "num_ctx": 8192, "num_predict": 5} and sent["format"] == "json"
    assert f'"num_ctx": {same_context.NUM_CTX}' in Path("ia/agent.py").read_text(encoding="utf-8")
