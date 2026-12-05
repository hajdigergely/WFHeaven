"""Add the maintainer to the demo's D1 database as an active tester.

The maintainer's profile is the reference profile in the repository,
profiles/gergely.yaml. This script checks it with the ranker's rules and
saves it in D1 with the role `maintainer`, so the daily run emails the
maintainer like any tester, and a `test email` run emails only the
maintainer. Run it again after editing the profile: it updates the row.

Run it from the repository root, after `npx wrangler login`:

    python daily/add_tester.py --remote

It asks for the email address, so the address never goes into the shell
history or a file. It runs Wrangler in demo/, like the invite script. Testers
never use this script: they sign up on the site and confirm their address.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ranker"))

from rank_jobs import ProfileError, load_profile  # noqa: E402

EMAIL = re.compile(r"^[^\s@<>(),;:\"'\[\]]+@[a-z0-9-]+(\.[a-z0-9-]+)+$")
# The maintainer runs the service, so there's no sign-up form to agree to.
CONSENT_VERSION = "maintainer"


def sql_text(value: str) -> str:
    """A SQL string literal. Wrangler's --command takes no parameters."""
    return "'" + value.replace("'", "''") + "'"


def build_sql(email: str, profile: dict, now: datetime, tester_id: str) -> str:
    """An insert that updates the profile if the address is already in D1."""
    stamp = now.isoformat()
    return (
        "INSERT INTO testers (id, email, status, role, profile, consent_version, consented_at, created_at, confirmed_at) "
        f"VALUES ({sql_text(tester_id)}, {sql_text(email)}, 'active', 'maintainer', {sql_text(json.dumps(profile))}, "
        f"{sql_text(CONSENT_VERSION)}, {sql_text(stamp)}, {sql_text(stamp)}, {sql_text(stamp)}) "
        "ON CONFLICT(email) DO UPDATE SET status = 'active', role = 'maintainer', profile = excluded.profile, "
        "confirmed_at = COALESCE(testers.confirmed_at, excluded.confirmed_at), "
        "confirm_hash = NULL, confirm_expires_at = NULL, resend_hash = NULL, invite_hash = NULL;"
    )


def main(argv: list[str] | None = None, ask=input, run=subprocess.run) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--local", action="store_true", help="the local preview's database")
    where.add_argument("--remote", action="store_true", help="the live database on Cloudflare")
    parser.add_argument("--profile", type=Path, default=ROOT / "profiles" / "gergely.yaml", help="profile file")
    args = parser.parse_args(argv)

    try:
        load_profile(args.profile)  # Check every rule before anything is saved.
    except (OSError, ProfileError) as error:
        print(f"Can't use the profile: {error}", file=sys.stderr)
        return 1
    import yaml

    profile = yaml.safe_load(args.profile.read_text(encoding="utf-8"))
    email = ask("Your email address: ").strip().lower()
    if not EMAIL.match(email):
        print("That doesn't look like an email address. Nothing was saved.", file=sys.stderr)
        return 1

    sql = build_sql(email, profile, datetime.now(timezone.utc), secrets.token_hex(16))
    result = run(
        ["npx", "wrangler", "d1", "execute", "DB", "--remote" if args.remote else "--local", "--command", sql],
        cwd=ROOT / "demo",
        stdout=subprocess.DEVNULL,
    )
    if result.returncode != 0:
        print("Wrangler couldn't save the tester. See its message above.", file=sys.stderr)
        return 1
    print(f"Saved you as the maintainer tester ({'remote' if args.remote else 'local'} database).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
