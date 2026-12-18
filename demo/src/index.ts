/**
 * The WFHeaven demo Worker (ADR 0011). Static pages come from public/; this
 * answers /api/*:
 *
 * - POST /api/access  { invite }  whether to show the upload card. A POST,
 *   so the code stays out of the request URL that Cloudflare's logs record.
 * - POST /api/draft               CV in, draft profile, remarks, and questions out,
 *   plus a chat token
 * - POST /api/chat                one message of the follow-up chat (Phase 3, see chat.ts)
 * - POST /api/signup, /api/resend, /api/confirm, /api/leave, and POST /leave:
 *   sign-up and unsubscribing (Phase 2, see signup.ts)
 *
 * Every response, static pages included, carries X-Robots-Tag: noindex,
 * nofollow, so search engines never index invite links or tester pages.
 * Static files that Cloudflare serves without the Worker get it from
 * public/_headers.
 *
 * The CV exists only in the memory of one /api/draft request. Logs show
 * counts and error codes only: never a CV, a profile, an email address, a
 * token, or an invite code.
 */
import Anthropic from "@anthropic-ai/sdk";
import { accessMode, mayUpload, reserveUpload } from "./access.ts";
import { askClaude, mockAnswer, readChatRequest, reserveMessage, startChat } from "./chat.ts";
import { type ClaudeClient, draftProfile, makeClient, mockDraftProfile } from "./claude.ts";
import { cvContent } from "./cv.ts";
import { type Env, intSetting, UserError } from "./env.ts";
import { confirm, leave, resendConfirmation, signup } from "./signup.ts";
import { verifyTurnstile } from "./turnstile.ts";

export interface Deps {
  makeClient: (apiKey: string) => ClaudeClient;
  fetch: typeof fetch;
}

const REFUSAL_STATUS: Record<string, number> = { invite: 403, daily: 429, ip: 429, config: 503 };

/** Keeps every response out of search engines: invite links and tester pages must never be indexed. */
export const ROBOTS_HEADER = "noindex, nofollow";

export function createApp(deps: Deps) {
  return {
    async fetch(request: Request, env: Env): Promise<Response> {
      let response: Response;
      try {
        response = await route(request, env, deps);
      } catch {
        // Every handler catches its own errors; this is the last net, so even a crash gets the header.
        log({ event: "request", ok: false, error: "failed" });
        response = json({ error: "failed" }, 500);
      }
      return noIndex(response);
    },
  };
}

/** A copy of the response with X-Robots-Tag set. Responses from ASSETS have read-only headers, so it copies. */
function noIndex(response: Response): Response {
  const copy = new Response(response.body, response);
  copy.headers.set("X-Robots-Tag", ROBOTS_HEADER);
  return copy;
}

async function route(request: Request, env: Env, deps: Deps): Promise<Response> {
  const url = new URL(request.url);
  if (url.pathname === "/api/access" && request.method === "POST") return access(request, env);
  if (url.pathname === "/api/draft" && request.method === "POST") return draft(request, env, deps);
  if (url.pathname === "/api/chat" && request.method === "POST") return chat(request, env, deps);
  if (request.method === "POST") {
    const ip = request.headers.get("cf-connecting-ip") ?? "";
    switch (url.pathname) {
      case "/api/signup":
        return step("signup", env, true, async () => ({ ok: true, ...(await signup(request, env, deps, ip)) }));
      case "/api/resend":
        return step("resend", env, true, async () => (await resendConfirmation(request, env, deps, ip), { ok: true }));
      case "/api/confirm":
        return step("confirm", env, false, async () => (await confirm(request, env), { ok: true }));
      case "/api/leave": {
        const body = (await request.json().catch(() => ({}))) as { token?: unknown };
        return step("leave", env, false, async () => (await leave(env, String(body.token ?? "")), { ok: true }));
      }
      case "/leave":
        // The one-click unsubscribe that mail apps send (RFC 8058): the token is in the address.
        return step("leave", env, false, async () => (await leave(env, url.searchParams.get("t") ?? ""), { ok: true }));
    }
  }
  if (url.pathname.startsWith("/api/")) return json({ error: "not_found" }, 404);
  return env.ASSETS.fetch(request);
}

async function access(request: Request, env: Env): Promise<Response> {
  const body = (await request.json().catch(() => ({}))) as { invite?: unknown };
  const invite = typeof body.invite === "string" ? body.invite.slice(0, 64) : "";
  const open = env.DEMO_OPEN === "true" && configured(env);
  const allowed = open && (await mayUpload(env, invite));
  return json({ open, allowed, siteKey: allowed ? env.TURNSTILE_SITE_KEY : "" });
}

function configured(env: Env): boolean {
  const claude = env.MOCK_CLAUDE === "true" || Boolean(env.ANTHROPIC_API_KEY);
  return Boolean(env.TURNSTILE_SITE_KEY && env.TURNSTILE_SECRET_KEY && claude);
}

async function draft(request: Request, env: Env, deps: Deps): Promise<Response> {
  const started = Date.now();
  const mode = accessMode(env);
  try {
    if (env.DEMO_OPEN !== "true" || !configured(env)) throw new UserError("paused", 503);
    const maxBytes = intSetting(env.MAX_UPLOAD_BYTES, 5 * 1024 * 1024);
    // Refuse a large body before reading it. 64 KB leaves room for the form fields.
    if (Number(request.headers.get("content-length") ?? 0) > maxBytes + 65_536) throw new UserError("too_large", 413);

    let form: FormData;
    try {
      form = await request.formData();
    } catch {
      throw new UserError("unreadable", 400);
    }
    const ip = request.headers.get("cf-connecting-ip") ?? "";
    const invite = String(form.get("invite") ?? "");
    const file = form.get("cv");
    if (form.get("consent") !== "yes") throw new UserError("consent", 400);
    if (!(file instanceof File)) throw new UserError("no_file", 400);
    const token = String(form.get("cf-turnstile-response") ?? "");
    if (!(await verifyTurnstile(env.TURNSTILE_SECRET_KEY!, token, ip, deps.fetch))) throw new UserError("bot", 403);

    // Read the file before counting it, so a file that can't be read doesn't use up a CV.
    const content = await cvContent(file, maxBytes);
    const reservation = await reserveUpload(env, invite, ip);
    if (!reservation.ok) throw new UserError(reservation.reason === "config" ? "paused" : reservation.reason, REFUSAL_STATUS[reservation.reason]);

    let result;
    try {
      result = env.MOCK_CLAUDE === "true" ? await mockDraftProfile() : await draftProfile(deps.makeClient(env.ANTHROPIC_API_KEY!), content);
    } catch (error) {
      // No answer was billed, so give the upload back. A refusal or a bad answer keeps it counted.
      if (!(error instanceof UserError)) await reservation.release();
      throw error;
    }
    const chatToken = await startChat(env);
    log({ event: "draft", ok: true, mode, ms: Date.now() - started });
    return json({ draft: result, chat: chatToken });
  } catch (error) {
    const userError = toUserError(error);
    log({ event: "draft", ok: false, mode, error: userError.code, ms: Date.now() - started });
    return json({ error: userError.code }, userError.status);
  }
}

/**
 * One message of the follow-up chat. Every refusal comes before Claude is
 * called: the demo is closed, the request is too large or malformed, the
 * chat has expired, or its messages are used up. The message, the
 * conversation, and the profile are never stored or logged.
 */
async function chat(request: Request, env: Env, deps: Deps): Promise<Response> {
  const started = Date.now();
  try {
    if (env.DEMO_OPEN !== "true" || !configured(env)) throw new UserError("paused", 503);
    if (Number(request.headers.get("content-length") ?? 0) > 65_536) throw new UserError("chat_input", 413);
    const body = await request.json().catch(() => {
      throw new UserError("chat_input", 400);
    });
    const chatRequest = readChatRequest(body);
    const reservation = await reserveMessage(env, chatRequest.chat);
    let answer;
    try {
      answer = env.MOCK_CLAUDE === "true" ? await mockAnswer(chatRequest) : await askClaude(deps.makeClient(env.ANTHROPIC_API_KEY!), chatRequest);
    } catch (error) {
      // No answer was billed, so give the message back. A refusal or a bad answer keeps it counted.
      if (!(error instanceof UserError)) await reservation.release();
      throw error;
    }
    log({ event: "chat", ok: true, changes: answer.changes.length, ms: Date.now() - started });
    return json(answer);
  } catch (error) {
    const userError = toUserError(error);
    log({ event: "chat", ok: false, error: userError.code, ms: Date.now() - started });
    return json({ error: userError.code }, userError.status);
  }
}

/**
 * Run one sign-up step and log its outcome. Steps that send email need the
 * demo to be open and Resend to be set up; confirming and leaving always work,
 * so a tester can leave even when the demo is closed.
 */
async function step(
  event: string,
  env: Env,
  sendsEmail: boolean,
  run: () => Promise<Record<string, unknown>>,
): Promise<Response> {
  const started = Date.now();
  try {
    const canEmail = env.MOCK_EMAIL === "true" || Boolean(env.RESEND_API_KEY);
    if (sendsEmail && (env.DEMO_OPEN !== "true" || !configured(env) || !canEmail)) {
      throw new UserError("paused", 503);
    }
    const result = await run();
    log({ event, ok: true, ms: Date.now() - started });
    return json(result);
  } catch (error) {
    const userError = error instanceof UserError ? error : new UserError("failed", 500);
    log({ event, ok: false, error: userError.code, ms: Date.now() - started });
    return json({ error: userError.code }, userError.status);
  }
}

function toUserError(error: unknown): UserError {
  if (error instanceof UserError) return error;
  // Spend limits pause the demo. The organization's tier cap has a stable code;
  // the workspace limit has none documented, only a 400 that names "usage limits".
  if (error instanceof Anthropic.APIError && error.errorCode === "enforced_spend_limit_reached") return new UserError("paused", 503);
  if (error instanceof Anthropic.BadRequestError && /usage limits/i.test(error.apiMessage ?? error.message)) return new UserError("paused", 503);
  if (error instanceof Anthropic.RateLimitError) return new UserError("paused", 503);
  return new UserError("failed", 502);
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

/** Counts and codes only. Never pass a CV, a profile, an email address, a token, an IP address, or an invite code. */
function log(fields: Record<string, string | number | boolean>): void {
  console.log(JSON.stringify(fields));
}

export default createApp({ makeClient, fetch: (input, init) => fetch(input, init) });
