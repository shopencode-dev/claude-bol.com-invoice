# bol-factuur

*English: a Claude plugin that reads the bol.com invoice request open in your browser and makes a Dutch PDF invoice with your own seller details, logo, number series and HTML template. The settings page and messages are in Turkish.*

bol.com partner panelinde açık olan fatura talebinden, Hollanda kurallarına uygun ve sıralı numaralı bir PDF fatura üretir. Satıcı bilgilerin, logon, numara serin ve fatura şablonun kendi özel ayar sayfanda durur.

Resmî bir bol.com ürünü değildir. bol.com tarafından yapılmamış veya onaylanmamıştır.

## Kurulum

claude.ai'de [Customize > Plugins](https://claude.ai/customize/plugins) sayfasını aç, **Add > Add marketplace** seç ve `shopencode-dev/claude-bol.com-invoice` yaz. Claude Code'da:

```text
/plugin install bol-factuur --marketplace shopencode-dev/claude-bol.com-invoice
```

## Kullanım

1. İlk kez: `/bol-factuur:fatura-ayarlar`. Claude sana özel bir ayar sayfası açar. Satıcı bilgilerini, logonu ve sıradaki fatura numarasını girip **Kaydet**'e bas.
2. Chrome'da bir fatura talebi aç: `https://partner.bol.com/sdd/invoice-requests/upload/...`
3. Claude'un yan panelinde `/bol-factuur:fatura-olustur` seç ya da "fatura oluştur" yaz.
4. Claude teslimat tarihini sorar, çünkü sayfada yazmaz. Sonra PDF'i gönderir.
5. PDF'i indir, sayfadaki yükleme alanına sürükle, kontrol et ve **Save invoice**'a kendin bas.

Numara harcamadan denemek için "taslak fatura oluştur" de. Üstünde CONCEPT yazan bir PDF gelir.

## Ayar sayfası

| Bölüm | Ne yaparsın |
|---|---|
| Satıcı bilgileri | Yasal ad, adres, KVK numarası, BTW kimlik numarası, iletişim. Biçim hataları yazarken görünür |
| Logo ve görünüm | PNG, JPG veya SVG logo yükle, renk ve alt metin seç |
| Sıradaki fatura numarası | Önek, sayı ve hane sayısı, örneğin `2026-0001` |
| BTW oranları | Varsayılan %21 veya %9, ürün bazında EAN ile istisna |
| Fatura şablonu | HTML ve CSS'i değiştir, yanında canlı önizlemesini gör |
| Oluşturulan faturalar | Verilen numaraların listesi |

Birden fazla bol.com hesabın varsa her biri için ayrı satıcı ekleyebilirsin. Claude, sayfanın sağ üstündeki hesap adına bakıp doğru satıcıyı seçer.

## Neyi garanti eder

- Aynı sipariş her zaman aynı numarayı ve tarihi alır. PDF üretimi hata verirse numara o siparişe ayrılı kalır, seride boşluk oluşmaz.
- Bir numara iki kez verilemez. Sayaç elle geri alınsa bile kayıt reddedilir.
- Tutarlar kuruşu kuruşuna tutmazsa fatura üretilmez, fark gösterilir.
- Şablonu değiştirsen de zorunlu bir alan eksikse veya IBAN yazıyorsa fatura çıkmaz. bol.com faturada hesap numarası istemiyor.

## Durduğu yerler

| Durum | Ne olur |
|---|---|
| Belçikalı müşteri, BTW numarası var | PDF üretilmez. Peppol e-fatura gerekebilir |
| NL dışı BTW numarası | Karar sana sorulur. %0 topluluk içi teslimat faturası desteklenmez |
| NL dışı müşteri, BTW numarası yok | Uygulanacak oran sorulur |
| Yıl değişti, önek eski yıldan | Yeni seriye geçilsin mi diye sorulur |

Creditfactuur üretmez. Kurallar bol.com ve Belastingdienst sayfalarına dayanır; hukuki veya mali tavsiye değildir. Emin olmadığın durumda muhasebecine sor.

## Verilerin

- Satıcı bilgilerin, logon ve fatura kayıtların kendi Claude hesabındaki `bol-factuur ayarlar` sayfasında durur. Sayfa özeldir, sen paylaşmadıkça başkası açamaz.
- Kayıtlarda sipariş numarası, tarih ve tutar vardır. Müşteri adı ve adresi kaydedilmez.
- Fatura talebindeki bilgiler sohbetin parçası olarak Claude tarafından okunur.
- Eklentinin kendi sunucusu yoktur. Script'ler ağa bağlanmaz, PDF üretilirken dış kaynak yüklenmez. Ayar sayfası yalnızca yazı tipini Google Fonts'tan alır.

## Gereksinimler

Python 3.9 veya üstü, Jinja2 ve Chrome ya da Chromium. Chrome yoksa WeasyPrint 70 kullanılabilir.

## Geliştirme

```bash
python3 -m unittest discover -s tests
```

Varsayılan fatura `templates/factuur.html`, ayar sayfası `templates/settings.html` dosyasındadır. `scripts/invoice.py` doğrulama, hesap ve numaralamayı, `scripts/render.py` PDF'i, `scripts/settings_page.py` ayar sayfasını üretir.
