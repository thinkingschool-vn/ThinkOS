# ThinkOS

**An AI workforce that runs on your own machine or server.** A product of [Thinking School](https://thinkingschool.vn).

*[Tiếng Việt](README.md)*

ThinkOS is an agentic AI assistant that is not tied to one vendor. You pick the model (Claude, ChatGPT, Gemini, Grok, Ollama and other APIs); memory, skills and tools stay with you. Switch the model and everything it has built up is still there.

## What it does

- **Chat and voice** on the web, Telegram, Zalo and other channels.
- **A second brain:** notes, memory and wiki are markdown files in your own folder, readable in Obsidian.
- **Background work:** jobs, reminders, loops, multi-step workflows and teams of AI coworkers.
- **Real data** (calendar, email, sales, ads) through MCP, with three permission levels.

## Install

You need Git. The script installs the Python, Node and CLIs that are missing.

| Machine | Command |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (in the source folder) |

Open http://localhost:7787, create your account and connect a model on the **Models** page. If you install another CLI while ThinkOS is running, restart ThinkOS.

On Windows, double-click `ThinkOS.bat` to open it later; `javis-autostart.bat` starts it with the computer.

Other ways to install: [QUICKSTART.en.md](QUICKSTART.en.md). Environment variables: [docs/en/16-env-configuration.md](docs/en/16-env-configuration.md).

## Documentation

[Guides for every page](docs/en/README.md) · [Architecture](ARCHITECTURE.md) · [Security](SECURITY.md) · [Privacy](PRIVACY.md)

Older specs and logs in `docs/dev/` and `docs/superpowers/` keep the name of the original project, Javis OS. Command, environment variable and tool names (`javis`, `JAVIS_*`, `javis_*`) are kept for compatibility.

## Origin and licence

ThinkOS is developed from [Javis OS](https://git.javisos.com/javis-os) by Nguyễn Minh Quý, released under the MIT licence. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
