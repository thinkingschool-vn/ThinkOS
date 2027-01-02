# Installing ThinkOS on a server / VPS

*[Tiếng Việt](DEPLOY.md) · **English***

ThinkOS is a personal AI agent plus a Second Brain. Its "brain" is the **Claude Code CLI**
(sign in once, no API key needed). There are 3 ways to run it, pick one.

> ⚠️ **Safety:** ThinkOS runs Claude with full power on the machine. When running public
> (Docker/VPS/Hostinger), ThinkOS **turns forced login on by itself**, so opening the app gives the
> **create admin / sign in** screen and nobody can drive it before a password exists. (To turn that
> off for internal use: `JAVIS_REQUIRE_LOGIN=0`.)

---

## Way 1 - Hostinger Docker Manager

ThinkOS publishes no ready-made image: the VPS builds it from the source, which takes a few minutes the first time.

> 🔑 **The source repository is private for now.** Docker on the VPS cannot fetch it without read access. The simplest
> way: SSH into the VPS, `git clone` the repository with a GitHub account that may read it, then set `THINKOS_SOURCE`
> to that folder (for example `THINKOS_SOURCE=/opt/thinkos`). Do not put a GitHub token in the Compose or Environment
> box.

On the Hostinger VPS go to **Docker Manager → Compose**, paste the content of
[`docker-compose.hostinger.yml`](docker-compose.hostinger.yml), fill in Environment and **Deploy**. Open the app at
`http://<vps-ip>:7787` (the IP is in hPanel → VPS) and you get the **create admin account** screen.

> 🌐 **Want a PRIVATE LINK with HTTPS (dropping `:7787` so the mic and voice work) WITHOUT buying a
> domain?** Use `docker-compose.hostinger.yml` and set `DOMAIN_NAME=javis.<vps-hostname>.hstgr.cloud`;
> see **"The default link + HTTPS on Hostinger"** in the HTTPS section below. This base compose file
> is only reachable by IP:7787.

**3 things to do once:**
1. **Put the source on the VPS** as the 🔑 note above says, so the image build can read it.
2. **Create the admin account safely** (Claude runs at full power, so account creation must not be
   open to everyone):
   - **Way A (recommended):** in the Hostinger compose, fill the two existing fields
     `JAVIS_ADMIN_USER` + `JAVIS_ADMIN_PASSWORD`, and the admin is created at startup so opening
     the app takes you **straight to sign-in**.
   - **Way B.** Leave them empty, open the ThinkOS link and create the account **right after installing** (no code under the IP or the name in `DOMAIN_NAME`; under any other name the page asks for the code in the logs, line `ThinkOS ACTIVATION CODE`). Before an account exists, whoever opens the link first becomes the owner. If a stranger got there first, set `JAVIS_ADMIN_PASSWORD` and `JAVIS_RESET_2FA=1` and Redeploy. To require a code: `JAVIS_REQUIRE_SETUP_CODE=1`; the code is in the logs on the line `ThinkOS ACTIVATION CODE`.
   - Once inside, **turn on 2FA** (the **Account** page) to protect the account.
3. **Sign Claude in (the brain) once:** open the **App terminal** and run:
   `claude auth login --claudeai`, open the link, paste the code. (The token lives in a volume and
   survives updates.)

---

## Way 2 - Docker on any VPS (built from the source)

> 🛒 **Need a VPS?** A [Hostinger VPS](https://www.hostinger.com) runs this option too.

Docker is required. Do not have it? `curl -fsSL https://get.docker.com | sh`
```bash
git clone https://github.com/thinkingschool-vn/ThinkOS.git javis && cd javis

docker compose run --rm javis claude auth login --claudeai   # SIGN CLAUDE IN ONCE (link + code)
docker compose up -d                                          # build the image from the source and run
```
Open `http://<vps-ip>:7787` (or through a tunnel, below) and you get the create-admin screen.

Everyday commands:
```bash
docker compose logs -f     # see what ThinkOS is doing
docker compose restart     # restart
docker compose down        # stop
docker compose build && docker compose up -d   # update
```

Every note, vault and setting lives in Docker volumes (`javis-data`, `claude-auth`), so
**nothing is lost** on a restart or an update.

### 🔒 Automatic HTTPS

> ⚠️ **Voice and the mic REQUIRE HTTPS.** Browsers only grant microphone and camera permission over
> `https://` (or on localhost), so opening `http://<ip>:7787` always blocks the mic with no manual
> override. **No HTTPS certificate is issued for a bare IP**, so making the mic work means one of the
> ways below (a domain or a tunnel).
>
> **The fastest (no domain needed), a Cloudflare Tunnel:**
> ```bash
> docker compose --profile tunnel up -d
> docker compose logs tunnel | grep trycloudflare
> ```
> then open the `https://...trycloudflare.com` URL and the mic and voice work. (The URL changes on
> every restart; for a stable one use a *named tunnel* plus `TUNNEL_TOKEN`, see the Cloudflare Tunnel
> section below.)

#### 🌐 A domain + HTTPS on Hostinger (NO domain purchase needed)

Hostinger provides **wildcard DNS** `*.<vps-hostname>.hstgr.cloud` plus **Traefik** issuing SSL
automatically. So you get a private link on HTTPS without buying a domain. **Note (verified):** Hostinger
does **NOT** provide the `TRAEFIK_HOST` variable for a hand-pasted compose (only for Catalog apps), so
you **must set a `DOMAIN_NAME` variable**:

1. Find the **VPS hostname** in hPanel → VPS (for example `srv1782015.hstgr.cloud`).
2. Docker Manager → Compose: paste the content of [`docker-compose.hostinger.yml`](docker-compose.hostinger.yml).
3. The new template's **Environment** box has only 3 meaningful fields:
   - `DOMAIN_NAME`: set `javis.<vps-hostname>.hstgr.cloud`
     (for example `javis.srv1782015.hstgr.cloud`), or your own domain with an A record pointed at the
     VPS IP.
   - `JAVIS_ADMIN_USER`: the username, `admin` by default.
   - `JAVIS_ADMIN_PASSWORD` sets the admin password. If empty, create the account right after installing, as in Way B.
   - `JAVIS_REQUIRE_SETUP_CODE` and `JAVIS_RESET_2FA`: leave empty. Fill one only when needed: to require a code for the
     first account, or to remove 2FA once when locked out (see `docs/en/14-security-and-accounts.md`).

   The older technical fields such as `JAVIS_HOST`, `JAVIS_PORT`, the state and brain paths and
   `CLAUDE_CWD` have been cleared from the form; the Docker image still uses the right defaults.
4. **Deploy**, wait 1-3 minutes for Traefik to issue SSL, then open `https://<DOMAIN_NAME>`.

> **A VPS link right after install (since 0.302.0):** on a VPS without Traefik (plain Ubuntu 26) `DOMAIN_NAME` can
> stay empty. The gateway reads the VPS name (`srvXXXX.hstgr.cloud`) and issues HTTPS for both
> `javis.srvXXXX.hstgr.cloud` and `srvXXXX.hstgr.cloud` itself (since 0.304.0; whichever points at the machine gets a
> certificate). **Settings → Domain** says whether the link works yet or is still waiting for its certificate. **Open** reaches
> `http://<ip>:7787`, and the page moves to that HTTPS link as soon as it works and answers as this ThinkOS. Add
> `?stay=1` to the IP link to stay. Apps installed from Hostinger's Catalog (e.g. `omniroute-xxxx.srv....hstgr.cloud`)
> are told the VPS name at install time; a "Compose from URL" deploy is not, so the Open button cannot carry that link.
> On the Ubuntu 24 template with Traefik, set `DOMAIN_NAME` once: open ThinkOS by IP → **Settings → Domain** shows
> the line to copy.
>
> **Hostinger VPS on Ubuntu 26 (or any plain OS without Traefik), since 0.300.0:** paste the SAME link, nothing to
> change. The compose now carries a `javis-gateway` container (Caddy): when ports 80/443 are free it requests and
> renews the Let's Encrypt certificate for `DOMAIN_NAME` itself; on a VPS with Hostinger's Traefik it stays idle and
> leaves HTTPS to Traefik. Two requirements: Docker installed (Docker Manager does it, or
> `curl -fsSL https://get.docker.com | sh`), and ports 80 + 443 open in the firewall. Before deploying, check the
> name points at the VPS: `ping javis.<vps-hostname>.hstgr.cloud` must show the VPS IP (for your own domain, an A
> record to the VPS IP). The `javis-gateway` log says what it is doing.
>
> **Traefik does not handle updates.** Traefik (or Caddy) only provides HTTPS for the domain. Updates: see the end of this page.

> Without `DOMAIN_NAME` it still deploys (running temporarily on `:7787` with no HTTPS), and since 0.302.0 the
> **Open** button goes to `http://<vps-ip>:7787` instead of `localhost` (Open follows the domain in the Traefik
> label, which used to say `localhost`). Don't know the VPS hostname? Open ThinkOS by IP → **Settings → Domain**: ThinkOS
> looks it up and shows the line `DOMAIN_NAME=javis.srvXXXX.hstgr.cloud` with a copy button. No Environment box?
> Click **Manage → edit the .yaml** and change the two label lines to `- traefik.enable=true` and
> `- traefik.http.routers.javis.rule=Host(\`javis.srv1782015.hstgr.cloud\`)`.
> **The key point:** the Traefik labels attach straight to the service, with **NO
> `networks:` / `external: traefik-proxy` declaration** (that is what used to make the deploy report
> "network not found").
> **Do not add `docker-compose.https.yml` on Hostinger**: it publishes ports 80/443 and clashes with their
> Traefik. The Hostinger compose already carries a Caddy gateway that turns itself on when there is no Traefik.
> Not confident? Use a **Cloudflare Tunnel** (below), which gives an HTTPS URL without touching
> Hostinger's proxy at all.

**A VPS with your own domain, automatic Let's Encrypt, configured RIGHT IN THE APP (recommended):**

You no longer set `DOMAIN` at run time; enable Caddy once then declare the domain in the interface.
1. Enable Caddy (On-Demand TLS): `docker compose -f docker-compose.yml -f docker-compose.https.yml up -d`
   *(needs Docker Compose v2.23.1+, check with `docker compose version`)*
2. Open `http://<vps-ip>:7787` → **Settings → Voice, branding and access → Domain and SSL** → enter
   `javis.yourname.com` → **Save and check**.
3. The wizard shows the exact DNS record to create (A: `javis.yourname.com → <vps-ip>`) with a copy
   button. Point the DNS then wait for propagation.
4. Open `https://javis.yourname.com` and Caddy **obtains and renews** the certificate on the first
   visit, with the Secure cookie turned on automatically. Done.

> Safety: Caddy asks the backend (`/tls-check`) before requesting a certificate, so it **only** issues
> for the domain you entered in the app. Someone pointing arbitrary DNS at the IP cannot force the
> server into requesting random certificates (which would exhaust the Let's Encrypt rate limit).
> Changing or removing the domain: edit it in ⚙ Settings, with **no** compose command to rerun.

**No domain:** use the Cloudflare Tunnel right below (which also gives an HTTPS URL).

---

## 🏢 Running SEVERAL ThinkOS instances on one VPS (each with its own link)

One VPS can run any number of ThinkOS instances, each on its own subdomain with its own data store,
and no instance sees another's brain or accounts.

**Three things must DIFFER between instances.** Whichever one collides is what breaks:

| Variable | Why it must differ | What a collision causes |
|---|---|---|
| `JAVIS_NAME` | Docker names containers machine-wide | `name is already in use`, the second instance never starts |
| `JAVIS_HOST_PORT` | One host port can only be held by one container | `port is already allocated` |
| `DOMAIN_NAME` | Each link must point at exactly one instance | Two instances fighting over one link |

Leaving all three empty gives `javis` plus port `7787`, which is **exactly the old install**, so
running a single instance needs no change at all.

### On Hostinger Docker Manager

Deploy `docker-compose.hostinger.yml` **once more** as a new stack, filling in the Environment:

```
Stack 1:  DOMAIN_NAME=shop.srv1782015.hstgr.cloud     (JAVIS_NAME, JAVIS_HOST_PORT left empty)
Stack 2:  DOMAIN_NAME=canhan.srv1782015.hstgr.cloud   JAVIS_NAME=javis-canhan   JAVIS_HOST_PORT=7778
```

The wildcard DNS `*.hstgr.cloud` is already there so any subdomain resolves immediately, and Traefik
issues SSL itself.

### On a self-managed VPS (Docker plus a shared proxy)

A machine has only **one port 443**, so Caddy must live OUTSIDE every instance. Run the proxy **once
for the whole machine**:

```bash
git clone https://github.com/thinkingschool-vn/ThinkOS.git ~/thinkos-proxy && cd ~/thinkos-proxy
docker network create javis-web
docker compose -f docker-compose.proxy.yml -p javis-proxy up -d
```

Then give each instance **its own folder**:

```bash
git clone https://github.com/thinkingschool-vn/ThinkOS.git ~/javis-shop && cd ~/javis-shop
cat > .env <<'EOF'
JAVIS_NAME=javis-shop
JAVIS_HOST_PORT=7787
JAVIS_BIND=127.0.0.1
DOMAIN_NAME=shop.yourname.com
JAVIS_ADMIN_USER=admin
JAVIS_ADMIN_PASSWORD=your-strong-password
EOF
chmod 600 .env

CF="-f docker-compose.yml -f docker-compose.multi.yml"
docker compose $CF run --rm javis claude auth login --claudeai   # sign Claude in for THIS instance
docker compose $CF up -d
```

Do the same for the second instance in `~/javis-canhan`, changing `.env` to `javis-canhan` / `7778` /
`canhan.yourname.com`. Point an A record for each subdomain at the VPS IP and you are done: the proxy
**discovers new instances through Docker labels**, so nothing on the proxy needs editing and it does
not need restarting.

> Each instance has its own admin account, so set `JAVIS_ADMIN_*` in **each** `.env` (with different
> passwords). If empty, create each account right after its instance starts.

> `JAVIS_BIND=127.0.0.1` pulls the port back to loopback because the proxy handles HTTPS. You can
> still get in to debug with `ssh -L 7787:localhost:7787 user@<vps-ip>` while DNS has not propagated.

**Updating** is still `./update.sh` in each folder; the script reads the `.env` of the folder you are
standing in so it only touches that instance. If the first instance runs `docker-compose.https.yml`
(with Caddy inside the project), move it to `docker-compose.multi.yml` before standing up the second
one, or two Caddys will fight over port 443.

**Two instances with different servers.** All instances on one machine share the image name `thinkos:local`, and that name
points at the image built last. A container that runs keeps its own image. When instances differ in `THINKOS_SERVER` or in
version, always create one again with `docker compose $CF up -d --build` in its own folder, never with a plain `up -d`: that
takes the image of whichever instance was built last. `./update.sh` and Hostinger's Redeploy always build, so they need no
care.

### A native install (no Docker)

Clone into a different folder then set two variables before running:

```bash
JAVIS_NAME=javis-shop JAVIS_PORT=7778 ./install.sh
```

The systemd service becomes `javis-shop.service` (`journalctl -u javis-shop -f`) rather than
overwriting the previous instance's `thinkos.service`. HTTPS is handled by whichever nginx or Caddy the
machine already runs.

### What is shared and what is private

**Private to each instance:** the brain, the notes, the settings, the admin account, the MCP
connections, the background work, and **the Claude/ChatGPT login token** (each instance needs its own
`claude auth login`).

**Shared:** nothing. To have two instances share one Claude login, point them at the same
`claude-auth` volume; that works but is at your own risk, because both will burn the same quota.

---

### 🌐 Remote access (Hostinger / any VPS) with a Cloudflare Tunnel

Open the ThinkOS interface from another machine with NO open ports and NO domain:

1. **Set a password FIRST (mandatory):** open ThinkOS (through the SSH tunnel in step 5) → Dashboard →
   **Account** → set the admin password. ThinkOS runs Claude with full power on the machine, so it must
   NEVER be exposed to the Internet without a password. (The server also prints a warning when running
   public without one.)
2. Start the tunnel: `docker compose --profile tunnel up -d`
3. Get the URL: `docker compose logs tunnel | grep trycloudflare`, then open
   `https://<random>.trycloudflare.com` in any browser and sign in with the password. Now you can view
   and drive ThinkOS remotely.

**A stable URL (your own domain, `*.hstgr.cloud` style):** create a *named tunnel* in Cloudflare Zero
Trust (free), take the token, put `TUNNEL_TOKEN=...` into `.env`, change the `tunnel` service's
`command` line to the `run --token` variant (commented out in `docker-compose.yml`), and point it at
`http://javis:7787`. A quick tunnel changes its URL on every restart; a named tunnel gives a stable one.

---

## Way 2 - Installing directly on Linux/macOS (no Docker)

```bash
git clone https://github.com/thinkingschool-vn/ThinkOS.git javis && cd javis
chmod +x install.sh && ./install.sh
```

The script installs Python, Node and the Claude CLI, creates a venv, installs dependencies, registers
a service to start at boot (systemd) and prints the address. If it reports that Claude is not signed
in, run once:
```bash
claude auth login --claudeai
```
Managing the service: `journalctl -u thinkos -f` · `sudo systemctl restart thinkos`

**Installing as root on Linux:** a fresh install no longer runs ThinkOS as root. The script creates a
regular account `thinkos` and runs the service under it, because Claude Code refuses Full access under
root. A clone inside `/root` (no other account can enter it) is moved to `/opt/<folder name>`. Sign in
to Claude on the Models page, or with `su - thinkos -c 'claude auth login --claudeai'`. Updating is still
`./update.sh` run as root. A machine installed earlier keeps the account it has. Options:
`JAVIS_USER=<name>` picks the account name, `JAVIS_INSTALL_DIR=<folder>` picks where the clone moves,
`JAVIS_RUN_AS_ROOT=1` keeps the old behaviour (it then needs `IS_SANDBOX=1` in `.env`, only on a
machine dedicated to ThinkOS, since the AI gets the whole machine).

---

## Way 3 - Windows (a personal machine)

Double-click `setup.bat` (which shows a window) or `start-javis.vbs` (which runs in the background).
Stop it with `stop-javis.bat`. Open http://localhost:7787

---

## Environment variables (`.env`)

| Variable | Meaning | Default |
|---|---|---|
| `JAVIS_HOST` | The listening address. `127.0.0.1` = this machine only; `0.0.0.0` = everywhere (Docker sets this itself) | `127.0.0.1` |
| `JAVIS_PORT` | The port | `7787` |
| `JAVIS_STATE_DIR` | Where ThinkOS writes state (settings, sessions, loop configuration) | `server/` (Docker: `/data/state`) |
| `OBSIDIAN_VAULT_PATH` | The main Second Brain vault | `vault/` in the repo (Docker: `/data/vault`) |
| `BRAIN_PATH` | The brain folder | `brain/` in the repo (Docker: `/data/brain`) |
| `CLAUDE_CWD` | Fallback folder for the Claude CLI (chat runs inside the brain folder) | the repo root |
| `THINKOS_SERVER` | `rust` = the Rust server in front of Python | empty (Python only) |

### Trying the Rust server on a VPS (optional)

By default ThinkOS runs in Python and compiles nothing extra. To try Rust, set `THINKOS_SERVER=rust`, then:

- **Docker**: add that line to the `.env` beside the compose file and run `docker compose up -d --build`.
- **Hostinger**: first **paste the new text** of `docker-compose.hostinger.yml` into hPanel, because the text of an
  older version does not know this variable and keeps running Python. Then fill it in the Environment box and Redeploy.
- **Your own compose file**: pass `THINKOS_SERVER` in both `build.args` and `environment`, remove a `command` that starts
  `uvicorn` (or change it to `python server/launch.py --host 0.0.0.0 --port 7787`), and add `stop_grace_period: 30s`. With
  `uvicorn` still there ThinkOS runs in Python, and the log of the container says why.
- **Native**: `THINKOS_SERVER=rust ./install.sh`. An existing install also needs `install.sh` once, because the service
  file lies outside the source folder.

The first time it may compile for long on a small VPS. It needs at least **1000 MB of free memory** (swap counts) **and
2000 MB of disk**; with less it stops at once and says so, to leave the ThinkOS that runs alone. On a 1 GB VPS add 2 GB of
swap first. `./update.sh` compiles the new version before it replaces any code, so the old one keeps running meanwhile.
When a native install cannot build it, ThinkOS still runs in Python. When Docker cannot build it, the version that runs stays as it is. Back to Python: remove the line, then run
`docker compose up -d` again (Docker) or restart the service (native).

---

## 🔄 Updating when new code lands

Without an update channel ThinkOS checks and downloads nothing. To turn it on, set in `.env`:

```bash
THINKOS_UPDATE_REPO=<owner>/<repo>     # a GitHub repository, branch main
```

> The check reads `VERSION` and `CHANGELOG.md` **without signing in**, so the channel repository must be public. While
> the ThinkOS repository is private, update by hand with a GitHub account that may read it:
> `git pull && docker compose up -d --build` (Docker), or the Native commands below.
>
> The original Javis OS repositories and images are refused, so an update can never replace ThinkOS with them.

Once there is a channel, on the VPS all you need is:

```bash
cd javis && ./update.sh
```

The script runs `git pull` then:
- **Docker**: `docker compose build && docker compose up -d`, and data in the volumes is NOT lost.
- **Native (systemd)**: `pip install -r requirements.txt` plus `systemctl restart thinkos`.

To force a mode: `./update.sh docker` or `./update.sh native`. The manual equivalent:
```bash
git pull && docker compose build && docker compose up -d          # Docker
git pull && ./.venv/bin/pip install -r requirements.txt && sudo systemctl restart thinkos   # Native
```

On your Windows machine, pushing code to GitHub: `git add -A && git commit -m "..." && git push`

Leaving variables empty uses the in-repo defaults, so an install on a new machine runs immediately with
nothing to edit.

---

## Signing Claude in is the only mandatory step

ThinkOS's "brain" is the Claude Code CLI. The login token lives in `~/.claude`
(Docker: the `claude-auth` volume). Sign in once and it survives every restart and update.
If you already signed in on another machine, you can copy the `~/.claude` folder across.

## (Optional) Using ChatGPT (the Plus plan) in chat

The **OpenAI OAuth (ChatGPT)** provider chats through the **Codex CLI** (already installed in the
image). Sign in once: open the **App terminal** and run `codex login` (opening the link and signing
into ChatGPT). The token lives in `~/.codex` (Docker: the `codex-auth` volume) and survives every
update. Check it with `codex --version`. Then go to **Models → Change model → ChatGPT** and chat works.
(ChatGPT-through-codex is experimental; for something more stable or with more models, use
**OpenRouter**, one key for every model, or Claude.)
