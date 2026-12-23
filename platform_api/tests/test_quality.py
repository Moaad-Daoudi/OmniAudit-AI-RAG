import json

from platform_api import quality


def test_measures_are_read_as_written(monkeypatch, tmp_path):
    monkeypatch.setattr(quality, "RESULTS", tmp_path)
    (tmp_path / "extraction_layout_fr.json").write_text('{"documents": 160}')
    (tmp_path / "search_modes.json").write_text("pas du JSON")
    model = {"model": "m", "date": "2026-12-22", "scores": {"questions": 47}}
    (tmp_path / "llm_m.json").write_text(json.dumps({**model, "rows": [{"id": "Q"}]}))
    (tmp_path / "llm_cassé.json").write_text("{}")
    (tmp_path / "agent.json").write_text('{"ecarts": 48, "details": {"agent": []}}')
    study = {
        "configurations": {
            "plateforme": {"modele": "m", "details": {"avec_controle": []}}
        }
    }
    (tmp_path / "agent_study.json").write_text(json.dumps(study))
    asked = {"questions": 80, "configurations": {"plateforme": {"details": [{}]}}}
    (tmp_path / "assistant.json").write_text(json.dumps(asked))
    result = quality.quality(user=None)
    assert result["agent"] == {"ecarts": 48}
    assert result["etude_agent"] == {"configurations": {"plateforme": {"modele": "m"}}}
    assert result["assistant"] == {
        "questions": 80,
        "configurations": {"plateforme": {}},
    }
    assert result["lecture"] == {"documents": 160}
    assert result["recherche"] is None and result["entrainement"] is None
    assert result["reponses"] == [model]


def test_the_measures_of_the_repository_are_complete():
    result = quality.quality(user=None)
    missing = {name for name, measure in result.items() if not measure}
    assert missing <= {
        "etude_agent",
        "assistant",
        "assistant_avant",
        "agent_verifie",
        "agent_verifie_avant",
        "recherche_traduite",
    }  # l'étude se lance à part, voir docs/agent.md
    assert {"rules", "both", "recall_gain_pct"} <= result["lecture"].keys()
    assert set(result["agent"]["scores"]) == {"etapes_fixes", "agent"}
    assert set(result["recherche"]["modes"]) == {"vector", "keyword", "hybrid"}
