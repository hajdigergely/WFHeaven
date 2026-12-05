/**
 * One call to Claude per CV, with the same prompt, schema, and model as the
 * prototype: both read profiler/prompt.json (ADR 0010, ADR 0011).
 */
import Anthropic from "@anthropic-ai/sdk";
import prompt from "../../profiler/prompt.json";
import type { CvContent } from "./cv.ts";
import { UserError } from "./env.ts";
import mockDraft from "./mock-draft.json";

export interface Weighted {
  phrase: string;
  weight: number;
}

export interface Draft {
  headline: string;
  level: string;
  profile: {
    target_titles: Weighted[];
    skills: Weighted[];
    languages: Weighted[];
    exclude_titles: string[];
    exclude_seniority: string[];
    boost_levels: string[];
    exclude_companies: string[];
    experience_years: number;
    experience_leeway: number;
  };
  remarks: string[];
  questions: string[];
}

/** The part of the SDK client this module uses, so tests can pass a fake. */
export type ClaudeClient = { beta: { messages: Pick<Anthropic["beta"]["messages"], "create"> } };

export function makeClient(apiKey: string): ClaudeClient {
  // One retry; the visitor is waiting, so give up after 2 minutes.
  return new Anthropic({ apiKey, maxRetries: 1, timeout: 120_000 });
}

export async function draftProfile(client: ClaudeClient, cv: CvContent): Promise<Draft> {
  const response = await client.beta.messages.create({
    model: prompt.model,
    max_tokens: prompt.max_tokens,
    system: prompt.system,
    messages: [{ role: "user", content: [cv, { type: "text", text: prompt.instruction }] }],
    output_config: {
      effort: prompt.effort as "high",
      format: { type: "json_schema", schema: prompt.schema },
    },
    // If the model declines, the API retries on another model in the same call.
    betas: [prompt.fallback_beta as Anthropic.Beta.AnthropicBeta],
    fallbacks: "default",
  });
  if (response.stop_reason === "refusal") throw new UserError("refusal", 422);
  if (response.stop_reason === "max_tokens") throw new UserError("failed", 502);
  const text = response.content.find((block) => block.type === "text");
  if (!text || text.type !== "text") throw new UserError("failed", 502);
  try {
    return cleanDraft(JSON.parse(text.text));
  } catch {
    throw new UserError("failed", 502);
  }
}

/** A fictional draft for the local preview, after a short pause. */
export async function mockDraftProfile(): Promise<Draft> {
  await new Promise((resolve) => setTimeout(resolve, 1500));
  return cleanDraft(structuredClone(mockDraft));
}

/** The draft with only the expected fields, trimmed, and weights in range. */
export function cleanDraft(raw: unknown): Draft {
  const d = raw as Draft;
  if (!d || typeof d !== "object" || !d.profile) throw new Error("not a draft");
  const words = (items: unknown, max = 20) =>
    (Array.isArray(items) ? items : [])
      .filter((s): s is string => typeof s === "string" && s.trim() !== "")
      .map((s) => s.trim())
      .slice(0, max);
  const weighted = (items: unknown, low: number, high: number) =>
    (Array.isArray(items) ? items : [])
      .filter((i): i is Weighted => i && typeof i.phrase === "string" && i.phrase.trim() !== "")
      .map((i) => ({
        phrase: i.phrase.trim(),
        weight: Math.min(high, Math.max(low, Math.round(Number(i.weight) || low))),
      }))
      .slice(0, 20);
  const p = d.profile;
  const years = (n: unknown, max: number) => Math.min(max, Math.max(0, Math.round(Number(n) || 0)));
  return {
    headline: typeof d.headline === "string" ? d.headline.trim().slice(0, 60) : "",
    level: typeof d.level === "string" ? d.level.trim().slice(0, 30) : "",
    profile: {
      target_titles: weighted(p.target_titles, 1, 10),
      skills: weighted(p.skills, 1, 5),
      languages: weighted(p.languages, 1, 5),
      exclude_titles: words(p.exclude_titles),
      exclude_seniority: words(p.exclude_seniority),
      boost_levels: words(p.boost_levels),
      exclude_companies: words(p.exclude_companies),
      experience_years: years(p.experience_years, 60),
      experience_leeway: years(p.experience_leeway, 5),
    },
    remarks: words(d.remarks, 8),
    questions: words(d.questions, 5),
  };
}
