/**
 * The confirmation email, sent with Resend's HTTP API (ADR 0007). The Worker
 * sends only this email; the daily picks come from the GitHub Actions run.
 *
 * The address is never logged. Errors carry Resend's status code only.
 */
import type { Env } from "./env.ts";

const RESEND_URL = "https://api.resend.com/emails";
export const REPLY_TO = "privacy@wfheaven.app";
const PRIVACY_URL = "https://hajdigergely.github.io/WFHeaven/privacy/";

export class EmailError extends Error {}

export interface Email {
  to: string;
  subject: string;
  html: string;
  text: string;
  idempotencyKey?: string;
}

export async function sendEmail(env: Env, fetchFn: typeof fetch, email: Email): Promise<void> {
  if (env.MOCK_EMAIL === "true") {
    // Local preview only (.dev.vars): show the link instead of sending. Never set in production.
    console.log(`MOCK_EMAIL: "${email.subject}" not sent. Its link: ${/https?:\/\/\S+#\S+/.exec(email.text)?.[0] ?? "none"}`);
    return;
  }
  const headers: Record<string, string> = {
    authorization: `Bearer ${env.RESEND_API_KEY}`,
    "content-type": "application/json",
    // Resend refuses requests without a user agent.
    "user-agent": "WFHeaven-demo/0.2 (+https://github.com/hajdigergely/WFHeaven)",
  };
  if (email.idempotencyKey) headers["idempotency-key"] = email.idempotencyKey;
  const response = await fetchFn(RESEND_URL, {
    method: "POST",
    headers,
    body: JSON.stringify({
      from: env.EMAIL_FROM,
      to: [email.to],
      reply_to: REPLY_TO,
      subject: email.subject,
      html: email.html,
      text: email.text,
    }),
  });
  if (!response.ok) throw new EmailError(`Resend answered ${response.status}`);
}

/** The double opt-in email. The token goes in the link's fragment, which browsers don't send to servers. */
export function confirmationEmail(siteUrl: string, token: string): Omit<Email, "to"> {
  const link = `${siteUrl}/confirm#${token}`;
  const text = [
    "Confirm your email address to start your WFHeaven daily picks:",
    "",
    link,
    "",
    "The link works for 24 hours.",
    "",
    "If you didn't sign up, ignore this email. The sign-up is deleted after 7 days, and you won't hear from us again.",
    "",
    "WFHeaven is an invite-only demo by Gergely Hajdi.",
    `Privacy notice: ${PRIVACY_URL}`,
    "",
  ].join("\n");
  const html = `<div style="font-family: Arial, sans-serif; max-width: 560px; line-height: 1.5; color: #16181D;">
<h1 style="font-size: 22px;">Confirm your email address</h1>
<p>Confirm your email address to start your WFHeaven daily picks.</p>
<p><a href="${link}" style="display: inline-block; padding: 12px 20px; border-radius: 10px; background: #C2255C; color: #FFFFFF; font-weight: bold; text-decoration: none;">Confirm my email</a></p>
<p>The link works for 24 hours.</p>
<p style="color: #5A6070; font-size: 14px;">If you didn't sign up, ignore this email. The sign-up is deleted after 7 days, and you won't hear from us again.</p>
<p style="color: #5A6070; font-size: 13px;">WFHeaven is an invite-only demo by Gergely Hajdi. <a href="${PRIVACY_URL}" style="color: #C2255C;">Privacy notice</a></p>
</div>
`;
  return { subject: "Confirm your WFHeaven daily picks", html, text };
}
