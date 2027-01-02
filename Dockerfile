# syntax=docker/dockerfile:1
# ============================================================================
# Javis OS - container image
# "Brain" = Claude Code CLI (npm global). server/launch.py starts the Python server, or
# the Rust server in front of it when THINKOS_SERVER=rust.
# Code tree is immutable; ALL mutable state lives on the /data volume and the
# Claude auth volume (~/.claude). Node comes from the official image (Debian's
# nodejs lags LTS), and tini runs as PID 1 so signals reach the server cleanly.
# ============================================================================

# The Rust server is compiled only for THINKOS_SERVER=rust (the compose files pass it from .env). Any other value leaves
# NOT_RUST non-empty, which selects the empty stage below: no Rust image is pulled and cargo never runs.
# The value counts in any case, as in server/launch.py. A Dockerfile can only replace letter by letter.
ARG THINKOS_SERVER=""
ARG LOWER_R=${THINKOS_SERVER//R/r}
ARG LOWER_U=${LOWER_R//U/u}
ARG LOWER_S=${LOWER_U//S/s}
ARG LOWER_T=${LOWER_S//T/t}
ARG SERVER_KIND=${LOWER_T:-python}
ARG NOT_RUST=${SERVER_KIND#rust}

# ---------- Stage 1: Node 22 LTS source ----------
# Copy node/npm/npx from the official image instead of apt (Debian's nodejs lags LTS).
# Pinned to an exact patched release: a floating `node:22` tag can be served from the gha build
# cache long after a security release. 22.23.4 = Node.js security release of 2026-10-21
# (CVE-2026-111497 Brotli RCE and 9 more). Bump together with server/node_security.py.
FROM node:22.23.4-bookworm-slim AS node_source

# ---------- Stage 2: the Rust server, for the architecture of this build ----------
FROM scratch AS rust_program_none
WORKDIR /rust-bin

# Debian 12: its C library is not newer than the one of the runtime stage, so the program starts there. The version is
# the one in rust/rust-toolchain.toml; RUSTUP_TOOLCHAIN keeps rustup from downloading the extra parts that file lists.
FROM rust:1.101.0-slim-bookworm AS rust_program
ENV RUSTUP_TOOLCHAIN=1.101.0
WORKDIR /src/rust
COPY bin/rust-lib.sh /src/bin/
COPY rust/ ./
# With the care of a native build (bin/rust-lib.sh), because a server may be running on the same machine: stop here when
# there is too little memory or disk, compile at the lowest priority, and be the first to end when memory runs out.
# The program names its own build id, and that is the folder server/rust_binary.py looks in.
RUN jobs="$(bash -c '. /src/bin/rust-lib.sh && thinkos_rust_jobs /src')" \
    && { echo 1000 > /proc/self/oom_score_adj || true; } 2>/dev/null \
    && nice -n 19 cargo build --release --locked -p thinkos-server --jobs "$jobs" \
    && id="$(target/release/thinkos-server --version | sed -n 's/^thinkos-server \([0-9a-f]\{12\}\)$/\1/p')" \
    && [ -n "$id" ] \
    && install -D -m 755 target/release/thinkos-server "/rust-bin/$id/thinkos-server"

FROM rust_program${NOT_RUST:+_none} AS rust_server

# ---------- Stage 3: runtime ----------
FROM python:3.12-slim

# OCI image labels: Docker Manager (Hostinger) + registry đọc để hiện cột "Guide"
# (Documentation / Quick start / Source). Trỏ về docs trên GitHub.
LABEL org.opencontainers.image.title="Javis OS" \
      org.opencontainers.image.description="AI operating layer: chat + voice + second brain + tự động hoá, xây trên CLI của nhà cung cấp AI (Claude Code, ChatGPT/Codex)." \
      org.opencontainers.image.url="https://github.com/thinkingschool-vn/ThinkOS" \
      org.opencontainers.image.source="https://github.com/thinkingschool-vn/ThinkOS" \
      org.opencontainers.image.documentation="https://github.com/thinkingschool-vn/ThinkOS/blob/main/docs/README.md" \
      org.opencontainers.image.licenses="MIT" \
      com.hostinger.documentation="https://github.com/thinkingschool-vn/ThinkOS/blob/main/docs/README.md" \
      com.hostinger.quickstart="https://github.com/thinkingschool-vn/ThinkOS/blob/main/QUICKSTART.md"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System deps: ca-certs (TLS), git (Claude tools), ripgrep (fast search used by
# Claude's Grep), ffmpeg (edge-tts mp3), curl, tini (PID-1 reaper for the node
# subprocesses Claude spawns).
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl git ripgrep ffmpeg tini \
    && rm -rf /var/lib/apt/lists/*

# Node 22 LTS from stage 1 (npm/npx are symlinks → recreate on PATH).
COPY --from=node_source /usr/local/bin/node /usr/local/bin/node
COPY --from=node_source /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# Thư viện hệ thống cho Chromium (kiểm thử giao diện bằng Playwright).
#
# Vì sao phải nằm TRONG ẢNH chứ không cài lúc chạy: container chạy bằng user `javis` không
# phải root và mã nguồn để chỉ đọc, nên một nút bấm trong app KHÔNG THỂ `apt-get` được. Đây là
# phần duy nhất bắt buộc phải có sẵn.
#
# Còn BẢN THÂN trình duyệt thì KHÔNG nằm trong ảnh: nó nặng và phần lớn người dùng không cần.
# Ai cần thì bấm nút trong trang Công cụ, Javis tải về `<state>/browsers` - thư mục nằm trên
# ổ gắn ngoài nên sống qua mỗi lần cập nhật, không phải tải lại.
#
# Để riêng MỘT lớp để đo được nó tốn bao nhiêu (`docker history`), và để tắt được bằng
# `--build-arg WITH_BROWSER_DEPS=0` khi ai đó muốn ảnh gọn nhất có thể.
#
# Since 0.375.0 the server downloads the browser itself on first start when nothing is there
# (server/optional_tools.py). Without the libraries it could not run, so tell the server.
ARG WITH_BROWSER_DEPS=1
ENV JAVIS_BROWSER_DEPS=${WITH_BROWSER_DEPS}
RUN if [ "$WITH_BROWSER_DEPS" = "1" ]; then \
        npx -y playwright@latest install-deps chromium \
        && rm -rf /var/lib/apt/lists/* /root/.npm; \
    fi

WORKDIR /app

# Layer-cached Python deps (copy requirements first so app changes don't re-pip). They sit BEFORE the Claude Code and
# Codex layers (0.686.0): those CLIs ship a new version almost every day, and every layer after a changed one is
# rebuilt and downloaded again, so a CLI bump used to drag the ~600 MB of Python packages along with it.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# The brain: Claude Code CLI, installed globally. Overridable build-arg.
ARG CLAUDE_CLI_VERSION=latest
RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CLI_VERSION}" \
    && npm cache clean --force \
    && claude --version

# Codex CLI - cho provider ChatGPT subscription (OpenAI OAuth). Đăng nhập 1 lần trên trang Models
# (token lưu ở volume .codex).
#
# HẾT best-effort từ 0.35.7: lối `|| echo` cũ nuốt lỗi cài, và nó đã xảy ra thật - có image phát
# hành ra ngoài KHÔNG có codex, người mới cài đăng nhập ChatGPT xanh (OAuth do Javis tự lo, không
# cần binary) rồi vào chat mới vỡ, không có lấy một dòng lỗi chỉ đường (báo cáo 16/08). Thiếu
# codex thì build phải ĐỎ để CI chặn lại, không được ship image què.
# CI resolves latest to a concrete version before building: a new CLI version
# changes this layer's cache key even when the Dockerfile itself is unchanged.
ARG CODEX_CLI_VERSION=0.153.4
RUN npm install -g @openai/codex@${CODEX_CLI_VERSION} && npm cache clean --force && codex --version

# Gemini CLI KHÔNG còn được cài sẵn (bỏ ở 0.29.1).
#
# 0.28.8 có cài, nhưng lúc đó chưa ai biết Google đã ngừng phục vụ Gemini CLI cho MỌI tài khoản
# cá nhân từ 18/06/2026 (miễn phí, AI Pro, Ultra - mã UNSUPPORTED_CLIENT). Với gần như mọi
# người cài Javis, gói đó nay tải về một CLI không dùng được: phình image, chậm build, và tệ
# hơn là làm thẻ đã chết trông như đã sẵn sàng.
#
# Engine đó đã GỠ HẲN khỏi repo ở 0.50.0. Đường Google cho tài khoản cá nhân hiện nay là
# Antigravity CLI (`agy`); đường xAI dùng gói SuperGrok / X Premium+ là Grok Build (`grok`).
# Cả hai đều là script tải về chạy thẳng, không cài qua npm nên không nằm trong image: nhúng
# binary của Google/xAI vào image công khai là phân phối lại phần mềm của họ. Thay vào đó
# docker/entrypoint.sh tự cài chúng lúc container khởi động (0.85.1), vào thư mục đã link sang
# volume /data nên chỉ cài một lần. Tắt bằng JAVIS_AUTO_INSTALL_CLIS=0.

# App source.
COPY . .

# The Rust server from stage 2, or an empty folder.
COPY --from=rust_server /rust-bin /app/rust-bin

# COPY keeps the build context's file modes. A host that clones with umask 077 hands over files only root can read
# (`-rw-------`, `drwx------`), and once `USER javis` (uid 10001) takes over, tini cannot exec entrypoint.sh and the
# container crash-loops (#2251). `a+rX` adds read, plus execute on directories and already-executable files only; it
# grants no write, so the code tree stays root-owned and read-only for javis. Kept before compileall so the bytecode
# files it writes come out readable too.
RUN chmod -R a+rX /app && chmod 755 /app/docker/entrypoint.sh

# Bytecode for server/, compiled once at build time (speed review 2026-11-23). PYTHONDONTWRITEBYTECODE=1 above and the
# read-only /app mean the running server can never write a .pyc, so without this step every start recompiled all of
# server/ (534 modules, a 36,000-line main.py): `import main` measured 20.4 s from source against 7.2 s with bytecode
# on a 2 vCPU machine, about 13 s of "dashboard unreachable" on every restart and update. compileall writes the files
# whatever PYTHONDONTWRITEBYTECODE says (that switch only stops the import system writing them). The step fails the
# build on a syntax error, and tests/python/test_image_bytecode.py fails when the step goes missing.
RUN python -m compileall -q server

# What this image starts when the container is not told otherwise. An image built for Rust must hold a program that fits
# its source and runs here; otherwise the build fails, instead of an image that quietly starts Python.
ARG THINKOS_SERVER=""
ARG NOT_RUST
RUN [ -n "$NOT_RUST" ] || python -c "import sys; sys.path.insert(0, 'server'); import pathlib, rust_binary; sys.exit(0 if rust_binary.find(pathlib.Path('/app')) else 'the Rust server does not fit the source in this image')"
ENV THINKOS_SERVER=${THINKOS_SERVER}

# Non-root runtime user. Code stays root-owned + read-only; state on volumes.
RUN useradd -u 10001 -m -d /home/javis javis \
    && mkdir -p /data/state /data/vault /brains /home/javis/.claude /home/javis/.codex \
    && chown -R javis:javis /data /brains /home/javis

# Writable state under /data; ALL second brains under /brains (mount riêng → git-backup được).
ENV JAVIS_HOST=0.0.0.0 \
    JAVIS_PORT=7787 \
    JAVIS_STATE_DIR=/data/state \
    BRAIN_PATH=/data/brain \
    BRAINS_DIR=/brains \
    OBSIDIAN_VAULT_PATH=/data/vault \
    CLAUDE_CWD=/app \
    THINKOS_PYTHON=/usr/local/bin/python \
    HOME=/home/javis \
    PATH=/usr/local/bin:$PATH

# Codex (ChatGPT) bọc mọi lệnh đọc/ghi file của nó bằng bubblewrap. Bubblewrap cần tạo được user
# namespace + đổi propagation của `/`, mà container này chạy user thường, không có CAP_SYS_ADMIN,
# và Ubuntu 24.04 còn chặn user namespace không đặc quyền bằng AppArmor. Nên Ở ĐÂY rào đó không
# phải "chặt hơn" mà là "chết hẳn": mọi việc nền chạy bằng ChatGPT đều trả
# `bwrap: Failed to make / slave: Permission denied` cho TỪNG lệnh một, và loop không đọc nổi
# một file nào (chủ repo báo 2026-08-07 kèm ảnh). Tắt rào riêng của Codex, để CHÍNH CONTAINER
# làm rào.
#
# Đánh đổi phải nói rõ: Codex không có allowlist per-call như Claude, nên với cờ này thì loop
# mức `suggest` chạy bằng Codex không còn thứ gì chặn nó ghi file trong container. Các rào về
# tiền/đơn/đăng bài/gửi tin KHÔNG bị ảnh hưởng - chúng nằm ở MCP Hub chứ không ở sandbox.
# Muốn bật lại rào: đặt JAVIS_CODEX_SANDBOX=auto và cấp quyền cho container (vd
# `security_opt: [apparmor:unconfined]`) để bubblewrap khởi động được.
ENV JAVIS_CODEX_SANDBOX=off

# Compact idle Codex databases on the dedicated Compose volumes only.
ENV JAVIS_CODEX_REBUILD=managed

# Where this image is published. ThinkOS publishes none, so a normal build leaves it empty and the Update page says
# that pulling cannot update it. A build pushed to a registry of your own passes its name here. Declared last so the stamp never invalidates the layers above.
ARG JAVIS_IMAGE_SOURCE=""
ENV JAVIS_IMAGE_SOURCE=${JAVIS_IMAGE_SOURCE}

USER javis

# Persist state (/data) + brains (/brains) + Claude auth + Codex auth (login ChatGPT).
VOLUME ["/data", "/brains", "/home/javis/.claude", "/home/javis/.codex"]

EXPOSE 7787

# Healthcheck hits the public /health endpoint with stdlib only (no curl).
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import urllib.request,os,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+os.getenv('JAVIS_PORT','7787')+'/health',timeout=4).status==200 else 1)" || exit 1

# tini reaps node subprocesses; entrypoint.sh links ~/.local, ~/.antigravity, ~/.config
# into /data/home first so CLI người dùng tự cài (agy) + đăng nhập của nó SỐNG QUA UPDATE
# (trước đây HOME không nằm trên volume nào → mỗi lần đổi image là cài + đăng nhập lại).
# No shell around the launcher: it becomes the Python server, or passes the signal of `docker stop` on to the Rust one.
# Host and port come from JAVIS_HOST and JAVIS_PORT above.
ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker/entrypoint.sh"]
CMD ["python", "server/launch.py"]
