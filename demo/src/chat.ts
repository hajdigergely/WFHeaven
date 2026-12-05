/**
 * The follow-up chat on the feedback screen (Phase 3, ADR 0014).
 *
 * The conversation lives only in the visitor's browser. Each message sends
 * the current draft, Claude's questions, the conversation so far, and the new
 * message; Claude answers with the updated profile. The CV is never sent
 * again. The Worker stores only a message counter per draft, under the
 * SHA-256 hash of a random chat token that /api/draft hands out, and deletes
 * it after a day. The updated profile is stored only if the tester signs up.
 */
import type Anthropic from "@anthropic-ai/sdk";
import prompt from "../../profiler/chat_prompt.json";
import { type ClaudeClient, cleanDraft, type Draft, type Weighted } from "./claude.ts";
import { type Env, intSetting, UserError } from "./env.ts";
import { randomToken, sha256 } from "./tokens.ts";

export const MAX_MESSAGE = 500;
const MAX_TURNS = 40;
const MAX_TURN_TEXT = 1000;
const CHAT_HOURS = 24;

export type Turn = { role: "assistant" | "user" | "undo"; text: string };

export interface ChatRequest {
  chat: string;
  draft: Draft;
  history: Turn[];
  message: string;
}

export interface ChatAnswer {
  draft: Draft;
  reply: string;
  next_question: string;
  quick_replies: string[];
  changes: string[];
}

const now = () => new Date().toISOString();

// ------------------------------------------------------------------ counter

/** A new chat for a draft that was just made. Returns the token for the browser. */
export async function startChat(env: Env): Promise<string> {
  await env.DB.prepare("DELETE FROM chats WHERE expires_at <= ?1").bind(now()).run();
  const token = randomToken();
  const expires = new Date(Date.now() + CHAT_HOURS * 3_600_000).toISOString();
  await env.DB.prepare("INSERT INTO chats (token_hash, expires_at) VALUES (?1, ?2)")
    .bind(await sha256(token), expires)
    .run();
  return token;
}

/**
 * Count one message before Claude is called, in one statement that fails at
 * the limit, so two messages at once can't pass it. `release` gives it back
 * if the call fails before Claude answers.
 */
export async function reserveMessage(env: Env, token: string): Promise<{ release: () => Promise<void> }> {
  const limit = intSetting(env.CHAT_MESSAGES_PER_PROFILE, 20);
  const hash = await sha256(token);
  const row = await env.DB.prepare(
    `UPDATE chats SET messages = messages + 1
     WHERE token_hash = ?1 AND messages < ?2 AND expires_at > ?3
     RETURNING messages`,
  )
    .bind(hash, limit, now())
    .first();
  if (row === null) {
    const live = await env.DB.prepare("SELECT 1 FROM chats WHERE token_hash = ?1 AND expires_at > ?2").bind(hash, now()).first();
    throw live ? new UserError("chat_limit", 429) : new UserError("chat_expired", 410);
  }
  return {
    release: async () => {
      await env.DB.prepare("UPDATE chats SET messages = messages - 1 WHERE token_hash = ?1 AND messages > 0").bind(hash).run();
    },
  };
}

// ------------------------------------------------------------------ request

/** Check the browser's request. Anything unexpected is refused before Claude is called. */
export function readChatRequest(body: unknown): ChatRequest {
  const b = (body ?? {}) as Record<string, unknown>;
  const chat = typeof b.chat === "string" && /^[0-9a-f]{64}$/.test(b.chat) ? b.chat : "";
  const message = typeof b.message === "string" ? b.message.trim() : "";
  if (!chat) throw new UserError("chat_expired", 410);
  if (!message || message.length > MAX_MESSAGE) throw new UserError("chat_input", 400);
  let draft: Draft;
  try {
    draft = cleanDraft(b.draft);
  } catch {
    throw new UserError("chat_input", 400);
  }
  if (!draft.profile.target_titles.length) throw new UserError("chat_input", 400);
  const history = (Array.isArray(b.history) ? b.history : [])
    .filter((t): t is Turn => t && ["assistant", "user", "undo"].includes(t.role) && typeof t.text === "string")
    .map((t) => ({ role: t.role, text: t.text.slice(0, MAX_TURN_TEXT) }))
    .slice(-MAX_TURNS);
  return { chat, draft, history, message };
}

// ------------------------------------------------------------------ Claude

/** One request: the profile, the questions, the conversation, and the new message, as data. */
export function chatContent(request: ChatRequest): string {
  const { draft, history, message } = request;
  const profile = {
    target_titles: draft.profile.target_titles,
    skills: draft.profile.skills,
    languages: draft.profile.languages,
    exclude_titles: draft.profile.exclude_titles,
    exclude_seniority: draft.profile.exclude_seniority,
    experience_years: draft.profile.experience_years,
  };
  const turns = history.map((t) =>
    t.role === "undo"
      ? "(The person pressed Undo on your last change, so the profile is back to how it was before it.)"
      : `${t.role === "user" ? "Person" : "You"}: ${t.text}`,
  );
  return [
    `<profile>\n${JSON.stringify(profile, null, 1)}\n</profile>`,
    `<open_questions>\n${draft.questions.map((q, i) => `${i + 1}. ${q}`).join("\n")}\n</open_questions>`,
    `<conversation>\n${turns.join("\n") || "(none yet: you asked question 1)"}\n</conversation>`,
    `<new_message>\n${message}\n</new_message>`,
  ].join("\n\n");
}

export async function askClaude(client: ClaudeClient, request: ChatRequest): Promise<ChatAnswer> {
  const response = await client.beta.messages.create({
    model: prompt.model,
    max_tokens: prompt.max_tokens,
    system: prompt.system,
    messages: [{ role: "user", content: chatContent(request) }],
    output_config: {
      effort: prompt.effort as "low",
      format: { type: "json_schema", schema: prompt.schema },
    },
  } as Anthropic.Beta.MessageCreateParamsNonStreaming);
  if (response.stop_reason === "refusal") throw new UserError("chat_refusal", 422);
  if (response.stop_reason === "max_tokens") throw new UserError("failed", 502);
  const text = response.content.find((block) => block.type === "text");
  if (!text || text.type !== "text") throw new UserError("failed", 502);
  try {
    return applyAnswer(request.draft, JSON.parse(text.text));
  } catch {
    throw new UserError("failed", 502);
  }
}

/** A canned answer for the local preview (MOCK_CLAUDE), after a short pause. */
export async function mockAnswer(request: ChatRequest): Promise<ChatAnswer> {
  await new Promise((resolve) => setTimeout(resolve, 600));
  const p = structuredClone(request.draft.profile);
  const skill = /add (.+?) to my skills/i.exec(request.message);
  if (skill) p.skills.push({ phrase: skill[1], weight: 3 });
  else if (p.target_titles.length > 1) p.target_titles[p.target_titles.length - 1].weight = 2;
  const asked = request.history.filter((t) => t.role === "user").length + 1;
  const next = request.draft.questions[asked] ?? "";
  return applyAnswer(request.draft, {
    reply: "Local preview: Claude wasn't called. I changed one thing so you can see the note.",
    profile: p,
    next_question: next ? `Next: ${next}` : "",
    quick_replies: next ? ["Yes", "No"] : [],
  });
}

// ------------------------------------------------------------------ answer

/**
 * Merge Claude's answer into the draft. Only the fields the sheet shows can
 * change; the rest stay as they were. The result goes through the same
 * cleaning as the first draft.
 */
export function applyAnswer(before: Draft, raw: unknown): ChatAnswer {
  const a = raw as Record<string, unknown>;
  if (!a || typeof a !== "object" || !a.profile || typeof a.profile !== "object") throw new Error("not an answer");
  const edit = a.profile as Partial<Draft["profile"]>;
  const draft = cleanDraft({
    ...before,
    profile: {
      ...before.profile,
      target_titles: edit.target_titles ?? before.profile.target_titles,
      skills: edit.skills ?? before.profile.skills,
      languages: edit.languages ?? before.profile.languages,
      exclude_titles: edit.exclude_titles ?? before.profile.exclude_titles,
      exclude_seniority: edit.exclude_seniority ?? before.profile.exclude_seniority,
      experience_years: edit.experience_years ?? before.profile.experience_years,
    },
  });
  // A word that's in a target title would stop that title from ever matching.
  const titles = draft.profile.target_titles.map((t) => t.phrase.toLowerCase());
  const keep = (word: string) => !titles.some((title) => title.includes(word.toLowerCase()));
  draft.profile.exclude_titles = draft.profile.exclude_titles.filter(keep);
  draft.profile.exclude_seniority = draft.profile.exclude_seniority.filter(keep);

  const text = (value: unknown, max: number) => (typeof value === "string" ? value.trim().slice(0, max) : "");
  const next = text(a.next_question, 300);
  const replies = next && Array.isArray(a.quick_replies) ? a.quick_replies : [];
  return {
    draft,
    reply: text(a.reply, 600),
    next_question: next,
    quick_replies: replies.map((r) => text(r, 40)).filter(Boolean).slice(0, 3),
    changes: describeChanges(before.profile, draft.profile),
  };
}

const capitalize = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);

/** The "Sheet updated" lines, in the words the sheet uses. */
export function describeChanges(before: Draft["profile"], after: Draft["profile"]): string[] {
  const changes: string[] = [];
  const weighted = (old: Weighted[], now: Weighted[], label: (phrase: string) => string) => {
    const key = (w: Weighted) => w.phrase.toLowerCase();
    const was = new Map(old.map((w) => [key(w), w]));
    const is = new Map(now.map((w) => [key(w), w]));
    for (const w of now) {
      const prior = was.get(key(w));
      if (!prior) changes.push(`${label(w.phrase)} added, strength ${w.weight}`);
      else if (prior.weight !== w.weight) changes.push(`${label(w.phrase)}, strength ${prior.weight} → ${w.weight}`);
    }
    for (const w of old) if (!is.has(key(w))) changes.push(`${label(w.phrase)} removed`);
  };
  weighted(before.target_titles, after.target_titles, capitalize);
  weighted(before.skills, after.skills, (phrase) => phrase);
  weighted(before.languages, after.languages, capitalize);

  const words = (old: string[], now: string[]) => {
    const lower = (list: string[]) => new Set(list.map((w) => w.toLowerCase()));
    const was = lower(old);
    const is = lower(now);
    for (const w of now) if (!was.has(w.toLowerCase())) changes.push(`Never show me: ${w} added`);
    for (const w of old) if (!is.has(w.toLowerCase())) changes.push(`Never show me: ${w} removed`);
  };
  words([...before.exclude_seniority, ...before.exclude_titles], [...after.exclude_seniority, ...after.exclude_titles]);

  if (before.experience_years !== after.experience_years) {
    changes.push(`Experience, ${before.experience_years} → ${after.experience_years} years`);
  }
  return changes;
}
