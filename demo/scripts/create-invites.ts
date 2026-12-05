/**
 * Create invite codes for the demo and print one invite link per code.
 *
 *   npm run invite -- --local --count 2      # for the local preview
 *   npm run invite -- --remote --count 5     # for wfheaven.app
 *
 * Only the SHA-256 hash of each code goes into D1; the codes and links are
 * printed here once, so copy them now. Options: --days (30), --max (3 CVs
 * per code), --note (a label for you, never a tester's name), --base (the
 * site's address).
 */
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";
import { hashCode, newCode } from "../src/invite-code.ts";

export interface Options {
  target: "local" | "remote";
  count: number;
  days: number;
  max: number;
  note: string;
  base: string;
}

export function parseArgs(argv: string[]): Options {
  const value = (name: string) => {
    const i = argv.indexOf(name);
    return i >= 0 ? argv[i + 1] : undefined;
  };
  const local = argv.includes("--local");
  const remote = argv.includes("--remote");
  if (local === remote) throw new Error("Say where: --local (the preview) or --remote (wfheaven.app).");
  const number = (name: string, fallback: number, low: number, high: number) => {
    const n = Number(value(name) ?? fallback);
    if (!Number.isInteger(n) || n < low || n > high) throw new Error(`${name} must be a whole number from ${low} to ${high}.`);
    return n;
  };
  return {
    target: local ? "local" : "remote",
    count: number("--count", 1, 1, 50),
    days: number("--days", 30, 1, 180),
    max: number("--max", 3, 1, 10),
    note: (value("--note") ?? "").slice(0, 60),
    base: value("--base") ?? (local ? "http://localhost:8787" : "https://wfheaven.app"),
  };
}

/** The SQL that stores the codes' hashes, and the links to print. */
export async function plan(options: Options, now = new Date()) {
  const expires = new Date(now.getTime() + options.days * 86_400_000).toISOString();
  const quote = (s: string) => `'${s.replaceAll("'", "''")}'`;
  const codes = Array.from({ length: options.count }, () => newCode());
  const rows = await Promise.all(
    codes.map(async (code) => `(${quote(await hashCode(code))}, ${quote(options.note)}, ${options.max}, ${quote(expires)})`),
  );
  return {
    sql: `INSERT INTO invite_codes (code_hash, note, max_cvs, expires_at) VALUES ${rows.join(", ")};`,
    links: codes.map((code) => `${options.base.replace(/\/$/, "")}/?invite=${code}`),
    expires,
  };
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  const { sql, links, expires } = await plan(options);
  execFileSync("npx", ["wrangler", "d1", "execute", "DB", `--${options.target}`, "--command", sql], {
    stdio: ["ignore", "ignore", "inherit"],
  });
  console.log(`Created ${links.length} invite link(s), ${options.max} CVs each, valid until ${expires.slice(0, 10)}:\n`);
  for (const link of links) console.log(link);
  console.log("\nOnly the codes' hashes are stored. Copy the links now; they can't be shown again.");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error: Error) => {
    console.error(error.message);
    process.exit(1);
  });
}
