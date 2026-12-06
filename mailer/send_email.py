"""Email the day's picks with Resend.

Reads a picks file written by `rank_jobs.py --out`, builds an HTML and a
plain-text email, and sends it with Resend's HTTP API (ADR 0007). On a day with
no picks it still sends a short email, so you know the run worked.

Run it from the repository root:

    python mailer/send_email.py data/picks.json

It reads two environment variables, which the daily workflow takes from
GitHub Secrets:

    RESEND_API_KEY      the Resend API key
    WFHEAVEN_TO_EMAIL   where to send the email

WFHEAVEN_FROM_EMAIL is optional and defaults to picks@wfheaven.app, the
domain verified in Resend. With testers (Phase 2 of the demo), the daily run
uses daily/daily_run.py, which builds each tester's email with the functions
here and adds the unsubscribe footer and headers.

To see the email without sending it, use --preview FOLDER. See
docs/developer/daily-email.md. Uses only Python's standard library.

Never print the API key, the recipient's address, or job details: the daily
workflow's logs are public.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RESEND_URL = "https://api.resend.com/emails"
DEFAULT_SENDER = "WFHeaven <picks@wfheaven.app>"
REPLY_TO = "privacy@wfheaven.app"
PRIVACY_URL = "https://hajdigergely.github.io/WFHeaven/privacy/"
UNSUBSCRIBE_LABEL = "Unsubscribe and delete my data"
WHY_YOU_GET_THIS = "You get this email because you signed up for WFHeaven's invite-only demo."
USER_AGENT = "WFHeaven/0.1 (+https://github.com/hajdigergely/WFHeaven)"  # Resend rejects requests without one.
TIMEOUT_SECONDS = 30
RETRY_STATUSES = {429, 500, 502, 503, 504}

PERIOD_WORDS = {
    "annual": "a year", "annually": "a year", "yearly": "a year", "year": "a year",
    "monthly": "a month", "month": "a month", "weekly": "a week", "week": "a week",
    "daily": "a day", "day": "a day", "hourly": "an hour", "hour": "an hour",
}


class SendError(RuntimeError):
    """Sending failed. The message never contains the key or an address."""


class AlreadySent(SendError):
    """Resend refused the idempotency key: an email with it was already sent.

    Resend answers 409 `invalid_idempotent_request` when the same key comes
    back within 24 hours with a different body. The daily run's key is the
    tester and the date, so this means the tester was already emailed today,
    for example by an earlier run the same day.
    """


# ---------------------------------------------------------------------------
# Building the email
# ---------------------------------------------------------------------------


def safe_url(url: str | None) -> str | None:
    """Only http and https links go in the email."""
    if url and re.match(r"https?://", url, flags=re.IGNORECASE):
        return url
    return None


# Sources whose description text the email never quotes. It shows their factual
# fields (title, company, salary, location label), the credit, and the link (docs/sources.md).
NO_QUOTE_SOURCES = {"remoteok"}
TIMEZONE_ELSEWHERE = "The posting asks for certain working hours. Read them on the job page."
EVIDENCE_ELSEWHERE = "The posting's description names the places. Read it on the job page."


def no_quotes(job: dict) -> bool:
    return job.get("source") in NO_QUOTE_SOURCES


def evidence_text(job: dict, assessment: dict) -> str:
    """Why a location is unclear. Never a quote from a description of a NO_QUOTE_SOURCES job."""
    evidence = assessment.get("location_evidence") or "no location given"
    if no_quotes(job) and not evidence.startswith("Remote OK location field:"):
        return EVIDENCE_ELSEWHERE
    return evidence


def salary_text(job: dict) -> str:
    """The salary as the posting gives it, such as `USD 45,000–60,000 a year`."""
    amounts = [a for a in (job.get("salary_min"), job.get("salary_max")) if isinstance(a, (int, float)) and a > 0]
    if not amounts:
        return "Not listed"
    low, high = min(amounts), max(amounts)
    numbers = f"{low:,.0f}" if low == high else f"{low:,.0f}–{high:,.0f}"
    currency = job.get("salary_currency") or ""
    period = PERIOD_WORDS.get((job.get("salary_period") or "").strip().lower(), "")
    return " ".join(part for part in (currency, numbers, period) if part)


def why_it_fits(assessment: dict, job: dict | None = None) -> list[str]:
    """Lines that explain a score: matched keywords and the experience signal.

    For a NO_QUOTE_SOURCES job, the experience line leaves out the years quoted
    from the description.
    """
    lines = []
    for label, key in (("Title", "matched_titles"), ("Skills", "matched_skills"), ("Languages", "matched_languages")):
        if assessment.get(key):
            lines.append(f"{label}: {', '.join(assessment[key])}")
    if assessment.get("matched_levels"):
        lines.append(f"Level: {', '.join(assessment['matched_levels'])}")
    experience = assessment.get("experience", "no years mentioned")
    if job and no_quotes(job):
        own = [signal for signal in experience.split("; ") if not signal.startswith("asks ")]
        experience = "; ".join(own) or "see the job page"
    lines.append(f"Experience: {experience}")
    return lines


def location_lines(assessment: dict, job: dict | None = None) -> list[tuple[str, str]]:
    """(label, text) pairs: where the job is open, and any timezone requirement."""
    lines = []
    if assessment.get("location"):
        lines.append(("Location", assessment["location"]))
    if assessment.get("timezone_requirement"):
        quoted = TIMEZONE_ELSEWHERE if job and no_quotes(job) else assessment["timezone_requirement"]
        lines.append(("Watch out", quoted))
    return lines


def credit_for(job: dict, credits: dict) -> dict:
    return credits.get(job.get("source"), {"name": job.get("source") or "unknown", "url": ""})


def subject_for(data: dict, test: bool) -> str:
    count = len(data["picks"])
    subject = f"WFHeaven picks: {data['date']} ({count} {'job' if count == 1 else 'jobs'})"
    return f"[Test] {subject}" if test else subject


AI_TAG = "AI-training gig"


def _tagged(job: dict, assessment: dict) -> str:
    """The job's title, with the AI-training tag if it is one (ADR 0009)."""
    title = job.get("title") or ""
    return f"{title} [{AI_TAG}]" if assessment.get("ai_training_gig") else title


def build_text(data: dict, test: bool, unsubscribe_url: str | None = None) -> str:
    credits = data.get("credits", {})
    lines = []
    if test:
        lines += ["TEST EMAIL: built from sample jobs. These jobs aren't real.", ""]
    picks = data["picks"]
    if picks:
        lines += [f"Your {len(picks)} new {'pick' if len(picks) == 1 else 'picks'} for {data['date']}:", ""]
    else:
        lines += [f"No new jobs matched your profile on {data['date']}. The daily run worked.", ""]
    for number, pick in enumerate(picks, start=1):
        job, credit = pick["job"], credit_for(pick["job"], credits)
        lines += [
            f"{number}. {_tagged(job, pick['assessment'])} at {job.get('company')}",
            f"   Salary: {salary_text(job)}",
            *[f"   {line}" for line in why_it_fits(pick["assessment"], job)],
            *[f"   {label}: {text}" for label, text in location_lines(pick["assessment"], job)],
            f"   Apply: {safe_url(job.get('apply_url')) or 'link missing'}",
            f"   Source: {credit['name']} ({credit['url']})",
            "",
        ]
    checking = data.get("worth_checking", [])
    if checking:
        lines += ["Worth checking: these match your profile, but it's unclear where you can work",
                  "from. Read the posting before you apply.", ""]
        for item in checking:
            job, credit, a = item["job"], credit_for(item["job"], credits), item["assessment"]
            lines += [f"- {_tagged(job, a)} at {job.get('company')}",
                      f"  Why unclear: {evidence_text(job, a)}"]
            lines += [f"  {label}: {text}" for label, text in location_lines(a, job) if label == "Watch out"]
            lines += [f"  Apply: {safe_url(job.get('apply_url')) or 'link missing'}",
                      f"  Source: {credit['name']} ({credit['url']})", ""]
    gigs = data.get("ai_training_gigs", [])
    if gigs:
        lines += ["AI-training gigs (optional): these match your profile, but they pay you to train",
                  "AI models, usually as gig contracts with irregular hours and income.", ""]
        for item in gigs:
            job, credit, a = item["job"], credit_for(item["job"], credits), item["assessment"]
            lines += [f"- {_tagged(job, a)} at {job.get('company')}",
                      f"  Salary: {salary_text(job)}",
                      *[f"  {label}: {text}" for label, text in location_lines(a, job)],
                      f"  Apply: {safe_url(job.get('apply_url')) or 'link missing'}",
                      f"  Source: {credit['name']} ({credit['url']})", ""]
    misses = data.get("near_misses", [])
    if misses:
        lines += ["Near misses: no target title, but matching skills or languages.",
                  "If one is a job you want, add its title to your profile.", ""]
        for miss in misses:
            job, credit = miss["job"], credit_for(miss["job"], credits)
            matched = miss["assessment"].get("matched_skills", {}) | miss["assessment"].get("matched_languages", {})
            lines += [
                f"- {_tagged(job, miss['assessment'])} at {job.get('company')}",
                f"  Matched: {', '.join(matched)}",
                f"  Apply: {safe_url(job.get('apply_url')) or 'link missing'}",
                f"  Source: {credit['name']} ({credit['url']})",
                "",
            ]
    lines += ["Picked by WFHeaven's rule-based ranker. Always apply through the link above."]
    if unsubscribe_url:
        lines += ["", WHY_YOU_GET_THIS, f"{UNSUBSCRIBE_LABEL}: {unsubscribe_url}", f"Privacy notice: {PRIVACY_URL}"]
    return "\n".join(lines) + "\n"


def _link(url: str | None, label: str) -> str:
    url = safe_url(url)
    if not url:
        return html.escape(label)
    return f'<a href="{html.escape(url, quote=True)}">{html.escape(label)}</a>'


def _location_html(label: str, text: str) -> str:
    style = "margin: 4px 0; background: #fff4ce; padding: 4px;" if label == "Watch out" else "margin: 4px 0;"
    return f'<p style="{style}"><strong>{html.escape(label)}:</strong> {html.escape(text)}</p>'


def build_html(data: dict, test: bool, unsubscribe_url: str | None = None) -> str:
    e = html.escape
    credits = data.get("credits", {})
    parts = ['<div style="font-family: Arial, sans-serif; max-width: 640px; line-height: 1.5; color: #1f2328;">']
    if test:
        parts.append('<p style="background: #fff4ce; padding: 8px;"><strong>Test email:</strong> '
                     "built from sample jobs. These jobs aren't real.</p>")
    picks = data["picks"]
    if picks:
        parts.append(f"<h1 style=\"font-size: 20px;\">Your {len(picks)} new "
                     f"{'pick' if len(picks) == 1 else 'picks'} for {e(data['date'])}</h1>")
    else:
        parts.append(f"<h1 style=\"font-size: 20px;\">No new picks for {e(data['date'])}</h1>"
                     "<p>No new jobs matched your profile today. The daily run worked.</p>")
    for pick in picks:
        job, credit = pick["job"], credit_for(pick["job"], credits)
        why = "".join(f"<li>{e(line)}</li>" for line in why_it_fits(pick["assessment"], job))
        parts.append(
            '<div style="border-top: 1px solid #d0d7de; padding: 12px 0;">'
            f"<h2 style=\"font-size: 17px; margin: 0;\">{e(_tagged(job, pick['assessment']))}</h2>"
            f"<p style=\"margin: 4px 0;\">{e(job.get('company') or '')} · {e(salary_text(job))}</p>"
            f"<p style=\"margin: 4px 0;\"><strong>Why it fits</strong></p><ul style=\"margin: 0;\">{why}</ul>"
            + "".join(_location_html(label, text) for label, text in location_lines(pick["assessment"], job))
            + f"<p style=\"margin: 8px 0 0;\"><strong>{_link(job.get('apply_url'), 'Apply')}</strong>"
            f" · Source: {_link(credit['url'], credit['name'])}</p>"
            "</div>"
        )
    checking = data.get("worth_checking", [])
    if checking:
        parts.append('<h2 style="font-size: 17px; border-top: 1px solid #d0d7de; padding-top: 12px;">Worth checking</h2>'
                     "<p>These match your profile, but it's unclear where you can work from. "
                     "Read the posting before you apply.</p><ul>")
        for item in checking:
            job, credit, a = item["job"], credit_for(item["job"], credits), item["assessment"]
            watch = "".join(f"<br><strong>Watch out:</strong> {e(text)}"
                            for label, text in location_lines(a, job) if label == "Watch out")
            parts.append(
                f"<li>{_link(job.get('apply_url'), _tagged(job, a))} at {e(job.get('company') or '')}"
                f" · Source: {_link(credit['url'], credit['name'])}"
                f"<br>Why unclear: {e(evidence_text(job, a))}{watch}</li>"
            )
        parts.append("</ul>")
    gigs = data.get("ai_training_gigs", [])
    if gigs:
        parts.append('<h2 style="font-size: 17px; border-top: 1px solid #d0d7de; padding-top: 12px;">'
                     "AI-training gigs (optional)</h2>"
                     "<p>These match your profile, but they pay you to train AI models, usually as gig "
                     "contracts with irregular hours and income.</p><ul>")
        for item in gigs:
            job, credit, a = item["job"], credit_for(item["job"], credits), item["assessment"]
            details = "".join(f"<br><strong>{e(label)}:</strong> {e(text)}" for label, text in location_lines(a, job))
            parts.append(
                f"<li>{_link(job.get('apply_url'), _tagged(job, a))} at {e(job.get('company') or '')}"
                f" · {e(salary_text(job))} · Source: {_link(credit['url'], credit['name'])}{details}</li>"
            )
        parts.append("</ul>")
    misses = data.get("near_misses", [])
    if misses:
        parts.append('<h2 style="font-size: 17px; border-top: 1px solid #d0d7de; padding-top: 12px;">Near misses</h2>'
                     "<p>No target title, but matching skills or languages. If one is a job you want, "
                     "add its title to your profile.</p><ul>")
        for miss in misses:
            job, credit = miss["job"], credit_for(miss["job"], credits)
            matched = miss["assessment"].get("matched_skills", {}) | miss["assessment"].get("matched_languages", {})
            parts.append(
                f"<li>{_link(job.get('apply_url'), _tagged(job, miss['assessment']))} at {e(job.get('company') or '')}"
                f" (matched: {e(', '.join(matched))}) · Source: {_link(credit['url'], credit['name'])}</li>"
            )
        parts.append("</ul>")
    parts.append('<p style="color: #59636e; font-size: 13px;">Picked by WFHeaven\'s rule-based ranker. '
                 "Always apply through the link given.</p>")
    if unsubscribe_url:
        parts.append('<p style="color: #59636e; font-size: 13px; border-top: 1px solid #d0d7de; padding-top: 12px;">'
                     f"{e(WHY_YOU_GET_THIS)}<br>{_link(unsubscribe_url, UNSUBSCRIBE_LABEL)} · "
                     f"{_link(PRIVACY_URL, 'Privacy notice')}</p>")
    parts.append("</div>")
    return "\n".join(parts) + "\n"


def idempotency_key(subject: str, text: str) -> str:
    """The same email gets the same key, so Resend sends it only once a day."""
    return "wfheaven-daily/" + hashlib.sha256(f"{subject}\n{text}".encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------


def redact(message: str, secrets: list[str]) -> str:
    """Remove secrets and any email address from a message before printing it."""
    for secret in secrets:
        if secret:
            message = message.replace(secret, "<hidden>")
    return re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "<email address>", message)


def send_email(api_key: str, sender: str, to: str, subject: str, html_body: str, text_body: str,
               key: str | None = None, retries: int = 1, reply_to: str | None = None,
               headers: dict[str, str] | None = None) -> str:
    """Send one email with Resend. Returns Resend's email ID.

    Retries once on a network error, a rate limit, or a server error. With an
    idempotency key, a retry can't send the email twice. `headers` are extra
    email headers, such as List-Unsubscribe.
    """
    body = {"from": sender, "to": [to], "subject": subject, "html": html_body, "text": text_body}
    if reply_to:
        body["reply_to"] = reply_to
    if headers:
        body["headers"] = headers
    payload = json.dumps(body).encode("utf-8")
    http_headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    if key:
        http_headers["Idempotency-Key"] = key

    for attempt in range(retries + 1):
        request = urllib.request.Request(RESEND_URL, data=payload, headers=http_headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response).get("id", "")
        except urllib.error.HTTPError as error:
            # An HTTPError holds the open response. Close it, or Python 3.14
            # warns that it was left open (ResourceWarning).
            with error:
                try:
                    body = json.loads(error.read().decode("utf-8") or "{}")
                except ValueError:
                    body = {}
            reason = f"Resend answered {error.code} {body.get('name', '')}: {body.get('message', '')}".strip()
            if error.code == 409 and body.get("name") == "invalid_idempotent_request":
                raise AlreadySent(redact(reason, [api_key, to])) from None
            if error.code not in RETRY_STATUSES or attempt == retries:
                raise SendError(redact(reason, [api_key, to])) from None
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == retries:
                raise SendError(redact(f"Couldn't reach Resend: {error}", [api_key, to])) from None
        time.sleep(2)
    raise SendError("unreachable")


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("picks_file", type=Path, help="picks file written by rank_jobs.py --out")
    parser.add_argument("--test", action="store_true", help="mark the email as a test built from sample jobs")
    parser.add_argument("--preview", type=Path, help="save email.html and email.txt to this folder instead of sending")
    args = parser.parse_args(argv)

    data = json.loads(args.picks_file.read_text(encoding="utf-8"))
    subject = subject_for(data, args.test)
    text_body, html_body = build_text(data, args.test), build_html(data, args.test)
    summary = (f"picks: {len(data['picks'])}, worth checking: {len(data.get('worth_checking', []))}, "
               f"AI-training gigs: {len(data.get('ai_training_gigs', []))}, "
               f"near misses: {len(data.get('near_misses', []))}")

    if args.preview:
        args.preview.mkdir(parents=True, exist_ok=True)
        (args.preview / "email.txt").write_text(f"Subject: {subject}\n\n{text_body}", encoding="utf-8")
        (args.preview / "email.html").write_text(html_body, encoding="utf-8")
        print(f"Preview saved to {args.preview} ({summary}). Nothing was sent.")
        return 0

    api_key = os.environ.get("RESEND_API_KEY", "")
    to = os.environ.get("WFHEAVEN_TO_EMAIL", "")
    sender = os.environ.get("WFHEAVEN_FROM_EMAIL") or DEFAULT_SENDER
    missing = [name for name, value in (("RESEND_API_KEY", api_key), ("WFHEAVEN_TO_EMAIL", to)) if not value]
    if missing:
        print(f"Not sent: {' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} missing.", file=sys.stderr)
        return 1

    key = None if args.test else idempotency_key(subject, text_body)
    try:
        send_email(api_key, sender, to, subject, html_body, text_body, key)
    except SendError as error:
        print(f"Sending failed. {error}", file=sys.stderr)
        return 1
    print(f"Email sent ({summary}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
