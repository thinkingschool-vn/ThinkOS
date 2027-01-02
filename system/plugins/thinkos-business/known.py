"""What this install has now that can be given to somebody. Made for one request; each list is read when first asked
for."""
import os
from collections import Counter
from functools import cached_property
from pathlib import Path

import account_spend
import ai_accounts
import brain_label
import made_by
import mcp_store
import sub_brain

from .grants import NEVER_SHARED

OWNER = "owner"


class Known:
    def __init__(self, ctx):
        self._ctx = ctx

    @cached_property
    def brains(self) -> dict:
        """{folder name: what it is called} of the main brains of the brain list that are nobody's own. {} when the
        folder of the brains cannot be read. Two that are called the same get their folder behind the name."""
        own = self._ctx.own_sub_brains()
        names = {path.name: brain_label.display(path) for path in _folders()
                 if sub_brain.parent_root(path) is None and not own.claimed_by_name(path.name)}
        often = Counter(label.casefold() for label in names.values())
        return {folder: f"{label} ({folder})" if often[label.casefold()] > 1 else label
                for folder, label in names.items()}

    def private_brains_elsewhere(self, company: str) -> int:
        """How many people have a brain of their own that is not under `company`."""
        own = self._ctx.own_sub_brains()
        parents = [sub_brain.parent_root(path) for path in _folders() if own.owner_of(path)]
        return sum(1 for parent in parents if parent is not None and parent.name != company)

    @cached_property
    def _all_connections(self) -> list:
        return mcp_store.list_connections()

    @cached_property
    def connection_labels(self) -> dict:
        return {row["id"]: str(row.get("label") or row["id"]) for row in self._all_connections}

    @cached_property
    def connections(self) -> dict:
        """{id: {"id", "label", "connector", "enabled"}} of the connections that can be given: not one kept for the
        owner's own chats, nor one made for some brains only."""
        return {row["id"]: {"id": row["id"], "label": self.connection_labels[row["id"]],
                            "connector": row["connector_id"], "enabled": row["enabled"]}
                for row in self._all_connections
                if not row["owner_only"] and mcp_store.brains_of(row) is None and made_by.of(row) is None}

    @cached_property
    def ai_accounts(self) -> dict:
        """{(provider, account, added_at): its row} of the owner's AI accounts that can be shared."""
        return {(row["provider"], row["account"], row["added_at"]): row for row in self._ctx.ai_accounts()
                if row["holder"] == OWNER and row["provider"] not in NEVER_SHARED}

    @cached_property
    def models(self) -> dict:
        """{provider: the model names known for it} of the cards with an account that can be shared."""
        return {provider: ai_accounts.models(provider) for provider in sorted({key[0] for key in self.ai_accounts})}

    @cached_property
    def unpriced(self) -> dict:
        """{provider: its models without a price}: refused to people with a limit. Only cards paid by key have any."""
        found = {provider: [name for name in names if account_spend.unpriced(provider, name)]
                 for provider, names in self.models.items()}
        return {provider: names for provider, names in found.items() if names}


def _folders() -> list:
    """The folders of the brain list."""
    try:
        with os.scandir(sub_brain._brains_dir()) as entries:
            return sorted(Path(e.path) for e in entries if not e.name.startswith(".") and e.is_dir())
    except OSError:
        return []
