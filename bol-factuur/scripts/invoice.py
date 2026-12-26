#!/usr/bin/env python3
"""Validate a bol.com invoice request, split VAT and plan the invoice number.

This script never talks to the network or to the settings store. It reads files
and prints one JSON object. The skill sends the returned `reserve_ops` to the
settings artifact unchanged, so no numbering decision is left to the model.

Exit codes: 0 = ok, 2 = needs input or blocked (see `issues`), 1 = usage error.
Messages are plain English; the skill passes them on in the user's language.
Codes are stable.
"""

import argparse
import datetime as dt
import json
import re
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import render  # noqa: E402
from languages import LANGUAGES, country_name, detect, fmt_date, fmt_eur, fmt_rate  # noqa: E402

CENT = Decimal("0.01")
VAT_RATES = {"NL": [Decimal(21), Decimal(9)],
             "BE": [Decimal(21), Decimal(12), Decimal(6), Decimal(9)]}  # 9: Dutch rate, for sellers without OSS
MAX_FOREIGN_RATE = Decimal(27)

COUNTRY_ALIASES = {
    "NEDERLAND": "NL", "NETHERLANDS": "NL", "THE NETHERLANDS": "NL",
    "BELGIË": "BE", "BELGIE": "BE", "BELGIUM": "BE", "BELGIQUE": "BE",
    "PAYS-BAS": "NL",
}


class Issues:
    """Collects everything that stops an invoice, so the user is asked once."""

    def __init__(self):
        self.items = []
        self.warnings = []

    def block(self, code, message):
        self.items.append({"code": code, "kind": "blocked", "message": message})

    def ask(self, code, message, resolve_with):
        self.items.append({"code": code, "kind": "question", "message": message,
                           "resolve_with": resolve_with})

    def warn(self, code, message):
        self.warnings.append({"code": code, "message": message})

    @property
    def status(self):
        if any(i["kind"] == "blocked" for i in self.items):
            return "blocked"
        return "needs_input" if self.items else "ok"


# --- reading ---------------------------------------------------------------

def load_docs(path):
    """Read documents as the settings store returns them: {id: {data, version}}.

    Accepts the JSON-lines file of a store read, one JSON object, a JSON list,
    or a bare document body.
    """
    text = Path(path).read_text(encoding="utf-8").strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
        rows = parsed if isinstance(parsed, list) else [parsed]
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    docs = {}
    for n, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("exists") is False:
            continue
        if isinstance(row.get("data"), dict):
            docs[str(row.get("id", n))] = {"data": row["data"], "version": row.get("version")}
        else:
            docs[str(n)] = {"data": row, "version": None}
    return docs


def clean(value):
    """Page text to a plain single-line string; '-' and empty become None."""
    if value is None:
        return None
    text = "".join(c if c.isprintable() else " " for c in str(value))
    text = " ".join(text.split())
    return None if text in ("", "-", "–", "—") else text


def parse_money(value):
    """'€ 1.234,56', '19,50', '19.50' or 19.5 to Decimal. Ambiguous input raises."""
    text = str(value).replace("€", "").replace("EUR", "").replace("\u00a0", "").replace(" ", "")
    if "," in text:
        if not re.fullmatch(r"(\d{1,3}(\.\d{3})+|\d+),\d{1,2}", text):
            raise ValueError(value)
        text = text.replace(".", "").replace(",", ".")
    elif not re.fullmatch(r"\d+(\.\d{1,2})?", text):
        raise ValueError(value)  # '1.234' could be 1234 or 1.234
    return Decimal(text).quantize(CENT)


def parse_date(value):
    text = str(value).strip()
    if not re.fullmatch(r"\d{2}-\d{2}-\d{4}", text):
        raise ValueError(value)
    return dt.datetime.strptime(text, "%d-%m-%Y").date()


def parse_rate(value):
    rate = Decimal(str(value).replace("%", "").replace(",", ".").strip())
    if not rate.is_finite():
        raise InvalidOperation
    return rate


def today_amsterdam(now=None):
    """Today in Europe/Amsterdam, also on systems without a time zone database."""
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return now.astimezone(ZoneInfo("Europe/Amsterdam")).date()
    except Exception:
        def last_sunday(month):
            day = dt.datetime(now.year, month, 31, 1, tzinfo=dt.timezone.utc)
            return day - dt.timedelta(days=(day.weekday() + 1) % 7)
        summer = last_sunday(3) <= now < last_sunday(10)
        return (now + dt.timedelta(hours=2 if summer else 1)).date()


# --- formatting ------------------------------------------------------------

def fmt_unit(net, quantity, language="nl"):
    """Unit price that multiplies back to the line amount: 2 decimals, else 4."""
    unit = net / quantity
    if unit == unit.quantize(CENT):
        return fmt_eur(unit, language=language)
    return fmt_eur(unit.quantize(Decimal("0.0001"), ROUND_HALF_UP), 4, language)


# --- seller profile --------------------------------------------------------

def valid_vat_checksum(vat_id):
    """Dutch btw-id check: mod 97 (since 2020) or the older eleven test."""
    digits = "".join(str(int(c, 36)) for c in vat_id)
    if int(digits) % 97 == 1:
        return True
    nine = vat_id[2:11]
    return sum(int(d) * w for d, w in zip(nine, range(9, 1, -1))) % 11 == int(nine[8]) % 11


def valid_be_vat_checksum(vat_id):
    """Belgian VAT number: the last two digits are 97 minus the first eight mod 97."""
    return 97 - int(vat_id[2:10]) % 97 == int(vat_id[10:])


def check_belgian_vat_id(value, issues):
    """The seller's own Belgian VAT number, used for Belgium when OSS is off."""
    if not value:
        issues.block("seller_vat_id_be", "OSS is off in the settings, so an invoice for Belgium needs your Belgian VAT number. "
                     "Fill it in on the settings page, or turn on OSS to use the Dutch number for both countries.")
        return ""
    number = re.sub(r"[\s.\-]", "", value).upper()
    number = "BE" + number if re.fullmatch(r"\d{10}", number) else number
    if not re.fullmatch(r"BE[01]\d{9}", number):
        issues.block("seller_vat_id_be", "Your Belgian VAT number must look like BE0123456749.")
    elif not valid_be_vat_checksum(number):
        issues.warn("seller_vat_checksum", "The check digits of your Belgian VAT number are wrong. "
                    "It may contain a typo; ask the user to check it.")
    return number


def check_profile(profile, issues, language="nl", customer_country=None):
    """Return the seller block for the template; missing legal fields block."""
    p = {k: clean(profile.get(k)) for k in (
        "legal_name", "trade_name", "street", "postcode", "city", "country",
        "email", "phone", "website", "kvk", "vat_id", "vat_id_be", "accent_color")}
    footers = {code: "\n".join(" ".join(line.split()) for line in
                               str(profile.get(text["footer"]) or "").strip().splitlines())
               for code, text in LANGUAGES.items()}
    footer = footers[language]
    if not footer and any(footers.values()):
        issues.warn("footer_language", f"The footer text has no {LANGUAGES[language]['name']} version, so this invoice "
                    "has no footer text. It can be added on the settings page.")

    labels = {"legal_name": "legal name", "street": "street and number", "postcode": "postcode",
              "city": "city", "kvk": "KVK number", "vat_id": "VAT identification number"}
    missing = [label for key, label in labels.items() if not p[key]]
    if not p["email"] and not p["phone"]:
        missing.append("email or phone")
    if missing:
        issues.block("seller_incomplete", "Seller details missing in the settings: " + ", ".join(missing)
                     + ". Fill them in on the settings page.")

    if p["street"] and re.match(r"(postbus|p\.?\s?o\.?\s?box|antwoordnummer)\b", p["street"], re.I):
        issues.block("seller_po_box", "The invoice needs a physical address; a PO box is not enough.")
    if p["kvk"]:
        p["kvk"] = re.sub(r"[\s.]", "", p["kvk"])
        if not re.fullmatch(r"\d{8}", p["kvk"]):
            issues.block("seller_kvk", "The KVK number must have 8 digits.")
    if p["vat_id"]:
        p["vat_id"] = re.sub(r"[\s.\-]", "", p["vat_id"]).upper()
        if not re.fullmatch(r"NL\d{9}B\d{2}", p["vat_id"]):
            issues.block("seller_vat_id", "The VAT identification number must look like NL123456789B01.")
        elif not valid_vat_checksum(p["vat_id"]):
            issues.warn("seller_vat_checksum", "The check digits of the VAT identification number are wrong. "
                        "It may contain a typo; ask the user to check it.")
    vat_id = p["vat_id"] or ""
    if profile.get("oss") is False and customer_country in (None, "BE"):  # None: check the whole profile
        belgian = check_belgian_vat_id(p["vat_id_be"], issues)
        vat_id = belgian if customer_country == "BE" else vat_id
    for text in (*footers.values(), p["website"], p["trade_name"], p["legal_name"]):
        if text and render.find_iban(text):
            issues.block("iban", "bol.com does not allow a bank account number on the invoice. "
                         "Remove the IBAN from the texts in the settings.")
            break
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", p["accent_color"] or ""):
        p["accent_color"] = "#1a1a1a"

    country = (p["country"] or "NL").upper()
    return {
        "legal_name": p["legal_name"] or "", "trade_name": p["trade_name"] or "",
        "display_name": p["trade_name"] or p["legal_name"] or "",
        "street": p["street"] or "", "postcode": p["postcode"] or "", "city": p["city"] or "",
        "country": country_name(country, language),
        "email": p["email"] or "", "phone": p["phone"] or "", "website": p["website"] or "",
        "kvk": p["kvk"] or "", "vat_id": vat_id,
        "footer_lines": footer.splitlines(), "accent_color": p["accent_color"], "logo": "",
    }


def select_profile(profiles, bol_account, profile_id, issues):
    """Pick by explicit id, else by the account name on the page. Never guess."""
    if not profiles:
        issues.block("no_profile", "There is no seller profile yet. Fill in the settings page first.")
        return None
    if profile_id:
        if profile_id in profiles:
            return profile_id
        issues.block("unknown_profile", f"There is no profile '{profile_id}'. Available: {', '.join(profiles)}.")
        return None

    def fold(text):
        return (clean(text) or "").casefold()
    hits = [i for i, d in profiles.items()
            if fold(bol_account) and fold(d["data"].get("bol_account_name")) == fold(bol_account)]
    if len(hits) == 1:
        return hits[0]
    options = "; ".join(f"{i} = {clean(d['data'].get('legal_name')) or '(no name)'}" for i, d in profiles.items())
    issues.ask("profile", f"The account name on the page ('{clean(bol_account) or 'unreadable'}') does not match "
               f"exactly one profile. Which seller profile should be used? {options}", "--profile-id <id>")
    return None


# --- request ---------------------------------------------------------------

def read_request(raw, issues):
    """Page fields to typed values. Unreadable fields become one question."""
    bad = []

    def take(key, parse=clean, required=True, source=raw, label=None):
        value = clean(source.get(key))
        if value is None:
            if required:
                bad.append(label or key)
            return None
        try:
            return parse(value)
        except (ValueError, InvalidOperation):
            bad.append(f"{label or key} ('{value}')")
            return None

    r = {
        "order_number": take("order_number"),
        "order_date": take("order_date", parse_date),
        "total": take("total_incl", parse_money),
        "bol_account": take("bol_account", required=False),
        "name": take("customer_name"), "street": take("customer_street"),
        "postcode_city": take("customer_postcode_city"),
        "extra_lines": [c for c in map(clean, raw.get("customer_extra_lines") or []) if c],
        "country": take("customer_country"), "language": take("language", required=False),
        "kvk": take("customer_kvk", required=False), "vat": take("customer_vat", required=False),
        "lines": [],
    }
    if r["order_number"] and not re.fullmatch(r"[A-Za-z0-9_-]{4,40}", r["order_number"]):
        bad.append(f"order_number ('{r['order_number']}')")
    if r["country"]:
        r["country"] = COUNTRY_ALIASES.get(r["country"].upper(), r["country"].upper())
        if not re.fullmatch(r"[A-Z]{2}", r["country"]):
            bad.append(f"customer_country ('{r['country']}')")
    if r["vat"]:
        r["vat"] = re.sub(r"[\s.\-]", "", r["vat"]).upper()

    if not raw.get("lines"):
        bad.append("lines")
    for n, item in enumerate(raw.get("lines") or [], 1):
        def quantity(text):
            if not re.fullmatch(r"[1-9]\d{0,5}", text):
                raise ValueError(text)
            return int(text)
        r["lines"].append({
            "title": take("title", source=item, label=f"line {n} title"),
            "ean": take("ean", source=item, required=False) or "",
            "quantity": take("quantity", quantity, source=item, label=f"line {n} quantity"),
            "unit": take("unit_incl", parse_money, source=item, label=f"line {n} unit_incl"),
            "gross": take("total_incl", parse_money, source=item, label=f"line {n} total_incl"),
        })
    if bad:
        issues.ask("unreadable", "Fields that could not be read from the page or are invalid: " + ", ".join(bad)
                   + ". Do not guess; read the page again or ask the user.", "request.json")
        return r, False

    for n, line in enumerate(r["lines"], 1):
        if line["unit"] * line["quantity"] != line["gross"]:
            issues.block("line_total", f"Line {n}: {line['quantity']} x {fmt_eur(line['unit'])} = "
                         f"{fmt_eur(line['unit'] * line['quantity'])}, but the page says {fmt_eur(line['gross'])}.")
    total = sum(line["gross"] for line in r["lines"])
    if total != r["total"]:
        issues.block("order_total", f"The lines add up to {fmt_eur(total)}, the order total is {fmt_eur(r['total'])}. "
                     "Show the difference to the user.")
    if r["total"] <= 0:
        issues.block("zero_total", "The order total is zero. No automatic invoice is made in that case.")
    return r, True


def check_vat_number(r, confirmed, issues):
    """A VAT number from abroad may mean a 0% supply. Returns False if the user has to decide."""
    number = r["vat"]
    if not number:
        return True
    vat_country = number[:2] if number[:2].isalpha() else r["country"]
    if r["country"] == "BE" and vat_country == "BE":
        issues.warn("be_vat_number", "The customer has a Belgian VAT number. This is a normal invoice with Belgian VAT, "
                    "not a 0% intra-Community invoice.")
        return True
    if (r["country"], vat_country) == ("NL", "NL") or "foreign_vat" in confirmed:
        return True
    issues.ask("foreign_vat", f"The customer may be VAT-registered abroad (country {r['country']}, VAT number {number}). "
               "This plugin does not make 0% intra-Community invoices; an accountant should decide on those. "
               "Continue only if the user explicitly wants a normal invoice with VAT.",
               "--confirm foreign_vat --vat-rate <rate>")
    return False


def assign_rates(r, profile, overrides, issues):
    """Rate per line: given by the user, else the EAN exception, else the default of the customer's country.

    Sales to Belgium get the Belgian rate, as under the One Stop Shop (OSS). An
    exception with only a Dutch rate says nothing about Belgium, so that is asked.
    """
    country, exceptions, default = r["country"], {}, None
    if country in VAT_RATES:
        saved = {code: {str(k).strip(): v for k, v in (profile.get(f"vat_overrides{suffix}") or {}).items()}
                 for code, suffix in (("NL", ""), ("BE", "_be"))}
        exceptions, default = saved[country], profile.get("default_vat_rate")
        if country == "BE":
            exceptions = {**dict.fromkeys(saved["NL"], "ask"), **exceptions}
            standard = 21 if default == 21 else None  # both countries have 21% as standard rate
            default = profile.get("default_vat_rate_be") or standard
    unknown = []
    for line in r["lines"]:
        chosen = next((v for v in (overrides.get(line["ean"]), overrides.get(None), exceptions.get(line["ean"]), default)
                       if v not in (None, "")), "ask" if country != "NL" else None)
        if chosen == "ask":
            unknown.append(f"{line['title']} (EAN {line['ean'] or 'unknown'})")
            continue
        try:
            rate = parse_rate(chosen)
        except (InvalidOperation, ValueError):
            issues.block("vat_rate", "The settings have no valid default VAT rate.")
            return False
        if rate == 0:
            issues.block("vat_zero", "An invoice with 0% VAT needs a special statement and is not supported by this plugin.")
            return False
        allowed = VAT_RATES.get(country)
        if rate not in allowed if allowed else not 0 < rate <= MAX_FOREIGN_RATE:
            issues.block("vat_rate", f"{fmt_rate(rate)} is not a VAT rate for customers in {country}."
                         + (f" Possible: {', '.join(map(fmt_rate, allowed))}." if allowed else ""))
            return False
        line["rate"] = rate
    if unknown:
        issues.ask("foreign_rate", f"Which VAT rate applies in {country} to: {'; '.join(unknown)}? For distance sales under "
                   "OSS it is the rate of the customer's country."
                   + (" It can be saved per product on the settings page." if country == "BE" else ""),
                   "--vat-rate <rate>, or --vat-rate <EAN>=<rate> per product")
        return False
    return True


def split_vat(lines):
    """Add `net` to each line; return groups per rate. Prices include VAT.

    The group amount is leading. A rounding difference between the group and
    its lines goes to the largest line, so every column adds up to the cent.
    """
    groups = []
    for rate in sorted({line["rate"] for line in lines}, reverse=True):
        members = [line for line in lines if line["rate"] == rate]
        divisor = 1 + rate / 100
        gross = sum(line["gross"] for line in members)
        net = (gross / divisor).quantize(CENT, ROUND_HALF_UP)
        for line in members:
            line["net"] = (line["gross"] / divisor).quantize(CENT, ROUND_HALF_UP)
        largest = max(members, key=lambda line: line["gross"])
        largest["net"] += net - sum(line["net"] for line in members)
        groups.append({"rate": rate, "net": net, "vat": gross - net, "gross": gross})
    return groups


# --- numbering -------------------------------------------------------------

def format_number(counter):
    prefix = str(counter.get("prefix") or "")
    if not re.fullmatch(r"[A-Za-z0-9._-]{0,20}", prefix):
        raise ValueError("the prefix may only contain letters, digits, dots, hyphens and underscores")
    nxt, padding = counter.get("next"), counter.get("padding", 4)
    if type(nxt) is not int or nxt < 1:
        raise ValueError("the next number must be a whole number of 1 or more")
    if type(padding) is not int or not 1 <= padding <= 10:
        raise ValueError("the number of digits must be between 1 and 10")
    return f"{prefix}{nxt:0{padding}d}"


def plan_number(r, profile_id, profile, counters, existing, delivery, today, confirmed, issues):
    """Number, invoice date and the exact store writes that reserve them.

    `numbers/<number>` is created without a version, which the store refuses
    when the document exists. That makes a duplicate number impossible, also
    when somebody lowers the counter by hand.
    """
    path = f"invoices/{r['order_number']}"
    created = {"op": "update", "path": path, "data": {"status": "created"}}

    if existing:
        old = existing["data"]
        try:
            invoice_date = parse_date(old["invoice_date"])
            old_total = Decimal(str(old["total_incl"])).quantize(CENT)
            number, version, done = old["invoice_number"], existing["version"], old["status"] == "created"
        except (KeyError, ValueError, InvalidOperation):
            issues.block("bad_record", f"The record {path} is incomplete or damaged. Check it on the settings page.")
            return None
        if version is None:
            issues.block("no_version", f"The version of {path} is missing. Read the record again with its version.")
            return None
        if done and old_total != r["total"] and "total_changed" not in confirmed:
            issues.ask("total_changed", f"Invoice {number} was already made for this order with a total of {fmt_eur(old_total)}, "
                       f"but the page now says {fmt_eur(r['total'])}. If the first invoice was sent, a correction needs "
                       "a credit note (creditfactuur). Make it again with the same number?",
                       "--confirm total_changed")
            return None
        changes = {k: v for k, v in (("delivery_date", fmt_date(delivery)), ("total_incl", float(r["total"])))
                   if old.get(k) != v}
        reserve = [{"op": "update", "path": path, "ifVersion": version, "data": changes}] if changes else []
        finish = [] if done else [{**created, "ifVersion": version + len(reserve)}]
        return {"number": number, "invoice_date": invoice_date, "reused": True,
                "reserve_ops": reserve, "created_ops": finish}

    counter_id = clean(profile.get("counter_id")) or "main"
    counter = counters.get(counter_id)
    if not counter:
        issues.block("no_counter", f"There is no counter '{counter_id}'. Save the number format on the settings page.")
        return None
    if counter["version"] is None:
        issues.block("no_version", "The version of the counter is missing. Read the counter again with its version.")
        return None
    try:
        number = format_number(counter["data"])
    except ValueError as error:
        issues.block("bad_counter", f"Invalid counter setting: {error}.")
        return None
    prefix, seq = str(counter["data"].get("prefix") or ""), counter["data"]["next"]
    year = re.search(r"(?<!\d)20\d\d(?!\d)", prefix)
    if year and int(year[0]) != today.year and "year_prefix" not in confirmed:
        issues.ask("year_prefix", f"The number prefix is '{prefix}', but the invoice date is in {today.year}. Change the "
                   "prefix and next number on the settings page for the new year, or continue this series?",
                   "settings page, or --confirm year_prefix")
        return None
    return {
        "number": number, "invoice_date": today, "reused": False,
        "reserve_ops": [
            {"op": "update", "path": f"counters/{counter_id}", "ifVersion": counter["version"],
             "data": {"next": seq + 1}},
            {"op": "set", "path": path, "data": {
                "invoice_number": number, "invoice_date": fmt_date(today), "delivery_date": fmt_date(delivery),
                "total_incl": float(r["total"]), "status": "reserved", "profile_id": profile_id}},
            {"op": "set", "path": f"numbers/{number}", "data": {
                "prefix": prefix, "seq": seq, "order_number": r["order_number"]}},
        ],
        "created_ops": [{**created, "ifVersion": 1}],
    }


# --- plan ------------------------------------------------------------------

def build_context(r, seller, groups, number, invoice_date, delivery, preview, language):
    """Everything the template may print, already formatted in the invoice language."""
    text = LANGUAGES[language]
    company_number = text["company_number"].get(r["country"]) or text["company_number"][None]

    def date(value):
        return fmt_date(value, language)

    def eur(amount):
        return fmt_eur(amount, language=language)

    def rate(value):
        return fmt_rate(value, language)
    return {
        "label": {**text["labels"], "customer_kvk": company_number},
        "invoice": {"number": number, "date": date(invoice_date), "delivery_date": date(delivery),
                    "order_number": r["order_number"], "order_date": date(r["order_date"]),
                    "preview": preview, "language": language},
        "seller": seller,
        "customer": {"name": r["name"], "extra_lines": r["extra_lines"], "street": r["street"],
                     "postcode_city": r["postcode_city"],
                     "country": "" if r["country"] == "NL" else country_name(r["country"], language),
                     "kvk": r["kvk"] or "", "vat_id": r["vat"] or ""},
        "lines": [{"title": l["title"], "ean": l["ean"], "quantity": str(l["quantity"]),
                   "unit_net": fmt_unit(l["net"], l["quantity"], language), "vat_rate": rate(l["rate"]),
                   "net": eur(l["net"]), "gross": eur(l["gross"])} for l in r["lines"]],
        "vat_groups": [{"rate": rate(g["rate"]), "net": eur(g["net"]), "vat": eur(g["vat"]),
                        "gross": eur(g["gross"])} for g in groups],
        "totals": {"net": eur(sum(g["net"] for g in groups)), "vat": eur(sum(g["vat"] for g in groups)),
                   "gross": eur(sum(g["gross"] for g in groups))},
    }


def prepare(request, profiles, counters, existing, *, profile_id=None, delivery_date=None, vat_rates=None,
            confirmed=(), language=None, preview=False, template=None, today=None, check_engine=True):
    """Run every check. Returns (result for the skill, plan for render.py or None)."""
    issues, today = Issues(), today or today_amsterdam()
    r, readable = read_request(request, issues)

    language = language or detect(r["language"])
    if not language:
        issues.ask("language", f"The customer's language on the page ('{r['language'] or 'unreadable'}') is not clearly "
                   "Dutch or French. In which of these two should the invoice be?", "--language nl or --language fr")

    if existing and not profile_id:
        profile_id = existing["data"].get("profile_id")
    chosen = select_profile(profiles, r["bol_account"], profile_id, issues)
    if existing and chosen and existing["data"].get("profile_id") not in (None, chosen):
        issues.block("profile_changed", "The number of this order was reserved with another seller profile: "
                     f"{existing['data']['profile_id']}.")
    profile = profiles[chosen]["data"] if chosen else {}
    seller = check_profile(profile, issues, language or "nl", r["country"] or "NL") if chosen else None

    delivery = None
    given = delivery_date or (existing and existing["data"].get("delivery_date"))
    if not given and r["order_date"]:  # never hold up the invoice for this; the user is told and can correct it
        given = fmt_date(r["order_date"])
        issues.warn("delivery_date_assumed", f"The delivery date is not known, so the order date {given} is printed as "
                    "delivery date. If the order was delivered on another day, the user can give that date and the "
                    "invoice is made again with the same number.")
    if given:
        try:
            delivery = parse_date(given)
            if delivery > today or (r["order_date"] and delivery < r["order_date"]):
                raise ValueError(given)
        except ValueError:
            delivery = None
            issues.ask("delivery_date", f"Invalid delivery date: '{given}'. Use DD-MM-YYYY, not before the order "
                       "date and not after today.", "--delivery-date DD-MM-YYYY")

    groups = None
    if readable:
        if check_vat_number(r, confirmed, issues) and chosen and assign_rates(r, profile, vat_rates or {}, issues):
            groups = split_vat(r["lines"])
        if r["country"] == "NL" and not re.match(r"\d{4} ?[A-Za-z]{2} \S", r["postcode_city"]):
            issues.warn("postcode", f"Unusual customer postcode: '{r['postcode_city']}'. Compare it with the page.")
    if check_engine and not render.find_engine():
        issues.block("no_pdf_engine", render.NO_ENGINE)

    numbering = None
    if issues.status == "ok":
        if preview:
            numbering = {"number": LANGUAGES[language]["labels"]["draft"], "invoice_date": today, "reused": False,
                         "reserve_ops": [], "created_ops": []}
        else:
            numbering = plan_number(r, chosen, profile, counters, existing, delivery, today,
                                    set(confirmed), issues)
    plan = None
    if numbering:
        context = build_context(r, seller, groups, numbering["number"], numbering["invoice_date"], delivery, preview,
                                language)
        logo_asset = clean(profile.get("logo_asset"))
        name = numbering["number"] if preview else f"{LANGUAGES[language]['file']}-{numbering['number']}"
        plan = {"context": context, "logo_asset": logo_asset, "filename": f"{name}-{r['order_number']}.pdf"}
        try:
            render.build_html(context, template)
        except render.TemplateProblem as error:
            issues.block("template", f"The invoice template cannot be used: {error}")
            plan = None
        if language != "nl" and template and not re.search(r"\blabel\.|\binvoice\.language\b", template):
            issues.warn("template_language", "The custom template has fixed headings, so they are not translated. Use the "
                        "label fields, for example {{ label.invoice }}, to have them in the invoice language.")
        month = delivery.month % 12 + 1
        deadline = dt.date(delivery.year + (delivery.month == 12), month, 15)
        if numbering["invoice_date"] > deadline:
            issues.warn("late", f"The legal deadline was {fmt_date(deadline)} (the 15th of the month after delivery).")

    result = {"status": issues.status, "issues": issues.items, "warnings": issues.warnings}
    if plan:
        result.update({
            "invoice_number": numbering["number"], "reused_number": numbering["reused"],
            "profile_id": chosen, "logo_asset": plan["logo_asset"], "filename": plan["filename"],
            "invoice_language": language,
            "summary": {"customer": r["name"], "lines": plan["context"]["lines"],
                        "vat_groups": plan["context"]["vat_groups"], "totals": plan["context"]["totals"],
                        "invoice_date": fmt_date(numbering["invoice_date"]), "delivery_date": fmt_date(delivery)},
            "reserve_ops": numbering["reserve_ops"], "created_ops": numbering["created_ops"],
        })
    return result, plan


SAMPLE_PROFILE = {
    "bol_account_name": "Voorbeeldwinkel", "legal_name": "Voorbeeld Handel B.V.", "trade_name": "Voorbeeldwinkel",
    "street": "Voorbeeldstraat 1", "postcode": "1234 AB", "city": "Amsterdam", "country": "NL",
    "email": "info@voorbeeld.example", "phone": "", "website": "", "kvk": "12345678", "vat_id": "NL123456789B13",
    "oss": True, "vat_id_be": "",
    "accent_color": "#1a1a1a", "footer_text": "", "default_vat_rate": 21,
    "vat_overrides": {"8700000000028": 9}, "default_vat_rate_be": 21, "vat_overrides_be": {"8700000000028": 6},
    "counter_id": "main",
}
SAMPLE_REQUEST = {
    "order_number": "C000TEST01", "order_date": "13-10-2026", "total_incl": "51.35",
    "customer_kvk": "87654321", "customer_vat": None, "customer_name": "Test Klant",
    "customer_street": "Klantweg 25", "customer_postcode_city": "5678 CD Utrecht", "customer_country": "NL",
    "bol_account": "Voorbeeldwinkel", "language": "nl Dutch",
    "lines": [
        {"title": "Voorbeeldproduct met 21% btw", "ean": "8700000000011", "quantity": 2,
         "unit_incl": "19.50", "total_incl": "39.00"},
        {"title": "Voorbeeldproduct met 9% btw", "ean": "8700000000028", "quantity": 1,
         "unit_incl": "12.35", "total_incl": "12.35"},
    ],
}


SAMPLE_CHANGES_FR = {
    "language": "fr French", "customer_kvk": "0123.456.749", "customer_vat": "BE0123456749", "customer_name": "Client Test",
    "customer_street": "Rue de l'Exemple 25", "customer_postcode_city": "1000 Bruxelles", "customer_country": "BE",
}


def sample_context(language="nl"):
    """Made-up invoice for template checks and the preview on the settings page."""
    request = SAMPLE_REQUEST
    if language == "fr":
        titles = ("Produit d'exemple avec 21 % de TVA", "Produit d'exemple avec 6 % de TVA")
        request = {**request, **SAMPLE_CHANGES_FR,
                   "lines": [{**line, "title": title} for line, title in zip(request["lines"], titles)]}
    counters = {"main": {"data": {"prefix": "2026-", "next": 1, "padding": 4}, "version": 1}}
    result, plan = prepare(request, {"main": {"data": SAMPLE_PROFILE, "version": 1}}, counters, None,
                           delivery_date="15-10-2026", today=dt.date(2026, 10, 16), check_engine=False)
    if not plan:
        raise RuntimeError(result["issues"])
    return plan["context"]


# --- command line ----------------------------------------------------------

def parse_rate_args(values):
    """'21' applies to every line, '<EAN>=9' to one product."""
    rates = {}
    for value in values or []:
        ean, _, rate = value.rpartition("=")
        rates[ean.strip() or None] = parse_rate(rate)
    return rates


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="validate a request and plan its invoice number")
    p.add_argument("--request", required=True, help="JSON with the fields read from the page")
    p.add_argument("--profiles", required=True, help="documents of the `profiles` collection")
    p.add_argument("--counters", help="documents of the `counters` collection (not needed with --preview)")
    p.add_argument("--existing", required=True, help="document invoices/<order number>, or 'none' if it does not exist")
    p.add_argument("--profile-id")
    p.add_argument("--delivery-date", help="DD-MM-YYYY, if known; otherwise the order date is used")
    p.add_argument("--vat-rate", action="append", help="21 for all lines, or <EAN>=9; repeatable")
    p.add_argument("--language", choices=sorted(LANGUAGES), help="only if the page does not show a usable language")
    p.add_argument("--confirm", action="append", default=[], choices=["foreign_vat", "year_prefix", "total_changed"])
    p.add_argument("--template", help="custom template: HTML file or store document")
    p.add_argument("--preview", action="store_true", help="draft without a number; writes nothing")
    p.add_argument("--out", required=True, help="where to write the plan for render.py")
    c = sub.add_parser("check-profile", help="validate seller profiles")
    c.add_argument("--profiles", required=True)
    args = parser.parse_args(argv)

    try:
        profiles = load_docs(args.profiles)
        if args.command == "check-profile":
            report = {}
            for key, doc in profiles.items():
                issues = Issues()
                check_profile(doc["data"], issues)
                report[key] = {"status": issues.status, "issues": issues.items, "warnings": issues.warnings}
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report and all(v["status"] == "ok" for v in report.values()) else 2
        if not args.preview and not args.counters:
            parser.error("--counters is required unless --preview is given")
        existing = None
        if args.existing != "none":
            existing = next(iter(load_docs(args.existing).values()), None)
        result, plan = prepare(
            json.loads(Path(args.request).read_text(encoding="utf-8")), profiles,
            load_docs(args.counters) if args.counters else {}, None if args.preview else existing,
            profile_id=args.profile_id, delivery_date=args.delivery_date, vat_rates=parse_rate_args(args.vat_rate),
            confirmed=args.confirm, language=args.language, preview=args.preview,
            template=render.load_template(args.template) if args.template else None)
    except (OSError, json.JSONDecodeError, InvalidOperation, render.TemplateProblem) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if plan:
        Path(args.out).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        Path(args.out).unlink(missing_ok=True)  # never leave an older plan behind
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if plan else 2


if __name__ == "__main__":
    sys.exit(main())
