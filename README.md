# bol.com invoice generator: Dutch and French PDF invoices with Claude

**bol-factuur** is a free, open-source Claude plugin for bol.com sellers. Open an invoice request in the bol.com partner panel, ask Claude to create the invoice, and get a PDF invoice with your own company details, logo, VAT breakdown and sequential invoice number. The invoice is in Dutch (*factuur*) or French (*facture*), whichever language bol.com shows for the customer.

Talk to Claude in any language: English, Dutch, German, French, Turkish or whichever you prefer. That does not change the language of the invoice.

[Install](#install-the-bolcom-invoice-plugin) · [How it works](#how-to-create-a-bolcom-invoice) · [Invoice template](#customise-the-invoice-template) · [FAQ](#frequently-asked-questions) · [Nederlands](#factuur-maken-voor-bolcom) · [Français](#créer-une-facture-pour-bolcom)

| Dutch customer | French-speaking customer |
|---|---|
| ![Example of a Dutch bol.com invoice (factuur) with logo, KVK number, btw-id and VAT of 21% and 9%](docs/bol-com-invoice-example.png) | ![Example of a French bol.com invoice (facture) with logo, TVA number and VAT of 21% and 6%](docs/bol-com-facture-example.png) |

## Features

- **Reads the bol.com invoice request** from the page you have open: order number, customer, products, EANs and prices.
- **Picks the invoice language automatically**, Dutch or French, from the customer's language on the page.
- **Prints the seller details a Dutch invoice needs:** legal name, address, KVK number, VAT identification number (btw-id) and contact details.
- **Puts your logo on the invoice**, from a PNG, JPG or SVG file.
- **Uses the right VAT rate and number per country**, with OSS or with a separate Belgian VAT number.
- **Splits VAT to the cent**, including orders with more than one rate.
- **Numbers invoices sequentially.** An order keeps its number, and a number is never used twice.
- **Lets you edit the HTML and CSS template** with a live A4 preview in both languages.
- **Supports several seller accounts**, each with its own details and logo.
- **Stops instead of guessing** when totals do not match, a required field is missing or the VAT treatment is unclear.

## Install the bol.com invoice plugin

**On claude.ai**

1. Open [claude.ai/customize/plugins](https://claude.ai/customize/plugins).
2. Choose **Add > Add marketplace** and enter `shopencode-dev/claude-bol.com-invoice`.
3. Install **bol-factuur** from the list.

**In Claude Code**

```text
/plugin install bol-factuur --marketplace shopencode-dev/claude-bol.com-invoice
```

## How to create a bol.com invoice

1. **Set up once.** Run `/bol-factuur:invoice-settings`. Claude makes a private settings page for you. Enter your seller details, upload your logo, choose your next invoice number and click **Save**.
2. **Open the invoice request** in your browser: `https://partner.bol.com/sdd/invoice-requests/upload/...`
3. **Ask Claude** to create the invoice, in your own words, or run `/bol-factuur:create-invoice`.
4. **Check the delivery date.** It is not on the bol.com page, so the order date is used. If the order arrived on another day, tell Claude the date and you get a corrected PDF with the same number.
5. **Upload the PDF** to the bol.com page, check it and click **Save invoice** yourself.

To try it without using an invoice number, ask for a draft. The PDF then has CONCEPT printed across it.

![Settings page of the bol.com invoice generator with seller details, KVK and VAT fields and a live invoice preview](docs/invoice-settings.png)

## Customise the invoice template

The default is a clean A4 invoice. One template serves both Dutch and French. Change its HTML and CSS on the settings page, or ask Claude to do it, for example "make the heading smaller and move the logo to the right". The preview updates as you type.

A template is only accepted if every required field is still visible, so a design change cannot remove your KVK number, btw-id or VAT amounts by accident.

## Frequently asked questions

### What does a Dutch bol.com invoice need to show?

The plugin prints the seller's legal name, address, KVK number and VAT identification number, the customer's name and address, invoice number, invoice date, delivery date, products, quantities, prices excluding VAT, VAT rate and amount, and the total. It also prints the bol.com order number. The rules come from the [Dutch Tax Administration](https://www.belastingdienst.nl/wps/wcm/connect/bldcontentnl/belastingdienst/zakelijk/btw/administratie_bijhouden/facturen_maken/factuureisen/factuureisen) and the [bol.com partner platform](https://partnerplatform.bol.com/en/need-help/finance/invoice-business-customers/).

### In which language is the invoice?

In the customer's language: Dutch or French, the two languages bol.com shows on invoice requests. Headings, dates, amounts and country names all follow it. You can write to Claude in any language without changing the invoice.

### Can I add my IBAN to the invoice?

No. bol.com does not allow a bank account number on these invoices, so the plugin refuses to print one.

### Does it upload the invoice to bol.com for me?

No. You download the PDF, upload it and click **Save invoice** yourself, so you always see the invoice before the customer does.

### Does it work for customers in Belgium?

Yes, for consumers and businesses. A customer in Belgium gets an invoice in Dutch or French with the Belgian VAT rate. If you use the One Stop Shop (OSS), your Dutch VAT number is printed. If not, turn OSS off on the settings page and enter your Belgian VAT number, which is then used for customers in Belgium. More in the [plugin documentation](bol-factuur/README.md#customers-in-belgium).

### Which invoices are not supported?

Credit notes (*creditfacturen*) and 0% intra-Community invoices. If the customer has a VAT number from outside the Netherlands and Belgium, Claude asks you first.

### Where is my data stored?

Your seller details, logo and invoice records are on a private page in your own Claude account. The records hold order numbers, invoice numbers, dates and totals, but no customer names or addresses. The plugin has no server of its own. Claude reads the invoice request as part of your chat. More in the [plugin documentation](bol-factuur/README.md#your-data).

### Is this an official bol.com plugin?

No. It is an independent project by Shopencode, not made or endorsed by bol.com. It gives no legal or tax advice; ask your accountant when in doubt.

## Factuur maken voor bol.com

Verkoop je via bol.com en vraagt een zakelijke klant om een factuur? Open het factuurverzoek in het partnerplatform en vraag Claude in het Nederlands om de factuur te maken. Je krijgt een pdf met je eigen logo, bedrijfsgegevens, KVK-nummer, btw-id, btw-specificatie en een opvolgend factuurnummer. Je uploadt de factuur daarna zelf bij bol.com.

## Créer une facture pour bol.com

Vous vendez sur bol.com et un client francophone demande une facture ? Ouvrez la demande de facture sur la plateforme partenaire et demandez à Claude, en français, de créer la facture. Vous recevez un PDF en français avec votre logo, vos coordonnées, votre numéro de TVA, le détail de la TVA et un numéro de facture séquentiel. Vous l'envoyez ensuite vous-même sur bol.com.

## Contributing

Found a bug or missing something? [Open an issue](https://github.com/shopencode-dev/claude-bol.com-invoice/issues). Leave real customer details out of it. Technical notes are in the [plugin documentation](bol-factuur/README.md#development).

## License

[MIT](LICENSE)
