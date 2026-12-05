/**
 * Phase 2: sign-up with double opt-in, and unsubscribing (ADR 0012, ADR 0013).
 *
 * - POST /api/signup   profile, countries, email, consent: saves a pending
 *                      tester and sends the confirmation email
 * - POST /api/resend   the "Send it again" link on the inbox page
 * - POST /api/confirm  the button on /confirm: makes the tester active
 * - POST /api/leave    the /leave page, and POST /leave, the one-click
 *                      unsubscribe that mail apps use: deletes the tester
 *
 * Every answer about an address is the same whether or not it's already
 * signed up, so the form can't be used to find out who is.
 */
import countries from "../public/countries.json";
import { reserveConfirmationEmail } from "./access.ts";
import { cleanDraft } from "./claude.ts";
import { confirmationEmail, sendEmail } from "./email.ts";
import { type Env, intSetting, UserError } from "./env.ts";
import { hashCode } from "./invite-code.ts";
import { checkLeaveToken, randomId, randomToken, sha256 } from "./tokens.ts";
import { verifyTurnstile } from "./turnstile.ts";

/** The consent text's version, as ADR 0012 lists it. A new wording gets a new version. */
export const SIGNUP_CONSENT = "signup-1";
export const AI_TRAINING = ["separate", "mixed", "hide"] as const;
const COUNTRIES = new Set<string>(countries);
const CONFIRM_HOURS = 24;
const PENDING_DAYS = 7;
const MAX_COUNTRIES = 10;

export interface SignupDeps {
  fetch: typeof fetch;
}

/** The profile as the daily run's ranker reads it (ranker/rank_jobs.py, profile_from_dict). */
export type RankerProfile = Record<string, unknown>;

/** Turn the draft and the sign-up choices into a ranker profile. Throws UserError("profile") if it's unusable. */
export function rankerProfile(body: Record<string, unknown>): RankerProfile {
  let draft;
  try {
    draft = cleanDraft({ profile: body.profile });
  } catch {
    throw new UserError("profile", 400);
  }
  const p = draft.profile;
  const weights = (items: { phrase: string; weight: number }[]) =>
    Object.fromEntries(items.map((i) => [i.phrase.toLowerCase().slice(0, 60), i.weight]));
  const lower = (items: string[]) => items.map((s) => s.toLowerCase().slice(0, 60));
  if (p.target_titles.length === 0) throw new UserError("profile", 400);

  const where = Array.isArray(body.countries) ? body.countries : [];
  const picked = [...new Set(where.filter((c): c is string => typeof c === "string" && COUNTRIES.has(c)))];
  if (picked.length === 0 || picked.length !== where.length || picked.length > MAX_COUNTRIES) {
    throw new UserError("countries", 400);
  }
  const ai = body.ai_training;
  if (typeof ai !== "string" || !(AI_TRAINING as readonly string[]).includes(ai)) throw new UserError("ai_training", 400);
  const salary = body.min_salary === "" || body.min_salary === undefined || body.min_salary === null ? 0 : Number(body.min_salary);
  if (!Number.isInteger(salary) || salary < 0 || salary > 10_000_000) throw new UserError("salary", 400);

  return {
    target_titles: weights(p.target_titles),
    skills: weights(p.skills),
    languages: weights(p.languages),
    exclude_titles: lower(p.exclude_titles),
    exclude_seniority: lower(p.exclude_seniority),
    boost_levels: lower(p.boost_levels),
    exclude_companies: lower(p.exclude_companies),
    experience_years: p.experience_years,
    experience_leeway: p.experience_leeway,
    min_salary_usd_per_year: salary,
    can_work_from: picked,
    ai_training: ai,
  };
}

/** A plain check that catches typos; the confirmation email proves the address. */
export function normalizeEmail(value: unknown): string {
  const email = typeof value === "string" ? value.trim().toLowerCase() : "";
  if (email.length > 254 || !/^[^\s@<>(),;:"[\]]+@[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(email)) {
    throw new UserError("email", 400);
  }
  return email;
}

const isoAfter = (ms: number) => new Date(Date.now() + ms).toISOString();

export async function signup(request: Request, env: Env, deps: SignupDeps, ip: string): Promise<{ resend: string }> {
  const body = (await request.json().catch(() => null)) as Record<string, unknown> | null;
  if (!body || typeof body !== "object") throw new UserError("failed", 400);
  if (body.consent !== "yes") throw new UserError("consent", 400);
  if (!(await verifyTurnstile(env.TURNSTILE_SECRET_KEY!, String(body.turnstile ?? ""), ip, deps.fetch))) {
    throw new UserError("bot", 403);
  }
  const profile = rankerProfile(body);
  const email = normalizeEmail(body.email);
  const inviteHash = typeof body.invite === "string" && body.invite ? await hashCode(body.invite.slice(0, 64)) : "";

  // Unconfirmed sign-ups are deleted after 7 days (ADR 0012).
  await env.DB.prepare("DELETE FROM testers WHERE status = 'pending' AND created_at < ?1")
    .bind(isoAfter(-PENDING_DAYS * 86_400_000))
    .run();

  const existing = await env.DB.prepare("SELECT status FROM testers WHERE email = ?1").bind(email).first();
  if (existing?.status === "active") {
    // Already getting picks: send nothing, and answer as if it worked.
    return { resend: randomToken() };
  }
  if (!existing) {
    const count = await env.DB.prepare("SELECT COUNT(*) AS n FROM testers").first();
    if (Number(count?.n ?? 0) >= intSetting(env.MAX_TESTERS, 20)) throw new UserError("full", 503);
  }

  const reservation = await reserveConfirmationEmail(env, inviteHash, ip);
  if (!reservation.ok) {
    throw reservation.reason === "config" ? new UserError("paused", 503) : new UserError(reservation.reason, reservation.reason === "invite" ? 403 : 429);
  }

  const token = randomToken();
  const resend = randomToken();
  const now = new Date().toISOString();
  // A pending row for the same address is replaced: the newest sign-up wins.
  await env.DB.prepare(
    `INSERT INTO testers (id, email, status, profile, consent_version, consented_at, created_at,
                          confirm_hash, confirm_expires_at, resend_hash, invite_hash)
     VALUES (?1, ?2, 'pending', ?3, ?4, ?5, ?5, ?6, ?7, ?8, ?9)
     ON CONFLICT(email) DO UPDATE SET
       profile = excluded.profile, consent_version = excluded.consent_version,
       consented_at = excluded.consented_at, created_at = excluded.created_at,
       confirm_hash = excluded.confirm_hash, confirm_expires_at = excluded.confirm_expires_at,
       resend_hash = excluded.resend_hash, invite_hash = excluded.invite_hash
     WHERE testers.status = 'pending'`,
  )
    .bind(
      randomId(),
      email,
      JSON.stringify(profile),
      SIGNUP_CONSENT,
      now,
      await sha256(token),
      isoAfter(CONFIRM_HOURS * 3_600_000),
      await sha256(resend),
      inviteHash,
    )
    .run();

  try {
    await sendEmail(env, deps.fetch, { to: email, ...confirmationEmail(env.SITE_URL, token) });
  } catch {
    await reservation.release();
    throw new UserError("email_failed", 502);
  }
  return { resend };
}

/** "Send it again": a new confirmation link, counted against the same code. */
export async function resendConfirmation(request: Request, env: Env, deps: SignupDeps, ip: string): Promise<void> {
  const body = (await request.json().catch(() => ({}))) as { resend?: unknown };
  const resend = typeof body.resend === "string" ? body.resend.slice(0, 128) : "";
  const row = resend
    ? await env.DB.prepare("SELECT id, email, invite_hash FROM testers WHERE resend_hash = ?1 AND status = 'pending'")
        .bind(await sha256(resend))
        .first()
    : null;
  // An unknown token gets the same answer, and no email.
  if (!row) return;

  const reservation = await reserveConfirmationEmail(env, String(row.invite_hash ?? ""), ip);
  if (!reservation.ok) {
    throw reservation.reason === "config" ? new UserError("paused", 503) : new UserError("signups", 429);
  }
  const token = randomToken();
  await env.DB.prepare("UPDATE testers SET confirm_hash = ?1, confirm_expires_at = ?2 WHERE id = ?3")
    .bind(await sha256(token), isoAfter(CONFIRM_HOURS * 3_600_000), row.id)
    .run();
  try {
    await sendEmail(env, deps.fetch, { to: String(row.email), ...confirmationEmail(env.SITE_URL, token) });
  } catch {
    await reservation.release();
    throw new UserError("email_failed", 502);
  }
}

/** The confirmation button. Clears every token, so the link works once. */
export async function confirm(request: Request, env: Env): Promise<void> {
  const body = (await request.json().catch(() => ({}))) as { token?: unknown };
  const token = typeof body.token === "string" ? body.token.slice(0, 128) : "";
  const row = token
    ? await env.DB.prepare(
        `UPDATE testers SET status = 'active', confirmed_at = ?2,
           confirm_hash = NULL, confirm_expires_at = NULL, resend_hash = NULL, invite_hash = NULL
         WHERE confirm_hash = ?1 AND status = 'pending' AND confirm_expires_at > ?2
         RETURNING id`,
      )
        .bind(await sha256(token), new Date().toISOString())
        .first()
    : null;
  if (!row) throw new UserError("expired", 410);
}

/** Unsubscribe and delete: the tester's row and their sent-job hashes. */
export async function leave(env: Env, token: string): Promise<void> {
  const id = env.UNSUBSCRIBE_KEY ? await checkLeaveToken(env.UNSUBSCRIBE_KEY, token) : null;
  if (!id) throw new UserError("link", 400);
  await env.DB.prepare("DELETE FROM sent_jobs WHERE tester_id = ?1").bind(id).run();
  await env.DB.prepare("DELETE FROM testers WHERE id = ?1").bind(id).run();
}
