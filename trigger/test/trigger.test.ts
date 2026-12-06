import { describe, expect, it } from "vitest";
import worker, { DispatchError, dispatchDailyRun, redact, type Env, type Fetch } from "../src/index.ts";

const TOKEN = "github_pat_fake_token_for_tests";
const ENV: Env = {
  GITHUB_TOKEN: TOKEN,
  GITHUB_REPO: "hajdigergely/WFHeaven",
  WORKFLOW_FILE: "collect.yml",
  GITHUB_REF: "main",
};

interface Call {
  url: string;
  init: RequestInit;
}

/** A fake GitHub: answers each call with the next response, or throws it if it's an Error. */
function fakeGitHub(...answers: (Response | Error)[]) {
  const calls: Call[] = [];
  const fetch: Fetch = async (url, init) => {
    calls.push({ url, init });
    const answer = answers.shift();
    if (!answer) throw new Error("unexpected call");
    if (answer instanceof Error) throw answer;
    return answer;
  };
  return { calls, fetch };
}

function setup(...answers: (Response | Error)[]) {
  const github = fakeGitHub(...answers);
  const logs: string[] = [];
  const sleeps: number[] = [];
  const options = {
    fetch: github.fetch,
    log: (message: string) => logs.push(message),
    sleep: async (ms: number) => void sleeps.push(ms),
  };
  return { ...github, logs, sleeps, options };
}

const noContent = () => new Response(null, { status: 204 });
const error = (status: number, message: string) =>
  new Response(JSON.stringify({ message }), { status, headers: { "Content-Type": "application/json" } });

describe("dispatchDailyRun", () => {
  it("starts collect.yml on main in daily mode", async () => {
    const { calls, logs, options } = setup(noContent());
    await dispatchDailyRun(ENV, options);

    expect(calls).toHaveLength(1);
    const [{ url, init }] = calls;
    expect(url).toBe("https://api.github.com/repos/hajdigergely/WFHeaven/actions/workflows/collect.yml/dispatches");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ ref: "main", inputs: { mode: "daily" } });
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe(`Bearer ${TOKEN}`);
    expect(headers["User-Agent"]).toBeTruthy();
    expect(logs).toEqual(["Daily run started: GitHub answered HTTP 204."]);
  });

  it("logs GitHub's answer and fails without a retry when the token is refused", async () => {
    const { calls, logs, options } = setup(error(401, "Bad credentials"));
    await expect(dispatchDailyRun(ENV, options)).rejects.toThrow(DispatchError);
    expect(calls).toHaveLength(1);
    expect(logs).toEqual(['Daily run not started (attempt 1 of 2): GitHub answered HTTP 401, "Bad credentials".']);
  });

  it("doesn't retry when the token lacks the permission", async () => {
    const { calls, options } = setup(error(403, "Resource not accessible by personal access token"));
    await expect(dispatchDailyRun(ENV, options)).rejects.toThrow("HTTP 403");
    expect(calls).toHaveLength(1);
  });

  it("retries once after a GitHub server error", async () => {
    const { calls, logs, sleeps, options } = setup(error(502, "Server Error"), noContent());
    await dispatchDailyRun(ENV, options);
    expect(calls).toHaveLength(2);
    expect(sleeps).toEqual([30_000]);
    expect(logs.at(-1)).toBe("Daily run started: GitHub answered HTTP 204.");
  });

  it("retries once after a network error, then fails", async () => {
    const { calls, logs, options } = setup(new Error("connection reset"), new Error("connection reset"));
    await expect(dispatchDailyRun(ENV, options)).rejects.toThrow("attempt 2 of 2");
    expect(calls).toHaveLength(2);
    expect(logs).toHaveLength(2);
  });

  it("never logs the token, even if an error message repeats it", async () => {
    const { logs, options } = setup(new Error(`bad header ${TOKEN}`), error(500, `echo ${TOKEN}`));
    const failure = await dispatchDailyRun(ENV, options).catch((e: Error) => e);
    expect(failure).toBeInstanceOf(DispatchError);
    expect((failure as Error).message).not.toContain(TOKEN);
    for (const line of logs) expect(line).not.toContain(TOKEN);
    expect(logs.join("\n")).toContain("[token]");
  });

  it("fails without calling GitHub when the secret isn't set", async () => {
    const { calls, logs, options } = setup();
    await expect(dispatchDailyRun({ ...ENV, GITHUB_TOKEN: undefined }, options)).rejects.toThrow(DispatchError);
    expect(calls).toHaveLength(0);
    expect(logs).toEqual(["Daily run not started: the GITHUB_TOKEN secret isn't set."]);
  });

  it("handles an error answer with no JSON body", async () => {
    const { logs, options } = setup(new Response("<html>", { status: 404 }));
    await expect(dispatchDailyRun(ENV, options)).rejects.toThrow(DispatchError);
    expect(logs).toEqual(["Daily run not started (attempt 1 of 2): GitHub answered HTTP 404."]);
  });
});

describe("redact", () => {
  it("replaces every copy of the token", () => {
    expect(redact("a TOKEN b TOKEN", "TOKEN")).toBe("a [token] b [token]");
  });

  it("leaves the text alone without a token", () => {
    expect(redact("text", undefined)).toBe("text");
  });
});

describe("the Worker", () => {
  it("has a scheduled handler and no fetch handler, so it serves no requests", () => {
    expect(typeof worker.scheduled).toBe("function");
    expect("fetch" in worker).toBe(false);
  });
});
