<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**Un equipo de IA que funciona en tu propio ordenador o servidor.** Un producto de [Thinking School](https://thinkingschool.vn).

<!-- flags:start -->
<p align="center">
<b>🌐 Disponible en 13 idiomas</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español">
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · 🇪🇸 **Español** · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> Esta es una traducción automática del README en inglés.

ThinkOS es un asistente de IA agéntica que no depende de un solo proveedor. Tú eliges el modelo (Claude, ChatGPT, Gemini, Grok, Ollama y otras API); la memoria, las habilidades y las herramientas se quedan contigo. Cambia de modelo y todo lo acumulado sigue ahí.

## Qué hace

- **Chat y voz** en la web, Telegram, Zalo y otros canales.
- **Un segundo cerebro:** las notas, la memoria y la wiki son archivos markdown en tu propia carpeta, legibles en Obsidian.
- **Trabajo en segundo plano:** tareas, recordatorios, bucles, flujos de varios pasos y equipos de compañeros de IA.
- **Datos reales** (calendario, correo, ventas, anuncios) a través de MCP, con tres niveles de permiso.

## Instalación

Necesitas Git. El script instala Python, Node y las CLI que falten.

| Equipo | Comando |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (en la carpeta del código fuente) |

Abre http://localhost:7787, crea tu cuenta y conecta un modelo en la página **Models**. Si instalas otra CLI con ThinkOS en marcha, reinicia ThinkOS.

En Windows, haz doble clic en `ThinkOS.bat` para abrirlo más adelante; `javis-autostart.bat` lo inicia con el ordenador.

Otras formas de instalar: [QUICKSTART.md](QUICKSTART.md)

## Documentación

[Guías de cada página](../../../docs/en/README.md) · [Arquitectura](../../../ARCHITECTURE.md) · [Seguridad](../../../SECURITY.md) · [Privacidad](../../../PRIVACY.md)

Los nombres de comandos, variables de entorno y herramientas (`javis`, `JAVIS_*`, `javis_*`) se mantienen por compatibilidad.

## Origen y licencia

ThinkOS se desarrolla a partir de [Javis OS](https://git.javisos.com/javis-os), de Nguyễn Minh Quý, publicado bajo la licencia MIT. Consulta [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE).
