import { describe, expect, it } from "vitest";

import { parseBlock, readSse } from "./sse";

function streamOf(...chunks: string[]) {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      chunks.forEach((c) => controller.enqueue(encoder.encode(c)));
      controller.close();
    },
  });
}

async function collect(stream: ReadableStream<Uint8Array>) {
  const events = [];
  for await (const e of readSse(stream)) events.push(e);
  return events;
}

describe("readSse", () => {
  it("ricompone eventi spezzati tra più pacchetti e con fine riga CRLF", async () => {
    const events = await collect(
      streamOf('event: token\r\ndata: {"te', 'xt": "Ciao"}\r\n\r\nevent: done\r\n', 'data: {}\r\n\r\n'),
    );
    expect(events).toEqual([
      { event: "token", data: '{"text": "Ciao"}' },
      { event: "done", data: "{}" },
    ]);
  });

  it("ignora commenti keep-alive e conserva l'ultimo evento senza riga vuota finale", async () => {
    const events = await collect(streamOf(": ping\n\n", "event: x\ndata: 1\n\n", "data: 2"));
    expect(events).toEqual([
      { event: "x", data: "1" },
      { event: "message", data: "2" },
    ]);
  });
});

describe("parseBlock", () => {
  it("unisce più righe data con a capo", () => {
    expect(parseBlock("data: a\ndata: b")).toEqual({ event: "message", data: "a\nb" });
  });
  it("blocco senza dati -> nessun evento", () => {
    expect(parseBlock("event: x")).toBeNull();
  });
});
