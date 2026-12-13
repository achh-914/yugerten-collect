"""Contrôles de cohérence d'une facture extraite. Ne corrige JAMAIS une valeur:
il signale. Toute facture avec au moins un problème est mise en attente."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.invoices.csv_parser import normalize_name
from app.invoices.pdf_parser import ExtractedInvoice

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Issue:
    code: str
    message: str


def _q(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def validate_invoice(inv: ExtractedInvoice) -> list[Issue]:
    if inv.no_text:
        return [Issue("pdf_sans_texte",
                      "PDF sans texte (scan/image): lecture impossible, OCR non disponible")]
    out: list[Issue] = []
    if inv.missing:
        out.append(Issue("champ_manquant", "introuvable: " + ", ".join(inv.missing)))

    if inv.issue_date and inv.due_date and inv.due_date < inv.issue_date:
        out.append(Issue("echeance_avant_emission",
                         f"échéance {inv.due_date:%d/%m/%Y} avant émission {inv.issue_date:%d/%m/%Y}"))

    if len(inv.currencies) > 1:
        out.append(Issue("devises_melangees",
                         "plusieurs devises sur la même facture: " + " / ".join(sorted(inv.currencies))))

    if inv.items and inv.total_ht is not None:
        s = sum((i.ht for i in inv.items), Decimal("0"))
        if s != inv.total_ht:
            out.append(Issue("total_ht_incoherent", f"somme des lignes {s} ≠ Total HT {inv.total_ht}"))

    if inv.total_ht is not None and inv.vat is not None and inv.vat_rate is not None:
        expected = _q(inv.total_ht * inv.vat_rate / 100)
        if expected != inv.vat:
            out.append(Issue("tva_incoherente",
                             f"TVA {inv.vat_rate}% de {inv.total_ht} = {expected}, facture indique {inv.vat}"))

    if None not in (inv.total_ht, inv.vat, inv.ttc) and inv.total_ht + inv.vat != inv.ttc:
        out.append(Issue("ttc_incoherent", f"HT {inv.total_ht} + TVA {inv.vat} ≠ TTC {inv.ttc}"))

    if None not in (inv.ttc, inv.paid, inv.balance):
        if inv.paid > inv.ttc:
            out.append(Issue("paye_superieur_ttc", f"payé {inv.paid} > TTC {inv.ttc}"))
        elif inv.ttc - inv.paid != inv.balance:
            out.append(Issue("solde_incoherent",
                             f"TTC {inv.ttc} − payé {inv.paid} = {inv.ttc - inv.paid}, "
                             f"facture indique {inv.balance}"))

    if not inv.seller_if:
        out.append(Issue("if_vendeur_manquant", "IF du vendeur absent ou non renseigné"))
    if not inv.client_if:
        out.append(Issue("if_client_manquant", "IF du client absent ou non renseigné"))
    if not inv.seller_ice:
        out.append(Issue("ice_vendeur_manquant", "ICE du vendeur absent"))
    if not inv.client_ice:
        out.append(Issue("ice_client_manquant", "ICE du client absent"))
    return out


def _fingerprint(inv: ExtractedInvoice):
    return (
        normalize_name(inv.client_name or ""), inv.client_ice, inv.issue_date, inv.ttc,
        tuple((normalize_name(i.description), i.ht) for i in inv.items),
    )


def batch_issues(invoices: list[ExtractedInvoice]) -> dict[str, list[Issue]]:
    """Contrôles croisés. Seule la facture LA PLUS RÉCENTE d'une paire est
    signalée: la première reste importable, l'humain tranche."""
    found: dict[str, list[Issue]] = {}

    def add(inv, issue):
        found.setdefault(inv.source, []).append(issue)

    seen_fp: dict[tuple, ExtractedInvoice] = {}
    seen_ice: dict[str, ExtractedInvoice] = {}
    seen_num: dict[str, ExtractedInvoice] = {}
    for inv in invoices:
        if inv.no_text:
            continue
        if inv.number:
            if inv.number in seen_num:
                add(inv, Issue("numero_en_double",
                               f"même numéro que {seen_num[inv.number].source}"))
            else:
                seen_num[inv.number] = inv
        fp = _fingerprint(inv)
        if inv.ttc is not None and fp in seen_fp and seen_fp[fp].number != inv.number:
            add(inv, Issue("doublon_possible",
                           f"contenu identique à {seen_fp[fp].number} (client, date, lignes, montant)"))
        else:
            seen_fp.setdefault(fp, inv)
        if inv.client_ice:
            prev = seen_ice.get(inv.client_ice)
            if prev and normalize_name(prev.client_name or "") != normalize_name(inv.client_name or ""):
                add(inv, Issue("ice_nom_different",
                               f"ICE {inv.client_ice} déjà vu avec le nom « {prev.client_name} » "
                               f"(ici « {inv.client_name} »)"))
            else:
                seen_ice.setdefault(inv.client_ice, inv)
    return found
