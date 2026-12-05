import Anthropic from "@anthropic-ai/sdk";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import prompt from "../../profiler/prompt.json";
import { accessMode } from "../src/access.ts";
import { cleanDraft } from "../src/claude.ts";
import { docxText } from "../src/docx.ts";
import { hashCode, newCode, normalizeCode } from "../src/invite-code.ts";
import { parseArgs, plan } from "../scripts/create-invites.ts";
import {
  CV_TEXT,
  DRAFT,
  addCode,
  app,
  draftRequest,
  fakeClaude,
  makeDocx,
  makeEnv,
} from "./helpers.ts";

const CODE = "K7QM-2XRP-9TWD";
let logs: string[];

beforeEach(() => {
  logs = [];
  vi.spyOn(console, "log").mockImplementation((line: string) => void logs.push(String(line)));
});
afterEach(() => vi.restoreAllMocks());

const accessFor = async (env: ReturnType<typeof makeEnv>, invite: string) =>
  (
    await app(fakeClaude()).fetch(
      new Request("https://wfheaven.app/api/access", { method: "POST", body: JSON.stringify({ invite }) }),
      env,
    )
  ).json() as Promise<{
    open: boolean;
    allowed: boolean;
    siteKey: string;
  }>;

describe("POST /api/access", () => {
  it("allows a valid invite and gives the Turnstile site key", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    expect(await accessFor(env, CODE)).toEqual({ open: true, allowed: true, siteKey: "site-key" });
  });

  it("accepts the code in any case and without dashes", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    expect((await accessFor(env, "k7qm2xrp9twd")).allowed).toBe(true);
  });

  it("refuses a missing, unknown, expired, or used-up code without saying which", async () => {
    const env = makeEnv();
    await addCode(env, "EXPI-REDC-ODE2", { expires: "2020-01-01T00:00:00.000Z" });
    await addCode(env, "USED-UPCO-DE22", { max: 0 });
    for (const code of ["", "NOPE-NOPE-NOPE", "EXPI-REDC-ODE2", "USED-UPCO-DE22"]) {
      expect(await accessFor(env, code)).toEqual({ open: true, allowed: false, siteKey: "" });
    }
  });

  it("ignores a GET with the code in the URL, and a body that isn't JSON", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    const get = await app(fakeClaude()).fetch(new Request(`https://wfheaven.app/api/access?invite=${CODE}`), env);
    expect(get.status).toBe(404);
    const bad = await app(fakeClaude()).fetch(new Request("https://wfheaven.app/api/access", { method: "POST", body: "x" }), env);
    expect(await bad.json()).toMatchObject({ allowed: false });
  });

  it("is closed when DEMO_OPEN isn't true, or a secret is missing", async () => {
    for (const overrides of [{ DEMO_OPEN: "false" }, { TURNSTILE_SECRET_KEY: "" }, { ANTHROPIC_API_KEY: "" }]) {
      const env = makeEnv(overrides);
      await addCode(env, CODE);
      expect(await accessFor(env, CODE)).toMatchObject({ open: false, allowed: false });
    }
  });
});

describe("POST /api/draft", () => {
  it("drafts a profile with the shared prompt and returns it", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    const claude = fakeClaude();
    const response = await app(claude).fetch(draftRequest(), env);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ draft: DRAFT, chat: expect.stringMatching(/^[0-9a-f]{64}$/) });

    expect(claude.calls).toHaveLength(1);
    const request = claude.calls[0] as Record<string, any>;
    expect(request.model).toBe(prompt.model);
    expect(request.system).toBe(prompt.system);
    expect(request.max_tokens).toBe(prompt.max_tokens);
    expect(request.output_config).toEqual({ effort: prompt.effort, format: { type: "json_schema", schema: prompt.schema } });
    expect(request.betas).toEqual([prompt.fallback_beta]);
    expect(request.fallbacks).toBe("default");
    expect(request.messages[0].content[0]).toEqual({ type: "text", text: `<cv>\n${CV_TEXT}\n</cv>` });
    expect(request.messages[0].content[1]).toEqual({ type: "text", text: prompt.instruction });
  });

  it("stores no CV text, and logs counts only", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    await app(fakeClaude()).fetch(draftRequest(), env);
    expect(env.DB.allText()).not.toContain("Unique-CV-marker-7731");
    expect(logs.join("\n")).not.toMatch(/Unique-CV-marker|K7QM|203\.0\.113|technical writer/i);
    expect(JSON.parse(logs[0])).toMatchObject({ event: "draft", ok: true, mode: "invite" });
  });

  it("sends a PDF as a base64 document", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    const claude = fakeClaude();
    const pdf = new File(["%PDF-1.7 fake"], "cv.pdf", { type: "application/pdf" });
    await app(claude).fetch(draftRequest({ file: pdf }), env);
    const block = (claude.calls[0] as any).messages[0].content[0];
    expect(block).toEqual({
      type: "document",
      source: { type: "base64", media_type: "application/pdf", data: Buffer.from("%PDF-1.7 fake").toString("base64") },
    });
  });

  it("reads a .docx file as text", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    const claude = fakeClaude();
    const docx = new File([makeDocx(["Alex Example", "Writer &amp; editor"])], "cv.docx");
    const response = await app(claude).fetch(draftRequest({ file: docx }), env);
    expect(response.status).toBe(200);
    expect((claude.calls[0] as any).messages[0].content[0].text).toBe("<cv>\nAlex Example\nWriter & editor\n</cv>");
  });

  it.each([
    ["no consent", { consent: null }, 400, "consent"],
    ["a wrong consent value", { consent: "no" }, 400, "consent"],
    ["no file", { file: null }, 400, "no_file"],
    ["a failed bot check", { token: "bad" }, 403, "bot"],
    ["an old Word file", { file: new File(["x"], "cv.doc") }, 415, "file_type"],
    ["a file that isn't a PDF", { file: new File(["hello"], "cv.pdf") }, 400, "unreadable"],
    ["a damaged .docx", { file: new File(["PK not a zip"], "cv.docx") }, 400, "unreadable"],
    ["an empty text file", { file: new File(["  "], "cv.txt") }, 400, "unreadable"],
    ["an unknown code", { invite: "NOPE-NOPE-NOPE" }, 403, "invite"],
  ])("refuses %s, without calling Claude", async (_name, upload, status, error) => {
    const env = makeEnv();
    await addCode(env, CODE);
    const claude = fakeClaude();
    const response = await app(claude).fetch(draftRequest(upload as object), env);
    expect(response.status).toBe(status);
    expect(await response.json()).toEqual({ error });
    expect(claude.calls).toHaveLength(0);
  });

  it("refuses a file over the size limit", async () => {
    const env = makeEnv({ MAX_UPLOAD_BYTES: "100" });
    await addCode(env, CODE);
    const response = await app(fakeClaude()).fetch(draftRequest({ file: new File(["x".repeat(101)], "cv.txt") }), env);
    expect(await response.json()).toEqual({ error: "too_large" });
  });

  it("allows 3 CVs per code, then refuses", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    const claude = fakeClaude();
    for (let i = 0; i < 3; i++) expect((await app(claude).fetch(draftRequest(), env)).status).toBe(200);
    const fourth = await app(claude).fetch(draftRequest(), env);
    expect(fourth.status).toBe(403);
    expect(await fourth.json()).toEqual({ error: "invite" });
    expect(claude.calls).toHaveLength(3);
  });

  it("uses CVS_PER_CODE when it's lower than the code's own limit", async () => {
    const env = makeEnv({ CVS_PER_CODE: "1" });
    await addCode(env, CODE, { max: 3 });
    expect((await app(fakeClaude()).fetch(draftRequest(), env)).status).toBe(200);
    expect((await app(fakeClaude()).fetch(draftRequest(), env)).status).toBe(403);
  });

  it("refuses an expired code", async () => {
    const env = makeEnv();
    await addCode(env, CODE, { expires: "2020-01-01T00:00:00.000Z" });
    expect((await app(fakeClaude()).fetch(draftRequest(), env)).status).toBe(403);
  });

  it("allows 30 CVs a day across all codes, then refuses", async () => {
    const env = makeEnv({ CVS_PER_DAY: "2" });
    for (const code of ["AAAA-AAAA-AAAA", "BBBB-BBBB-BBBB"]) await addCode(env, code);
    expect((await app(fakeClaude()).fetch(draftRequest({ invite: "AAAA-AAAA-AAAA" }), env)).status).toBe(200);
    expect((await app(fakeClaude()).fetch(draftRequest({ invite: "BBBB-BBBB-BBBB" }), env)).status).toBe(200);
    const third = await app(fakeClaude()).fetch(draftRequest({ invite: "BBBB-BBBB-BBBB" }), env);
    expect(third.status).toBe(429);
    expect(await third.json()).toEqual({ error: "daily" });
  });

  it("doesn't count a refused code against the daily limit", async () => {
    const env = makeEnv({ CVS_PER_DAY: "1" });
    await addCode(env, CODE);
    await app(fakeClaude()).fetch(draftRequest({ invite: "NOPE-NOPE-NOPE" }), env);
    expect((await app(fakeClaude()).fetch(draftRequest(), env)).status).toBe(200);
  });

  it("gives the upload back when the call to Claude fails", async () => {
    const env = makeEnv({ CVS_PER_CODE: "1" });
    await addCode(env, CODE);
    const failing = fakeClaude(DRAFT, {}, new Anthropic.APIConnectionError({ message: "network" }));
    const response = await app(failing).fetch(draftRequest(), env);
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "failed" });
    expect((await app(fakeClaude()).fetch(draftRequest(), env)).status).toBe(200);
  });

  it("keeps the upload counted when Claude declines, and says so", async () => {
    const env = makeEnv({ CVS_PER_CODE: "1" });
    await addCode(env, CODE);
    const refusing = fakeClaude(DRAFT, { stop_reason: "refusal" });
    const response = await app(refusing).fetch(draftRequest(), env);
    expect(response.status).toBe(422);
    expect(await response.json()).toEqual({ error: "refusal" });
    expect((await app(fakeClaude()).fetch(draftRequest(), env)).status).toBe(403);
  });

  it("pauses the demo when the workspace's spend limit is reached", async () => {
    const env = makeEnv();
    await addCode(env, CODE);
    const limit = new Anthropic.BadRequestError(
      400,
      { type: "error", error: { type: "invalid_request_error", message: "You have reached your specified workspace API usage limits." } },
      undefined,
      new Headers(),
    );
    const response = await app(fakeClaude(DRAFT, {}, limit)).fetch(draftRequest(), env);
    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({ error: "paused" });
  });

  it("is paused when DEMO_OPEN isn't true", async () => {
    const env = makeEnv({ DEMO_OPEN: "false" });
    await addCode(env, CODE);
    const claude = fakeClaude();
    const response = await app(claude).fetch(draftRequest(), env);
    expect(response.status).toBe(503);
    expect(claude.calls).toHaveLength(0);
  });

  it("answers with a fictional draft in MOCK_CLAUDE mode, without a key", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, advanceTimeDelta: 500 });
    try {
      const env = makeEnv({ MOCK_CLAUDE: "true", ANTHROPIC_API_KEY: "" });
      await addCode(env, CODE);
      const claude = fakeClaude();
      const response = await app(claude).fetch(draftRequest(), env);
      const body = (await response.json()) as { draft: typeof DRAFT };
      expect(response.status).toBe(200);
      expect(body.draft.remarks[0]).toMatch(/fictional draft/);
      expect(claude.calls).toHaveLength(0);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("INVITE_REQUIRED", () => {
  it("is on unless it's exactly false", () => {
    for (const value of ["true", "", "False", "no", "0"]) expect(accessMode(makeEnv({ INVITE_REQUIRED: value }))).toBe("invite");
    expect(accessMode(makeEnv({ INVITE_REQUIRED: "false" }))).toBe("public");
  });

  it("when false, needs no code and limits CVs per IP address", async () => {
    const env = makeEnv({ INVITE_REQUIRED: "false", IP_HASH_KEY: "secret", CVS_PER_IP: "2" });
    expect((await accessFor(env, "")).allowed).toBe(true);
    for (let i = 0; i < 2; i++) expect((await app(fakeClaude()).fetch(draftRequest({ invite: "" }), env)).status).toBe(200);
    const third = await app(fakeClaude()).fetch(draftRequest({ invite: "" }), env);
    expect(await third.json()).toEqual({ error: "ip" });
    expect((await app(fakeClaude()).fetch(draftRequest({ invite: "", ip: "198.51.100.9" }), env)).status).toBe(200);
    expect(env.DB.allText()).not.toContain("203.0.113.7");
  });

  it("when false and IP_HASH_KEY is missing, stays closed", async () => {
    const env = makeEnv({ INVITE_REQUIRED: "false" });
    expect((await accessFor(env, "")).allowed).toBe(false);
    const response = await app(fakeClaude()).fetch(draftRequest({ invite: "" }), env);
    expect(await response.json()).toEqual({ error: "paused" });
  });
});

describe("other routes", () => {
  it("serves pages from the static assets, and 404s unknown API paths", async () => {
    const env = makeEnv();
    expect(await (await app(fakeClaude()).fetch(new Request("https://wfheaven.app/"), env)).text()).toBe("static");
    expect((await app(fakeClaude()).fetch(new Request("https://wfheaven.app/api/nope"), env)).status).toBe(404);
  });
});

describe("cleanDraft", () => {
  it("keeps weights in range and drops empty or unexpected entries", () => {
    const clean = cleanDraft({
      ...DRAFT,
      extra: "dropped",
      profile: {
        ...DRAFT.profile,
        target_titles: [{ phrase: " writer ", weight: 15 }, { phrase: "", weight: 5 }],
        skills: [{ phrase: "Jira", weight: 0 }],
        experience_years: 99,
      },
      remarks: ["one", "", 3],
    });
    expect(clean.profile.target_titles).toEqual([{ phrase: "writer", weight: 10 }]);
    expect(clean.profile.skills).toEqual([{ phrase: "Jira", weight: 1 }]);
    expect(clean.profile.experience_years).toBe(60);
    expect(clean.remarks).toEqual(["one"]);
    expect(clean).not.toHaveProperty("extra");
  });
});

describe("docxText", () => {
  it("joins paragraphs with new lines and skips empty ones", async () => {
    expect(await docxText(makeDocx(["One", "", "Two &lt;3&gt;"]))).toBe("One\nTwo <3>");
  });
});

describe("invite codes", () => {
  it("are 12 characters in three groups, without look-alike characters", () => {
    for (let i = 0; i < 200; i++) expect(newCode()).toMatch(/^[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}$/);
  });

  it("hash the same with or without dashes and case", async () => {
    expect(normalizeCode("k7qm-2xrp 9twd")).toBe("K7QM2XRP9TWD");
    expect(await hashCode("k7qm2xrp9twd")).toBe(await hashCode(CODE));
  });

  it("the script stores only hashes and prints full invite links", async () => {
    const options = parseArgs(["--remote", "--count", "2", "--note", "Batch 1"]);
    expect(options).toMatchObject({ target: "remote", count: 2, days: 30, max: 3, base: "https://wfheaven.app" });
    const result = await plan(options, new Date("2026-12-05T12:00:00Z"));
    expect(result.links).toHaveLength(2);
    for (const link of result.links) {
      const code = new URL(link).searchParams.get("invite")!;
      expect(link).toBe(`https://wfheaven.app/?invite=${code}`);
      expect(result.sql).not.toContain(code);
      expect(result.sql).toContain(await hashCode(code));
    }
    expect(result.expires).toBe("2027-01-04T12:00:00.000Z");
  });

  it("the script's links work with the Worker", async () => {
    const env = makeEnv();
    const { sql, links } = await plan(parseArgs(["--local"]));
    expect(links[0]).toMatch(/^http:\/\/localhost:8787\/\?invite=/);
    (env.DB as any).db.exec(sql);
    expect((await accessFor(env, new URL(links[0]).searchParams.get("invite")!)).allowed).toBe(true);
  });

  it("the script needs --local or --remote", () => {
    expect(() => parseArgs([])).toThrow(/--local/);
    expect(() => parseArgs(["--local", "--remote"])).toThrow(/--local/);
    expect(() => parseArgs(["--local", "--count", "500"])).toThrow(/--count/);
  });
});

describe("prompt.json", () => {
  it("asks for the headline and level the character sheet shows", () => {
    expect(prompt.schema.required).toEqual(["headline", "level", "profile", "remarks", "questions"]);
    expect(prompt.system).toMatch(/headline:/);
  });
});
