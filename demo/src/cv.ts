/**
 * The uploaded CV as a content block for Claude. It lives only in this
 * request's memory: nothing here writes it anywhere (ADR 0012).
 */
import { Buffer } from "node:buffer";
import { DocxError, docxText } from "./docx.ts";
import { UserError } from "./env.ts";

export type CvContent =
  | { type: "document"; source: { type: "base64"; media_type: "application/pdf"; data: string } }
  | { type: "text"; text: string };

export async function cvContent(file: File, maxBytes: number): Promise<CvContent> {
  if (file.size === 0) throw new UserError("unreadable", 400);
  if (file.size > maxBytes) throw new UserError("too_large", 413);
  const name = file.name.toLowerCase();
  const bytes = new Uint8Array(await file.arrayBuffer());
  const startsWith = (...magic: number[]) => magic.every((b, i) => bytes[i] === b);

  if (name.endsWith(".pdf")) {
    if (!startsWith(0x25, 0x50, 0x44, 0x46)) throw new UserError("unreadable", 400); // %PDF
    return {
      type: "document",
      source: { type: "base64", media_type: "application/pdf", data: Buffer.from(bytes).toString("base64") },
    };
  }
  let text: string;
  if (name.endsWith(".docx")) {
    if (!startsWith(0x50, 0x4b)) throw new UserError("unreadable", 400); // PK, a zip archive
    try {
      text = await docxText(bytes);
    } catch (error) {
      if (error instanceof DocxError) throw new UserError("unreadable", 400);
      throw error;
    }
  } else if (name.endsWith(".txt")) {
    text = new TextDecoder().decode(bytes);
  } else {
    throw new UserError("file_type", 415);
  }
  if (!text.trim()) throw new UserError("unreadable", 400);
  return { type: "text", text: `<cv>\n${text}\n</cv>` };
}
