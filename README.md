# bol-factuur

A Claude plugin for bol.com sellers: open an invoice request in the partner panel, say "fatura oluştur", and get a Dutch PDF invoice with your own details, logo and numbering. The interface is in Turkish.

bol.com satıcıları için Claude eklentisi. Fatura talebini aç, "fatura oluştur" de, kendi bilgilerin ve logonla hazır PDF faturayı al.

| Fatura | Ayar sayfası |
|---|---|
| ![Örnek fatura](docs/fatura.png) | ![Ayar sayfası](docs/ayarlar.png) |

## Kurulum

**claude.ai:** [claude.ai/customize/plugins](https://claude.ai/customize/plugins) sayfasında **Add > Add marketplace** seç, şunu yaz ve listeden **bol-factuur**'u kur:

```text
shopencode-dev/claude-bol.com-invoice
```

**Claude Code (terminal):**

```bash
claude plugin marketplace add shopencode-dev/claude-bol.com-invoice
```

```bash
claude plugin install bol-factuur@shopencode
```

Kurduktan sonra `/bol-factuur:fatura-ayarlar` ile satıcı bilgilerini ve logonu gir. Kullanım, veri ve sınırlar: [bol-factuur/README.md](bol-factuur/README.md).

Resmî bir bol.com ürünü değildir. Lisans: [MIT](LICENSE).
