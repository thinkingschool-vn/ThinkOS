<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**Ein KI-Team, das auf deinem eigenen Rechner oder Server läuft.** Ein Produkt der [Thinking School](https://thinkingschool.vn).

<!-- flags:start -->
<p align="center">
<b>🌐 In 13 Sprachen verfügbar</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch">
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · 🇩🇪 **Deutsch** · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> Dies ist eine automatische Übersetzung des englischen README.

ThinkOS ist ein agentischer KI-Assistent, der an keinen Anbieter gebunden ist. Du wählst das Modell (Claude, ChatGPT, Gemini, Grok, Ollama und weitere APIs); Gedächtnis, Skills und Tools bleiben bei dir. Wechselst du das Modell, bleibt alles erhalten, was sich angesammelt hat.

## Was es kann

- **Chat und Sprache** im Web, in Telegram, Zalo und weiteren Kanälen.
- **Ein zweites Gehirn:** Notizen, Gedächtnis und Wiki sind Markdown-Dateien in deinem eigenen Ordner, lesbar in Obsidian.
- **Hintergrundarbeit:** Aufgaben, Erinnerungen, Loops, mehrstufige Workflows und Teams aus KI-Kollegen.
- **Echte Daten** (Kalender, E-Mail, Verkäufe, Werbung) über MCP, mit drei Berechtigungsstufen.

## Installation

Du brauchst Git. Das Skript installiert Python, Node und die CLIs, die noch fehlen.

| Rechner | Befehl |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (im Quellcode-Ordner) |

Öffne http://localhost:7787, lege dein Konto an und verbinde auf der Seite **Models** ein Modell. Wenn du eine weitere CLI installierst, während ThinkOS läuft, starte ThinkOS neu.

Unter Windows öffnest du es später per Doppelklick auf `ThinkOS.bat`; `javis-autostart.bat` startet es mit dem Computer.

Weitere Installationswege: [QUICKSTART.md](QUICKSTART.md)

## Dokumentation

[Anleitungen zu jeder Seite](../../../docs/en/README.md) · [Architektur](../../../ARCHITECTURE.md) · [Sicherheit](../../../SECURITY.md) · [Datenschutz](../../../PRIVACY.md)

Die Namen von Befehlen, Umgebungsvariablen und Tools (`javis`, `JAVIS_*`, `javis_*`) bleiben aus Kompatibilitätsgründen unverändert.

## Herkunft und Lizenz

ThinkOS wurde aus [Javis OS](https://git.javisos.com/javis-os) von Nguyễn Minh Quý entwickelt, veröffentlicht unter der MIT-Lizenz. Siehe [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE).
