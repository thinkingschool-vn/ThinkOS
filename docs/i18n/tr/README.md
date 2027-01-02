<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**Kendi bilgisayarınızda veya sunucunuzda çalışan bir yapay zeka ekibi.** Bir [Thinking School](https://thinkingschool.vn) ürünü.

<!-- flags:start -->
<p align="center">
<b>🌐 13 dilde mevcut</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe">
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · 🇹🇷 **Türkçe** · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> Bu, İngilizce README dosyasının otomatik çevirisidir.

ThinkOS, tek bir sağlayıcıya bağlı olmayan ajan tabanlı bir yapay zeka asistanıdır. Modeli siz seçersiniz (Claude, ChatGPT, Gemini, Grok, Ollama ve diğer API'ler); hafıza, beceriler ve araçlar sizde kalır. Modeli değiştirdiğinizde biriken her şey yerinde durur.

## Neler yapar

- **Sohbet ve ses:** web, Telegram, Zalo ve diğer kanallarda.
- **İkinci beyin:** notlar, hafıza ve wiki kendi klasörünüzdeki markdown dosyalarıdır, Obsidian ile okunabilir.
- **Arka plan işleri:** görevler, hatırlatıcılar, döngüler, çok adımlı iş akışları ve yapay zeka ekip arkadaşlarından oluşan takımlar.
- **Gerçek veriler** (takvim, e-posta, satış, reklam): MCP üzerinden, üç izin düzeyiyle.

## Kurulum

Git gereklidir. Betik eksik olan Python, Node ve CLI'leri kurar.

| Makine | Komut |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (kaynak kod klasöründe) |

http://localhost:7787 adresini açın, hesabınızı oluşturun ve **Models** sayfasında bir model bağlayın. ThinkOS çalışırken başka bir CLI kurarsanız ThinkOS'u yeniden başlatın.

Windows'ta daha sonra açmak için `ThinkOS.bat` dosyasına çift tıklayın; `javis-autostart.bat` onu bilgisayarla birlikte başlatır.

Diğer kurulum yolları: [QUICKSTART.md](QUICKSTART.md)

## Belgeler

[Her sayfanın kılavuzu](../../../docs/en/README.md) · [Mimari](../../../ARCHITECTURE.md) · [Güvenlik](../../../SECURITY.md) · [Gizlilik](../../../PRIVACY.md)

Komut, ortam değişkeni ve araç adları (`javis`, `JAVIS_*`, `javis_*`) uyumluluk için olduğu gibi bırakılmıştır.

## Köken ve lisans

ThinkOS, Nguyễn Minh Quý tarafından geliştirilen ve MIT lisansıyla yayımlanan [Javis OS](https://git.javisos.com/javis-os) temel alınarak geliştirilmiştir. Bkz. [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE).
