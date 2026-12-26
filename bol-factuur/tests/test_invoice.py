"""Run from the plugin folder: python3 -m unittest discover -s tests"""

import copy
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import invoice  # noqa: E402
import render  # noqa: E402
from languages import LANGUAGES, detect, fmt_eur  # noqa: E402

TODAY = dt.date(2026, 10, 16)
REQUEST = {
    "order_number": "C000TEST01", "order_date": "13-10-2026", "total_incl": "19.50",
    "customer_kvk": None, "customer_vat": None, "language": "nl Dutch", "customer_name": "Test Klant",
    "customer_street": "Voorbeeldstraat 1", "customer_postcode_city": "1234 AB Amsterdam", "customer_country": "NL",
    "bol_account": "Voorbeeldwinkel",
    "lines": [{"title": "Cosmed Alight – Enzyme Powder – 75g", "ean": "8684184600304", "quantity": 1,
               "unit_incl": "19.50", "total_incl": "19.50"}],
}


class VersionConflict(Exception):
    pass


class Store:
    """Behaves like the settings artifact: versions, atomic writes, no blind overwrite."""

    def __init__(self, **profile):
        self.docs = {
            "profiles/main": [{**invoice.SAMPLE_PROFILE, "vat_overrides": {}, "vat_overrides_be": {}, **profile}, 1],
            "counters/main": [{"prefix": "2026-", "next": 1, "padding": 4}, 1],
        }

    def collection(self, name):
        return {path.split("/")[1]: {"data": copy.deepcopy(data), "version": version}
                for path, (data, version) in self.docs.items() if path.startswith(name + "/")}

    def write(self, ops):
        for op in ops:
            current = self.docs.get(op["path"])
            if (current[1] if current else None) != op.get("ifVersion"):
                raise VersionConflict(op["path"])
        for op in ops:
            data, version = self.docs.get(op["path"], ({}, 0))
            self.docs[op["path"]] = [{**(data if op["op"] == "update" else {}), **op["data"]}, version + 1]

    def prepare(self, request=REQUEST, delivery_date="15-10-2026", today=TODAY, **kwargs):
        return invoice.prepare(request, self.collection("profiles"), self.collection("counters"),
                               self.collection("invoices").get(request["order_number"]),
                               delivery_date=delivery_date, today=today, check_engine=False, **kwargs)


def request(**changes):
    return {**copy.deepcopy(REQUEST), **changes}


def codes(result):
    return [issue["code"] for issue in result["issues"]]


class Amounts(unittest.TestCase):
    def test_example_from_spec(self):
        result, _ = Store().prepare()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["summary"]["totals"],
                         {"net": "€\u00a016,12", "vat": "€\u00a03,38", "gross": "€\u00a019,50"})

    def test_mixed_rates_add_up_to_the_cent(self):
        lines = [(Decimal(cents) / 100, rate) for cents, rate in
                 [(999, 21), (1, 21), (333, 9), (1995, 21), (777, 9), (12345, 21), (10, 9)]]
        rows = [{"gross": gross, "rate": Decimal(rate)} for gross, rate in lines]
        groups = invoice.split_vat(rows)
        self.assertEqual(sum(g["net"] + g["vat"] for g in groups), sum(gross for gross, _ in lines))
        for group in groups:
            self.assertEqual(sum(r["net"] for r in rows if r["rate"] == group["rate"]), group["net"])

    def test_rounding_difference_goes_to_largest_line(self):
        rows = [{"gross": Decimal("0.03"), "rate": Decimal(21)} for _ in range(10)]
        rows.append({"gross": Decimal("5.00"), "rate": Decimal(21)})
        invoice.split_vat(rows)
        self.assertEqual([r["net"] for r in rows[:10]], [Decimal("0.02")] * 10)
        self.assertEqual(rows[10]["net"], Decimal("4.18"))  # 5.30 / 1.21 = 4.38, minus 0.20

    def test_mixed_order_with_ean_exception(self):
        r = request(total_incl="51.35", lines=copy.deepcopy(invoice.SAMPLE_REQUEST["lines"]))
        result, plan = Store(vat_overrides={"8700000000028": 9}).prepare(r)
        self.assertEqual([g["rate"] for g in plan["context"]["vat_groups"]], ["21%", "9%"])
        self.assertEqual(result["summary"]["totals"]["gross"], "€\u00a051,35")

    def test_unit_price_shows_more_decimals_only_when_needed(self):
        self.assertEqual(invoice.fmt_unit(Decimal("32.23"), 2), "€\u00a016,1150")
        self.assertEqual(invoice.fmt_unit(Decimal("32.24"), 2), "€\u00a016,12")

    def test_money_formats(self):
        for text, value in [("€ 1.234,56", "1234.56"), ("€\u00a019,50", "19.50"), (19.5, "19.50"), ("7", "7.00")]:
            self.assertEqual(invoice.parse_money(text), Decimal(value))
        for text in ("1.234", "abc", "-5,00", "1,234", "1.23,45"):
            with self.assertRaises(ValueError, msg=text):
                invoice.parse_money(text)

    def test_totals_that_do_not_match_stop(self):
        result, plan = Store().prepare(request(total_incl="22.45"))
        self.assertEqual((result["status"], codes(result), plan), ("blocked", ["order_total"], None))
        r = request()
        r["lines"][0]["quantity"] = 2
        self.assertIn("line_total", codes(Store().prepare(r)[0]))


class Numbering(unittest.TestCase):
    def test_same_order_keeps_number_and_date(self):
        store = Store()
        first, _ = store.prepare()
        store.write(first["reserve_ops"])
        store.write(first["created_ops"])
        again, plan = store.prepare(delivery_date=None, today=TODAY + dt.timedelta(days=30))
        self.assertEqual(again["invoice_number"], "2026-0001")
        self.assertEqual(plan["context"]["invoice"]["date"], "16-10-2026")
        self.assertEqual((again["reserve_ops"], again["created_ops"]), ([], []))
        self.assertEqual(store.docs["counters/main"][0]["next"], 2)

    def test_two_orders_get_consecutive_numbers(self):
        store, numbers = Store(), []
        for order in ("C000TEST01", "C000TEST02"):
            result, _ = store.prepare(request(order_number=order))
            store.write(result["reserve_ops"])
            numbers.append(result["invoice_number"])
        self.assertEqual(numbers, ["2026-0001", "2026-0002"])

    def test_failed_pdf_keeps_number_for_next_try(self):
        store = Store()
        store.write(store.prepare()[0]["reserve_ops"])  # reserved, then the PDF fails
        retry, _ = store.prepare(delivery_date="14-10-2026")
        self.assertEqual((retry["invoice_number"], retry["reused_number"]), ("2026-0001", True))
        store.write(retry["reserve_ops"])
        store.write(retry["created_ops"])
        record = store.docs["invoices/C000TEST01"][0]
        self.assertEqual((record["status"], record["delivery_date"]), ("created", "14-10-2026"))

    def test_parallel_sessions_cannot_share_a_number(self):
        store = Store()
        a, _ = store.prepare(request(order_number="C000TEST01"))
        b, _ = store.prepare(request(order_number="C000TEST02"))
        store.write(a["reserve_ops"])
        with self.assertRaises(VersionConflict):
            store.write(b["reserve_ops"])
        self.assertNotIn("invoices/C000TEST02", store.docs)

    def test_lowered_counter_cannot_repeat_a_number(self):
        store = Store()
        store.write(store.prepare()[0]["reserve_ops"])
        store.docs["counters/main"][0]["next"] = 1
        with self.assertRaises(VersionConflict) as caught:
            store.write(store.prepare(request(order_number="C000TEST02"))[0]["reserve_ops"])
        self.assertEqual(str(caught.exception), "numbers/2026-0001")

    def test_changed_total_after_invoice_asks(self):
        store = Store()
        first, _ = store.prepare()
        store.write(first["reserve_ops"])
        store.write(first["created_ops"])
        r = request(total_incl="10.00")
        r["lines"][0].update(unit_incl="10.00", total_incl="10.00")
        self.assertEqual(codes(store.prepare(r)[0]), ["total_changed"])
        self.assertEqual(store.prepare(r, confirmed=["total_changed"])[0]["status"], "ok")

    def test_new_year_asks_before_using_old_prefix(self):
        store, january = Store(), dt.date(2027, 1, 2)
        self.assertEqual(codes(store.prepare(today=january)[0]), ["year_prefix"])
        self.assertEqual(store.prepare(today=january, confirmed=["year_prefix"])[0]["invoice_number"], "2026-0001")

    def test_preview_reserves_nothing(self):
        result, plan = Store().prepare(preview=True)
        self.assertEqual((result["reserve_ops"], result["created_ops"]), ([], []))
        self.assertEqual(plan["context"]["invoice"]["number"], "CONCEPT")

    def test_number_format(self):
        self.assertEqual(invoice.format_number({"prefix": "F", "next": 12345, "padding": 4}), "F12345")
        for bad in ({"prefix": "a/b", "next": 1}, {"prefix": "", "next": 0}, {"prefix": "", "next": "3"}):
            with self.assertRaises(ValueError):
                invoice.format_number(bad)


class Stops(unittest.TestCase):
    def belgian(self, **changes):
        return request(**{"customer_country": "BE", "customer_postcode_city": "1000 Brussel", **changes})

    def test_belgian_customer_gets_belgian_vat_without_questions(self):
        result, plan = Store().prepare(self.belgian())
        self.assertEqual((result["status"], result["warnings"]), ("ok", []))
        self.assertEqual(plan["context"]["vat_groups"][0]["rate"], "21%")
        self.assertEqual(plan["context"]["customer"]["country"], "België")
        result, _ = Store(default_vat_rate_be=6).prepare(self.belgian())
        self.assertEqual(result["summary"]["vat_groups"][0]["rate"], "6%")

    def test_belgian_business_customer_gets_an_invoice(self):
        for number in ("BE 0123.456.749", "0123456749"):
            result, _ = Store().prepare(self.belgian(customer_vat=number))
            self.assertEqual((result["status"], [w["code"] for w in result["warnings"]]), ("ok", ["be_vat_number"]), number)
            self.assertEqual(len(result["reserve_ops"]), 3)
        self.assertEqual(codes(Store().prepare(self.belgian(customer_vat="DE123456789"))[0]), ["foreign_vat"])

    def test_oss_decides_which_vat_number_is_printed(self):
        def printed(store, r):
            result, plan = store.prepare(r)
            self.assertEqual(result["status"], "ok", result["issues"])
            return plan["context"]["seller"]["vat_id"]
        dutch, belgian = "NL123456789B13", "BE0123456749"
        for on in ({}, {"oss": True, "vat_id_be": belgian}, {"oss": None}):
            self.assertEqual([printed(Store(**on), r) for r in (request(), self.belgian())], [dutch, dutch], on)
        for typed in ("BE 0123.456.749", "0123456749"):
            store = Store(oss=False, vat_id_be=typed)
            self.assertEqual([printed(store, r) for r in (request(), self.belgian())], [dutch, belgian], typed)
            french = self.belgian(language="fr French", customer_vat="BE0123456749")
            self.assertEqual(printed(store, french), belgian)

    def test_belgian_vat_number_is_needed_only_for_belgium(self):
        for number, code in (("", "seller_vat_id_be"), ("NL123456789B13", "seller_vat_id_be"), ("BE2123456789", "seller_vat_id_be")):
            store = Store(oss=False, vat_id_be=number)
            self.assertEqual(codes(store.prepare(self.belgian())[0]), [code], number)
            self.assertEqual(store.prepare()[0]["status"], "ok", number)
        result, _ = Store(oss=False, vat_id_be="BE0123456789").prepare(self.belgian())
        self.assertEqual((result["status"], [w["code"] for w in result["warnings"]]), ("ok", ["seller_vat_checksum"]))
        issues = invoice.Issues()
        invoice.check_profile({**invoice.SAMPLE_PROFILE, "oss": False}, issues)
        self.assertEqual([i["code"] for i in issues.items], ["seller_vat_id_be"])

    def test_dutch_exception_is_not_used_for_belgium(self):
        ean = REQUEST["lines"][0]["ean"]
        store = Store(vat_overrides={ean: 9})
        self.assertEqual(store.prepare()[0]["summary"]["vat_groups"][0]["rate"], "9%")
        self.assertEqual(codes(store.prepare(self.belgian())[0]), ["foreign_rate"])
        self.assertEqual(store.prepare(self.belgian(), vat_rates={ean: Decimal(6)})[0]["status"], "ok")
        result, _ = Store(vat_overrides={ean: 9}, vat_overrides_be={ean: 6}).prepare(self.belgian())
        self.assertEqual(result["summary"]["vat_groups"][0]["rate"], "6%")

    def test_belgian_default_is_asked_when_it_cannot_be_known(self):
        self.assertEqual(Store(default_vat_rate_be=None).prepare(self.belgian())[0]["status"], "ok")
        self.assertEqual(codes(Store(default_vat_rate=9, default_vat_rate_be=None).prepare(self.belgian())[0]), ["foreign_rate"])
        self.assertEqual(codes(Store().prepare(self.belgian(), vat_rates={None: Decimal(19)})[0]), ["vat_rate"])

    def test_foreign_vat_number_needs_a_decision(self):
        r = request(customer_country="DE", customer_vat="DE123456789", customer_postcode_city="10115 Berlin")
        self.assertEqual(codes(Store().prepare(r)[0]), ["foreign_vat"])
        self.assertEqual(codes(Store().prepare(r, confirmed=["foreign_vat"])[0]), ["foreign_rate"])
        result, _ = Store().prepare(r, confirmed=["foreign_vat"], vat_rates={None: Decimal(19)})
        self.assertEqual(result["status"], "ok")

    def test_other_countries_need_a_rate_for_every_line(self):
        r = request(customer_country="LU", customer_postcode_city="1111 Luxembourg", total_incl="51.35",
                    lines=copy.deepcopy(invoice.SAMPLE_REQUEST["lines"]))
        self.assertEqual(codes(Store().prepare(r)[0]), ["foreign_rate"])
        self.assertEqual(codes(Store().prepare(r, vat_rates={"8700000000028": Decimal(3)})[0]), ["foreign_rate"])
        self.assertEqual(Store().prepare(r, vat_rates={None: Decimal(17)})[0]["status"], "ok")

    def test_dutch_rates_only_for_dutch_customers(self):
        self.assertEqual(codes(Store().prepare(vat_rates={None: Decimal(19)})[0]), ["vat_rate"])
        self.assertEqual(codes(Store(default_vat_rate=0).prepare()[0]), ["vat_zero"])

    def test_delivery_date(self):
        for value in ("12-10-2026", "17-10-2026", "2026-10-15", "31-02-2026"):
            self.assertEqual(codes(Store().prepare(delivery_date=value)[0]), ["delivery_date"], value)

    def test_unknown_delivery_date_does_not_stop_the_invoice(self):
        store = Store()
        result, plan = store.prepare(delivery_date=None)
        self.assertEqual((result["status"], [w["code"] for w in result["warnings"]]), ("ok", ["delivery_date_assumed"]))
        self.assertEqual(plan["context"]["invoice"]["delivery_date"], "13-10-2026")  # the order date
        store.write(result["reserve_ops"])
        store.write(result["created_ops"])
        corrected, plan = store.prepare(delivery_date="15-10-2026")
        self.assertEqual((corrected["invoice_number"], corrected["warnings"]), ("2026-0001", []))
        self.assertEqual(plan["context"]["invoice"]["delivery_date"], "15-10-2026")
        store.write(corrected["reserve_ops"])
        self.assertEqual(store.docs["invoices/C000TEST01"][0]["delivery_date"], "15-10-2026")
        self.assertEqual(store.docs["counters/main"][0]["next"], 2)

    def test_unknown_account_asks(self):
        self.assertEqual(codes(Store().prepare(request(bol_account="Andere winkel"))[0]), ["profile"])
        self.assertEqual(Store().prepare(request(bol_account=None), profile_id="main")[0]["status"], "ok")

    def test_missing_page_fields_ask(self):
        result, _ = Store().prepare(request(customer_street="-", total_incl="??"))
        self.assertEqual(codes(result), ["unreadable"])
        self.assertIn("customer_street", result["issues"][0]["message"])

    def test_seller_profile(self):
        for change, code in [({"legal_name": ""}, "seller_incomplete"), ({"email": "", "phone": ""}, "seller_incomplete"),
                             ({"street": "Postbus 12"}, "seller_po_box"), ({"kvk": "123"}, "seller_kvk"),
                             ({"vat_id": "123456789B01"}, "seller_vat_id"),
                             ({"footer_text": "Rekening NL91 ABNA 0417 1643 00"}, "iban")]:
            self.assertIn(code, codes(Store(**change).prepare()[0]), change)
        result, _ = Store(vat_id="NL123456789B01").prepare()
        self.assertEqual((result["status"], result["warnings"][0]["code"]), ("ok", "seller_vat_checksum"))


class Template(unittest.TestCase):
    def setUp(self):
        self.context = invoice.sample_context()
        self.source = render.DEFAULT_TEMPLATE.read_text(encoding="utf-8")

    def test_page_text_is_escaped(self):
        r = request(customer_name="<script>alert(1)</script>")
        r["lines"][0]["title"] = "{{ seller.kvk }} <b>x</b>"
        _, plan = Store().prepare(r)
        html = render.build_html(plan["context"])
        self.assertNotIn("<script", html)
        self.assertIn("{{ seller.kvk }} &lt;b&gt;x&lt;/b&gt;", html)

    def test_custom_template_must_keep_legal_fields(self):
        with self.assertRaisesRegex(render.TemplateProblem, "delivery date"):
            render.build_html(self.context, self.source.replace("{{ invoice.delivery_date }}", ""))

    def test_custom_template_may_not_print_an_iban(self):
        with self.assertRaisesRegex(render.TemplateProblem, "IBAN"):
            render.build_html(self.context, self.source.replace("</body>", "<p>NL91ABNA0417164300</p></body>"))

    def test_broken_template_is_reported(self):
        for source in (self.source.replace("{% endfor %}", "", 1), self.source.replace("totals.net", "totals.nett")):
            with self.assertRaises(render.TemplateProblem):
                render.build_html(self.context, source)
        with self.assertRaises(render.TemplateProblem):
            render.build_html(self.context, "<head></head>{{ ''.__class__.__mro__ }}")

    def test_vat_id_is_not_mistaken_for_iban(self):
        self.assertIsNone(render.find_iban("Btw-id NL123456789B13 EAN 8684184600304 BE0123456789"))
        self.assertTrue(render.find_iban("BE68 5390 0754 7034"))


class Language(unittest.TestCase):
    def french(self, **changes):
        return request(**{"language": "fr French", "customer_country": "BE", "customer_kvk": "0123.456.749",
                          "customer_postcode_city": "1000 Bruxelles", **changes})

    def test_language_comes_from_the_page(self):
        for text, code in [("nl Dutch", "nl"), ("Dutch", "nl"), ("nl-BE", "nl"), ("Nederlands", "nl"), ("fr French", "fr"),
                           ("fr-BE", "fr"), ("Français", "fr"), ("Frans", "fr"), ("de German", None), ("", None),
                           (None, None), ("Dutch / French", None)]:
            self.assertEqual(detect(text), code, text)

    def test_french_invoice(self):
        result, plan = Store().prepare(self.french(), vat_rates={None: Decimal(21)})
        self.assertEqual((result["status"], result["invoice_language"]), ("ok", "fr"))
        self.assertEqual(result["filename"], "Facture-2026-0001-C000TEST01.pdf")
        html = render.build_html(plan["context"])
        for text in ('lang="fr"', "Facture", "16,12\u00a0€", "21\u00a0%", "15/10/2026", "Pays-Bas", "Belgique", "N° d&#39;entreprise"):
            self.assertIn(text, html)
        for text in ("Factuur", "btw", "Btw", "Leverdatum", "Nederland", "KVK-nummer"):
            self.assertNotIn(text, html)
        self.assertEqual(result["summary"]["invoice_date"], "16-10-2026")
        self.assertEqual(result["reserve_ops"][1]["data"]["invoice_date"], "16-10-2026")  # stored the same in any language

    def test_both_languages_have_the_same_texts(self):
        nl, fr = LANGUAGES["nl"], LANGUAGES["fr"]
        self.assertEqual(nl.keys(), fr.keys())
        self.assertEqual(nl["labels"].keys(), fr["labels"].keys())
        self.assertEqual(nl["countries"].keys(), fr["countries"].keys())

    def test_unclear_language_asks(self):
        self.assertEqual(codes(Store().prepare(request(language="de German"))[0]), ["language"])
        self.assertEqual(codes(Store().prepare(request(language=None))[0]), ["language"])
        self.assertEqual(Store().prepare(request(language=None), language="nl")[0]["invoice_language"], "nl")

    def test_french_amounts(self):
        self.assertEqual(fmt_eur(Decimal("1234.5"), language="fr"), "1\u00a0234,50\u00a0€")
        self.assertEqual(fmt_eur(Decimal("1234.5")), "€\u00a01.234,50")

    def test_footer_text_per_language(self):
        rates = {None: Decimal(21)}
        result, plan = Store(footer_text="Bedankt", footer_text_fr="Merci").prepare(self.french(), vat_rates=rates)
        self.assertEqual((plan["context"]["seller"]["footer_lines"], result["warnings"]), (["Merci"], []))
        result, plan = Store(footer_text="Bedankt").prepare(self.french(), vat_rates=rates)
        self.assertEqual(plan["context"]["seller"]["footer_lines"], [])
        self.assertEqual([w["code"] for w in result["warnings"]], ["footer_language"])
        self.assertIn("iban", codes(Store(footer_text_fr="Compte NL91 ABNA 0417 1643 00").prepare()[0]))

    def test_fixed_headings_in_a_custom_template_are_reported(self):
        fixed = re.sub(r"\{\{ label\.\w+ \}\}", "Factuur", render.DEFAULT_TEMPLATE.read_text(encoding="utf-8")).replace("{{ invoice.language }}", "nl")
        result, _ = Store().prepare(self.french(), vat_rates={None: Decimal(21)}, template=fixed)
        self.assertEqual((result["status"], [w["code"] for w in result["warnings"]]), ("ok", ["template_language"]))
        self.assertEqual(Store().prepare(template=fixed)[0]["warnings"], [])

    def test_draft_is_marked_in_the_invoice_language(self):
        result, plan = Store().prepare(self.french(), vat_rates={None: Decimal(21)}, preview=True)
        self.assertEqual(result["filename"], "BROUILLON-C000TEST01.pdf")
        self.assertIn(">BROUILLON</div>", render.build_html(plan["context"]))


@unittest.skipUnless(render.find_engine(), "no PDF engine")
class Pdf(unittest.TestCase):
    def test_french_pdf_has_all_fields(self):
        context = invoice.sample_context("fr")
        with tempfile.TemporaryDirectory() as tmp:
            target, _ = render.write_pdf(render.build_html(context), Path(tmp, "f.pdf"))
            if not shutil.which("pdftotext"):
                self.skipTest("pdftotext not installed")
            text = subprocess.run(["pdftotext", "-layout", str(target), "-"], capture_output=True, text=True).stdout
        text = " ".join(text.split())
        for label, value in render.required_fields(context):
            self.assertIn(" ".join(value.split()), text, label)
        for value in ("Date de livraison", "Total TVA comprise", "Page 1 sur 1"):
            self.assertIn(value, text)

    def test_pdf_has_all_fields_and_no_iban(self):
        store = Store(footer_text="Bedankt voor uw bestelling.")
        r = request(customer_kvk="87654321", customer_vat="NL123456789B13")
        _, plan = store.prepare(r)
        with tempfile.TemporaryDirectory() as tmp:
            target, size = render.write_pdf(render.build_html(plan["context"]), Path(tmp, plan["filename"]))
            self.assertEqual(target.name, "Factuur-2026-0001-C000TEST01.pdf")
            self.assertLess(size, 2_000_000)
            if not shutil.which("pdftotext"):
                self.skipTest("pdftotext not installed")
            text = subprocess.run(["pdftotext", "-layout", str(target), "-"], capture_output=True, text=True).stdout
        text = " ".join(text.split())
        for label, value in render.required_fields(plan["context"]):
            self.assertIn(" ".join(value.split()), text, label)
        self.assertIsNone(render.find_iban(text))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class SettingsPage(unittest.TestCase):
    def test_preview_renderer_matches_jinja(self):
        """The settings page previews templates with its own small renderer."""
        from jinja2 import Environment
        page = (ROOT / "templates" / "settings.html").read_text(encoding="utf-8")
        code = page.split("/* renderer:start */")[1].split("/* renderer:end */")[0]
        extra = ("{# note #}{% for l in lines %}{{ loop.index }}{% if not loop.last %}, {% else %}.{% endif %}{% endfor %}"
                 "{% if customer.vat_id and seller.kvk %}a{% elif invoice.preview or seller.kvk == '12345678' %}b{% endif %}"
                 "{% if vat_groups[0].rate != \"9%\" %}<c>{{ customer.name }}{% endif %}")
        context = {**self.context(), "customer": {**self.context()["customer"], "name": "A & <B> \"'"}}
        default = render.DEFAULT_TEMPLATE.read_text(encoding="utf-8")
        for source, context in ((default, context), (extra, context), (default, invoice.sample_context("fr"))):
            script = code + "\nconst [s, c] = JSON.parse(require('fs').readFileSync(0));process.stdout.write(renderTemplate(s, c));"
            done = subprocess.run(["node", "-e", script], input=json.dumps([source, context]),
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            expected = Environment(autoescape=True, trim_blocks=True, lstrip_blocks=True).from_string(source).render(context)
            self.assertEqual("".join(done.stdout.split()), "".join(expected.split()))

    def context(self):
        context = invoice.sample_context()
        context["seller"]["logo"] = ""
        return context


if __name__ == "__main__":
    unittest.main()
