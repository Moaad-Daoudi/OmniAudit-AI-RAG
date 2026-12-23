"""Parcours synchrone du dossier et conservation des preuves."""

import hashlib
import os
import time
from datetime import UTC, timedelta
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError

from . import services as svc
from .models import (
    AuditLog,
    Decision,
    Document,
    Dossier,
    Report,
    Role,
    Statut,
    User,
    utcnow,
)
from .security import Current, Database, dossiers_visibles, refuse

router = APIRouter(prefix="/api/v1")


class Creation(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    fournisseur: str = Field(min_length=1, max_length=200)
    contrat: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    affectation_id: str | None = None


def access(db, user, uid, lock=False):
    q = select(Dossier).where(Dossier.id == uid, dossiers_visibles(user))
    if lock and db.get_bind().dialect.name == "postgresql":
        # Un audit peut durer deux minutes : un second clic reçoit une réponse claire au lieu d'attendre.
        db.execute(text("SET LOCAL lock_timeout = '3s'"))
    d = db.scalar(q.with_for_update() if lock else q)
    if not d:
        raise refuse(404, "introuvable", "Dossier inaccessible.")
    return d


def writer(user: Current):
    if user.role not in (Role.ANALYSTE, Role.ADMIN):
        raise refuse(403, "interdit", "Droits de traitement requis.")
    return user


Writer = Annotated[User, Depends(writer)]


def latest(db, d, version=None):
    q = select(Report).where(Report.dossier_id == d.id)
    if version is not None:
        q = q.where(Report.version == version)
    return db.scalar(q.order_by(Report.version.desc()).limit(1))


def documents(db, d):
    return grouped(db, [d.id]).get(d.id, {})


def grouped(db, ids):
    """Pièces courantes de plusieurs dossiers en une seule requête : {dossier: {type: pièce}}."""
    q = (
        select(Document)
        .where(Document.dossier_id.in_(ids))
        .order_by(Document.created_at)
    )
    found = {}
    for doc in db.scalars(q):
        found.setdefault(doc.dossier_id, {})[doc.type_document] = doc
    return found


def last_reports(db, ids):
    """Dernier rapport de chaque dossier, en une seule requête."""
    last = (
        select(Report.dossier_id, func.max(Report.version).label("version"))
        .where(Report.dossier_id.in_(ids))
        .group_by(Report.dossier_id)
        .subquery()
    )
    q = select(Report).join(
        last,
        (Report.dossier_id == last.c.dossier_id) & (Report.version == last.c.version),
    )
    return {r.dossier_id: r for r in db.scalars(q)}


def tick(d):
    """Ordonner aussi les imports successifs dans le même tic d'horloge Windows."""
    previous = d.updated_at
    if previous.tzinfo is None:
        previous = previous.replace(tzinfo=UTC)
    d.updated_at = max(utcnow(), previous + timedelta(microseconds=1))
    return d.updated_at


def event(db, user, d, action, target, details=None, report=None):
    db.add(
        AuditLog(
            created_at=tick(d),
            user_id=user.id,
            dossier_id=d.id,
            action=action,
            cible=target,
            details=details or {},
            rules_version=report.rules_version if report else None,
            model=report.model if report else None,
        )
    )


def failure(db, user, d, message):
    d.statut = Statut.ERREUR
    event(db, user, d, "erreur", d.id, {"message": message})
    db.commit()
    raise refuse(502, "traitement", message)


@router.post("/dossiers", status_code=201)
def create(body: Creation, user: Writer, db: Database):
    if body.affectation_id:
        reviewer = db.scalar(
            select(User).where(
                or_(
                    User.id == body.affectation_id,
                    User.email == body.affectation_id.lower(),
                )
            )
        )
    else:
        reviewers = db.scalars(
            select(User).where(User.active, User.role == Role.APPROBATEUR).limit(2)
        ).all()
        reviewer = reviewers[0] if len(reviewers) == 1 else None
    if not reviewer or not reviewer.active or reviewer.role != Role.APPROBATEUR:
        raise refuse(422, "affectation", "Indiquer un approbateur actif.")
    d = Dossier(
        fournisseur=body.fournisseur,
        contrat=body.contrat,
        auteur_id=user.id,
        affectation_id=reviewer.id,
    )
    db.add(d)
    db.flush()
    event(db, user, d, "creation", d.id, {"affectation_id": reviewer.id})
    db.commit()
    return {"id": d.id, "statut": d.statut}


def storage():
    return Path(
        os.getenv("PLATFORM_STORAGE_DIR") or Path(__file__).parent / "storage"
    ).resolve()


def imported(db, doc):
    return db.scalar(
        select(AuditLog).where(AuditLog.cible == doc.id, AuditLog.action == "import")
    )


def reason(db, doc):
    log = imported(db, doc)
    return log.details.get("message") if log else "Import non confirmé."


def check_contract(db, reference, digest):
    """Le RAG remplace tout l'index d'une référence à chaque ingestion."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(
            select(func.pg_advisory_xact_lock(func.hashtext("platform:" + reference)))
        )
    others = db.scalars(
        select(Document)
        .join(Dossier)
        .where(
            Dossier.contrat == reference,
            Document.type_document == "contract",
            Document.sha256 != digest,
        )
    )
    if any(not reason(db, doc) for doc in others):
        raise refuse(
            409,
            "contrat_existant",
            "Cette référence est déjà liée à un autre PDF. Utiliser une référence distincte.",
        )


@router.post("/dossiers/{uid}/documents", status_code=201)
def upload(
    uid: str,
    user: Writer,
    db: Database,
    file: UploadFile,
    type_document: Annotated[
        Literal["invoice", "purchase_order", "goods_received_note", "contract"], Form()
    ],
):
    d = access(db, user, uid, True)
    data = file.file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024 or not data.startswith(b"%PDF-"):
        raise refuse(422, "pdf", "PDF requis, 20 Mio maximum.")
    ident = str(uuid4())
    sha = hashlib.sha256(data).hexdigest()
    path = storage() / (ident + ".pdf")
    message = source = None
    try:
        started = time.perf_counter()
        extraction = svc.extract(data, ident)
        duration = round((time.perf_counter() - started) * 1000)
        if type_document == "contract":
            if d.contrat:
                check_contract(db, d.contrat, sha)
            source = svc.ingest(d.contrat, data, sha)
            if not source:
                message = "Contrat sans référence connue ou PDF différent de l’échantillon, MinIO indisponible."
        elif extraction["document_type"] != type_document or not extraction.get(
            "document"
        ):
            message = "Pièce inconnue ou incompatible avec le type déclaré."
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except (svc.Failure, OSError) as exc:
        failure(
            db,
            user,
            d,
            str(exc)
            if isinstance(exc, svc.Failure)
            else "Stockage local indisponible.",
        )
    doc = Document(
        created_at=tick(d),
        id=ident,
        dossier_id=uid,
        type_document=type_document,
        nom=Path(file.filename or "piece.pdf").name,
        sha256=sha,
        chemin=path.name,
        document_id=extraction["document_id"],
        extraction=extraction,
    )
    db.add(doc)
    event(
        db,
        user,
        d,
        "import",
        ident,
        {
            "type": type_document,
            "source": source,
            "message": message,
            "duree_ms": duration,
        },
    )
    try:
        d.statut = (
            Statut.VERIFIER
            if any(reason(db, x) for x in documents(db, d).values())
            else Statut.TRAITER
        )
        db.commit()
    except SQLAlchemyError:
        path.unlink(missing_ok=True)
        raise
    return {
        "id": ident,
        "traitement_id": ident,
        "statut": d.statut,
        "message": message,
        "source": source,
    }


def piece(db, user, uid):
    doc = db.get(Document, uid)
    if not doc:
        raise refuse(404, "introuvable", "Pièce inaccessible.")
    access(db, user, doc.dossier_id)
    return doc


@router.get("/documents/{uid}/extraction")
def extraction(uid: str, user: Current, db: Database):
    return piece(db, user, uid).extraction


def original(db, user, doc):
    """Chemin du PDF déposé, après contrôle de son empreinte."""
    path = (storage() / doc.chemin).resolve()
    if (
        path.parent != storage()
        or not path.is_file()
        or hashlib.sha256(path.read_bytes()).hexdigest() != doc.sha256
    ):
        failure(
            db,
            user,
            access(db, user, doc.dossier_id, True),
            "Original absent ou altéré.",
        )
    return path


@router.get("/documents/{uid}/pdf")
def pdf(uid: str, user: Current, db: Database):
    return FileResponse(
        original(db, user, piece(db, user, uid)),
        media_type="application/pdf",
        headers={"Cache-Control": "private, no-store", "Content-Disposition": "inline"},
    )


@router.get("/documents/{uid}/pages/{number}")
def page_image(uid: str, number: int, user: Current, db: Database):
    path = original(db, user, piece(db, user, uid))
    try:
        image = svc.page_image(path.read_bytes(), number) if number > 0 else None
    except svc.Failure as exc:
        raise refuse(503, "service_indisponible", str(exc)) from None
    if image is None:
        raise refuse(404, "introuvable", "Page absente de la pièce.")
    return Response(
        image, media_type="image/png", headers={"Cache-Control": "private, no-store"}
    )


def old_invoices(db, d, limit=200):
    """Factures du même fournisseur dans les autres dossiers : doublons et anciens prix.

    Un dossier rejeté n'est pas compté : sa facture peut être renvoyée corrigée.
    """
    refused = select(Decision.dossier_id).where(Decision.decision == "rejeter")
    q = (
        select(Document)
        .join(Dossier, Dossier.id == Document.dossier_id)
        .where(
            Dossier.fournisseur == d.fournisseur,
            Dossier.id != d.id,
            Dossier.id.not_in(refused),
            Document.type_document == "invoice",
        )
        .order_by(Document.created_at.desc())
        .limit(limit)
    )
    # Une facture remplacée reste en base : seule la dernière de chaque dossier compte.
    last = {}
    for doc in db.scalars(q):
        last.setdefault(doc.dossier_id, doc)
    return [doc.extraction for doc in last.values() if doc.extraction]


@router.post("/dossiers/{uid}/rapprochements")
def audit(uid: str, user: Writer, db: Database):
    d = access(db, user, uid, True)
    docs = documents(db, d)
    warnings = [msg for doc in docs.values() if (msg := reason(db, doc))]
    warnings.extend("Pièce absente : " + t for t in svc.TYPES if t not in docs)
    if warnings:
        d.statut = Statut.VERIFIER
        event(db, user, d, "verification", uid, {"avertissements": warnings})
        db.commit()
        return {"id": None, "statut": d.statut, "avertissements": warnings}
    try:
        raw = svc.reconcile(uid, docs, old_invoices(db, d), d.contrat)
        if not raw or raw["dossier_id"] != uid or not isinstance(raw["findings"], list):
            raise ValueError
        status = Statut(raw["functional_status"])
        metadata = raw["metadata"]
        rules = metadata["rules_version"]
        model = metadata["tolerance_config"].get("model_info") or "non communiqué"
        if status == Statut.ERREUR or any(
            step.get("status") == "error" for step in raw.get("trace", [])
        ):
            raise svc.Failure("Le rapprochement a signalé une erreur de traitement.")
    except svc.Failure as exc:
        failure(db, user, d, str(exc))
    except (ValueError, KeyError, TypeError, AttributeError):
        failure(db, user, d, "Rapport de rapprochement invalide.")
    previous = latest(db, d)
    r = Report(
        created_at=tick(d),
        dossier_id=uid,
        rapport=raw,
        version=previous.version + 1 if previous else 1,
        rules_version=rules,
        model=model,
    )
    db.add(r)
    db.flush()
    if raw.get("contract_id") != d.contrat:
        status = Statut.VERIFIER
        warnings.append("Contrat du rapprochement différent du contrat importé.")
    d.statut = status
    event(
        db,
        user,
        d,
        "rapprochement",
        r.id,
        {
            "version": r.version,
            "documents": {k: v.id for k, v in docs.items()},
            "avertissements": warnings,
        },
        r,
    )
    db.commit()
    return {
        "id": r.id,
        "version": r.version,
        "statut": status,
        "avertissements": warnings,
    }


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: str
    field_path: str = Field(pattern=r"^[a-zA-Z0-9_.]+$", max_length=200)
    ancienne: str | int | bool | None
    nouvelle: str | int | bool | None


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    decision: Literal["approuver", "rejeter", "demander_verification"]
    motif: str = Field(min_length=1, max_length=4000)
    version: int = Field(gt=0)
    idempotency_key: str = Field(min_length=1, max_length=128)
    corrections: list[Correction] = Field(default_factory=list, max_length=100)


def check_corrections(body, docs):
    seen = set()
    for c in body.corrections:
        key = (c.document_id, c.field_path)
        try:
            node = docs[c.document_id].extraction["document"]
            for part in c.field_path.split("."):
                node = (
                    node[int(part)]
                    if isinstance(node, list) and part.isdigit()
                    else node[part]
                )
            if key in seen or node["value"] != c.ancienne or c.ancienne == c.nouvelle:
                raise ValueError
        except (ValueError, KeyError, IndexError, TypeError):
            raise refuse(
                409, "correction", "Champ ou ancienne valeur incompatible."
            ) from None
        seen.add(key)


@router.post("/dossiers/{uid}/decisions")
def decide(uid: str, body: Review, user: Current, db: Database):
    if user.role != Role.APPROBATEUR:
        raise refuse(403, "interdit", "Approbateur requis.")
    d = access(db, user, uid, True)
    existing = db.scalar(
        select(Decision).where(
            Decision.dossier_id == uid, Decision.idempotency_key == body.idempotency_key
        )
    )
    values = body.model_dump(exclude={"version"})
    if existing:
        if (
            existing.user_id != user.id
            or existing.report_version != body.version
            or any(getattr(existing, k) != v for k, v in values.items())
        ):
            raise refuse(409, "doublon", "Clé déjà utilisée.")
        return {"id": existing.id}
    report = latest(db, d)
    docs = documents(db, d)
    if (
        not report
        or body.version != report.version
        or d.statut == Statut.ERREUR
        or any(x.created_at > report.created_at for x in docs.values())
    ):
        raise refuse(409, "version", "Rapport absent ou obsolète.")
    check_corrections(body, {x.id: x for x in docs.values()})
    decision = Decision(
        created_at=tick(d),
        dossier_id=uid,
        user_id=user.id,
        report_version=body.version,
        **values,
    )
    db.add(decision)
    db.flush()
    event(
        db,
        user,
        d,
        "decision",
        decision.id,
        {
            "decision": body.decision,
            "version": body.version,
            "champs": [c.field_path for c in body.corrections],
        },
        report,
    )
    db.commit()
    return {"id": decision.id}
