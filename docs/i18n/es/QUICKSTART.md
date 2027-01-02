<!-- translated-from: QUICKSTART.en.md sha256:785c8eed7bc0 -->
# ThinkOS - Inicio rápido

*[English](../../../QUICKSTART.en.md) · [Tiếng Việt](../../../QUICKSTART.md) · [简体中文](../zh/QUICKSTART.md) · **Español** · [日本語](../ja/QUICKSTART.md) · [हिन्दी](../hi/QUICKSTART.md) · [Português](../pt-BR/QUICKSTART.md) · [한국어](../ko/QUICKSTART.md) · [Русский](../ru/QUICKSTART.md) · [Deutsch](../de/QUICKSTART.md) · [Français](../fr/QUICKSTART.md) · [Bahasa Indonesia](../id/QUICKSTART.md) · [Türkçe](../tr/QUICKSTART.md)*

> Esta es una traducción automática de la guía de inicio rápido en inglés.

Pon ThinkOS en marcha en pocos minutos. Guías completas: [docs/en/](../../../docs/en/README.md).

## Ordenador personal (Windows, macOS)

Los instaladores de un solo archivo de ThinkOS para Windows y macOS aún no se han publicado. Mientras tanto:

- **Windows 10/11:** sigue la **Opción 3** de abajo o ejecuta `install.ps1` en la carpeta del código fuente. El script comprueba qué falta en el ordenador (Git, Python, Node, los cerebros de IA) e instala solo eso.
- **macOS, Linux:** ejecuta `install.sh` en la carpeta del código fuente.

Después abre http://localhost:7787 en Chrome o Edge y pulsa **Open as app** para que ThinkOS tenga su propia ventana.

Qué envía ThinkOS y adónde: [Privacy policy](../../../PRIVACY.md) (en inglés).

## Opción 1 - VPS de Hostinger (Docker Manager, en un clic)

1. hPanel → VPS → **Docker Manager** → **Compose** → **Compose from URL**.
2. Pega esta URL:
   ```
   https://raw.githubusercontent.com/thinkingschool-vn/ThinkOS/main/docker-compose.hostinger.yml
   ```
3. (Opcional, para HTTPS + un dominio) define esto en el cuadro **Environment**:
   ```
   DOMAIN_NAME=javis.<vps-hostname>.hstgr.cloud
   ```
   (El hostname está en hPanel → VPS, p. ej. `javis.srv1782015.hstgr.cloud`.)
4. **Deploy**. Espera de 1-3 minutos. Abre la app con el botón **Open** (o en `https://<DOMAIN_NAME>`).
5. En el primer arranque, la pantalla te pide crear una cuenta de administrador. Después, inicia sesión en Claude Code una vez desde el terminal del contenedor: `claude auth login --claudeai`.

Para actualizar: pulsa **⬆ Update now** en la app (página Updates) o **Redeploy** en Docker Manager; el VPS vuelve a construir la imagen desde el código más reciente. Los datos del cerebro permanecen en el volumen.

## Opción 2 - Docker en cualquier máquina o VPS

```
docker compose -f docker-compose.yml up -d
```
Abre http://localhost:7787. Para HTTPS mediante Caddy, añade `-f docker-compose.https.yml`.

## Opción 3 - Ejecutarlo directamente (Windows, sin Docker)

1. Instala Python 3.12 + Node 22.
2. En la carpeta del proyecto, ejecuta `setup.bat` una vez: crea .venv, instala las dependencias e instala por ti los dos motores CLI (Claude Code, Codex).
3. `start-javis.bat` para ejecutarlo en segundo plano (`stop-javis.bat` para detenerlo).
4. Abre http://localhost:7787.

## Una vez en marcha

- **Elige un motor/modelo**: la página **Models** (Claude Code, ChatGPT/Codex, Antigravity CLI, OpenRouter, OpenAI, Google Gemini, Anthropic API, Groq, Ollama).
- **Configura las conexiones** (TPV, anuncios, calendario, Zalo...) para que los informes usen cifras reales: la página **Apps**; consulta [docs/09](../../../docs/en/09-connections-and-business-data.md).
- **Haz una copia de seguridad del Brain en GitHub** para no perder datos: la página **Self-learning**; consulta [docs/18](../../../docs/en/18-github-backup.md).
- **Vigila el gasto de tokens**: la página **Usage**; consulta [docs/23](../../../docs/en/23-usage-and-cost.md).

## Documentación completa

Consulta [docs/en/README.md](../../../docs/en/README.md): una guía por función (chat/voz, grafo de conocimiento, skills, agents, workflows, trabajos periódicos, Kanban, autoaprendizaje, conexiones, Telegram, Zalo, plugins, seguridad, copias de seguridad...). Las mismas guías en vietnamita: [docs/README.md](../../../docs/README.md).

## Problemas habituales

- **El botón de actualizar de la app no funciona en Hostinger**: necesita el contenedor incluido `javis-watchtower`. Si el stack muestra "Partially running", abre el registro de ese contenedor; si no se puede arreglar, actualiza con **Redeploy** en Docker Manager.
- **ChatGPT/Codex dice "model not supported"**: elige un modelo de Codex válido en la página Models (p. ej. `gpt-5.5`). No uses `gpt-5-mini` ni `gpt-4o`: son modelos de API y una cuenta de Codex no puede ejecutarlos.
- Más: [docs/17 - Solución de problemas](../../../docs/en/17-troubleshooting.md).
