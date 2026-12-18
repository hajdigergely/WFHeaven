import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { ROBOTS_HEADER } from "../src/index.ts";
import { app, fakeClaude, makeEnv } from "./helpers.ts";

beforeEach(() => vi.spyOn(console, "log").mockImplementation(() => {}));
afterEach(() => vi.restoreAllMocks());

const send = (request: Request, env = makeEnv()) => app(fakeClaude()).fetch(request, env);
const robots = (response: Response) => response.headers.get("X-Robots-Tag");

describe("X-Robots-Tag", () => {
  it("is noindex, nofollow", () => {
    expect(ROBOTS_HEADER).toBe("noindex, nofollow");
  });

  it("is on API answers, refusals, and unknown API paths", async () => {
    const access = await send(new Request("https://wfheaven.app/api/access", { method: "POST", body: "{}" }));
    expect(access.status).toBe(200);
    expect(robots(access)).toBe(ROBOTS_HEADER);
    const refused = await send(new Request("https://wfheaven.app/api/draft", { method: "POST", body: "x" }));
    expect(refused.status).toBeGreaterThanOrEqual(400);
    expect(robots(refused)).toBe(ROBOTS_HEADER);
    const missing = await send(new Request("https://wfheaven.app/api/nothing"));
    expect(missing.status).toBe(404);
    expect(robots(missing)).toBe(ROBOTS_HEADER);
  });

  it("is on the one-click unsubscribe link", async () => {
    const response = await send(new Request("https://wfheaven.app/leave?t=bad", { method: "POST" }));
    expect(robots(response)).toBe(ROBOTS_HEADER);
  });

  it("is on static pages and their 404s, and keeps their status, body, and headers", async () => {
    const assets = {
      fetch: async (request: Request) => {
        const found = new URL(request.url).pathname === "/confirm.html";
        return new Response(found ? "page" : "missing", {
          status: found ? 200 : 404,
          headers: { "content-type": "text/html" },
        });
      },
    } as unknown as Fetcher;
    const env = makeEnv({ ASSETS: assets });
    const page = await send(new Request("https://wfheaven.app/confirm.html"), env);
    expect([page.status, await page.text(), page.headers.get("content-type")]).toEqual([200, "page", "text/html"]);
    expect(robots(page)).toBe(ROBOTS_HEADER);
    const missing = await send(new Request("https://wfheaven.app/no-such-page"), env);
    expect(missing.status).toBe(404);
    expect(robots(missing)).toBe(ROBOTS_HEADER);
  });

  it("is on the answer when the Worker fails", async () => {
    const env = makeEnv({ ASSETS: { fetch: async () => { throw new Error("down"); } } as unknown as Fetcher });
    const response = await send(new Request("https://wfheaven.app/"), env);
    expect(response.status).toBe(500);
    expect(await response.json()).toEqual({ error: "failed" });
    expect(robots(response)).toBe(ROBOTS_HEADER);
  });

  it("is in public/_headers for static files served without the Worker", () => {
    const headers = readFileSync(new URL("../public/_headers", import.meta.url), "utf8");
    expect(headers).toMatch(/^\/\*\n(?: {2}.+\n)*? {2}X-Robots-Tag: noindex, nofollow\n/);
  });
});
