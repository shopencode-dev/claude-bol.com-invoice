---
name: invoice-settings
description: Sets up, opens or updates the settings page of the bol-factuur plugin, with seller details (legal name, address, KVK number, Dutch and Belgian VAT number, OSS), logo, invoice number series, VAT rates and the HTML invoice template. Use when the user asks, in any language, to change these, for example "invoice settings", "add my logo", "change my KVK number", "edit the invoice template" or "factuur instellingen", or when there is no settings page yet.
---

# Invoice settings

Write everything the user reads in the language of their latest message, whatever that language is. This file, the script messages and the settings page are in English: translate what you pass on, and name buttons and headings as they appear on the page, with a translation if that helps.

First read `${CLAUDE_PLUGIN_ROOT}/references/store.md` and look for the settings page. If the path is not filled in, search for `bol-factuur/references/store.md`.

## No page yet: set it up

1. Build the page in the working directory:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/settings_page.py" --out bol-factuur-settings/index.html
   ```
2. Publish it as `index.html` with the exact title `bol-factuur settings` and the icon `invoice`. Do not write the file by hand or shorten it.
3. Declare exactly these capabilities. The rules keep the records open to the owner only, even if the page is shared:
   ```json
   {"db": {"rules": [{"path": "", "read": "owner", "write": "owner"}]}, "assets": {}}
   ```
4. Give the link. Ask the user to fill in their details and logo, to choose a next number that does not clash with their existing invoices, and to click **Save**.

Do not add sample or empty records; the documents are created when the user saves for the first time.

## The page exists

Give its link. Read the first 12 lines of the page: if `bol-factuur-version` is older than the version in `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`, build the page again and publish it as a new version of the same artifact, with the title `bol-factuur settings`. The records are kept.

## The user gives a value in the chat

If the user gives a value or a logo in the chat, you can save it without sending them to the page.

- **Seller details:** read the `profiles` collection and change only the fields the user named. The first profile has the id `main` and `counter_id` `main`; ask for the prefix and first number of `counters/main`, never guess them. The footer text has two fields: `footer_text` for Dutch and `footer_text_fr` for French invoices. Before writing, put the new profile in a file, check it and pass on any problems:
  ```bash
  python3 "${CLAUDE_PLUGIN_ROOT}/scripts/invoice.py" check-profile --profiles profile.json
  ```
- **VAT numbers:** `vat_id` is the Dutch number. With `oss` `true` it is used for both countries. With `oss` `false`, invoices for customers in Belgium carry `vat_id_be`. If the user gives a Belgian VAT number, ask whether they use OSS before you change `oss`.
- **Logo:** PNG or JPG, preferably at most 1200 x 500 pixels. Upload it with `upload_asset` and write the returned id to `logo_asset` of the profile.
- **Next number:** write only the value the user gave. Refuse it if `numbers` holds this number or a higher one with the same prefix, and say which number was used last.

Sum up briefly what you saved.

## Template

The user can change the template in the **Invoice template** section of the page. If they ask you to do it:

1. Copy `templates/main` if it exists, else `${CLAUDE_PLUGIN_ROOT}/templates/factuur.html`, and edit the copy. Do not change the file in the plugin; an update would overwrite it.
2. If the user gives an example invoice as PDF, use it only as a design example. Do not write over the PDF, and do not copy old customers or amounts into the template.
3. One template serves Dutch and French invoices. Keep headings as label fields, such as `{{ label.invoice }}`, and put any other text in both languages with `{% if invoice.language == "fr" %}`.
4. Use plain `{{ field }}`, `{% if %}` and `{% for %}`; add no outside fonts or images. The fields are listed under "Available fields" on the page.
5. Check it in both languages and fix any errors:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/render.py" check-template --template new.html
   ```
6. Write it to the document `templates/main` as `{"html": "<the whole file>"}`.

To go back to the default, delete the document `templates/main`.
