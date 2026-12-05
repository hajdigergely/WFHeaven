"""A small client for Cloudflare's D1 HTTP API, standard library only.

The daily GitHub Actions run uses it to read the demo's testers and to save
the keyed hashes of the jobs sent to them (ADR 0011, ADR 0012). The Worker
uses D1 directly; only the daily run goes through this API.

It needs a Cloudflare API token with D1 edit access, CLOUDFLARE_API_TOKEN,
and the account ID, CLOUDFLARE_ACCOUNT_ID. The database ID is public and is
read from demo/wrangler.jsonc, so the Worker and the run can't disagree.

Errors never include the token, and never a row of data.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query"
WRANGLER_CONFIG = Path(__file__).resolve().parent.parent / "demo" / "wrangler.jsonc"
USER_AGENT = "WFHeaven/0.2 (+https://github.com/hajdigergely/WFHeaven)"
TIMEOUT_SECONDS = 30
RETRY_STATUSES = {429, 500, 502, 503, 504}


class D1Error(RuntimeError):
    """A query failed. The message has a status or Cloudflare's error code, never data."""


def database_id(config: Path = WRANGLER_CONFIG) -> str:
    """The D1 database ID from the Worker's config."""
    match = re.search(r'"database_id"\s*:\s*"([0-9a-f-]{36})"', config.read_text(encoding="utf-8"))
    if not match:
        raise D1Error(f"no database_id in {config.name}")
    return match.group(1)


class D1:
    def __init__(self, account_id: str, token: str, database: str | None = None, opener=urllib.request.urlopen):
        self.url = API.format(account=account_id, database=database or database_id())
        self.token = token
        self.opener = opener

    def query(self, sql: str, params: list | tuple = (), retries: int = 1) -> list[dict]:
        """Run one statement and return its rows. Retries once on a rate limit or a server error."""
        body = json.dumps({"sql": sql, "params": list(params)}).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        for attempt in range(retries + 1):
            request = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
            try:
                with self.opener(request, timeout=TIMEOUT_SECONDS) as response:
                    data = json.load(response)
                break
            except urllib.error.HTTPError as error:
                with error:
                    code = _error_code(error)
                if error.code not in RETRY_STATUSES or attempt == retries:
                    raise D1Error(f"D1 answered {error.code}{code}") from None
            except (urllib.error.URLError, TimeoutError) as error:
                if attempt == retries:
                    raise D1Error(f"couldn't reach D1: {type(error).__name__}") from None
            time.sleep(2)
        if not data.get("success"):
            codes = ", ".join(str(e.get("code")) for e in data.get("errors", []))
            raise D1Error(f"D1 refused the query (error {codes or 'unknown'})")
        results = data.get("result") or [{}]
        return results[0].get("results") or []


def _error_code(error: urllib.error.HTTPError) -> str:
    """Cloudflare's error codes from an error response, such as ` (error 10000)`."""
    try:
        data = json.loads(error.read().decode("utf-8") or "{}")
    except ValueError:
        return ""
    codes = [str(e.get("code")) for e in data.get("errors", []) if e.get("code") is not None]
    return f" (error {', '.join(codes)})" if codes else ""
