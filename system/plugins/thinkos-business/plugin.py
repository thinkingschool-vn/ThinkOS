"""ThinkOS Business: people, teams and what each of them may do.

Being built. It answers the core's permission questions from its register (store.py); there is no page to edit the
register yet. What a person has is worked out in grants.py, the answers are in provider.py."""
from . import live, provider


def register(ctx) -> None:
    business = live.of(ctx)
    ctx.register_permission_provider(business.provider, kinds=provider.KINDS)
    ctx.on_brain_deleted(business.brain_deleted)
    ctx.on_ai_account(business.ai_account_added, business.ai_account_removed)
