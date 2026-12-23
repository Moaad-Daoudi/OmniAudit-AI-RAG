"""Consultation des dossiers autorisés, journal et exports."""

import csv
import io
import json
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, or_, select

from . import services as svc
from .models import AuditLog, Decision, Dossier, Report, Role, Statut, User
from .security import Current, Database, dossiers_visibles, refuse
from .workflow import (
    access,
    documents,
    grouped,
    imported,
    last_reports,
    latest,
    reason,
)

router = APIRouter(prefix="/api/v1")
Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]


def page_of(items, page, size):
    return {
        "items": items[(page - 1) * size : page * size],
        "page": page,
        "page_size": size,
        "total": len(items),
    }


def period(q, col, debut, fin):
    if debut:
        q = q.where(col >= datetime.combine(debut, time.min, UTC))
    if fin and fin < date.max:
        q = q.where(col < datetime.combine(fin + timedelta(days=1), time.min, UTC))
    return q


def fields(obj):
    if isinstance(obj, dict):
        if "value" in obj and "status" in obj:
            yield obj["status"]
        else:
            for v in obj.values():
                yield from fields(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from fields(v)


def summary(d, docs, report):
    inv = (
        (docs["invoice"].extraction.get("document") or {}) if "invoice" in docs else {}
    )
    amount = ((inv.get("totals") or {}).get("total_excl_tax") or {}).get("value")
    statuses = [s for x in docs.values() for s in fields(x.extraction)]
    stale = bool(
        report and any(x.created_at > report.created_at for x in docs.values())
    )
    raw = report.rapport if report and not stale else {}
    penalties = [
        Decimal(p["computed_penalty_percent"])
        for p in raw.get("contract_penalties", {}).values()
        if p.get("computed_penalty_percent")
    ]
    types = [f.get("type") for f in raw.get("findings", [])]
    return {
        "id": d.id,
        "supplier": d.fournisseur,
        "date": d.created_at.date(),
        "status": d.statut,
        "risk": raw.get("risk_level"),
        "amount": int(Decimal(amount) * 100) if amount is not None else None,
        "devise": (inv.get("currency") or {}).get("value"),
        "penalty": int(max(penalties) * 100) if penalties else None,
        "fields": len(statuses),
        "uncertain": sum(s != "ok" for s in statuses),
        "types": [
            types.count("price_variance"),
            sum(t.startswith("quantity") for t in types if t),
            types.count("late_delivery"),
        ],
        "simulated": False,
        "affectation_id": d.affectation_id,
        "contrat": d.contrat,
        "version": report.version if report else 0,
        "obsolete": stale,
        "pieces": sorted(docs),
    }


def summaries(db, dossiers):
    """Trois requêtes en tout, quel que soit le nombre de dossiers."""
    ids = [d.id for d in dossiers]
    docs, reports = grouped(db, ids), last_reports(db, ids)
    return [summary(d, docs.get(d.id, {}), reports.get(d.id)) for d in dossiers]


@router.get("/dossiers")
def listing(
    user: Current,
    db: Database,
    page: Page = 1,
    page_size: Size = 20,
    debut: date | None = None,
    fin: date | None = None,
    statut: Statut | None = None,
    fournisseur: str | None = None,
    risque: str | None = None,
    origine: Literal["sim", "import"] | None = None,
):
    q = period(
        select(Dossier).where(dossiers_visibles(user)), Dossier.created_at, debut, fin
    )
    if statut:
        q = q.where(Dossier.statut == statut)
    if fournisseur:
        q = q.where(Dossier.fournisseur.icontains(fournisseur, autoescape=True))
    rows = (
        []
        if origine == "sim"
        else summaries(db, db.scalars(q.order_by(Dossier.created_at.desc())).all())
    )
    return page_of(
        [r for r in rows if not risque or r["risk"] == risque], page, page_size
    )


@router.get("/dossiers/{uid}")
def detail(uid: str, user: Current, db: Database):
    d = access(db, user, uid)
    return {
        **summaries(db, [d])[0],
        "fournisseur": d.fournisseur,
        "statut": d.statut,
        "auteur_id": d.auteur_id,
        "documents": [
            {"id": x.id, "type": x.type_document, "nom": x.nom, "sha256": x.sha256}
            for x in documents(db, d).values()
        ],
    }


# Les alertes qui portent sur une valeur sont comptées et montrées à leur place dans la lecture.
# Celles-ci portent sur la pièce entière : elles restent des avertissements.
WHOLE_PIECE = {
    "no_lines": "aucune ligne d’article n’a été lue. Vérifiez le PDF.",
    "low_type_confidence": "le type de la pièce est peu sûr. Vérifiez que c’est le bon PDF.",
}


def reading(db, doc):
    """Bilan de lecture d'une pièce : ce qui est lu, ce qui reste à vérifier, en combien de temps."""
    statuses = list(fields(doc.extraction.get("document")))
    log = imported(db, doc)
    return {
        "id": doc.id,
        "lues": statuses.count("ok"),
        "a_verifier": statuses.count("uncertain") + statuses.count("invalid"),
        "duree_ms": log.details.get("duree_ms") if log else None,
    }


@router.get("/dossiers/{uid}/statut")
def status(uid: str, user: Current, db: Database):
    d = access(db, user, uid)
    docs = documents(db, d)
    log = db.scalar(
        select(AuditLog)
        .where(
            AuditLog.dossier_id == uid,
            AuditLog.action.not_in(("decision", "assistant")),
        )
        .order_by(AuditLog.created_at.desc())
        .limit(1)
    )
    info = log.details if log else {}
    warnings = [msg for doc in docs.values() if (msg := reason(db, doc))]
    warnings += [
        f"{doc.nom} : {WHOLE_PIECE[i['code']]}"
        for doc in docs.values()
        for i in doc.extraction["issues"]
        if i["code"] in WHOLE_PIECE
    ]
    return {
        "statut": d.statut,
        "avancement": {
            "pieces": len(docs),
            "attendues": 4,
            "etape": log.action if log else None,
        },
        "lecture": [reading(db, doc) for doc in docs.values()],
        "avertissements": list(
            dict.fromkeys(warnings + info.get("avertissements", []))
        ),
        "erreur": info.get("message") if d.statut == Statut.ERREUR else None,
    }


@router.get("/dossiers/{uid}/historique")
def history(uid: str, user: Current, db: Database):
    access(db, user, uid)
    return {
        "rapports": [
            {
                "id": r.id,
                "version": r.version,
                "date": r.created_at,
                "regles": r.rules_version,
                "modele": r.model,
            }
            for r in db.scalars(
                select(Report).where(Report.dossier_id == uid).order_by(Report.version)
            )
        ],
        "decisions": list(
            db.scalars(
                select(Decision)
                .where(Decision.dossier_id == uid)
                .order_by(Decision.created_at)
            )
        ),
    }


def get_report(db, user, uid, version):
    r = latest(db, access(db, user, uid), version)
    if not r:
        raise refuse(404, "rapport_absent", "Rapport introuvable.")
    return r


@router.get("/dossiers/{uid}/rapport")
def report(uid: str, user: Current, db: Database, version: int | None = None):
    return get_report(db, user, uid, version).rapport


def safe_cell(value):
    text = (
        json.dumps(value, ensure_ascii=False)
        if isinstance(value, (dict, list))
        else str(value)
    )
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


@router.get("/dossiers/{uid}/export")
def export(
    uid: str,
    user: Current,
    db: Database,
    format: Literal["json", "csv"] = "json",
    version: int | None = None,
):
    r = get_report(db, user, uid, version)
    headers = {"Content-Disposition": f'attachment; filename="rapport-{r.id}.{format}"'}
    if format == "json":
        from fastapi.responses import JSONResponse

        return JSONResponse(r.rapport, headers=headers)
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    keys = [
        "discrepancy_id",
        "type",
        "severity",
        "rule_applied",
        "explanation",
        "deltas",
        "contract_analysis",
    ]
    writer.writerow(["dossier", "version", "statut", "regles", "modele", *keys])
    for f in r.rapport["findings"] or [{}]:
        writer.writerow(
            map(
                safe_cell,
                [
                    uid,
                    r.version,
                    r.rapport["functional_status"],
                    r.rules_version,
                    r.model,
                    *[f.get(k, "") for k in keys],
                ],
            )
        )
    # Sans cette marque, Excel en français affiche mal les accents.
    return Response(
        "\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers=headers
    )


@router.get("/journal")
def journal(
    user: Current,
    db: Database,
    page: Page = 1,
    page_size: Size = 20,
    dossier_id: str | None = None,
    categorie: str | None = None,
    acteur: str | None = None,
    debut: date | None = None,
    fin: date | None = None,
):
    """``dossier_id`` accepte aussi un nom de fournisseur, ``acteur`` une adresse, même incomplets."""
    q = period(
        select(AuditLog, Dossier.fournisseur, Dossier.contrat, User.email)
        .outerjoin(Dossier, Dossier.id == AuditLog.dossier_id)
        .outerjoin(User, User.id == AuditLog.user_id),
        AuditLog.created_at,
        debut,
        fin,
    )
    if user.role != Role.ADMIN:
        q = q.where(
            AuditLog.dossier_id.in_(select(Dossier.id).where(dossiers_visibles(user)))
        )
    if categorie:
        q = q.where(AuditLog.action == categorie)
    for uid, name, value in [
        (AuditLog.dossier_id, Dossier.fournisseur, dossier_id),
        (AuditLog.user_id, User.email, acteur),
    ]:
        if value:
            q = q.where(or_(uid == value, name.icontains(value, autoescape=True)))
    total = db.scalar(
        select(func.count()).select_from(q.with_only_columns(AuditLog.id).subquery())
    )
    rows = db.execute(
        q.order_by(AuditLog.created_at.desc(), AuditLog.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [
        {
            **{c.key: getattr(line, c.key) for c in AuditLog.__table__.columns},
            "fournisseur": supplier,
            "contrat": contract,
            "personne": email,
        }
        for line, supplier, contract, email in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/fournisseurs")
def suppliers(user: Current, db: Database):
    return [
        {"fournisseur": f, "contrat": c}
        for f, c in db.execute(
            select(Dossier.fournisseur, Dossier.contrat)
            .where(dossiers_visibles(user))
            .distinct()
        )
    ]


@router.get("/contrats/{contract}")
def contract_details(
    contract: str, user: Current, db: Database, dossier_id: str | None = None
):
    q = select(Dossier).where(dossiers_visibles(user), Dossier.contrat == contract)
    if dossier_id:
        q = q.where(Dossier.id == dossier_id)
    d = db.scalar(q.order_by(Dossier.created_at.desc()).limit(1))
    doc = documents(db, d).get("contract") if d else None
    if not doc or reason(db, doc):
        raise refuse(404, "contrat_absent", "Contrat indexé introuvable.")
    try:
        clauses = svc.clauses(contract)
    except svc.Failure as exc:
        # Consulter un contrat ne change jamais l'état du dossier.
        raise refuse(502, "service_indisponible", str(exc)) from None
    r = latest(db, d)
    raw = (
        r.rapport
        if r
        and r.created_at >= doc.created_at
        and r.rapport.get("contract_id") == contract
        else {}
    )
    return {
        "id": contract,
        "document_id": doc.id,
        "version": doc.sha256,
        "clauses": clauses,
        "regles": raw.get("contract_penalties", {}),
        "tolerances": [
            f["contract_analysis"]["extracted_parameters"]
            for f in raw.get("findings", [])
            if f.get("contract_analysis")
            and f["contract_analysis"].get("extracted_parameters")
        ],
    }
