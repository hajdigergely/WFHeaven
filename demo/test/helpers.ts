/** Test doubles: D1 on Node's built-in SQLite, a fake Claude client, Turnstile. */
import { readFileSync, readdirSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { deflateRawSync } from "node:zlib";
import type { ClaudeClient } from "../src/claude.ts";
import type { Env } from "../src/env.ts";
import { createApp } from "../src/index.ts";
import { hashCode } from "../src/invite-code.ts";

/** Enough of D1's API for the Worker: prepare, bind, first, run, all. */
export class FakeD1 {
  readonly db = new DatabaseSync(":memory:");
  constructor() {
    const dir = new URL("../migrations/", import.meta.url);
    for (const name of readdirSync(dir).sort()) this.db.exec(readFileSync(new URL(name, dir), "utf8"));
  }
  prepare(sql: string) {
    const db = this.db;
    // D1 uses ?1, ?2; node:sqlite accepts the same numbered parameters.
    let params: unknown[] = [];
    const statement = {
      bind(...values: unknown[]) {
        params = values;
        return statement;
      },
      async first() {
        const row = db.prepare(sql).get(...(params as never[]));
        return row === undefined ? null : { ...row };
      },
      async all() {
        return { results: db.prepare(sql).all(...(params as never[])) };
      },
      async run() {
        db.prepare(sql).run(...(params as never[]));
        return { success: true };
      },
    };
    return statement;
  }
  /** Every text value in every table, to check that no CV text was stored. */
  allText(): string {
    const tables = this.db.prepare("SELECT name FROM sqlite_master WHERE type = 'table'").all() as { name: string }[];
    return tables.map((t) => JSON.stringify(this.db.prepare(`SELECT * FROM ${t.name}`).all())).join("\n");
  }
}

export function makeEnv(overrides: Partial<Env> = {}): Env & { DB: FakeD1 } {
  return {
    DB: new FakeD1() as unknown as D1Database,
    ASSETS: { fetch: async () => new Response("static") } as unknown as Fetcher,
    INVITE_REQUIRED: "true",
    DEMO_OPEN: "true",
    CVS_PER_CODE: "3",
    CVS_PER_DAY: "30",
    CVS_PER_IP: "3",
    MAX_UPLOAD_BYTES: String(5 * 1024 * 1024),
    MOCK_CLAUDE: "false",
    TURNSTILE_SITE_KEY: "site-key",
    TURNSTILE_SECRET_KEY: "turnstile-secret",
    ANTHROPIC_API_KEY: "test-key",
    SIGNUP_EMAILS_PER_CODE: "3",
    MAX_TESTERS: "20",
    EMAIL_FROM: "WFHeaven <picks@wfheaven.app>",
    MOCK_EMAIL: "false",
    SITE_URL: "https://wfheaven.app",
    CHAT_MESSAGES_PER_PROFILE: "20",
    RESEND_API_KEY: "resend-test-key",
    UNSUBSCRIBE_KEY: "leave-test-key",
    ...overrides,
  } as Env & { DB: FakeD1 };
}

export async function addCode(env: Env, code: string, options: { max?: number; expires?: string } = {}) {
  const expires = options.expires ?? new Date(Date.now() + 86_400_000).toISOString();
  await env.DB.prepare("INSERT INTO invite_codes (code_hash, max_cvs, expires_at) VALUES (?1, ?2, ?3)")
    .bind(await hashCode(code), options.max ?? 3, expires)
    .run();
}

export const DRAFT = {
  headline: "Support content specialist",
  level: "Junior",
  profile: {
    target_titles: [{ phrase: "technical writer", weight: 9 }],
    skills: [{ phrase: "Confluence", weight: 4 }],
    languages: [{ phrase: "spanish", weight: 3 }],
    exclude_titles: ["engineer"],
    exclude_seniority: ["senior"],
    boost_levels: ["junior"],
    exclude_companies: [],
    experience_years: 2,
    experience_leeway: 1,
  },
  remarks: ["Your CV shows X but not Y."],
  questions: ["Which roles do you want next?"],
};

export interface FakeClaude {
  client: ClaudeClient;
  calls: Record<string, unknown>[];
}

/** A Claude client that records each request and answers with `answer`. */
export function fakeClaude(answer: unknown = DRAFT, extra: Record<string, unknown> = {}, error?: Error): FakeClaude {
  const calls: Record<string, unknown>[] = [];
  const client = {
    beta: {
      messages: {
        create: async (request: Record<string, unknown>) => {
          calls.push(request);
          if (error) throw error;
          return { stop_reason: "end_turn", content: [{ type: "text", text: JSON.stringify(answer) }], ...extra };
        },
      },
    },
  } as unknown as ClaudeClient;
  return { client, calls };
}

/** Turnstile's siteverify: passes for the token "good". */
export const turnstileFetch = (async (_url: string | URL | Request, init?: RequestInit) => {
  const token = (init?.body as FormData).get("response");
  return Response.json({ success: token === "good" });
}) as typeof fetch;

export interface SentEmail {
  headers: Record<string, string>;
  body: { from: string; to: string[]; reply_to: string; subject: string; html: string; text: string };
}

/** Turnstile and Resend together. Resend records each email and answers `resendStatus`. */
export function fakeServices(resendStatus = 200) {
  const emails: SentEmail[] = [];
  const fetchFn = (async (url: string | URL | Request, init?: RequestInit) => {
    if (String(url).startsWith("https://api.resend.com/")) {
      emails.push({ headers: init?.headers as Record<string, string>, body: JSON.parse(String(init?.body)) });
      return Response.json({ id: "email-1" }, { status: resendStatus });
    }
    return turnstileFetch(url, init);
  }) as typeof fetch;
  return { fetch: fetchFn, emails };
}

/** The confirmation token in an email's link, after the #. */
export const linkToken = (email: SentEmail) => /\/confirm#([0-9a-f]{64})/.exec(email.body.text)![1];

export interface Signup {
  invite?: string;
  email?: string;
  consent?: string;
  turnstile?: string;
  countries?: unknown;
  ai_training?: string;
  min_salary?: unknown;
  profile?: unknown;
  ip?: string;
}

export function signupRequest(signup: Signup = {}): Request {
  const { ip, ...fields } = signup;
  const body = {
    invite: "K7QM-2XRP-9TWD",
    email: "alex@example.com",
    consent: "yes",
    turnstile: "good",
    countries: ["Hungary", "Japan"],
    ai_training: "separate",
    min_salary: 40000,
    profile: DRAFT.profile,
    ...fields,
  };
  return post("/api/signup", body, ip);
}

export function post(path: string, body: unknown, ip = "203.0.113.7"): Request {
  return new Request(`https://wfheaven.app${path}`, {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "content-type": "application/json", "cf-connecting-ip": ip },
  });
}

export function app(claude: FakeClaude, fetchFn: typeof fetch = turnstileFetch) {
  return createApp({ makeClient: () => claude.client, fetch: fetchFn });
}

export interface Upload {
  invite?: string;
  consent?: string | null;
  token?: string;
  file?: File | null;
  ip?: string;
}

export const CV_TEXT = "Alex Example. Technical writer with two years of help center work. Unique-CV-marker-7731.";

export function draftRequest(upload: Upload = {}): Request {
  const form = new FormData();
  form.append("invite", upload.invite ?? "K7QM-2XRP-9TWD");
  if (upload.consent !== null) form.append("consent", upload.consent ?? "yes");
  form.append("cf-turnstile-response", upload.token ?? "good");
  const file = upload.file === undefined ? new File([CV_TEXT], "cv.txt", { type: "text/plain" }) : upload.file;
  if (file) form.append("cv", file);
  return new Request("https://wfheaven.app/api/draft", {
    method: "POST",
    body: form,
    headers: { "cf-connecting-ip": upload.ip ?? "203.0.113.7" },
  });
}

/** A minimal .docx: a zip archive with word/document.xml, deflated. */
export function makeDocx(paragraphs: string[]): Uint8Array<ArrayBuffer> {
  const xml =
    '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' +
    paragraphs.map((p) => `<w:p><w:r><w:t xml:space="preserve">${p}</w:t></w:r></w:p>`).join("") +
    "</w:body></w:document>";
  const name = Buffer.from("word/document.xml");
  const data = deflateRawSync(Buffer.from(xml));
  const size = Buffer.byteLength(xml);
  const local = Buffer.alloc(30);
  local.writeUInt32LE(0x04034b50, 0);
  local.writeUInt16LE(8, 8);
  local.writeUInt32LE(data.length, 18);
  local.writeUInt32LE(size, 22);
  local.writeUInt16LE(name.length, 26);
  const central = Buffer.alloc(46);
  central.writeUInt32LE(0x02014b50, 0);
  central.writeUInt16LE(8, 10);
  central.writeUInt32LE(data.length, 20);
  central.writeUInt32LE(size, 24);
  central.writeUInt16LE(name.length, 28);
  central.writeUInt32LE(0, 42);
  const centralOffset = local.length + name.length + data.length;
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(1, 8);
  end.writeUInt16LE(1, 10);
  end.writeUInt32LE(central.length + name.length, 12);
  end.writeUInt32LE(centralOffset, 16);
  return new Uint8Array(Buffer.concat([local, name, data, central, name, end]));
}
