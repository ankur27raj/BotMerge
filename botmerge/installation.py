"""Verify an owner-installed loader separately from data ingestion and visitor admission."""

import secrets
import time

from bs4 import BeautifulSoup
from psycopg.types.json import Jsonb

from .intake import location
from .knowledge import robots
from .transport import fetch
from .workspace import Conflict


def active(installation):
    return installation.get("until", 0) > time.time()


def snippet(base, bot, installation):
    proof = f' data-install="{installation["proof"]}"' if installation else ""
    return f'<script defer src="{base}/embed.js" data-bot="{bot}"{proof}></script>'


def check_page(origin, base, bot, proof):
    try:
        if not robots(origin).can_fetch("BotMerge", origin.url + "/"):
            raise Conflict("The site does not permit verification.")
        html = fetch(origin, "/", "text/html", max_bytes=524288)
    except (ValueError, OSError):
        raise Conflict(
            "Cannot read the homepage. Check the address, HTTPS and crawler access."
        ) from None
    page = BeautifulSoup(html, "html.parser")
    for tag in page.find_all("script", src=base + "/embed.js"):
        if (
            tag.get("data-bot") == str(bot)
            and tag.get("data-install") == proof
            and not tag.find_parent(["noscript", "template", "textarea"])
        ):
            return
    raise Conflict(
        "Installation not found. Save the exact script in the homepage HTML and verify again."
    )


def change(workspace, scope, actor, base, revision, action, address):
    row = workspace.get(scope)
    if row["stage"] not in ("published", "review", "failed"):
        raise Conflict("Wait for onboarding to finish.")
    if revision != row["revision"] or not row["published_revision"]:
        raise Conflict("Publish the current bot and refresh before continuing.")
    old = row["installation"]
    if action == "start":
        address = address.strip().removesuffix("/")
        origin, path = location(address, workspace.public_origin)
        if path != "/" or origin.url != address or address == base:
            raise Conflict("Choose an exact website origin without a path.")
        if old:
            raise Conflict("Disconnect the current installation first.")
        new = {"origin": address, "proof": secrets.token_urlsafe(24)}
    elif action == "verify" and old:
        check_page(workspace.public_origin(old["origin"]), base, scope.bot, old["proof"])
        new = {**old, "until": int(time.time()) + 30 * 86400}
    elif action == "disconnect" and old:
        new = {}
    else:
        raise Conflict("Prepare the installation first.")
    with workspace.registry.guard(scope) as db:
        if not db.execute(
            """UPDATE bm_workspace SET installation=%s,revision=revision+1
           WHERE tenant=%s AND bot=%s AND revision=%s AND published_revision IS NOT NULL RETURNING bot""",
            (Jsonb(new), scope.tenant, scope.bot, revision),
        ).fetchone():
            raise Conflict("Publication changed. Refresh and try again.")
        if not new:
            db.execute(
                "DELETE FROM bm_viewer WHERE tenant=%s AND bot=%s AND installation IS NOT NULL",
                (scope.tenant, scope.bot),
            )
        workspace.event(
            db,
            scope,
            revision + 1,
            actor,
            "installation_" + action,
            {"origin": (new or old)["origin"]},
        )


def invite_link(workspace, scope, revision):
    row = workspace.get(scope)
    host = row["installation"]
    if row["revision"] != revision or not row["published_revision"] or not active(host):
        raise Conflict("Verify the current installation before inviting a visitor.")
    invite = workspace.invite(
        scope, row["published_revision"], host["origin"], installation=host["proof"]
    )
    return {"url": host["origin"] + "/#bm-invite=" + invite}
