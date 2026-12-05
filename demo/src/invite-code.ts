/**
 * Invite codes: how they're made, written, and hashed. Shared by the Worker
 * and scripts/create-invites.ts, so both always agree on the hash.
 */

// No 0/O, 1/I/L, so a code read aloud or typed can't be confused.
const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
export const CODE_LENGTH = 12;

/** A new random code, written as three groups of four, e.g. `K7QM-2XRP-9TWD`. */
export function newCode(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(CODE_LENGTH));
  // 256 isn't a multiple of 31, so reject the top values to stay uniform.
  const limit = 256 - (256 % ALPHABET.length);
  let raw = "";
  for (const byte of bytes) if (byte < limit) raw += ALPHABET[byte % ALPHABET.length];
  if (raw.length < CODE_LENGTH) return newCode();
  return raw.match(/.{4}/g)!.join("-");
}

/** The code without dashes, spaces, or case, as it's hashed. */
export function normalizeCode(code: string): string {
  return code.toUpperCase().replace(/[^A-Z0-9]/g, "");
}

/** The SHA-256 hash of the normalized code, in hex. Only the hash is stored. */
export async function hashCode(code: string): Promise<string> {
  const data = new TextEncoder().encode(normalizeCode(code));
  return hex(await crypto.subtle.digest("SHA-256", data));
}

export function hex(buffer: ArrayBuffer): string {
  return [...new Uint8Array(buffer)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
