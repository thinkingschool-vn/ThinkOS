<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**आपके अपने कंप्यूटर या server पर चलने वाली AI टीम।** [Thinking School](https://thinkingschool.vn) का product।

<!-- flags:start -->
<p align="center">
<b>🌐 13 भाषाओं में उपलब्ध</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी">
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · 🇮🇳 **हिन्दी** · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> यह अंग्रेज़ी README का स्वचालित (automatic) अनुवाद है।

ThinkOS एक agentic AI assistant है जो किसी एक vendor से बँधा नहीं है। Model आप चुनते हैं (Claude, ChatGPT, Gemini, Grok, Ollama और दूसरे API); memory, skills और tools आपके पास रहते हैं। Model बदलिए, अब तक जो बना है वह सब बना रहता है।

## यह क्या करता है

- **Chat और आवाज़**: web, Telegram, Zalo और दूसरे channels पर।
- **Second brain**: notes, memory और wiki आपके अपने folder की markdown files हैं, जिन्हें Obsidian में पढ़ा जा सकता है।
- **Background काम**: tasks, reminders, loops, कई steps वाले workflows और AI साथियों की teams।
- **असली data** (calendar, email, sales, ads): MCP के ज़रिए, permission के तीन स्तरों के साथ।

## Install कीजिए

Git चाहिए। जो Python, Node और CLI मौजूद नहीं हैं, उन्हें script install करती है।

| मशीन | Command |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (source folder में) |

http://localhost:7787 खोलिए, अपना account बनाइए और **Models** page पर model जोड़िए। ThinkOS के चलते समय कोई दूसरी CLI install करें, तो ThinkOS को restart कीजिए।

Windows पर बाद में खोलने के लिए `ThinkOS.bat` पर double-click कीजिए; `javis-autostart.bat` इसे कंप्यूटर के साथ शुरू करता है।

Install करने के दूसरे तरीके: [QUICKSTART.md](QUICKSTART.md)

## Documentation

[हर page की guide](../../../docs/en/README.md) · [Architecture](../../../ARCHITECTURE.md) · [Security](../../../SECURITY.md) · [Privacy](../../../PRIVACY.md)

Commands, environment variables और tools के नाम (`javis`, `JAVIS_*`, `javis_*`) compatibility के लिए वैसे ही रखे गए हैं।

## मूल और licence

ThinkOS को Nguyễn Minh Quý के [Javis OS](https://git.javisos.com/javis-os) से विकसित किया गया है, जो MIT licence के तहत जारी है। देखिए [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE)।
