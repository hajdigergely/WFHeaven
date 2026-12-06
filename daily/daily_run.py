"""The daily run for the demo's testers: rank per tester, one email each.

The daily GitHub Actions run calls it twice (docs/architecture/demo-plan.md):

    python daily/daily_run.py prepare --out "$RUNNER_TEMP/testers"
    python daily/daily_run.py send "$RUNNER_TEMP"/data/jobs-*.json --testers "$RUNNER_TEMP/testers/testers.json"

`prepare` deletes expired data in D1, reads the active testers, checks each
profile with the ranker's rules, and writes three files for the next steps:
testers.json, countries.txt (the Himalayas country queries), and
hide_ai_training.txt. A profile that fails the rules is skipped and counted.

`send` ranks the collected jobs once per tester, with that tester's memory of
sent jobs, emails the picks with an unsubscribe footer and headers, and saves
keyed hashes of the picks in D1 after each email is sent (ADR 0012). One
failed email doesn't stop the others; the run fails at the end if any
failed. With --test, it emails only the maintainer, marks the email as a
test, and neither reads nor saves the memory.

The output and the summary file hold counts only: never an address, a
profile, a job, or a key. Standard library and PyYAML only, like the ranker.

Environment variables (GitHub secrets):

    CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID   D1 (both commands)
    RESEND_API_KEY      the Resend key for GitHub Actions (send)
    UNSUBSCRIBE_KEY     signs unsubscribe links; the Worker has the same value (send)
    WFHEAVEN_HASH_KEY   keys the sent-job hashes (send, not needed with --test)
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for folder in ("ranker", "mailer", "collector"):
    sys.path.insert(0, str(ROOT / folder))

from d1 import D1, D1Error  # noqa: E402
from rank_jobs import Profile, ProfileError, profile_from_dict, rank_result  # noqa: E402
from send_email import (  # noqa: E402
    DEFAULT_SENDER,
    REPLY_TO,
    AlreadySent,
    SendError,
    build_html,
    build_text,
    send_email,
    subject_for,
)

SITE_URL = "https://wfheaven.app"
KEEP_DAYS = 60  # Sent-job hashes are deleted after this many days (ADR 0012).
PENDING_DAYS = 7  # Unconfirmed sign-ups are deleted after this many days.
MAX_COUNTRY_QUERIES = 10  # Himalayas country queries a day (ADR 0008).


class ConfigError(RuntimeError):
    """A setting is missing. The message names it, never its value."""


# ---------------------------------------------------------------------------
# Keys and links
# ---------------------------------------------------------------------------


def keyed_hash(key: str, tester_id: str, job_id: str) -> str:
    """HMAC-SHA256 of the tester's ID and the job's ID, so a hash can't be matched to a job without the key."""
    return hmac.new(key.encode(), f"{tester_id}:{job_id}".encode(), hashlib.sha256).hexdigest()


def leave_token(key: str, tester_id: str) -> str:
    """The unsubscribe token, `ID.SIGNATURE`, as the Worker checks it (demo/src/tokens.ts)."""
    signature = hmac.new(key.encode(), f"leave:{tester_id}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{tester_id}.{signature}"


def unsubscribe_links(key: str, tester_id: str, site: str = SITE_URL) -> tuple[str, str]:
    """(page link for the footer, one-click address for the List-Unsubscribe header).

    The footer's token is in the fragment, which browsers don't send to the
    server. Mail apps need it in the address itself, as `?t=`.
    """
    token = leave_token(key, tester_id)
    return f"{site}/leave#{token}", f"{site}/leave?t={token}"


# ---------------------------------------------------------------------------
# Choosing what to collect
# ---------------------------------------------------------------------------


def choose_countries(profiles: list[Profile], cap: int = MAX_COUNTRY_QUERIES) -> tuple[list[str], int]:
    """The Himalayas country queries for all testers, and how many were left out.

    A job open to a tester lists every one of their countries, so one query
    per tester finds it (ADR 0008). First, every tester gets a country: each
    round picks the country that most testers still without one have,
    alphabetically on a tie. Then the rest of the testers' countries are
    added, most shared first, up to `cap`, because a query also finds jobs on
    pages that another query didn't reach.
    """
    lists = [set(p.can_work_from) for p in profiles if p.can_work_from]
    chosen: list[str] = []
    uncovered = list(lists)
    while uncovered and len(chosen) < cap:
        counts = Counter(country for countries in uncovered for country in countries)
        best = min(counts, key=lambda c: (-counts[c], c))
        chosen.append(best)
        uncovered = [countries for countries in uncovered if best not in countries]
    everyone = Counter(country for countries in lists for country in countries)
    rest = sorted((c for c in everyone if c not in chosen), key=lambda c: (-everyone[c], c))
    room = cap - len(chosen)
    chosen += rest[:room]
    return chosen, len(rest[room:]) + len(uncovered)


def hide_ai_training(profiles: list[Profile]) -> bool:
    """Ask Himalayas to leave AI-training gigs out only if every tester hides them (ADR 0009)."""
    return bool(profiles) and all(p.ai_training == "hide" for p in profiles)


# ---------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------


def prepare(db: D1, out: Path, today: date) -> dict:
    """Clean up D1, read the active testers, and write the files the next steps need."""
    now = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
    db.query("DELETE FROM testers WHERE status = 'pending' AND created_at < ?1",
             [(now - timedelta(days=PENDING_DAYS)).isoformat()])
    db.query("DELETE FROM sent_jobs WHERE day < ?1", [(today - timedelta(days=KEEP_DAYS)).isoformat()])
    rows = db.query("SELECT id, email, role, profile FROM testers WHERE status = 'active' ORDER BY confirmed_at")

    testers, profiles, skipped = [], [], 0
    for row in rows:
        try:
            raw = json.loads(row["profile"])
            profiles.append(profile_from_dict(raw))
        except (ValueError, TypeError, ProfileError):
            skipped += 1
            continue
        testers.append({"id": row["id"], "email": row["email"], "role": row["role"], "profile": raw})

    countries, left_out = choose_countries(profiles)
    out.mkdir(parents=True, exist_ok=True)
    (out / "testers.json").write_text(json.dumps(testers), encoding="utf-8")
    (out / "countries.txt").write_text("".join(f"{c}\n" for c in countries), encoding="utf-8")
    (out / "hide_ai_training.txt").write_text("true\n" if hide_ai_training(profiles) else "false\n", encoding="utf-8")
    return {"testers": len(testers), "profiles_skipped": skipped,
            "country_queries": len(countries), "countries_left_out": left_out}


# ---------------------------------------------------------------------------
# send
# ---------------------------------------------------------------------------


def send(db: D1 | None, testers: list[dict], jobs_data: dict, today: date, *, keys: dict[str, str],
         test: bool = False, sender: str = DEFAULT_SENDER, site: str = SITE_URL) -> dict:
    """Rank, email, and remember, one tester at a time. Returns counts only."""
    jobs, credits = jobs_data.get("jobs", []), jobs_data.get("credits", {})
    counts = Counter(testers=0, sent=0, already_sent=0, failed=0, not_remembered=0, picks=0)
    excluded: Counter = Counter()
    for tester in testers:
        if test and tester.get("role") != "maintainer":
            continue
        counts["testers"] += 1
        tester_id = tester["id"]
        profile = profile_from_dict(tester["profile"])

        def hash_job(job_id: str, _id: str = tester_id) -> str:
            return keyed_hash(keys.get("hash", ""), _id, job_id)

        seen = {}
        if not test:
            try:
                rows = db.query("SELECT job_hash, day FROM sent_jobs WHERE tester_id = ?1", [tester_id])
                seen = {row["job_hash"]: row["day"] for row in rows}
            except D1Error:
                # Without the memory, some jobs may be sent again. Better than no email.
                counts["memory_unread"] += 1
        data = rank_result(jobs, credits, profile, today, seen=seen, hash_job=hash_job)
        # Why jobs weren't picked, added up over all testers: counts only.
        excluded.update(data["excluded"])

        page, one_click = unsubscribe_links(keys["unsubscribe"], tester_id, site)
        subject = subject_for(data, test)
        text, html = build_text(data, test, page), build_html(data, test, page)
        headers = {"List-Unsubscribe": f"<{one_click}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
        # One email per tester a day, even if the run is started again.
        key = None if test else f"wfheaven-daily/{tester_id}/{today.isoformat()}"
        try:
            send_email(keys["resend"], sender, tester["email"], subject, html, text, key,
                       reply_to=REPLY_TO, headers=headers)
        except AlreadySent:
            # An earlier run already emailed this tester today: one email a
            # day, as intended, not a failure. Its picks were remembered then.
            print(f"Tester {counts['testers']}: already emailed today, skipped.", file=sys.stderr)
            counts["already_sent"] += 1
            continue
        except SendError as error:
            # Numbered, never named. SendError's message holds no key or address.
            print(f"Tester {counts['testers']}: email not sent: {error}", file=sys.stderr)
            counts["failed"] += 1
            continue
        counts["sent"] += 1
        counts["picks"] += len(data["picks"])

        if test or not data["picks"]:
            continue
        # Only after the email is sent: if sending failed, tomorrow's run tries these jobs again.
        hashes = [hash_job(pick["job"]["id"]) for pick in data["picks"]]
        placeholders = ", ".join(f"(?1, ?{2 + i}, ?{2 + len(hashes)})" for i in range(len(hashes)))
        try:
            db.query(f"INSERT OR IGNORE INTO sent_jobs (tester_id, job_hash, day) VALUES {placeholders}",
                     [tester_id, *hashes, today.isoformat()])
        except D1Error:
            counts["not_remembered"] += 1
    return {**counts, "excluded": dict(sorted(excluded.items()))}


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def _env(*names: str) -> dict[str, str]:
    values = {name: os.environ.get(name, "") for name in names}
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise ConfigError(f"missing: {', '.join(missing)}")
    return values


def _db() -> D1:
    env = _env("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
    return D1(env["CLOUDFLARE_ACCOUNT_ID"], env["CLOUDFLARE_API_TOKEN"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(timezone.utc).date(),
                        help="date of this run, YYYY-MM-DD (default: today in UTC)")
    commands = parser.add_subparsers(dest="command", required=True)
    p_prepare = commands.add_parser("prepare", help="read the testers from D1 and write the files for the run")
    p_prepare.add_argument("--out", type=Path, required=True, help="folder for testers.json and the collection settings")
    p_send = commands.add_parser("send", help="rank and email the picks for every tester")
    p_send.add_argument("jobs_file", type=Path, help="a job file written by the collector, or the sample jobs")
    p_send.add_argument("--testers", type=Path, required=True, help="testers.json, written by prepare")
    p_send.add_argument("--test", action="store_true", help="email only the maintainer, as a test, without the memory")
    p_send.add_argument("--summary", type=Path, help="also save the counts to this JSON file")
    args = parser.parse_args(argv)

    try:
        if args.command == "prepare":
            counts = prepare(_db(), args.out, args.today)
            print(f"Testers: {counts['testers']}. Profiles skipped: {counts['profiles_skipped']}. "
                  f"Himalayas country queries: {counts['country_queries']}.")
            return 0

        needed = ["RESEND_API_KEY", "UNSUBSCRIBE_KEY"] + ([] if args.test else ["WFHEAVEN_HASH_KEY"])
        env = _env(*needed)
        keys = {"resend": env["RESEND_API_KEY"], "unsubscribe": env["UNSUBSCRIBE_KEY"],
                "hash": env.get("WFHEAVEN_HASH_KEY", "")}
        db = None if args.test else _db()
        testers = json.loads(args.testers.read_text(encoding="utf-8"))
        jobs_data = json.loads(args.jobs_file.read_text(encoding="utf-8"))
        sender = os.environ.get("WFHEAVEN_FROM_EMAIL") or DEFAULT_SENDER
        counts = send(db, testers, jobs_data, args.today, keys=keys, test=args.test, sender=sender)
    except (ConfigError, D1Error) as error:
        print(f"Stopped: {error}.", file=sys.stderr)
        return 1

    if args.summary:
        args.summary.write_text(json.dumps(counts), encoding="utf-8")
    print(f"Testers: {counts['testers']}. Emails sent: {counts['sent']}. "
          f"Already emailed today: {counts['already_sent']}. Failed: {counts['failed']}. "
          f"Picks sent: {counts['picks']}. Not remembered: {counts['not_remembered']}.")
    if args.test and counts["testers"] == 0:
        print("No maintainer in D1. Add yourself with daily/add_tester.py.", file=sys.stderr)
        return 1
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
