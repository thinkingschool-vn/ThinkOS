<!-- translated-from: QUICKSTART.en.md sha256:785c8eed7bc0 -->
# ThinkOS - Démarrage rapide

*[English](../../../QUICKSTART.en.md) · [Tiếng Việt](../../../QUICKSTART.md) · [简体中文](../zh/QUICKSTART.md) · [Español](../es/QUICKSTART.md) · [日本語](../ja/QUICKSTART.md) · [हिन्दी](../hi/QUICKSTART.md) · [Português](../pt-BR/QUICKSTART.md) · [한국어](../ko/QUICKSTART.md) · [Русский](../ru/QUICKSTART.md) · [Deutsch](../de/QUICKSTART.md) · **Français** · [Bahasa Indonesia](../id/QUICKSTART.md) · [Türkçe](../tr/QUICKSTART.md)*

> Ceci est une traduction automatique du guide de démarrage rapide anglais.

Faites tourner ThinkOS en quelques minutes. Guides complets : [docs/en/](../../../docs/en/README.md).

## Ordinateur personnel (Windows, macOS)

Les installateurs ThinkOS en un seul fichier pour Windows et macOS ne sont pas encore publiés. En attendant :

- **Windows 10/11:** suivez l'**Option 3** ci-dessous ou lancez `install.ps1` dans le dossier source. Le script vérifie ce qui manque à l'ordinateur (Git, Python, Node, les cerveaux IA) et n'installe que cela.
- **macOS, Linux:** lancez `install.sh` dans le dossier source.

Ouvrez ensuite http://localhost:7787 dans Chrome ou Edge et cliquez sur **Open as app** pour donner à ThinkOS sa propre fenêtre.

Ce que ThinkOS envoie et où : [Privacy policy](../../../PRIVACY.md) (en anglais).

## Option 1 - VPS Hostinger (Docker Manager, en un clic)

1. hPanel → VPS → **Docker Manager** → **Compose** → **Compose from URL**.
2. Collez cette URL :
   ```
   https://raw.githubusercontent.com/thinkingschool-vn/ThinkOS/main/docker-compose.hostinger.yml
   ```
3. (Facultatif, pour le HTTPS + un domaine) définissez ceci dans le champ **Environment** :
   ```
   DOMAIN_NAME=javis.<vps-hostname>.hstgr.cloud
   ```
   (Le hostname se trouve dans hPanel → VPS, par ex. `javis.srv1782015.hstgr.cloud`.)
4. **Deploy**. Attendez 1-3 minutes. Ouvrez l'application avec le bouton **Open** (ou via `https://<DOMAIN_NAME>`).
5. Au premier lancement, l'écran vous demande de créer un compte administrateur. Ensuite, connectez-vous une fois à Claude Code depuis le terminal du conteneur : `claude auth login --claudeai`.

Pour mettre à jour : cliquez sur **⬆ Update now** dans l'application (page Updates) ou sur **Redeploy** dans Docker Manager ; le VPS reconstruit l'image à partir du code source le plus récent. Les données du cerveau restent dans le volume.

## Option 2 - Docker sur n'importe quelle machine ou VPS

```
docker compose -f docker-compose.yml up -d
```
Ouvrez http://localhost:7787. Pour le HTTPS via Caddy, ajoutez `-f docker-compose.https.yml`.

## Option 3 - Lancement direct (Windows, sans Docker)

1. Installez Python 3.12 + Node 22.
2. Dans le dossier du projet, lancez `setup.bat` une fois : il crée .venv, installe les dépendances et installe pour vous les deux moteurs CLI (Claude Code, Codex).
3. `start-javis.bat` pour le lancer en arrière-plan (`stop-javis.bat` pour l'arrêter).
4. Ouvrez http://localhost:7787.

## Une fois lancé

- **Choisir un moteur/modèle** : la page **Models** (Claude Code, ChatGPT/Codex, Antigravity CLI, OpenRouter, OpenAI, Google Gemini, Anthropic API, Groq, Ollama).
- **Brancher des connexions** (caisse, publicité, agenda, Zalo...) pour que les rapports reposent sur de vrais chiffres : la page **Apps** (voir [docs/09](../../../docs/en/09-connections-and-business-data.md)).
- **Sauvegarder le Brain sur GitHub** pour ne pas perdre de données : la page **Self-learning** (voir [docs/18](../../../docs/en/18-github-backup.md)).
- **Surveiller la consommation de tokens** : la page **Usage** (voir [docs/23](../../../docs/en/23-usage-and-cost.md)).

## Documentation complète

Voir [docs/en/README.md](../../../docs/en/README.md) : un guide par fonctionnalité (chat/voix, graphe de connaissances, skills, agents, workflows, tâches récurrentes, Kanban, auto-apprentissage, connexions, Telegram, Zalo, plugins, sécurité, sauvegarde...). Les mêmes guides en vietnamien : [docs/README.md](../../../docs/README.md).

## Problèmes courants

- **Le bouton de mise à jour de l'application ne fonctionne pas sur Hostinger** : il a besoin du conteneur fourni `javis-watchtower`. Si la stack affiche "Partially running", ouvrez le journal de ce conteneur ; si rien n'y fait, mettez à jour avec **Redeploy** dans Docker Manager.
- **ChatGPT/Codex indique "model not supported"** : choisissez un modèle Codex valide sur la page Models (par ex. `gpt-5.5`). N'utilisez pas `gpt-5-mini` ni `gpt-4o` : ce sont des modèles d'API, et un compte Codex ne peut pas les exécuter.
- Plus d'informations : [docs/17 - Dépannage](../../../docs/en/17-troubleshooting.md).
