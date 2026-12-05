/**
 * Who may upload a CV, and how many. This is the only place that reads
 * INVITE_REQUIRED (ADR 0011):
 *
 * - "true" (the demo): a valid invite code is needed. Each code allows
 *   CVS_PER_CODE CVs and expires; nothing about the visitor is stored.
 * - "false" (a public site): no code. Each visitor allows CVS_PER_IP CVs a
 *   day, counted by an HMAC of the IP address with the IP_HASH_KEY secret.
 *   A per-email limit joins it when sign-up exists (Phase 2).
 *
 * In both modes, CVS_PER_DAY caps all uploads together.
 *
 * Sign-up (Phase 2) follows the same switch: with a code, only a code that
 * has drafted a profile may sign up, and each code allows
 * SIGNUP_EMAILS_PER_CODE confirmation emails. Without codes, each visitor
 * allows that many a day, counted like the uploads.
 */
import { type Env, intSetting } from "./env.ts";
import { hashCode, hex } from "./invite-code.ts";

export type AccessMode = "invite" | "public";
export type Refusal = "invite" | "daily" | "ip" | "config";
export type SignupRefusal = "invite" | "signups" | "config";
export type EmailReservation = { ok: true; release: () => Promise<void> } | { ok: false; reason: SignupRefusal };
export type Reservation = { ok: true; release: () => Promise<void> } | { ok: false; reason: Refusal };

/** Anything but an explicit "false" keeps the invite check on. */
export function accessMode(env: Env): AccessMode {
  return env.INVITE_REQUIRED === "false" ? "public" : "invite";
}

const today = () => new Date().toISOString().slice(0, 10);
const now = () => new Date().toISOString();

/** Whether the start page should show the upload card. Reads only. */
export async function mayUpload(env: Env, invite: string): Promise<boolean> {
  if (accessMode(env) === "public") return Boolean(env.IP_HASH_KEY);
  if (!invite) return false;
  const row = await env.DB.prepare(
    "SELECT 1 FROM invite_codes WHERE code_hash = ?1 AND used_cvs < MIN(max_cvs, ?2) AND expires_at > ?3",
  )
    .bind(await hashCode(invite), intSetting(env.CVS_PER_CODE, 3), now())
    .first();
  return row !== null;
}

/**
 * Count one upload before Claude is called. Each counter goes up in one
 * statement that fails at its limit, so two uploads at once can't pass it.
 * `release` gives the upload back if the call to Claude fails.
 */
export async function reserveUpload(env: Env, invite: string, ip: string): Promise<Reservation> {
  const mode = accessMode(env);
  if (mode === "public" && !env.IP_HASH_KEY) return { ok: false, reason: "config" };

  const day = today();
  const daily = await env.DB.prepare(
    `INSERT INTO daily_usage (day, cvs) VALUES (?1, 1)
     ON CONFLICT(day) DO UPDATE SET cvs = cvs + 1 WHERE cvs < ?2
     RETURNING cvs`,
  )
    .bind(day, intSetting(env.CVS_PER_DAY, 30))
    .first();
  if (daily === null || (daily.cvs as number) > intSetting(env.CVS_PER_DAY, 30)) {
    if (daily !== null) await undoDaily(env, day);
    return { ok: false, reason: "daily" };
  }

  if (mode === "invite") {
    const codeHash = await hashCode(invite);
    const used = invite
      ? await env.DB.prepare(
          `UPDATE invite_codes SET used_cvs = used_cvs + 1
           WHERE code_hash = ?1 AND used_cvs < MIN(max_cvs, ?2) AND expires_at > ?3
           RETURNING used_cvs`,
        )
          .bind(codeHash, intSetting(env.CVS_PER_CODE, 3), now())
          .first()
      : null;
    if (used === null) {
      await undoDaily(env, day);
      return { ok: false, reason: "invite" };
    }
    return {
      ok: true,
      release: async () => {
        await undoDaily(env, day);
        await env.DB.prepare("UPDATE invite_codes SET used_cvs = used_cvs - 1 WHERE code_hash = ?1 AND used_cvs > 0")
          .bind(codeHash)
          .run();
      },
    };
  }

  const ipHash = await hmac(env.IP_HASH_KEY!, ip);
  await env.DB.prepare("DELETE FROM ip_usage WHERE day < ?1").bind(day).run();
  const perIp = await env.DB.prepare(
    `INSERT INTO ip_usage (ip_hash, day, cvs) VALUES (?1, ?2, 1)
     ON CONFLICT(ip_hash, day) DO UPDATE SET cvs = cvs + 1 WHERE cvs < ?3
     RETURNING cvs`,
  )
    .bind(ipHash, day, intSetting(env.CVS_PER_IP, 3))
    .first();
  if (perIp === null) {
    await undoDaily(env, day);
    return { ok: false, reason: "ip" };
  }
  return {
    ok: true,
    release: async () => {
      await undoDaily(env, day);
      await env.DB.prepare("UPDATE ip_usage SET cvs = cvs - 1 WHERE ip_hash = ?1 AND day = ?2 AND cvs > 0")
        .bind(ipHash, day)
        .run();
    },
  };
}

/**
 * Count one confirmation email before it's sent. `inviteHash` is the hash of
 * the tester's invite code, or "" in public mode. `release` gives it back if
 * Resend fails.
 */
export async function reserveConfirmationEmail(env: Env, inviteHash: string, ip: string): Promise<EmailReservation> {
  const limit = intSetting(env.SIGNUP_EMAILS_PER_CODE, 3);
  if (accessMode(env) === "invite") {
    // used_cvs > 0: the code has drafted a profile, so this sign-up follows one.
    const row = inviteHash
      ? await env.DB.prepare(
          `UPDATE invite_codes SET signup_emails = signup_emails + 1
           WHERE code_hash = ?1 AND used_cvs > 0 AND signup_emails < ?2 AND expires_at > ?3
           RETURNING signup_emails`,
        )
          .bind(inviteHash, limit, now())
          .first()
      : null;
    if (row !== null) {
      return {
        ok: true,
        release: async () => {
          await env.DB.prepare(
            "UPDATE invite_codes SET signup_emails = signup_emails - 1 WHERE code_hash = ?1 AND signup_emails > 0",
          )
            .bind(inviteHash)
            .run();
        },
      };
    }
    // Tell a used-up code apart from an unknown one only for a code that exists.
    const known = inviteHash
      ? await env.DB.prepare("SELECT 1 FROM invite_codes WHERE code_hash = ?1 AND used_cvs > 0 AND expires_at > ?2")
          .bind(inviteHash, now())
          .first()
      : null;
    return { ok: false, reason: known ? "signups" : "invite" };
  }

  if (!env.IP_HASH_KEY) return { ok: false, reason: "config" };
  const day = today();
  const ipHash = await hmac(env.IP_HASH_KEY, ip);
  await env.DB.prepare("DELETE FROM ip_usage WHERE day < ?1").bind(day).run();
  const row = await env.DB.prepare(
    `INSERT INTO ip_usage (ip_hash, day, cvs, signups) VALUES (?1, ?2, 0, 1)
     ON CONFLICT(ip_hash, day) DO UPDATE SET signups = signups + 1 WHERE signups < ?3
     RETURNING signups`,
  )
    .bind(ipHash, day, limit)
    .first();
  if (row === null) return { ok: false, reason: "signups" };
  return {
    ok: true,
    release: async () => {
      await env.DB.prepare("UPDATE ip_usage SET signups = signups - 1 WHERE ip_hash = ?1 AND day = ?2 AND signups > 0")
        .bind(ipHash, day)
        .run();
    },
  };
}

async function undoDaily(env: Env, day: string): Promise<void> {
  await env.DB.prepare("UPDATE daily_usage SET cvs = cvs - 1 WHERE day = ?1 AND cvs > 0").bind(day).run();
}

async function hmac(key: string, value: string): Promise<string> {
  const cryptoKey = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(key),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  return hex(await crypto.subtle.sign("HMAC", cryptoKey, new TextEncoder().encode(value)));
}
