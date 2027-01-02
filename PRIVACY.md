# Privacy policy

ThinkOS is software you install and run yourself, on your own computer or server. There is no ThinkOS cloud service and no ThinkOS account. The developer does not receive your notes, your chats, your files, your settings or anything about how you use the app. It sends nothing about itself on its own.

**This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.**

## What stays on your machine

Everything ThinkOS stores: your brain (notes, memory, wiki), chat history, settings, connection tokens and API keys. They live in the install folder (`ThinkOS` in your user folder for the desktop installers). API keys and tokens are encrypted in `settings.json` with a key that stays on that machine.

No analytics, no crash reports, no advertising identifiers.

## Daily install count (off by default)

There is no built-in counting server and the count is off by default. An operator who runs many installs and wants to count them can set `JAVIS_INSTALL_PING_URL` to a server of their own; the switch then appears in Settings, still off until the owner turns it on.

- **What is sent:** a random ID made on this machine the first time it is needed (a random string, not taken from your hardware, your account or anything else), the version number, and one yes or no: whether a permission add-on (a plugin that manages other people's accounts) is active. As JSON: `{"id": "<32 random characters>", "version": "0.758.0", "paid": false}`. Nothing else: no names, no chats, no files, no settings and none of your data.
- **Where:** only to the address the operator set.
- **How often:** at most once a day, when the server starts or when ThinkOS does real work (a chat turn or a background job).
- **How to turn it off:** the **Count this install** switch at the bottom of the **Settings** page, next to the version number. Off means nothing is sent at all, not even a message saying it is off.

## What ThinkOS downloads on its own

These requests go over HTTPS and carry no information about you or your data. As with any download, the server sees your IP address.

- **The update channel**, only when the operator set one (`THINKOS_UPDATE_REPO`): the current version number, the changelog and announcements from that GitHub repository and, when you press **Update**, the new release. With no channel nothing is asked.
- **A pack store**, only when the operator set its address: the catalog of packs. None is set by default.
- **PyPI** (`pypi.org`): the latest version number of the Claude Agent SDK.

ThinkOS itself is updated only when you press **Update**. The AI command-line tools are different: once a day ThinkOS runs the vendor's own update command for Claude Code and Antigravity CLI, and takes a newer Claude Agent SDK from PyPI, so that new models and security fixes arrive. The Claude part has a switch on the Models page (or `JAVIS_CLAUDE_AUTO_UPDATE=0`); `JAVIS_AGY_AUTO_UPDATE=0` turns the Antigravity part off.

## What is sent because you asked

ThinkOS is a tool for talking to AI models and to the services you connect. When you use those features, the data they need goes to the service **you** chose, under that service's own privacy policy:

- **The AI brain you pick on the Models page** (Anthropic, OpenAI, Google, xAI, OpenRouter, Groq, DeepSeek, Ollama and others) receives the messages you send it, together with the context ThinkOS attaches: the files, notes and tool results that the conversation needs.
- **Connections you add** (Telegram, Zalo, Slack, Discord, Google, Meta, a POS, any MCP server) exchange data with that service when you or a job you scheduled uses them.
- **Web search and web pages** the AI opens at your request are fetched from the sites concerned.
- **Voice** features send audio or text to the speech service you selected.
- **GitHub backup**, when you turn it on, pushes your brain to the private repository you name.
- **GitHub sign-in**, when you connect it, uses the GitHub App named Javis OS, registered by the original project. The app can act only on the repositories you install it on. There it has read and write access to nearly every repository permission: code, pull requests, issues, Actions and workflows, checks, secrets, webhooks, deployments, Pages, packages and more. It has no Administration access, so it cannot delete a repository or change its settings, and it asks for nothing on your account or organization. The access token stays on your ThinkOS; it is not sent to the ThinkOS project. You can narrow the repositories or remove the app at any time on GitHub under Settings, Applications.

Nothing in this list happens until you configure it.

## Software the installer adds

The Windows and macOS installers download ThinkOS from GitHub and install Git, Python and Node.js if they are missing. They also install four AI command-line tools (on Windows this is an option you can untick) from their vendors: Claude Code (Anthropic), Codex (OpenAI), Antigravity CLI (Google) and Grok Build (xAI). Those are separate products with their own terms and privacy policies. ThinkOS does not control what they send to their vendors.

## People who talk to your bots

If you run ThinkOS as a chatbot for your own customers (Telegram, Zalo, Messenger and so on), their messages are stored on **your** machine and you are responsible for them towards those people.

## Questions

Open an issue at <https://github.com/thinkingschool-vn/ThinkOS/issues>. For a security problem, follow [SECURITY.md](SECURITY.md).
