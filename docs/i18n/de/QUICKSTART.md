<!-- translated-from: QUICKSTART.en.md sha256:785c8eed7bc0 -->
# ThinkOS - Schnellstart

*[English](../../../QUICKSTART.en.md) · [Tiếng Việt](../../../QUICKSTART.md) · [简体中文](../zh/QUICKSTART.md) · [Español](../es/QUICKSTART.md) · [日本語](../ja/QUICKSTART.md) · [हिन्दी](../hi/QUICKSTART.md) · [Português](../pt-BR/QUICKSTART.md) · [한국어](../ko/QUICKSTART.md) · [Русский](../ru/QUICKSTART.md) · **Deutsch** · [Français](../fr/QUICKSTART.md) · [Bahasa Indonesia](../id/QUICKSTART.md) · [Türkçe](../tr/QUICKSTART.md)*

> Dies ist eine automatische Übersetzung der englischen Schnellstart-Anleitung.

Bring ThinkOS in wenigen Minuten zum Laufen. Vollständige Anleitungen: [docs/en/](../../../docs/en/README.md).

## Eigener Computer (Windows, macOS)

Die Ein-Datei-Installer von ThinkOS für Windows und macOS sind noch nicht veröffentlicht. Bis dahin:

- **Windows 10/11:** Folge **Option 3** weiter unten oder führe `install.ps1` im Quellcode-Ordner aus. Das Skript prüft, was dem Computer fehlt (Git, Python, Node, die KI-Gehirne), und installiert nur das.
- **macOS, Linux:** Führe `install.sh` im Quellcode-Ordner aus.

Öffne dann http://localhost:7787 in Chrome oder Edge und klicke auf **Open as app**, damit ThinkOS ein eigenes Fenster bekommt.

Was ThinkOS wohin sendet: [Privacy policy](../../../PRIVACY.md) (auf Englisch).

## Option 1 - Hostinger VPS (Docker Manager, ein Klick)

1. hPanel → VPS → **Docker Manager** → **Compose** → **Compose from URL**.
2. Füge diese URL ein:
   ```
   https://raw.githubusercontent.com/thinkingschool-vn/ThinkOS/main/docker-compose.hostinger.yml
   ```
3. (Optional, für HTTPS + eine Domain) trage dies im Feld **Environment** ein:
   ```
   DOMAIN_NAME=javis.<vps-hostname>.hstgr.cloud
   ```
   (Den Hostnamen findest du unter hPanel → VPS, z. B. `javis.srv1782015.hstgr.cloud`.)
4. **Deploy**. Warte 1-3 Minuten. Öffne die App über den Button **Open** (oder unter `https://<DOMAIN_NAME>`).
5. Beim ersten Start fordert dich der Bildschirm auf, ein Admin-Konto anzulegen. Melde dich danach einmal im Terminal des Containers bei Claude Code an: `claude auth login --claudeai`.

Zum Aktualisieren: Klicke in der App auf **⬆ Update now** (Seite Updates) oder in Docker Manager auf **Redeploy**; der VPS baut das Image aus dem neuesten Quellcode neu. Die Daten des Brains bleiben im Volume erhalten.

## Option 2 - Docker auf einem beliebigen Rechner oder VPS

```
docker compose -f docker-compose.yml up -d
```
Öffne http://localhost:7787. Für HTTPS über Caddy füge `-f docker-compose.https.yml` hinzu.

## Option 3 - Direkt ausführen (Windows, ohne Docker)

1. Installiere Python 3.12 + Node 22.
2. Führe im Projektordner einmal `setup.bat` aus: Es legt .venv an, installiert die Abhängigkeiten und installiert für dich die beiden CLI-Engines (Claude Code, Codex).
3. `start-javis.bat` startet ThinkOS im Hintergrund (`stop-javis.bat` beendet es).
4. Öffne http://localhost:7787.

## Sobald es läuft

- **Eine Engine/ein Modell wählen**: die Seite **Models** (Claude Code, ChatGPT/Codex, Antigravity CLI, OpenRouter, OpenAI, Google Gemini, Anthropic API, Groq, Ollama).
- **Verbindungen einrichten** (Kassensystem, Werbung, Kalender, Zalo...), damit Berichte auf echten Zahlen beruhen: die Seite **Apps**, siehe [docs/09](../../../docs/en/09-connections-and-business-data.md).
- **Das Brain auf GitHub sichern**, damit du keine Daten verlierst: die Seite **Self-learning**, siehe [docs/18](../../../docs/en/18-github-backup.md).
- **Den Tokenverbrauch im Blick behalten**: die Seite **Usage**, siehe [docs/23](../../../docs/en/23-usage-and-cost.md).

## Vollständige Dokumentation

Siehe [docs/en/README.md](../../../docs/en/README.md): eine Anleitung pro Funktion (Chat/Sprache, Wissensgraph, Skills, Agents, Workflows, wiederkehrende Jobs, Kanban, Selbstlernen, Verbindungen, Telegram, Zalo, Plugins, Sicherheit, Sicherung...). Dieselben Anleitungen auf Vietnamesisch: [docs/README.md](../../../docs/README.md).

## Häufige Probleme

- **Der Update-Button in der App funktioniert auf Hostinger nicht**: Er braucht den mitgelieferten Container `javis-watchtower`. Zeigt der Stack "Partially running", öffne das Log dieses Containers; lässt es sich nicht beheben, aktualisiere mit **Redeploy** in Docker Manager.
- **ChatGPT/Codex meldet "model not supported"**: Wähle auf der Seite Models ein gültiges Codex-Modell (z. B. `gpt-5.5`). Verwende nicht `gpt-5-mini` oder `gpt-4o`: Das sind API-Modelle, die ein Codex-Konto nicht ausführen kann.
- Mehr: [docs/17 - Fehlerbehebung](../../../docs/en/17-troubleshooting.md).
