/**
 * The daily trigger (ADR 0015): a Cron Trigger that starts the Daily
 * collection workflow on GitHub, as the Run workflow button does.
 *
 * It has no routes and reads no job source. It only calls GitHub's
 * workflow_dispatch API, and logs the HTTP status, never the token. The
 * workflow's own guard stops a second daily run on the same day, so a retry
 * here, or GitHub's own fallback schedule, can't read a source twice.
 */

export interface Env {
  /** A fine-grained GitHub token, for this repository only, with Actions: read and write. A secret. */
  GITHUB_TOKEN?: string;
  /** owner/name, from wrangler.jsonc. */
  GITHUB_REPO: string;
  /** The workflow file, from wrangler.jsonc. */
  WORKFLOW_FILE: string;
  /** The branch the run starts on, from wrangler.jsonc. */
  GITHUB_REF: string;
}

export type Fetch = (input: string, init: RequestInit) => Promise<Response>;
export type Log = (message: string) => void;

export interface Options {
  fetch?: Fetch;
  log?: Log;
  /** Waits before the one retry. Tests pass a function that doesn't wait. */
  sleep?: (ms: number) => Promise<void>;
}

/** How long to wait before the one retry after a GitHub server error or a network error. */
export const RETRY_DELAY_MS = 30_000;

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** Thrown when the run couldn't be started, so Cloudflare marks the invocation as failed. */
export class DispatchError extends Error {}

/** Removes the token from a text before it's logged, in case a message ever repeats it. */
export function redact(text: string, token: string | undefined): string {
  return token ? text.split(token).join("[token]") : text;
}

/**
 * Asks GitHub to start the workflow in `daily` mode. GitHub answers 204 No
 * Content when the run is queued. A server error (5xx) or a network error is
 * retried once; any other answer, such as 401 for an expired token, isn't,
 * because a retry would get the same answer.
 */
export async function dispatchDailyRun(env: Env, options: Options = {}): Promise<void> {
  const fetcher = options.fetch ?? ((input, init) => fetch(input, init));
  const log = options.log ?? ((message) => console.log(message));
  const sleep = options.sleep ?? wait;
  const token = env.GITHUB_TOKEN;
  if (!token) {
    const message = "Daily run not started: the GITHUB_TOKEN secret isn't set.";
    log(message);
    throw new DispatchError(message);
  }

  const url = `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/${env.WORKFLOW_FILE}/dispatches`;
  const init: RequestInit = {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      // GitHub refuses API requests without a User-Agent.
      "User-Agent": "wfheaven-trigger",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    body: JSON.stringify({ ref: env.GITHUB_REF, inputs: { mode: "daily" } }),
  };

  for (let attempt = 1; attempt <= 2; attempt++) {
    let problem: string;
    let retry: boolean;
    try {
      const response = await fetcher(url, init);
      if (response.ok) {
        log(`Daily run started: GitHub answered HTTP ${response.status}.`);
        return;
      }
      problem = `GitHub answered HTTP ${response.status}${await githubMessage(response)}`;
      retry = response.status >= 500;
    } catch (error) {
      problem = `the request failed: ${error instanceof Error ? error.message : String(error)}`;
      retry = true;
    }
    const message = redact(`Daily run not started (attempt ${attempt} of 2): ${problem}.`, token);
    log(message);
    if (!retry || attempt === 2) throw new DispatchError(message);
    await sleep(RETRY_DELAY_MS);
  }
}

/** GitHub's short error message, such as "Bad credentials", if the answer has one. */
async function githubMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { message?: unknown };
    return typeof body.message === "string" ? `, "${body.message.slice(0, 200)}"` : "";
  } catch {
    return "";
  }
}

export default {
  async scheduled(_controller: ScheduledController, env: Env, _ctx: ExecutionContext): Promise<void> {
    await dispatchDailyRun(env);
  },
} satisfies ExportedHandler<Env>;
