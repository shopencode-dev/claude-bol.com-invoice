---
name: fatura-ayarlar
description: bol-factuur eklentisinin ayar sayfasını kurar, açar veya günceller. Satıcı bilgileri (yasal ad, adres, KVK, BTW no), logo, fatura numarası serisi, BTW oranları ve HTML fatura şablonu buradadır. Kullanıcı "fatura ayarları", "logo ekle", "KVK numaramı değiştir", "fatura şablonunu değiştir" veya "factuur instellingen" dediğinde ya da ayar sayfası henüz yokken kullan.
---

# Fatura ayarları

Kullanıcıyla onun dilinde konuş. Önce `${CLAUDE_PLUGIN_ROOT}/references/depo.md` dosyasını oku ve ayar sayfasını ara. Yol çözülmemişse `bol-factuur/references/depo.md` dosyasını ara.

## Sayfa yoksa: kur

1. Sayfayı çalışma klasöründe üret:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/settings_page.py" --out bol-factuur-ayarlar/index.html
   ```
2. `index.html` olarak, tam `bol-factuur ayarlar` başlığıyla ve `invoice` simgesiyle yayınla. Dosyayı elle yazma veya kısaltma.
3. Yetenekleri aynen şöyle tanımla. Kurallar, sayfa paylaşılsa bile verileri yalnızca sahibine açar:
   ```json
   {"db": {"rules": [{"path": "", "read": "owner", "write": "owner"}]}, "assets": {}}
   ```
4. Bağlantıyı ver. Kullanıcıya bilgilerini ve logosunu girip **Kaydet**'e basmasını, sıradaki numarayı mevcut faturalarıyla çakışmayacak şekilde seçmesini söyle.

Örnek veya boş kayıt ekleme; kullanıcı ilk kez kaydedince belgeler oluşur.

## Sayfa varsa

Bağlantısını ver. Sayfanın ilk 12 satırını oku: `bol-factuur-version` değeri `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json` içindeki sürümden eskiyse sayfayı yeniden üretip aynı artifact'e yeni sürüm olarak yayınla. Kayıtlar korunur.

## Bilgiyi sohbette verirse

Kullanıcı bir değeri veya logoyu sohbette verirse sayfaya göndermeden kaydedebilirsin.

- **Satıcı bilgisi:** `profiles` koleksiyonunu oku, yalnızca söylenen alanları değiştir. İlk profilin kimliği `main`, `counter_id` değeri `main` olur; `counters/main` için önek ve başlangıç sayısını sor, tahmin etme. Yazmadan önce yeni hali bir dosyaya koyup denetle ve sorunları aktar:
  ```bash
  python3 "${CLAUDE_PLUGIN_ROOT}/scripts/invoice.py" check-profile --profiles profil.json
  ```
- **Logo:** PNG veya JPG olmalı, tercihen 1200 x 500 pikselden küçük. `upload_asset` ile yükle, dönen kimliği profilin `logo_asset` alanına yaz.
- **Sıradaki numara:** Yalnızca kullanıcının verdiği değeri yaz. `numbers` içinde aynı önekle bu sayı veya daha büyüğü varsa reddet ve son kullanılan numarayı söyle.

Kaydettiklerini kısaca özetle.

## Şablon

Kullanıcı şablonu sayfadaki **Fatura şablonu** bölümünde kendisi değiştirebilir. Senden isterse:

1. `templates/main` varsa onu, yoksa `${CLAUDE_PLUGIN_ROOT}/templates/factuur.html` dosyasını kopyala ve düzenle. Eklentideki dosyayı değiştirme, güncellemede kaybolur.
2. Örnek bir fatura PDF'i verdiyse yalnızca tasarım örneği olarak kullan. PDF'in üstüne yazma, içindeki eski müşteri veya tutarları şablona taşıma.
3. Basit `{{ alan }}`, `{% if %}`, `{% for %}` kullan; dış font veya görsel ekleme. Alanların listesi sayfadaki "Kullanılabilir alanlar" bölümündedir.
4. Denetle; hata varsa düzelt:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/render.py" check-template --template yeni.html
   ```
5. `templates/main` belgesine `{"html": "<dosyanın tamamı>"}` olarak yaz.

Varsayılana dönmek için `templates/main` belgesini sil.
