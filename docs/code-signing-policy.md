# Code signing policy

**ThinkOS installers are not signed, and none is published yet.** `ThinkOS-Setup.exe` is built from [`packaging/windows/javis-setup.iss`](../packaging/windows/javis-setup.iss) by the ThinkOS team. Windows shows "Unknown publisher" for it. Get it only from a Thinking School address, never from a forwarded file.

`JavisOS-Setup.exe` is the installer of a different program, Javis OS, by another developer and signed for that project. It does not install ThinkOS.

## What the installer does

It tells you on a page before it starts, and the two optional parts can be unticked:

1. Clones this repository into `%USERPROFILE%\ThinkOS`.
2. Installs Git, Python and Node.js if they are missing, through winget or from git-scm.com, python.org and nodejs.org.
3. Installs the Python libraries listed in [`requirements.txt`](../requirements.txt).
4. Optional, ticked by default: installs four AI command-line tools from their own vendors: Claude Code (Anthropic), Codex (OpenAI), Antigravity CLI (Google) and Grok Build (xAI). They have their own licenses and privacy policies.
5. Optional, ticked by default: starts ThinkOS when you sign in to Windows.

Uninstalling (Windows Settings, Apps, **ThinkOS**) stops ThinkOS, removes the shortcuts and the start with Windows, and keeps the `ThinkOS` folder with your notes until you delete it.

## Side by side with Javis OS

Both can be installed on one computer. ThinkOS uses its own port (7787, Javis OS uses 7777), folder, Windows uninstall entry, macOS launch labels and Linux service, and its scripts only stop the server of their own folder.

What they still share:

- Both sign in on `127.0.0.1` with a cookie of the same name, so with a password on both, signing in to one signs you out of the other in the same browser.
- Docker containers are both named `javis` by default: set `JAVIS_NAME=thinkos` in `.env` to run both.
- With Antigravity as the model, both write the entry `javis` in `~/.gemini`. Two chats running at the same moment can reach the other app's tools: use another model in one of them.

## Privacy

See [PRIVACY.md](../PRIVACY.md).
