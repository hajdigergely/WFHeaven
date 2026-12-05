/** The Worker's settings and bindings (wrangler.jsonc, plus secrets). */
export interface Env {
  DB: D1Database;
  ASSETS: Fetcher;
  INVITE_REQUIRED: string;
  DEMO_OPEN: string;
  CVS_PER_CODE: string;
  CVS_PER_DAY: string;
  CVS_PER_IP: string;
  MAX_UPLOAD_BYTES: string;
  MOCK_CLAUDE: string;
  TURNSTILE_SITE_KEY: string;
  // Secrets, set with `wrangler secret put`, never in a file in git.
  TURNSTILE_SECRET_KEY?: string;
  ANTHROPIC_API_KEY?: string;
  // Only needed when INVITE_REQUIRED is "false".
  IP_HASH_KEY?: string;
}

/** A whole number from a setting, or the fallback if it's missing or invalid. */
export function intSetting(value: string | undefined, fallback: number): number {
  const number = Number.parseInt(value ?? "", 10);
  return Number.isFinite(number) && number >= 0 ? number : fallback;
}

/** A problem the visitor can see. `code` picks the message in the page. */
export class UserError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
  ) {
    super(code);
  }
}
