"""La mémoire des décisions : précédents semblables, droits, accord entre l'audit et les personnes."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_api.memoire import likeness, traits
from platform_api.models import Decision, Dossier, Report, Statut, User
from platform_api.tests.test_workflow import api  # noqa: F401


def finding(kind, status=None, line=None):
    analysis = {"status": status} if status else None
    return {"type": kind, "line_reference": line, "contract_analysis": analysis}


PRICE = finding("price_variance", "contradicted_by_clause", "ROUL-6204")


@pytest.fixture
def case(seeded):
    """Écrit un dossier audité, avec ou sans décision, et rend son identifiant."""

    def make(findings, decision=None, statut=Statut.NON_JUSTIFIE, **given):
        with Session(seeded) as db, db.begin():
            people = {u.role.value: u.id for u in db.scalars(select(User))}
            values = {
                "fournisseur": "Atlas",
                "contrat": "CTR-1",
                "affectation_id": people["approbateur"],
                **given,
            }
            d = Dossier(auteur_id=people["analyste"], statut=statut, **values)
            db.add(d)
            db.flush()
            raw = {"functional_status": statut, "findings": findings}
            db.add(
                Report(
                    dossier_id=d.id,
                    version=1,
                    rapport=raw,
                    rules_version="v1",
                    model="m",
                )
            )
            db.flush()
            if decision:
                db.add(
                    Decision(
                        dossier_id=d.id,
                        report_version=1,
                        user_id=people["approbateur"],
                        decision=decision,
                        motif="Avoir demandé.",
                        idempotency_key=d.id,
                    )
                )
            return d.id

    return make


def test_un_dossier_semblable_est_retrouve_avec_ses_raisons(api, case):  # noqa: F811
    mine = case([PRICE])
    near = case([PRICE], "rejeter")
    same_kind = case([PRICE], "rejeter", contrat="CTR-9", fournisseur="Cèdre")
    case([finding("late_delivery")], "approuver")  # même contrat, autre écart
    case([PRICE])  # semblable, mais personne n'a décidé
    found = api(f"dossiers/{mine}/precedents")
    assert found["examines"] == 3
    assert [p["dossier_id"] for p in found["precedents"]] == [near, same_kind]
    assert found["precedents"][0]["points_communs"] == [
        "même contrat CTR-1",
        "hausse de prix, non admis par le contrat",
        "même référence ROUL-6204",
    ]
    assert found["precedents"][0]["motif"] == "Avoir demandé."


def test_le_dossier_lui_meme_et_ceux_des_autres_ne_sont_pas_montres(api, case):  # noqa: F811
    mine = case([PRICE], "rejeter")
    case([PRICE], "rejeter", affectation_id=None)
    found = api(f"dossiers/{mine}/precedents", role="approbateur")
    assert found == {"examines": 0, "precedents": []}
    assert len(api(f"dossiers/{mine}/precedents")["precedents"]) == 1
    api("dossiers/inconnu/precedents", expected=404)


def test_accord_entre_l_audit_et_les_personnes(api, case):  # noqa: F811
    assert api("qualite/accord")["decisions"] == 0
    case([PRICE], "rejeter")
    case([PRICE], "demander_verification")
    case([], "approuver", Statut.CONFORME)
    against = case([PRICE], "approuver")
    case([PRICE], "approuver", Statut.VERIFIER)  # l'audit n'a rien suggéré
    found = api("qualite/accord")
    assert (found["decisions"], found["comparables"], found["suivies"]) == (5, 4, 3)
    assert [x["dossier_id"] for x in found["contraires"]] == [against]
    assert found["contraires"][0]["statut"] == Statut.NON_JUSTIFIE


def test_le_fournisseur_seul_ne_fait_pas_un_precedent():
    a, b = (Dossier(fournisseur="Atlas", contrat=c) for c in ("CTR-1", "CTR-2"))
    late, price = (
        traits({"findings": [finding("late_delivery")]}),
        traits({"findings": [PRICE]}),
    )
    assert likeness(a, late, b, price) == (0, [])
    assert traits({}) == {"types": set(), "lectures": set(), "references": set()}
    # Même nature d'écart, sans analyse du contrat : le fournisseur commun reste cité.
    assert likeness(a, late, b, late) == (
        3,
        ["même fournisseur", "retard de livraison"],
    )
