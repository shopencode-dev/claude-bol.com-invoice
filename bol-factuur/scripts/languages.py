"""Everything on the invoice that depends on its language.

bol.com shows the language of the customer on the invoice request. It serves
customers in Dutch and French, so those are the languages an invoice can have.
"""

import re

LANGUAGES = {
    "nl": {
        "name": "Dutch", "words": {"nl", "dutch", "nederlands", "néerlandais", "neerlandais", "niederländisch"},
        "date": "%d-%m-%Y", "file": "Factuur", "footer": "footer_text",
        "company_number": {"NL": "KVK-nummer", None: "Ondernemingsnummer"},
        "labels": {
            "invoice": "Factuur", "kvk": "KVK-nummer", "vat_id": "Btw-id", "billing_address": "Factuuradres",
            "number": "Factuurnummer", "date": "Factuurdatum", "delivery_date": "Leverdatum",
            "order_number": "Bestelnummer bol", "description": "Omschrijving", "ean": "EAN", "quantity": "Aantal",
            "unit_price": "Prijs excl. btw", "vat_rate": "Btw %", "amount": "Bedrag excl. btw",
            "subtotal": "Subtotaal excl. btw", "vat_amount": "Btw-bedrag", "over": "over",
            "total": "Totaal incl. btw", "draft": "CONCEPT", "page": "Pagina", "of": "van",
        },
        "countries": {
            "AT": "Oostenrijk", "BE": "België", "BG": "Bulgarije", "CY": "Cyprus", "CZ": "Tsjechië", "DE": "Duitsland",
            "DK": "Denemarken", "EE": "Estland", "ES": "Spanje", "FI": "Finland", "FR": "Frankrijk", "GR": "Griekenland",
            "HR": "Kroatië", "HU": "Hongarije", "IE": "Ierland", "IT": "Italië", "LT": "Litouwen", "LU": "Luxemburg",
            "LV": "Letland", "MT": "Malta", "NL": "Nederland", "PL": "Polen", "PT": "Portugal", "RO": "Roemenië",
            "SE": "Zweden", "SI": "Slovenië", "SK": "Slowakije",
        },
    },
    "fr": {
        "name": "French", "words": {"fr", "french", "frans", "français", "francais", "französisch"},
        "date": "%d/%m/%Y", "file": "Facture", "footer": "footer_text_fr",
        "company_number": {"NL": "N° KVK", None: "N° d'entreprise"},
        "labels": {
            "invoice": "Facture", "kvk": "N° KVK", "vat_id": "N° TVA", "billing_address": "Adresse de facturation",
            "number": "Numéro de facture", "date": "Date de facture", "delivery_date": "Date de livraison",
            "order_number": "N° de commande bol", "description": "Description", "ean": "EAN", "quantity": "Quantité",
            "unit_price": "Prix hors TVA", "vat_rate": "TVA %", "amount": "Montant hors TVA",
            "subtotal": "Sous-total hors TVA", "vat_amount": "TVA", "over": "sur",
            "total": "Total TVA comprise", "draft": "BROUILLON", "page": "Page", "of": "sur",
        },
        "countries": {
            "AT": "Autriche", "BE": "Belgique", "BG": "Bulgarie", "CY": "Chypre", "CZ": "Tchéquie", "DE": "Allemagne",
            "DK": "Danemark", "EE": "Estonie", "ES": "Espagne", "FI": "Finlande", "FR": "France", "GR": "Grèce",
            "HR": "Croatie", "HU": "Hongrie", "IE": "Irlande", "IT": "Italie", "LT": "Lituanie", "LU": "Luxembourg",
            "LV": "Lettonie", "MT": "Malte", "NL": "Pays-Bas", "PL": "Pologne", "PT": "Portugal", "RO": "Roumanie",
            "SE": "Suède", "SI": "Slovénie", "SK": "Slovaquie",
        },
    },
}


def detect(text):
    """'nl Dutch', 'fr-BE' or 'Français' to 'nl' or 'fr'; None if absent, unknown or ambiguous."""
    words = set(re.findall(r"[^\W\d_]+", str(text or "").lower()))
    found = [code for code, language in LANGUAGES.items() if words & language["words"]]
    return found[0] if len(found) == 1 else None


def fmt_date(value, language="nl"):
    return value.strftime(LANGUAGES[language]["date"])


def fmt_eur(amount, places=2, language="nl"):
    whole, cents = f"{amount:,.{places}f}".split(".")
    if language == "fr":
        return whole.replace(",", "\u00a0") + "," + cents + "\u00a0€"
    return "€\u00a0" + whole.replace(",", ".") + "," + cents


def fmt_rate(rate, language="nl"):
    return f"{rate.normalize():f}".replace(".", ",") + ("\u00a0%" if language == "fr" else "%")


def country_name(code, language="nl"):
    return LANGUAGES[language]["countries"].get(code, code)
