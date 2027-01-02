<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**Une équipe d'IA qui tourne sur votre propre machine ou serveur.** Un produit de [Thinking School](https://thinkingschool.vn).

<!-- flags:start -->
<p align="center">
<b>🌐 Disponible en 13 langues</b><br><br>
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
<img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français">
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · 🇫🇷 **Français** · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> Ceci est une traduction automatique du README anglais.

ThinkOS est un assistant IA agentique qui n'est lié à aucun fournisseur. Vous choisissez le modèle (Claude, ChatGPT, Gemini, Grok, Ollama et d'autres API) ; la mémoire, les compétences et les outils restent chez vous. Changez de modèle et tout ce qui a été accumulé est toujours là.

## Ce qu'il fait

- **Chat et voix** sur le web, Telegram, Zalo et d'autres canaux.
- **Un second cerveau :** les notes, la mémoire et le wiki sont des fichiers markdown dans votre propre dossier, lisibles dans Obsidian.
- **Travail en arrière-plan :** tâches, rappels, boucles, workflows en plusieurs étapes et équipes de collègues IA.
- **Données réelles** (agenda, e-mail, ventes, publicité) via MCP, avec trois niveaux d'autorisation.

## Installation

Il vous faut Git. Le script installe Python, Node et les CLI manquants.

| Machine | Commande |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (dans le dossier source) |

Ouvrez http://localhost:7787, créez votre compte et connectez un modèle sur la page **Models**. Si vous installez une autre CLI pendant que ThinkOS tourne, redémarrez ThinkOS.

Sous Windows, double-cliquez sur `ThinkOS.bat` pour l'ouvrir plus tard ; `javis-autostart.bat` le lance avec l'ordinateur.

Autres façons d'installer : [QUICKSTART.md](QUICKSTART.md)

## Documentation

[Guides de chaque page](../../../docs/en/README.md) · [Architecture](../../../ARCHITECTURE.md) · [Sécurité](../../../SECURITY.md) · [Confidentialité](../../../PRIVACY.md)

Les noms des commandes, des variables d'environnement et des outils (`javis`, `JAVIS_*`, `javis_*`) sont conservés pour la compatibilité.

## Origine et licence

ThinkOS est développé à partir de [Javis OS](https://git.javisos.com/javis-os) de Nguyễn Minh Quý, publié sous licence MIT. Voir [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE).
