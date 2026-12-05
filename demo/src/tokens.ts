/**
 * Tokens for the links in emails (ADR 0013).
 *
 * - The confirmation link and the "Send it again" button carry a random
 *   token. Only its SHA-256 hash is stored, so a copy of the database can't
 *   confirm anyone.
 * - The unsubscribe link carries the tester's ID and an HMAC of it, made with
 *   UNSUBSCRIBE_KEY. Nothing is stored for it, so the daily run can build the
 *   link for every email, and a link in an old email keeps working. The
 *   Python side, daily/daily_run.py, makes the same signature.
 */
import { hex } from "./invite-code.ts";

/** 32 random bytes, as 64 hex characters. */
export function randomToken(): string {
  return hex(crypto.getRandomValues(new Uint8Array(32)).buffer as ArrayBuffer);
}

/** A tester's ID: 16 random bytes, as 32 hex characters. */
export function randomId(): string {
  return hex(crypto.getRandomValues(new Uint8Array(16)).buffer as ArrayBuffer);
}

export async function sha256(value: string): Promise<string> {
  return hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value)));
}

export async function hmacHex(key: string, value: string): Promise<string> {
  const cryptoKey = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(key),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  return hex(await crypto.subtle.sign("HMAC", cryptoKey, new TextEncoder().encode(value)));
}

/** The unsubscribe token for a tester: `ID.SIGNATURE`. */
export async function leaveToken(key: string, testerId: string): Promise<string> {
  return `${testerId}.${await leaveSignature(key, testerId)}`;
}

async function leaveSignature(key: string, testerId: string): Promise<string> {
  return (await hmacHex(key, `leave:${testerId}`)).slice(0, 32);
}

/** The tester's ID if the token's signature is right, or null. */
export async function checkLeaveToken(key: string, token: string): Promise<string | null> {
  const match = /^([0-9a-f]{32})\.([0-9a-f]{32})$/.exec(token);
  if (!match) return null;
  const expected = await leaveSignature(key, match[1]);
  // Compare every character, so the time taken doesn't hint at a match.
  let difference = 0;
  for (let i = 0; i < expected.length; i++) difference |= expected.charCodeAt(i) ^ match[2].charCodeAt(i);
  return difference === 0 ? match[1] : null;
}
