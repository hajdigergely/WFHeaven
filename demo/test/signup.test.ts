import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { checkLeaveToken, leaveToken } from "../src/tokens.ts";
import {
  DRAFT,
  addCode,
  app,
  fakeClaude,
  fakeServices,
  linkToken,
  makeEnv,
  post,
  signupRequest,
} from "./helpers.ts";

const CODE = "K7QM-2XRP-9TWD";
const ID = "0123456789abcdef0123456789abcdef";
let logs: string[];

beforeEach(() => {
  logs = [];
  vi.spyOn(console, "log").mockImplementation((line: string) => void logs.push(String(line)));
});
afterEach(() => vi.restoreAllMocks());

/** An env with a code that has already drafted a profile, as the page's flow requires. */
async function setup(overrides = {}) {
  const env = makeEnv(overrides);
  await addCode(env, CODE);
  env.DB.db.exec("UPDATE invite_codes SET used_cvs = 1");
  const services = fakeServices();
  const worker = app(fakeClaude(), services.fetch);
  return { env, services, worker };
}

const testers = (env: ReturnType<typeof makeEnv>) =>
  env.DB.db.prepare("SELECT * FROM testers ORDER BY created_at").all() as Record<string, string>[];

describe("POST /api/signup", () => {
  it("saves a pending tester with a ranker profile, and sends the confirmation email", async () => {
    const { env, services, worker } = await setup();
    const response = await worker.fetch(signupRequest(), env);
    expect(response.status).toBe(200);
    const body = (await response.json()) as { ok: boolean; resend: string };
    expect(body.ok).toBe(true);
    expect(body.resend).toMatch(/^[0-9a-f]{64}$/);

    const [row] = testers(env);
    expect(row).toMatchObject({ email: "alex@example.com", status: "pending", role: "tester", consent_version: "signup-1" });
    expect(JSON.parse(row.profile)).toEqual({
      target_titles: { "technical writer": 9 },
      skills: { confluence: 4 },
      languages: { spanish: 3 },
      exclude_titles: ["engineer"],
      exclude_seniority: ["senior"],
      boost_levels: ["junior"],
      exclude_companies: [],
      experience_years: 2,
      experience_leeway: 1,
      min_salary_usd_per_year: 40000,
      can_work_from: ["Hungary", "Japan"],
      ai_training: "separate",
    });

    expect(services.emails).toHaveLength(1);
    const [email] = services.emails;
    expect(email.body).toMatchObject({
      from: "WFHeaven <picks@wfheaven.app>",
      to: ["alex@example.com"],
      reply_to: "privacy@wfheaven.app",
      subject: "Confirm your WFHeaven daily picks",
    });
    expect(email.headers.authorization).toBe("Bearer resend-test-key");
    expect(email.body.text).toContain("https://wfheaven.app/confirm#");
    expect(email.body.html).toContain(`https://wfheaven.app/confirm#${linkToken(email)}`);
  });

  it("stores only hashes of the tokens, and logs no address or token", async () => {
    const { env, services, worker } = await setup();
    const { resend } = (await (await worker.fetch(signupRequest(), env)).json()) as { resend: string };
    const text = env.DB.allText();
    expect(text).not.toContain(linkToken(services.emails[0]));
    expect(text).not.toContain(resend);
    expect(text).not.toContain(CODE);
    expect(logs.join("\n")).not.toMatch(/alex|example\.com|[0-9a-f]{64}|K7QM/i);
    expect(JSON.parse(logs[0])).toMatchObject({ event: "signup", ok: true });
  });

  it.each([
    ["no consent", { consent: "no" }, 400, "consent"],
    ["a failed bot check", { turnstile: "bad" }, 403, "bot"],
    ["no country", { countries: [] }, 400, "countries"],
    ["a country the ranker doesn't know", { countries: ["Hungary", "Atlantis"] }, 400, "countries"],
    ["11 countries", { countries: ["Albania", "Austria", "Belgium", "Bulgaria", "Croatia", "Cyprus", "Czechia", "Denmark", "Estonia", "Finland", "France"] }, 400, "countries"],
    ["an unknown AI-training choice", { ai_training: "maybe" }, 400, "ai_training"],
    ["a negative salary", { min_salary: -5 }, 400, "salary"],
    ["a salary that isn't a number", { min_salary: "lots" }, 400, "salary"],
    ["an address without a domain", { email: "alex@" }, 400, "email"],
    ["a profile without target roles", { profile: { ...DRAFT.profile, target_titles: [] } }, 400, "profile"],
    ["no profile", { profile: null }, 400, "profile"],
    ["an unknown code", { invite: "NOPE-NOPE-NOPE" }, 403, "invite"],
  ])("refuses %s, and sends nothing", async (_name, fields, status, error) => {
    const { env, services, worker } = await setup();
    const response = await worker.fetch(signupRequest(fields), env);
    expect(response.status).toBe(status);
    expect(await response.json()).toEqual({ error });
    expect(services.emails).toHaveLength(0);
    expect(testers(env)).toHaveLength(0);
  });

  it("accepts an empty salary as no minimum", async () => {
    const { env, worker } = await setup();
    expect((await worker.fetch(signupRequest({ min_salary: "" }), env)).status).toBe(200);
    expect(JSON.parse(testers(env)[0].profile).min_salary_usd_per_year).toBe(0);
  });

  it("needs a code that has drafted a profile", async () => {
    const { env, services, worker } = await setup();
    env.DB.db.exec("UPDATE invite_codes SET used_cvs = 0");
    const response = await worker.fetch(signupRequest(), env);
    expect(await response.json()).toEqual({ error: "invite" });
    expect(services.emails).toHaveLength(0);
  });

  it("sends at most 3 confirmation emails per code", async () => {
    const { env, services, worker } = await setup();
    for (const name of ["a", "b", "c"]) {
      expect((await worker.fetch(signupRequest({ email: `${name}@example.com` }), env)).status).toBe(200);
    }
    const fourth = await worker.fetch(signupRequest({ email: "d@example.com" }), env);
    expect(fourth.status).toBe(429);
    expect(await fourth.json()).toEqual({ error: "signups" });
    expect(services.emails).toHaveLength(3);
  });

  it("answers the same for an address that's already active, and sends nothing", async () => {
    const { env, services, worker } = await setup();
    await worker.fetch(signupRequest(), env);
    await worker.fetch(post("/api/confirm", { token: linkToken(services.emails[0]) }), env);
    const again = await worker.fetch(signupRequest({ countries: ["Taiwan"] }), env);
    expect(again.status).toBe(200);
    expect(await again.json()).toMatchObject({ ok: true });
    expect(services.emails).toHaveLength(1);
    expect(JSON.parse(testers(env)[0].profile).can_work_from).toEqual(["Hungary", "Japan"]);
  });

  it("replaces a pending sign-up for the same address, case and spaces ignored", async () => {
    const { env, services, worker } = await setup();
    await worker.fetch(signupRequest(), env);
    await worker.fetch(signupRequest({ email: " Alex@Example.com ", countries: ["Taiwan"] }), env);
    const rows = testers(env);
    expect(rows).toHaveLength(1);
    expect(JSON.parse(rows[0].profile).can_work_from).toEqual(["Taiwan"]);
    // Only the newest link works.
    const old = await worker.fetch(post("/api/confirm", { token: linkToken(services.emails[0]) }), env);
    expect(old.status).toBe(410);
    expect((await worker.fetch(post("/api/confirm", { token: linkToken(services.emails[1]) }), env)).status).toBe(200);
  });

  it("deletes sign-ups that weren't confirmed within 7 days", async () => {
    const { env, worker } = await setup();
    await worker.fetch(signupRequest(), env);
    env.DB.db.exec("UPDATE testers SET created_at = '2020-01-01T00:00:00.000Z'");
    await worker.fetch(signupRequest({ email: "b@example.com" }), env);
    expect(testers(env).map((t) => t.email)).toEqual(["b@example.com"]);
  });

  it("is full at MAX_TESTERS", async () => {
    const { env, services, worker } = await setup({ MAX_TESTERS: "1" });
    await worker.fetch(signupRequest(), env);
    const second = await worker.fetch(signupRequest({ email: "b@example.com" }), env);
    expect(second.status).toBe(503);
    expect(await second.json()).toEqual({ error: "full" });
    expect(services.emails).toHaveLength(1);
  });

  it("gives the email back to the code when Resend fails", async () => {
    const env = makeEnv({ SIGNUP_EMAILS_PER_CODE: "1" });
    await addCode(env, CODE);
    env.DB.db.exec("UPDATE invite_codes SET used_cvs = 1");
    const failing = fakeServices(500);
    const response = await app(fakeClaude(), failing.fetch).fetch(signupRequest(), env);
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "email_failed" });
    const working = fakeServices();
    expect((await app(fakeClaude(), working.fetch).fetch(signupRequest(), env)).status).toBe(200);
  });

  it("is paused when DEMO_OPEN isn't true, or Resend isn't set up", async () => {
    for (const overrides of [{ DEMO_OPEN: "false" }, { RESEND_API_KEY: "" }]) {
      const { env, services, worker } = await setup(overrides);
      const response = await worker.fetch(signupRequest(), env);
      expect(response.status).toBe(503);
      expect(await response.json()).toEqual({ error: "paused" });
      expect(services.emails).toHaveLength(0);
    }
  });

  it("with MOCK_EMAIL, prints the link instead of sending (local preview only)", async () => {
    const { env, services, worker } = await setup({ MOCK_EMAIL: "true", RESEND_API_KEY: "" });
    expect((await worker.fetch(signupRequest(), env)).status).toBe(200);
    expect(services.emails).toHaveLength(0);
    expect(logs.join("\n")).toMatch(/MOCK_EMAIL: .* https:\/\/wfheaven\.app\/confirm#[0-9a-f]{64}/);
  });
});

describe("POST /api/confirm", () => {
  it("makes the tester active once, and clears every token", async () => {
    const { env, services, worker } = await setup();
    await worker.fetch(signupRequest(), env);
    const token = linkToken(services.emails[0]);
    const first = await worker.fetch(post("/api/confirm", { token }), env);
    expect(first.status).toBe(200);
    const [row] = testers(env);
    expect(row.status).toBe("active");
    expect(row.confirmed_at).toBeTruthy();
    expect([row.confirm_hash, row.resend_hash, row.invite_hash]).toEqual([null, null, null]);
    const second = await worker.fetch(post("/api/confirm", { token }), env);
    expect(second.status).toBe(410);
    expect(await second.json()).toEqual({ error: "expired" });
  });

  it("refuses a link older than 24 hours", async () => {
    const { env, services, worker } = await setup();
    await worker.fetch(signupRequest(), env);
    env.DB.db.exec("UPDATE testers SET confirm_expires_at = '2020-01-01T00:00:00.000Z'");
    expect((await worker.fetch(post("/api/confirm", { token: linkToken(services.emails[0]) }), env)).status).toBe(410);
    expect(testers(env)[0].status).toBe("pending");
  });

  it("refuses a made-up token", async () => {
    const { env, worker } = await setup();
    await worker.fetch(signupRequest(), env);
    expect((await worker.fetch(post("/api/confirm", { token: "f".repeat(64) }), env)).status).toBe(410);
    expect((await worker.fetch(post("/api/confirm", {}), env)).status).toBe(410);
  });
});

describe("POST /api/resend", () => {
  it("sends a new link, which replaces the old one, and counts against the code", async () => {
    const { env, services, worker } = await setup({ SIGNUP_EMAILS_PER_CODE: "2" });
    const { resend } = (await (await worker.fetch(signupRequest(), env)).json()) as { resend: string };
    expect((await worker.fetch(post("/api/resend", { resend }), env)).status).toBe(200);
    expect(services.emails).toHaveLength(2);
    expect((await worker.fetch(post("/api/confirm", { token: linkToken(services.emails[0]) }), env)).status).toBe(410);

    const third = await worker.fetch(post("/api/resend", { resend }), env);
    expect(third.status).toBe(429);
    expect(services.emails).toHaveLength(2);
    expect((await worker.fetch(post("/api/confirm", { token: linkToken(services.emails[1]) }), env)).status).toBe(200);
  });

  it("answers the same for an unknown token, and sends nothing", async () => {
    const { env, services, worker } = await setup();
    const response = await worker.fetch(post("/api/resend", { resend: "a".repeat(64) }), env);
    expect(response.status).toBe(200);
    expect(services.emails).toHaveLength(0);
  });
});

describe("unsubscribing", () => {
  async function activeTester() {
    const setupResult = await setup();
    const { env, services, worker } = setupResult;
    await worker.fetch(signupRequest(), env);
    await worker.fetch(post("/api/confirm", { token: linkToken(services.emails[0]) }), env);
    const id = testers(env)[0].id;
    env.DB.db.exec(`INSERT INTO sent_jobs (tester_id, job_hash, day) VALUES ('${id}', 'abc', '2026-12-05')`);
    return { ...setupResult, token: await leaveToken("leave-test-key", id) };
  }

  it("deletes the tester and their sent jobs, from the /leave page", async () => {
    const { env, worker, token } = await activeTester();
    const response = await worker.fetch(post("/api/leave", { token }), env);
    expect(response.status).toBe(200);
    expect(testers(env)).toHaveLength(0);
    expect(env.DB.db.prepare("SELECT * FROM sent_jobs").all()).toHaveLength(0);
  });

  it("deletes with the one-click POST that mail apps send, even when the demo is closed", async () => {
    const { env, worker, token } = await activeTester();
    env.DEMO_OPEN = "false";
    const oneClick = new Request(`https://wfheaven.app/leave?t=${token}`, {
      method: "POST",
      body: "List-Unsubscribe=One-Click",
      headers: { "content-type": "application/x-www-form-urlencoded" },
    });
    expect((await worker.fetch(oneClick, env)).status).toBe(200);
    expect(testers(env)).toHaveLength(0);
  });

  it("refuses a link with a wrong signature, and keeps the data", async () => {
    const { env, worker, token } = await activeTester();
    const forged = token.slice(0, -1) + (token.endsWith("0") ? "1" : "0");
    const response = await worker.fetch(post("/api/leave", { token: forged }), env);
    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({ error: "link" });
    expect(testers(env)).toHaveLength(1);
  });

  it("serves the /leave page itself from the static files", async () => {
    const { env, worker } = await setup();
    expect(await (await worker.fetch(new Request("https://wfheaven.app/leave"), env)).text()).toBe("static");
  });

  it("signs links the same way as the daily run (daily/daily_run.py)", async () => {
    // The same value is checked in tests/test_daily_run.py.
    expect(await leaveToken("leave-test-key", ID)).toBe(`${ID}.79d0e1494ac800ee53504f621d72abdd`);
    expect(await checkLeaveToken("leave-test-key", `${ID}.79d0e1494ac800ee53504f621d72abdd`)).toBe(ID);
    expect(await checkLeaveToken("other-key", `${ID}.79d0e1494ac800ee53504f621d72abdd`)).toBeNull();
    expect(await checkLeaveToken("leave-test-key", "not-a-token")).toBeNull();
  });
});

describe("sign-up without invite codes (INVITE_REQUIRED=false)", () => {
  it("limits confirmation emails per visitor a day", async () => {
    const env = makeEnv({ INVITE_REQUIRED: "false", IP_HASH_KEY: "secret", SIGNUP_EMAILS_PER_CODE: "1" });
    const services = fakeServices();
    const worker = app(fakeClaude(), services.fetch);
    expect((await worker.fetch(signupRequest({ invite: "" }), env)).status).toBe(200);
    const second = await worker.fetch(signupRequest({ invite: "", email: "b@example.com" }), env);
    expect(await second.json()).toEqual({ error: "signups" });
    expect((await worker.fetch(signupRequest({ invite: "", email: "c@example.com", ip: "198.51.100.9" }), env)).status).toBe(200);
    expect(env.DB.allText()).not.toContain("203.0.113.7");
  });

  it("stays closed without IP_HASH_KEY", async () => {
    const env = makeEnv({ INVITE_REQUIRED: "false" });
    const response = await app(fakeClaude(), fakeServices().fetch).fetch(signupRequest({ invite: "" }), env);
    expect(await response.json()).toEqual({ error: "paused" });
  });
});
