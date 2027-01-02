"""ThinkOS Business: people, teams and what each of them may do.

It answers the core's permission questions from its register (store.py), and the Staff page edits that register. What a
person has is worked out in grants.py, the answers are in provider.py, the actions in people.py, the page in pages.py."""
from . import live, provider, routes, told


def register(ctx) -> None:
    business = live.of(ctx)
    ctx.register_permission_provider(business.provider, kinds=provider.KINDS)
    ctx.on_brain_deleted(business.brain_deleted)
    ctx.on_ai_account(business.ai_account_added, business.ai_account_removed)
    routes.register(ctx)
    told.start(business, ctx)
