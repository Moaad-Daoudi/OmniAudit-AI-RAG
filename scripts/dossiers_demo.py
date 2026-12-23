"""Remplit la plateforme de douze dossiers fictifs, faits pour montrer chaque situation.

    python scripts/dossiers_demo.py              # crée les PDF, les importe et lance les contrôles
    python scripts/dossiers_demo.py --pdf        # crée seulement les PDF, pour les importer à la main

Fournisseurs, contrats et prix se correspondent. Les PDF vont dans ``data/dossiers_demo``.
La plateforme ne reçoit que les PDF : ce qu'elle affiche vient de sa lecture et de ses contrôles.
Relancer la commande reprend où elle s'est arrêtée : les dossiers déjà créés sont passés.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from doc_service.tools.make_samples import ClassicDoc, Line, Party, _date_ref, _text_ref, render_classic, scan

SORTIE = RACINE / "data" / "dossiers_demo"
CONTRATS = RACINE / "rag_service" / "data" / "samples" / "pdf"
TANJA = Party("Tanja Agro SA", "002145890000042", "Zone Franche Logistique, Lot 18, 90000 Tanger")
NORDIA = Party("Nordia Industrie SARL", "009988776000043", "3 avenue Hassan II, 90000 Tanger")
HARBOR = Party("Harbor Assembly Inc.", "009911002200033", "12 quai du Port, 90000 Tanger")

# contrat : (fichier, fournisseur, acheteur, devise, jours de paiement, articles)
FOURNISSEURS = {
    "CTR-FR-001": (
        "contract_fr_001.pdf",
        Party("Atlas Composants SA", "001122334000056", "14 rue Ibn Batouta, 20250 Casablanca"),
        NORDIA,
        "EUR",
        45,
        [
            ("ROUL-6204", "Roulement à billes 6204", "200", "11.90"),
            ("JOINT-T40", "Joint torique 40 mm", "100", "2.35"),
            ("VIS-M8-30", "Vis tête hexagonale M8x30", "500", "0.42"),
        ],
    ),
    "CTR-MA-001": (
        "contract_ma_001.pdf",
        Party("Argan Services SARL", "000252406843088", "3 avenue Moulay Youssef, 10000 Rabat"),
        TANJA,
        "MAD",
        45,
        [
            ("GANT-NIT", "Gants nitrile, boîte de 100", "120", "68.00"),
            ("CASQ-EN397", "Casque de chantier EN 397", "40", "95.00"),
            ("FILT-HYD", "Filtre hydraulique 10 microns", "25", "310.00"),
        ],
    ),
    "CTR-MA-002": (
        "contract_ma_002.pdf",
        Party("Nord Équipement SA", "000899260526324", "Zone industrielle Gzenaya, lot 52, 90100 Tanger"),
        TANJA,
        "MAD",
        30,
        [
            ("PAL-EUR", "Palette bois 800 x 1200", "150", "85.00"),
            ("FILM-23", "Film étirable 23 microns", "90", "42.50"),
        ],
    ),
    "CTR-MA-003": (
        "contract_ma_003.pdf",
        Party("Médina Papeterie SARL", "000540804513433", "7 place du 9 Avril, 93000 Tétouan"),
        TANJA,
        "MAD",
        45,
        [
            ("PAP-A4-80", "Papier A4 80 g, ramette", "160", "46.00"),
            ("CLAS-LEV", "Classeur à levier dos 80 mm", "60", "28.50"),
        ],
    ),
    "CTR-MA-004": (
        "contract_ma_004.pdf",
        Party("Kasbah Informatique SA", "000187419360019", "112 boulevard Zerktouni, 20000 Casablanca"),
        TANJA,
        "MAD",
        30,
        [
            ("ECR-24", "Écran 24 pouces Full HD", "12", "1450.00"),
            ("CLAV-FR", "Clavier filaire AZERTY", "30", "120.00"),
        ],
    ),
    "CTR-MA-005": (
        "contract_ma_005.pdf",
        Party("Cèdre Logistique SARL", "000113343459516", "Parc d'activités Ouled Saleh, lot 9, 27182 Bouskoura"),
        TANJA,
        "MAD",
        60,
        [
            ("CART-60", "Carton double cannelure 60 x 40", "800", "7.20"),
            ("ADH-50", "Ruban adhésif 50 mm", "200", "9.50"),
        ],
    ),
    "CTR-EN-001": (
        "contract_en_001.pdf",
        Party("Brightfield Parts Ltd", "008877665500011", "27 rue de la Liberté, 90000 Tanger"),
        HARBOR,
        "EUR",
        60,
        [
            ("CON-M12", "Connecteur M12 5 broches", "400", "6.80"),
            ("CAP-IND", "Capteur inductif 8 mm", "50", "34.00"),
        ],
    ),
}


@dataclass
class Dossier:
    """Une commande, puis ce qui change à la réception et sur la facture."""

    numero: int
    contrat: str
    commande: date
    situation: str
    retard: int = 0  # jours après la date prévue ; négatif : en avance
    recu: dict[str, str] = field(default_factory=dict)  # référence -> quantité reçue
    facture: dict[str, tuple[str, str]] = field(default_factory=dict)  # référence -> (quantité, prix)
    scan: bool = False
    sans_reception: bool = False


DOSSIERS = [
    Dossier(1, "CTR-FR-001", date(2026, 9, 7), "tout concorde", retard=-1),
    Dossier(2, "CTR-FR-001", date(2026, 10, 5), "livraison en retard de 3 jours", retard=3),
    Dossier(
        3, "CTR-FR-001", date(2026, 11, 2), "hausse de prix sous le plafond", facture={"ROUL-6204": ("200", "12.10")}
    ),
    Dossier(
        4,
        "CTR-FR-001",
        date(2026, 11, 9),
        "prix, quantité et retard",
        retard=5,
        facture={"ROUL-6204": ("200", "12.50"), "JOINT-T40": ("110", "2.35")},
    ),
    Dossier(5, "CTR-MA-001", date(2026, 10, 12), "tout concorde, pièces scannées", scan=True),
    Dossier(6, "CTR-MA-001", date(2026, 11, 16), "livraison en retard de 6 jours", retard=6),
    Dossier(
        7,
        "CTR-MA-002",
        date(2026, 11, 18),
        "facturé plus que reçu",
        recu={"PAL-EUR": "140"},
        facture={"PAL-EUR": ("150", "85.00")},
    ),
    Dossier(8, "CTR-MA-003", date(2026, 11, 20), "tout concorde", retard=-2),
    Dossier(9, "CTR-MA-004", date(2026, 11, 23), "hausse de prix de 8 %", facture={"ECR-24": ("12", "1566.00")}),
    Dossier(10, "CTR-MA-005", date(2026, 11, 25), "retard, contrat sans pénalité", retard=4),
    Dossier(
        11,
        "CTR-EN-001",
        date(2026, 11, 26),
        "hausse de prix sous le plafond, contrat en anglais",
        facture={"CON-M12": ("400", "6.95")},
    ),
    Dossier(12, "CTR-MA-003", date(2026, 12, 10), "bon de réception pas encore reçu", sans_reception=True),
]


def lignes(articles, quantites=None, facture=None) -> list[Line]:
    resultat = []
    for reference, nom, quantite, prix in articles:
        quantite = (quantites or {}).get(reference, quantite)
        quantite, prix = (facture or {}).get(reference, (quantite, prix))
        resultat.append(Line(reference, nom, Decimal(quantite), "unité", Decimal(prix), Decimal(20)))
    return resultat


def pieces(d: Dossier) -> dict[str, bytes]:
    fichier, fournisseur, acheteur, devise, paiement, articles = FOURNISSEURS[d.contrat]
    bc, br, fa = f"BC-2026-{d.numero + 100:04d}", f"BR-2026-{d.numero + 300:04d}", f"FA-2026-{d.numero + 500:04d}"
    prevue = d.commande + timedelta(days=21 if d.contrat == "CTR-FR-001" else 14)
    recue = prevue + timedelta(days=d.retard)
    emise = recue + timedelta(days=2)
    docs = {
        "purchase_order": ClassicDoc(
            kind="purchase_order",
            title="BON DE COMMANDE",
            references=[
                _text_ref("Commande N°", bc, "document.po_number"),
                _date_ref("Date", d.commande, "document.po_date"),
                _date_ref("Livraison prévue", prevue, "document.expected_delivery_date"),
            ],
            supplier=fournisseur,
            buyer=acheteur,
            currency=devise,
            lines=lignes(articles),
            footer=f"Commande passée selon le contrat {d.contrat}.",
        ),
        "goods_received_note": ClassicDoc(
            kind="goods_received_note",
            title="BON DE RÉCEPTION",
            references=[
                _text_ref("Bon N°", br, "document.grn_number"),
                _date_ref("Date de réception", recue, "document.receipt_date"),
                _text_ref("Réf. commande", bc, "document.po_reference"),
            ],
            supplier=fournisseur,
            buyer=None,
            currency=None,
            lines=lignes(articles, d.recu),
            footer=f"Document interne de réception - {acheteur.name}.",
        ),
        "invoice": ClassicDoc(
            kind="invoice",
            title="FACTURE",
            references=[
                _text_ref("Facture N°", fa, "document.invoice_number"),
                _date_ref("Date", emise, "document.invoice_date"),
                _date_ref("Échéance", emise + timedelta(days=paiement), "document.due_date"),
                _text_ref("Réf. commande", bc, "document.po_reference"),
            ],
            supplier=fournisseur,
            buyer=acheteur,
            currency=devise,
            lines=lignes(articles, facture=d.facture),
            footer=f"Conditions de paiement : {paiement} jours à compter de la date de facture.",
        ),
    }
    if d.sans_reception:
        del docs["goods_received_note"]
    rendus = {genre: render_classic(doc)[0] for genre, doc in docs.items()}
    if d.scan:
        rendus = {genre: scan(pdf, 0.4, d.numero) for genre, pdf in rendus.items()}
    return {"contract": (CONTRATS / fichier).read_bytes()} | rendus


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8003")
    parser.add_argument("--pdf", action="store_true", help="créer les PDF sans rien importer")
    parser.add_argument("--dossiers", type=int, nargs="*", help="numéros à traiter ; par défaut, tous")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    client = httpx.Client(base_url=args.url + "/api/v1", headers={"X-Demo-Role": "analyste"}, timeout=180)
    deja: Counter[tuple[str, str]] = Counter()
    if not args.pdf and not args.dossiers:
        for item in client.get("/dossiers", params={"page_size": 100}).raise_for_status().json()["items"]:
            deja[item["supplier"], item["contrat"]] += 1
    for d in DOSSIERS:
        if args.dossiers and d.numero not in args.dossiers:
            continue
        nom = FOURNISSEURS[d.contrat][1].name
        if deja[nom, d.contrat]:
            deja[nom, d.contrat] -= 1
            print(f"{d.numero:2d}  {nom} : déjà présent")
            continue
        dossier = SORTIE / f"{d.numero:02d}_{d.contrat}"
        dossier.mkdir(parents=True, exist_ok=True)
        contenu = pieces(d)
        for genre, pdf in contenu.items():
            (dossier / f"{genre}.pdf").write_bytes(pdf)
        if args.pdf:
            print(f"{d.numero:2d}  {nom} : {d.situation}")
            continue
        debut = time.perf_counter()
        cree = client.post("/dossiers", json={"fournisseur": nom, "contrat": d.contrat}).raise_for_status().json()["id"]
        for genre, pdf in contenu.items():
            client.post(
                f"/dossiers/{cree}/documents",
                data={"type_document": genre},
                files={"file": (f"{genre}.pdf", pdf, "application/pdf")},
            ).raise_for_status()
        resultat = "pièces incomplètes, contrôle non lancé"
        if not d.sans_reception:
            reponse = client.post(f"/dossiers/{cree}/rapprochements")
            resultat = client.get(f"/dossiers/{cree}").json()["status"] if reponse.is_success else reponse.text[:200]
        print(f"{d.numero:2d}  {nom} ({d.situation}) → {resultat}  {time.perf_counter() - debut:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
