"""Where this ThinkOS install gets new releases from: one setting, read here and nowhere else.

ThinkOS is a fork frozen at Javis OS 0.817.0. The addresses that code asked for releases belong to the upstream
author, so they are gone: an install with no channel checks nothing, updates nothing and never touches its git
checkout. A channel is chosen by the operator, in the environment or in .env:

    THINKOS_UPDATE_REPO=owner/repository        # a GitHub repository; releases are its `main` branch

`repo()` is read by the update check (release_feed.py), the Update button (main.py), the detached updater
(updater.py) and op=source of javis_improve (self_upgrade.py). update.sh reads the same setting for itself.

The upstream author's repositories and hosts are refused even when someone sets them: merging that code would
overwrite ThinkOS. Standard library only, because updater.py must run on a half-updated tree.
"""
from __future__ import annotations

import os
import re

ENV_REPO = "THINKOS_UPDATE_REPO"
BRANCH = "main"

_REPO_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}")

# The upstream author's GitHub account and domain. Used only to REFUSE them, never to build an address.
_UPSTREAM_OWNER = "blogminhquy"
_UPSTREAM_DOMAIN = "javisos.com"


def is_upstream(address) -> bool:
    """True for an address, image name or `owner/repo` that belongs to the upstream author."""
    text = str(address or "").strip().lower()
    return (re.search(rf"(^|[/.@:]){re.escape(_UPSTREAM_DOMAIN)}($|[/:?#])", text) is not None
            or re.search(rf"(^|[/:]){re.escape(_UPSTREAM_OWNER)}/", text) is not None)


def repo() -> str:
    """The configured `owner/repository`, or "" for no channel (unset, malformed, or an upstream repository)."""
    raw = os.environ.get(ENV_REPO, "").strip()
    if not _REPO_RE.fullmatch(raw) or raw.endswith((".", ".git")) or ".." in raw or is_upstream(raw):
        return ""
    return raw


def configured() -> bool:
    return bool(repo())


def git_url() -> str:
    r = repo()
    return f"https://github.com/{r}.git" if r else ""


def raw_base() -> str:
    """Address of the release branch's files (VERSION, CHANGELOG.md, ...), without a trailing slash."""
    r = repo()
    return f"https://raw.githubusercontent.com/{r}/{BRANCH}" if r else ""


def none_text() -> str:
    """What every update surface says when there is no channel."""
    vi = (f"Chưa cấu hình kênh cập nhật nên không có gì được kiểm tra hay thay đổi. Người quản trị đặt {ENV_REPO} "
          "(dạng chủ/kho trên GitHub) trong .env rồi khởi động lại để bật.")
    en = (f"No update channel configured, so nothing was checked or changed. The operator sets {ENV_REPO} "
          "(owner/repository on GitHub) in .env and restarts to turn it on.")
    try:
        import localefmt
        return localefmt.chu(vi, en)
    except Exception:  # noqa: BLE001 - the updater may run on a half-updated tree
        return vi
