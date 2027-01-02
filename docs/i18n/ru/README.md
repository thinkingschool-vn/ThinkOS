<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**Команда ИИ, которая работает на вашем компьютере или сервере.** Продукт [Thinking School](https://thinkingschool.vn).

<!-- flags:start -->
<p align="center">
<b>🌐 Доступно на 13 языках</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский">
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · 🇷🇺 **Русский** · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> Это автоматический перевод английского README.

ThinkOS - агентный ИИ-ассистент, не привязанный к одному поставщику. Модель выбираете вы (Claude, ChatGPT, Gemini, Grok, Ollama и другие API), а память, навыки и инструменты остаются у вас. Смените модель, и всё накопленное останется на месте.

## Что он умеет

- **Чат и голос** в браузере, Telegram, Zalo и других каналах.
- **Второй мозг:** заметки, память и вики - это файлы markdown в вашей собственной папке, которые открываются в Obsidian.
- **Фоновая работа:** задачи, напоминания, циклы, многошаговые процессы и команды ИИ-коллег.
- **Реальные данные** (календарь, почта, продажи, реклама) через MCP, с тремя уровнями доступа.

## Установка

Нужен Git. Скрипт установит недостающие Python, Node и CLI.

| Система | Команда |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (в папке с исходным кодом) |

Откройте http://localhost:7787, создайте учётную запись и подключите модель на странице **Models**. Если вы установили ещё один CLI, пока ThinkOS работает, перезапустите ThinkOS.

В Windows в дальнейшем открывайте его двойным щелчком по `ThinkOS.bat`; `javis-autostart.bat` запускает его вместе с компьютером.

Другие способы установки: [QUICKSTART.md](QUICKSTART.md)

## Документация

[Руководства по каждой странице](../../../docs/en/README.md) · [Архитектура](../../../ARCHITECTURE.md) · [Безопасность](../../../SECURITY.md) · [Конфиденциальность](../../../PRIVACY.md)

Имена команд, переменных окружения и инструментов (`javis`, `JAVIS_*`, `javis_*`) сохранены для совместимости.

## Происхождение и лицензия

ThinkOS разработан на основе [Javis OS](https://git.javisos.com/javis-os) (автор Nguyễn Minh Quý), выпущенного под лицензией MIT. См. [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE).
