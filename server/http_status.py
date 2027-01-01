"""The status check for downloads of the channels. `httpx.Response.raise_for_status` puts the whole address into its text,
and that text goes to the model, the chat history and the log."""
from __future__ import annotations


class BadStatus(RuntimeError):
    pass


def check(response) -> None:
    status = response.status_code
    if not 200 <= status < 300:
        raise BadStatus(f"HTTP {status} {getattr(response, 'reason_phrase', '')}".strip())
