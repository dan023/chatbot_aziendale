export type Part = { kind: "text"; text: string } | { kind: "cite"; n: number };

/** Divide la risposta in testo e riferimenti `[n]` alle fonti (senza interpretare HTML). */
export function splitCitations(content: string, validNumbers: Set<number>): Part[] {
  const parts: Part[] = [];
  const re = /\[(\d{1,3})\]/g;
  let last = 0;
  for (const match of content.matchAll(re)) {
    const n = Number(match[1]);
    if (!validNumbers.has(n)) continue;
    if (match.index > last) parts.push({ kind: "text", text: content.slice(last, match.index) });
    parts.push({ kind: "cite", n });
    last = match.index + match[0].length;
  }
  if (last < content.length) parts.push({ kind: "text", text: content.slice(last) });
  return parts;
}
