/**
 * The text of a .docx file, one line per paragraph, like the prototype's
 * docx_text(). A .docx file is a zip archive; the text is in
 * word/document.xml. This reads that one entry with the platform's
 * DecompressionStream, so the Worker needs no zip package.
 */
const DOCUMENT = "word/document.xml";
const MAX_XML_BYTES = 20 * 1024 * 1024;

export class DocxError extends Error {}

export async function docxText(bytes: Uint8Array): Promise<string> {
  const xml = new TextDecoder().decode(await readEntry(bytes, DOCUMENT));
  const paragraphs = xml.split(/<\/w:p>/).map((paragraph) =>
    [...paragraph.matchAll(/<w:t(?:\s[^>]*)?>([^<]*)<\/w:t>/g)].map((m) => decodeEntities(m[1])).join(""),
  );
  return paragraphs.filter((p) => p.trim()).join("\n");
}

async function readEntry(bytes: Uint8Array, name: string): Promise<Uint8Array> {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  // The end-of-central-directory record is in the last 64 KB + 22 bytes.
  let end = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i--) {
    if (view.getUint32(i, true) === 0x06054b50) {
      end = i;
      break;
    }
  }
  if (end < 0) throw new DocxError("not a zip file");
  const entries = view.getUint16(end + 10, true);
  let offset = view.getUint32(end + 16, true);
  for (let n = 0; n < entries; n++) {
    if (offset + 46 > bytes.length || view.getUint32(offset, true) !== 0x02014b50) break;
    const method = view.getUint16(offset + 10, true);
    const compressedSize = view.getUint32(offset + 20, true);
    const size = view.getUint32(offset + 24, true);
    const nameLength = view.getUint16(offset + 28, true);
    const extraLength = view.getUint16(offset + 30, true);
    const commentLength = view.getUint16(offset + 32, true);
    const localOffset = view.getUint32(offset + 42, true);
    const entryName = new TextDecoder().decode(bytes.subarray(offset + 46, offset + 46 + nameLength));
    if (entryName === name) {
      if (size > MAX_XML_BYTES) throw new DocxError("document too large");
      if (view.getUint32(localOffset, true) !== 0x04034b50) throw new DocxError("bad local header");
      const start = localOffset + 30 + view.getUint16(localOffset + 26, true) + view.getUint16(localOffset + 28, true);
      const data = bytes.subarray(start, start + compressedSize);
      if (method === 0) return data;
      if (method === 8) return inflate(data);
      throw new DocxError("unsupported compression");
    }
    offset += 46 + nameLength + extraLength + commentLength;
  }
  throw new DocxError("no word/document.xml");
}

async function inflate(data: Uint8Array): Promise<Uint8Array> {
  const stream = new Blob([new Uint8Array(data)]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  try {
    return new Uint8Array(await new Response(stream).arrayBuffer());
  } catch {
    throw new DocxError("damaged file");
  }
}

function decodeEntities(text: string): string {
  return text.replace(/&(lt|gt|amp|quot|apos|#\d+|#x[0-9a-f]+);/gi, (_, entity: string) => {
    const named: Record<string, string> = { lt: "<", gt: ">", amp: "&", quot: '"', apos: "'" };
    if (entity in named) return named[entity];
    const code = entity[1] === "x" || entity[1] === "X" ? parseInt(entity.slice(2), 16) : parseInt(entity.slice(1), 10);
    return Number.isFinite(code) ? String.fromCodePoint(code) : "";
  });
}
