"""Generate the sample PDFs and their ground truth, deterministically.

Run from the repository root:
    doc_service\\.venv\\Scripts\\python.exe -m doc_service.tools.make_samples

All companies, people, identifiers and amounts are fictitious.
"""

import io
import json
import math
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFilter

from doc_service.app.evaluation.ground_truth import GroundTruth, TruthValue

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "data" / "samples"
PAGE_W, PAGE_H = 595.28, 841.89  # A4 in PDF points
REGULAR, BOLD = "helv", "hebo"
CENT = Decimal("0.01")
SCAN_DPI = 150
SCAN_BBOX_TOLERANCE = 3.0
FIXED_PDF_DATE = "D:20261201000000Z"
PAYMENT_TERM = timedelta(days=45)  # same term as the sample contracts of rag_service
MONTHS_FR = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)  # fmt: skip


_FONTS = {name: pymupdf.Font(name) for name in (REGULAR, BOLD)}


def text_width(text: str, *, bold: bool = False, size: float = 9) -> float:
    """Printed width in points. ``Font.text_length`` handles accented letters correctly
    (``pymupdf.get_text_length`` under-measures them)."""
    return _FONTS[BOLD if bold else REGULAR].text_length(text, fontsize=size)


# --------------------------------------------------------------------------- formatting


def fr_amount(value: Decimal) -> str:
    """French printed amount: ``1 234,56``."""
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def fr_quantity(value: Decimal) -> str:
    """French printed quantity: ``50`` or ``12,5``."""
    return str(value).replace(".", ",")


def fr_date_numeric(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def fr_date_long(day: date) -> str:
    return f"{day.day} {MONTHS_FR[day.month - 1]} {day.year}"


# --------------------------------------------------------------------------- business data


@dataclass(frozen=True)
class Party:
    name: str
    tax_id: str | None
    address: str


@dataclass(frozen=True)
class Line:
    reference: str
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    tax_rate: Decimal

    @property
    def total(self) -> Decimal:
        return (self.quantity * self.unit_price).quantize(CENT, rounding=ROUND_HALF_UP)


def compute_totals(lines: list[Line]) -> tuple[Decimal, Decimal, Decimal]:
    """Total excl. tax, tax (rounded once, half up, at document level), total incl. tax."""
    excl = sum((line.total for line in lines), Decimal("0"))
    tax = sum((line.total * line.tax_rate / 100 for line in lines), Decimal("0"))
    tax = tax.quantize(CENT, rounding=ROUND_HALF_UP)
    return excl, tax, excl + tax


ATLAS = Party("Atlas Fournitures SARL", "001234567000089", "12 rue des Orangers, 90000 Tanger")
RIF = Party("Rif Équipements SARL", "002468013000057", "8 boulevard Pasteur, 90000 Tanger")
OMNIDEMO = Party("OmniDemo Industries SA", "009876543000021", "45 avenue Mohammed V, 93000 Tétouan")
OMNIDEMO_NO_TAX_ID = Party(OMNIDEMO.name, None, OMNIDEMO.address)

ORDER_LINES = [
    Line("PAP-A4-80", "Ramette papier A4 80 g", Decimal("50"), "ramette",
         Decimal("45.00"), Decimal("20")),
    Line("ENC-NOIR-12", "Cartouche d'encre noire", Decimal("10"), "unité",
         Decimal("320.00"), Decimal("20")),
    Line("CLS-LEV-75", "Classeur à levier 75 mm", Decimal("40"), "unité",
         Decimal("18.50"), Decimal("20")),
]  # fmt: skip

_CATALOGUE = [
    ("Gants de manutention", "paire", "34.90", "20"),
    ("Casque de chantier", "unité", "89.00", "20"),
    ("Câble électrique 3G2,5", "m", "11.40", "20"),
    ("Ruban adhésif isolant", "rouleau", "7.25", "20"),
    ("Lampe frontale LED", "unité", "129.00", "20"),
    ("Eau minérale 1,5 L (pack de 6)", "pack", "21.60", "10"),
    ("Vis inox 6x40", "boîte", "56.80", "20"),
    ("Chevilles nylon 8 mm", "boîte", "23.10", "20"),
    ("Cadenas laiton 40 mm", "unité", "64.50", "20"),
    ("Gilet haute visibilité", "unité", "42.00", "20"),
    ("Sucre en morceaux 1 kg", "kg", "13.80", "10"),
    ("Extincteur CO2 2 kg", "unité", "640.00", "20"),
    ("Trousse de premiers secours", "unité", "215.00", "20"),
]


def _workshop_lines() -> list[Line]:
    """26 deterministic lines with two VAT rates and decimal quantities."""
    rng = random.Random(2026)
    lines = []
    for index in range(26):
        description, unit, price, rate = _CATALOGUE[index % len(_CATALOGUE)]
        if unit in ("m", "kg"):
            quantity = Decimal(rng.randint(5, 80)) / 2
        else:
            quantity = Decimal(rng.randint(1, 60))
        lines.append(
            Line(
                reference=f"RIF-{index + 1:03d}",
                description=description,
                quantity=quantity.normalize() if quantity % 1 else quantity.quantize(Decimal(1)),
                unit=unit,
                unit_price=Decimal(price),
                tax_rate=Decimal(rate),
            )
        )
    return lines


# --------------------------------------------------------------------------- drawing


class Sheet:
    """A PDF being drawn, recording the ground truth of every value it prints."""

    def __init__(self) -> None:
        self.doc = pymupdf.open()
        self.values: list[TruthValue] = []

    def new_page(self) -> pymupdf.Page:
        return self.doc.new_page(width=PAGE_W, height=PAGE_H)

    def text(
        self,
        page: pymupdf.Page,
        x: float,
        y: float,
        text: str,
        *,
        size: float = 9,
        bold: bool = False,
        right: bool = False,
    ) -> float:
        """Draw ``text`` with its baseline at ``y``; return the x where it ends."""
        width = text_width(text, bold=bold, size=size)
        x0 = x - width if right else x
        page.insert_text((x0, y), text, fontname=BOLD if bold else REGULAR, fontsize=size)
        return x0 + width

    def value(
        self,
        page: pymupdf.Page,
        x: float,
        y: float,
        printed: str,
        path: str,
        value: str,
        *,
        size: float = 9,
        bold: bool = False,
        right: bool = False,
    ) -> None:
        """Draw a field value and record its ground truth."""
        width = text_width(printed, bold=bold, size=size)
        x0 = x - width if right else x
        self.text(page, x0, y, printed, size=size, bold=bold)
        metrics = _FONTS[BOLD if bold else REGULAR]
        bbox = (x0, y - metrics.ascender * size, x0 + width, y - metrics.descender * size)
        self.values.append(
            TruthValue(
                path=path,
                value=value,
                raw_text=printed,
                page=page.number + 1,
                bbox=tuple(round(v, 2) for v in bbox),
            )
        )

    def labelled(
        self,
        page: pymupdf.Page,
        x: float,
        y: float,
        label: str,
        printed: str,
        path: str,
        value: str,
    ) -> None:
        """Draw ``label`` followed by the value on the same line."""
        end = self.text(page, x, y, label)
        self.value(page, end + text_width(" "), y, printed, path, value)

    def absent(self, path: str) -> None:
        """Record a field the document does not show."""
        self.values.append(TruthValue(path=path, value=None, raw_text=None, page=None, bbox=None))

    def rule(self, page: pymupdf.Page, y: float) -> None:
        page.draw_line((40, y), (PAGE_W - 40, y), color=(0.6, 0.6, 0.6), width=0.5)

    def to_bytes(self, title: str) -> bytes:
        self.doc.set_metadata(
            {
                "title": title,
                "author": "TriviumAI doc_service samples",
                "creator": "doc_service.tools.make_samples",
                "producer": "PyMuPDF",
                "creationDate": FIXED_PDF_DATE,
                "modDate": FIXED_PDF_DATE,
            }
        )
        return self.doc.tobytes(garbage=4, deflate=True, no_new_id=True)


def _party(sheet: Sheet, page, x, y, party: Party, prefix: str, *, right: bool = False) -> None:
    sheet.value(
        page, x, y, party.name, f"{prefix}.name", party.name, size=10, bold=True, right=right
    )
    sheet.value(page, x, y + 13, party.address, f"{prefix}.address", party.address, right=right)
    if party.tax_id is None:
        sheet.absent(f"{prefix}.tax_id")
    elif right:
        sheet.value(page, x, y + 26, party.tax_id, f"{prefix}.tax_id", party.tax_id, right=True)
        sheet.text(page, x - text_width(party.tax_id + " "), y + 26, "ICE :", right=True)
    else:
        sheet.labelled(page, x, y + 26, "ICE :", party.tax_id, f"{prefix}.tax_id", party.tax_id)


def _priced_line(sheet, page, y, index, line: Line, columns: dict[str, float]) -> None:
    p = f"document.lines[{index}]"
    sheet.value(page, columns["reference"], y, line.reference, f"{p}.reference", line.reference)
    sheet.value(
        page, columns["description"], y, line.description, f"{p}.description", line.description
    )
    sheet.value(
        page,
        columns["quantity"],
        y,
        fr_quantity(line.quantity),
        f"{p}.quantity",
        str(line.quantity),
        right=True,
    )
    sheet.value(page, columns["unit"], y, line.unit, f"{p}.unit", line.unit)
    sheet.value(
        page,
        columns["unit_price"],
        y,
        fr_amount(line.unit_price),
        f"{p}.unit_price",
        f"{line.unit_price:.2f}",
        right=True,
    )
    sheet.value(
        page,
        columns["tax_rate"],
        y,
        f"{line.tax_rate} %",
        f"{p}.tax_rate_percent",
        f"{line.tax_rate:.2f}",
        right=True,
    )
    sheet.value(
        page,
        columns["total"],
        y,
        fr_amount(line.total),
        f"{p}.line_total_excl_tax",
        f"{line.total:.2f}",
        right=True,
    )


def _totals(sheet: Sheet, page, y: float, lines: list[Line]) -> None:
    excl, tax, incl = compute_totals(lines)
    rows = (
        ("Total HT", excl, "total_excl_tax", False),
        ("TVA", tax, "total_tax", False),
        ("Total TTC", incl, "total_incl_tax", True),
    )
    for offset, (label, amount, name, bold) in enumerate(rows):
        row_y = y + 15 * offset
        sheet.text(page, 380, row_y, label, bold=bold)
        sheet.value(
            page,
            555,
            row_y,
            fr_amount(amount),
            f"document.totals.{name}",
            f"{amount:.2f}",
            bold=bold,
            right=True,
        )


# --------------------------------------------------------------------------- layout A (classic)

CLASSIC_COLUMNS = {
    "reference": 40, "description": 110, "quantity": 330, "unit": 340,
    "unit_price": 450, "tax_rate": 495, "total": 555,
}  # fmt: skip


@dataclass(frozen=True)
class ClassicDoc:
    kind: str  # invoice | purchase_order | goods_received_note
    title: str
    references: list[tuple[str, str, str, str]]  # label, printed, path, value
    supplier: Party
    buyer: Party | None
    currency: str | None
    lines: list[Line]
    footer: str


def render_classic(spec: ClassicDoc) -> tuple[bytes, list[TruthValue]]:
    sheet = Sheet()
    page = sheet.new_page()
    _party(sheet, page, 40, 60, spec.supplier, "document.supplier")
    sheet.text(page, 555, 62, spec.title, size=16, bold=True, right=True)
    for offset, (label, printed, path, value) in enumerate(spec.references):
        y = 90 + 14 * offset
        sheet.text(page, 330, y, label)
        sheet.value(page, 440, y, printed, path, value)

    if spec.buyer is not None:
        sheet.text(page, 40, 170, "Client" if spec.kind == "invoice" else "Acheteur", bold=True)
        _party(sheet, page, 40, 184, spec.buyer, "document.buyer")
    if spec.currency is not None:
        sheet.labelled(page, 40, 245, "Devise :", spec.currency, "document.currency", spec.currency)

    sheet.rule(page, 262)
    if spec.kind == "goods_received_note":
        headers = [
            (40, "Réf.", False),
            (110, "Désignation", False),
            (420, "Qté reçue", True),
            (435, "Unité", False),
        ]
    else:
        c = CLASSIC_COLUMNS
        headers = [
            (c["reference"], "Réf.", False),
            (c["description"], "Désignation", False),
            (c["quantity"], "Qté", True),
            (c["unit"], "Unité", False),
            (c["unit_price"], "P.U. HT", True),
            (c["tax_rate"], "TVA", True),
            (c["total"], "Total HT", True),
        ]
    for x, label, right in headers:
        sheet.text(page, x, 275, label, bold=True, right=right)
    sheet.rule(page, 281)

    y = 296.0
    for index, line in enumerate(spec.lines):
        if spec.kind == "goods_received_note":
            p = f"document.lines[{index}]"
            sheet.value(page, 40, y, line.reference, f"{p}.reference", line.reference)
            sheet.value(page, 110, y, line.description, f"{p}.description", line.description)
            sheet.value(
                page,
                420,
                y,
                fr_quantity(line.quantity),
                f"{p}.quantity_received",
                str(line.quantity),
                right=True,
            )
            sheet.value(page, 435, y, line.unit, f"{p}.unit", line.unit)
        else:
            _priced_line(sheet, page, y, index, line, CLASSIC_COLUMNS)
        y += 18
    sheet.rule(page, y - 8)

    if spec.kind != "goods_received_note":
        _totals(sheet, page, y + 12, spec.lines)
    else:
        sheet.text(page, 40, y + 30, "Réceptionné par : Magasin central - contrôle quantitatif")
        sheet.text(page, 40, y + 44, "Signature :")
    sheet.text(page, 40, 790, spec.footer, size=8)
    sheet.text(page, 555, 790, "Page 1/1", size=8, right=True)
    return sheet.to_bytes(spec.title), sheet.values


# --------------------------------------------------------------------------- layout B (modern)

MODERN_COLUMNS = {
    "description": 40, "reference": 225, "quantity": 330, "unit": 340,
    "unit_price": 440, "tax_rate": 485, "total": 555,
}  # fmt: skip
MODERN_FIRST_PAGE_ROWS = 20


def render_modern_invoice() -> tuple[bytes, list[TruthValue]]:
    """Two-page invoice with another layout, long dates and no buyer tax identifier."""
    lines = _workshop_lines()
    sheet = Sheet()
    page = sheet.new_page()
    sheet.text(page, 40, 70, "Facture", size=22, bold=True)
    issued = date(2026, 12, 5)
    due = issued + PAYMENT_TERM
    sheet.labelled(
        page, 40, 100, "Facture n° :", "FAC/2026/00731", "document.invoice_number", "FAC/2026/00731"
    )
    sheet.labelled(
        page,
        40,
        114,
        "Date d'émission :",
        fr_date_long(issued),
        "document.invoice_date",
        issued.isoformat(),
    )
    sheet.labelled(
        page, 40, 128, "Date d'échéance :", fr_date_long(due), "document.due_date", due.isoformat()
    )
    sheet.labelled(
        page, 40, 142, "Votre commande :", "PO-2026-0057", "document.po_reference", "PO-2026-0057"
    )
    _party(sheet, page, 555, 62, RIF, "document.supplier", right=True)
    sheet.text(page, 40, 175, "Facturé à :", bold=True)
    _party(sheet, page, 40, 189, OMNIDEMO_NO_TAX_ID, "document.buyer")
    sheet.labelled(page, 40, 228, "Montants exprimés en", "MAD", "document.currency", "MAD")

    def header(target, y: float) -> None:
        c = MODERN_COLUMNS
        for x, label, right in [
            (c["description"], "Désignation", False),
            (c["reference"], "Code", False),
            (c["quantity"], "Qté", True),
            (c["unit"], "Unité", False),
            (c["unit_price"], "Prix unit.", True),
            (c["tax_rate"], "TVA", True),
            (c["total"], "Montant HT", True),
        ]:
            sheet.text(target, x, y, label, bold=True, right=right)
        sheet.rule(target, y + 6)

    header(page, 255)
    y = 272.0
    for index, line in enumerate(lines):
        if index == MODERN_FIRST_PAGE_ROWS:
            sheet.text(page, 555, 790, "Page 1/2", size=8, right=True)
            page = sheet.new_page()
            sheet.text(page, 40, 60, "Facture FAC/2026/00731 (suite)", size=10, bold=True)
            header(page, 90)
            y = 107.0
        _priced_line(sheet, page, y, index, line, MODERN_COLUMNS)
        y += 17
    sheet.rule(page, y - 8)
    _totals(sheet, page, y + 12, lines)
    sheet.text(page, 40, y + 70, "Paiement à 45 jours. Pénalités de retard selon contrat.", size=8)
    sheet.text(page, 555, 790, "Page 2/2", size=8, right=True)
    return sheet.to_bytes("Facture FAC/2026/00731"), sheet.values


# --------------------------------------------------------------------------- scans


def _rotate_bbox(bbox, angle_degrees: float) -> tuple[float, float, float, float]:
    """Envelope of ``bbox`` after a counter-clockwise rotation around the page centre."""
    theta = math.radians(angle_degrees)
    cx, cy = PAGE_W / 2, PAGE_H / 2
    x0, y0, x1, y1 = bbox
    points = []
    for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
        dx, dy = x - cx, y - cy
        points.append(
            (
                cx + dx * math.cos(theta) + dy * math.sin(theta),
                cy - dx * math.sin(theta) + dy * math.cos(theta),
            )
        )
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2))


def scan(pdf_bytes: bytes, angle_degrees: float, seed: int) -> bytes:
    """Image-only copy of a PDF: rasterised, slightly rotated, speckled, JPEG-compressed."""
    source = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    rng = random.Random(seed)
    sheet = Sheet()
    for source_page in source:
        pix = source_page.get_pixmap(dpi=SCAN_DPI, colorspace=pymupdf.csGRAY)
        image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        image = image.rotate(angle_degrees, resample=Image.Resampling.BICUBIC, fillcolor=255)
        draw = ImageDraw.Draw(image)
        for _ in range(2500):
            x, y = rng.randrange(image.width), rng.randrange(image.height)
            draw.point((x, y), fill=rng.randrange(60, 200))
        image = image.filter(ImageFilter.GaussianBlur(0.4))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=70)
        page = sheet.new_page()
        # Fill the page exactly so that image and page coordinates stay aligned.
        page.insert_image(page.rect, stream=buffer.getvalue(), keep_proportion=False)
    source.close()
    return sheet.to_bytes("Scanned document")


# --------------------------------------------------------------------------- samples


@dataclass(frozen=True)
class Sample:
    name: str
    pdf: bytes
    truth: GroundTruth


def _truth(name, document_id, kind, source, pdf, values, tolerance=0.0) -> GroundTruth:
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        page_count = document.page_count
    return GroundTruth(
        document_id=document_id,
        file=f"{name}.pdf",
        document_type=kind,
        text_source=source,
        page_count=page_count,
        bbox_tolerance=tolerance,
        values=values,
    )


def _text_ref(label: str, text: str, path: str) -> tuple[str, str, str, str]:
    return (label, text, path, text)


def _date_ref(label: str, day: date, path: str) -> tuple[str, str, str, str]:
    return (label, fr_date_numeric(day), path, day.isoformat())


def _classic_specs() -> dict[str, tuple[str, ClassicDoc]]:
    footer_invoice = "Conditions de paiement : 45 jours à compter de la date de facture."
    invoice_date = date(2026, 11, 20)
    return {
        "invoice_001": (
            "DOC-INV-0001",
            ClassicDoc(
                kind="invoice",
                title="FACTURE",
                references=[
                    _text_ref("Facture N°", "F-2026-0118", "document.invoice_number"),
                    _date_ref("Date", invoice_date, "document.invoice_date"),
                    _date_ref("Échéance", invoice_date + PAYMENT_TERM, "document.due_date"),
                    _text_ref("Réf. commande", "PO-2026-0042", "document.po_reference"),
                ],
                supplier=ATLAS,
                buyer=OMNIDEMO,
                currency="MAD",
                lines=ORDER_LINES,
                footer=footer_invoice,
            ),
        ),
        "purchase_order_001": (
            "DOC-PO-0001",
            ClassicDoc(
                kind="purchase_order",
                title="BON DE COMMANDE",
                references=[
                    _text_ref("Commande N°", "PO-2026-0042", "document.po_number"),
                    _date_ref("Date", date(2026, 11, 2), "document.po_date"),
                    _date_ref(
                        "Livraison prévue", date(2026, 11, 16), "document.expected_delivery_date"
                    ),
                ],
                supplier=ATLAS,
                buyer=OMNIDEMO,
                currency="MAD",
                lines=ORDER_LINES,
                footer="Merci de rappeler le numéro de commande sur la facture.",
            ),
        ),
        "goods_received_note_001": (
            "DOC-GRN-0001",
            ClassicDoc(
                kind="goods_received_note",
                title="BON DE RÉCEPTION",
                references=[
                    _text_ref("Bon N°", "BR-2026-0107", "document.grn_number"),
                    _date_ref("Date de réception", date(2026, 11, 14), "document.receipt_date"),
                    _text_ref("Réf. commande", "PO-2026-0042", "document.po_reference"),
                ],
                supplier=ATLAS,
                buyer=None,
                currency=None,
                lines=ORDER_LINES,
                footer="Document interne de réception - OmniDemo Industries SA.",
            ),
        ),
    }


SCANS: dict[str, tuple[str, float, int]] = {
    # scanned sample name: (native sample name, rotation in degrees, noise seed)
    "invoice_001_scan": ("invoice_001", 0.6, 11),
    "goods_received_note_001_scan": ("goods_received_note_001", -0.9, 12),
}


def build_samples() -> list[Sample]:
    """Build every sample in memory (no file written)."""
    samples: dict[str, Sample] = {}
    for name, (document_id, spec) in _classic_specs().items():
        pdf, values = render_classic(spec)
        truth = _truth(name, document_id, spec.kind, "native_text", pdf, values)
        samples[name] = Sample(name, pdf, truth)

    pdf, values = render_modern_invoice()
    truth = _truth("invoice_002", "DOC-INV-0002", "invoice", "native_text", pdf, values)
    samples["invoice_002"] = Sample("invoice_002", pdf, truth)

    for name, (native, angle, seed) in SCANS.items():
        base = samples[native].truth
        pdf = scan(samples[native].pdf, angle, seed)
        values = [_rotated(item, angle) for item in base.values]
        document_id = base.document_id + "-SCAN"
        truth = _truth(
            name, document_id, base.document_type, "ocr", pdf, values, SCAN_BBOX_TOLERANCE
        )
        samples[name] = Sample(name, pdf, truth)
    return list(samples.values())


def _rotated(item: TruthValue, angle_degrees: float) -> TruthValue:
    """Same expected value, box moved by the scan rotation."""
    if item.bbox is None:
        return item
    return item.model_copy(update={"bbox": _rotate_bbox(item.bbox, angle_degrees)})


def truth_json(truth: GroundTruth) -> str:
    return json.dumps(truth.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def write_samples(target: Path = SAMPLES_DIR) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for sample in build_samples():
        (target / f"{sample.name}.pdf").write_bytes(sample.pdf)
        (target / f"{sample.name}.truth.json").write_text(
            truth_json(sample.truth), encoding="utf-8"
        )
        print(f"wrote {sample.name}.pdf ({len(sample.pdf) // 1024} KB) and its ground truth")


if __name__ == "__main__":
    write_samples()
