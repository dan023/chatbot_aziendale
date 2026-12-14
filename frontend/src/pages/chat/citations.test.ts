import { describe, expect, it } from "vitest";

import { splitCitations } from "./citations";

describe("splitCitations", () => {
  it("separa i riferimenti alle fonti esistenti e lascia il resto come testo", () => {
    expect(splitCitations("Il listino è 10 € [1], confermato [2][9].", new Set([1, 2]))).toEqual([
      { kind: "text", text: "Il listino è 10 € " },
      { kind: "cite", n: 1 },
      { kind: "text", text: ", confermato " },
      { kind: "cite", n: 2 },
      { kind: "text", text: "[9]." },
    ]);
  });

  it("senza fonti restituisce il testo intatto", () => {
    expect(splitCitations("Nessuna [1]", new Set())).toEqual([{ kind: "text", text: "Nessuna [1]" }]);
  });
});
