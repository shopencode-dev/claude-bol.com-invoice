# bol-factuur: bol.com invoice generator for Claude

Makes a PDF invoice from the bol.com invoice request open in your browser, with your own seller details, logo, sequential numbering and HTML template. The invoice is in Dutch or French, after the customer's language on the page. Claude talks to you in the language you write in. The settings page is in English.

This is not an official bol.com product and is not made or endorsed by bol.com.

## Install

On claude.ai, open [Customize > Plugins](https://claude.ai/customize/plugins), choose **Add > Add marketplace** and enter `shopencode-dev/claude-bol.com-invoice`. In Claude Code:

```text
/plugin install bol-factuur --marketplace shopencode-dev/claude-bol.com-invoice
```

## Use

| Command | What it does |
|---|---|
| `/bol-factuur:invoice-settings` | Sets up or opens your private settings page |
| `/bol-factuur:create-invoice` | Makes the invoice for the open request, or a draft if you ask for one |

You can also just ask in your own words. The invoice request is a page like `https://partner.bol.com/sdd/invoice-requests/upload/...`. You upload the PDF and click **Save invoice** yourself.

## Delivery date

A Dutch invoice shows the delivery date, but the bol.com page does not. Claude does not hold up the invoice for it: the order date is printed as delivery date, and Claude tells you so. If the order was delivered on another day, give Claude that date, for example "delivered on 15-10-2026". The invoice is made again with the same number.

## Settings page

| Section | What you do there |
|---|---|
| Seller details | Legal name, address, KVK number, VAT numbers, OSS and contact details, checked as you type |
| Logo and style | Upload a PNG, JPG or SVG logo, choose a colour, and add a footer text in Dutch and French |
| Next invoice number | Prefix, number and digits, for example `2026-0001` |
| VAT rates | A default for the Netherlands and one for Belgium, with exceptions per product by EAN |
| Invoice template | Change the HTML and CSS beside a live preview in Dutch or French |
| Invoices made | List of the numbers given out |

With several bol.com accounts, add a seller for each. Claude picks the right one from the account name at the top right of the partner panel.

## Invoice language

bol.com shows the customer's language on the invoice request, for example `nl Dutch` or `fr French`. The headings, dates, amounts and country names on the invoice follow it. If the page shows no language or another one, Claude asks you to choose Dutch or French.

One template serves both languages. Headings come from label fields such as `{{ label.invoice }}`, which print "Factuur" or "Facture". For your own text, use `{% if invoice.language == "fr" %}`.

## Customers in Belgium

An order for Belgium gets a normal invoice with Belgian VAT. The default is 21%; choose another rate, or a rate per product, on the settings page. The OSS checkbox there decides which of your VAT numbers is printed:

| I use OSS (One Stop Shop) | Customer in the Netherlands | Customer in Belgium |
|---|---|---|
| On (default) | Dutch VAT number | Dutch VAT number |
| Off | Dutch VAT number | Your Belgian VAT number |

With OSS off and no Belgian VAT number filled in, Claude makes no invoice for Belgium and asks you to add the number. Invoices for the Netherlands still work. If you have no Belgian VAT number and charge Dutch VAT in Belgium, leave the checkbox on and choose the Dutch rates for Belgium.

This also applies to a Belgian customer with a VAT number, and Claude then mentions that it is not a 0% intra-Community invoice. OSS itself covers sales to consumers, so check with your accountant how you report sales to businesses. The plugin is for sellers established in the Netherlands. If your company also has an establishment in Belgium, Belgian e-invoicing through Peppol may be required.

## What it guarantees

- The same order always gets the same number and invoice date. If making the PDF fails, the number stays reserved for that order, so the series has no gap.
- A number cannot be given out twice, even if the counter is lowered by hand.
- If the amounts do not add up to the cent, no invoice is made and you see the difference.
- A custom template is refused if a required field is missing or an IBAN is shown.

## When it stops

| Situation | What happens |
|---|---|
| VAT number from outside the Netherlands and Belgium | You decide. 0% intra-Community invoices are not supported |
| Customer outside the Netherlands and Belgium | Claude asks for the VAT rate |
| Product with a VAT exception, but no Belgian rate saved | Claude asks for the Belgian rate |
| Customer's language missing or not Dutch or French | Claude asks which of the two to use |
| New year, but the prefix has the old year | Claude asks whether to start a new series |

It makes no credit notes. The rules follow the bol.com and Belastingdienst pages; this is not legal or tax advice.

## Your data

- Seller details, logo and invoice records are on the page `bol-factuur settings` in your own Claude account. It is private unless you share it.
- The records hold order numbers, invoice numbers, dates and totals. Customer names and addresses are not saved.
- Claude reads the details in the invoice request as part of your chat.
- The plugin has no server of its own. The scripts do not use the network, and nothing from outside is loaded while the PDF is made. The settings page loads only its font, from Google Fonts.

## Requirements

Python 3.9 or later, Jinja2, and Chrome or Chromium. Without Chrome, WeasyPrint 70 also works.

## Development

```bash
python3 -m unittest discover -s tests
```

The default invoice is `templates/factuur.html` and the settings page is `templates/settings.html`. `scripts/invoice.py` validates, calculates and numbers, `scripts/languages.py` holds the Dutch and French texts, `scripts/render.py` makes the PDF and `scripts/settings_page.py` builds the settings page.
