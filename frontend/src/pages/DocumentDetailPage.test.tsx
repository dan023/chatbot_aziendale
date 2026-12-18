import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { CATEGORY, makeDoc, page } from "../test/fixtures";
import { mockApi, renderApp, USER } from "../test/utils";
import { DocumentDetailPage } from "./DocumentDetailPage";

const opts = { route: "/documents/d1", path: "/documents/:id" };

describe("DocumentDetailPage (FR-META-*, AC-003)", () => {
  it("mostra i metadati del file e salva solo dopo una modifica", async () => {
    const updated = makeDoc({ metadata: { ...makeDoc().metadata, title: "Listino 2027" } });
    const { calls } = mockApi({
      "GET /api/v1/auth/me": USER,
      "GET /api/v1/categories": page([CATEGORY]),
      "GET /api/v1/documents/d1/notes": page([]),
      "GET /api/v1/documents/d1": makeDoc(),
      "PATCH /api/v1/documents/d1": updated,
    });
    renderApp(<DocumentDetailPage />, opts);

    const title = await screen.findByLabelText("Titolo");
    expect(screen.getByText("listino.xlsx")).toBeInTheDocument();
    expect(screen.getByText("a".repeat(64))).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Salva" });
    expect(save).toBeDisabled();

    await userEvent.clear(title);
    await userEvent.type(title, "Listino 2027");
    await userEvent.click(save);
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")!.body).toMatchObject({
      title: "Listino 2027",
      category_ids: ["c1"],
    });
    expect(await screen.findByRole("heading", { name: "Listino 2027" })).toBeInTheDocument();
  });

  it("un tag scritto senza Invio attiva Salva e viene salvato (FR-META-003)", async () => {
    const { calls } = mockApi({
      "GET /api/v1/auth/me": USER,
      "GET /api/v1/categories": page([CATEGORY]),
      "GET /api/v1/documents/d1/notes": page([]),
      "GET /api/v1/documents/d1": makeDoc(),
      "PATCH /api/v1/documents/d1": makeDoc(),
    });
    renderApp(<DocumentDetailPage />, opts);

    const tags = await screen.findByLabelText("Tag");
    const save = screen.getByRole("button", { name: "Salva" });
    expect(save).toBeDisabled();
    await userEvent.type(tags, "fornitori");
    expect(save).toBeEnabled();

    await userEvent.click(save);
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")!.body).toMatchObject({
      tags: expect.arrayContaining(["fornitori"]),
    });
  });

  it("documento in errore: messaggio e dettaglio tecnico per l'admin (AC-011)", async () => {
    mockApi({
      "GET /api/v1/auth/me": { ...USER, role: "admin" },
      "GET /api/v1/categories": page([]),
      "GET /api/v1/documents/d1/notes": page([]),
      "GET /api/v1/documents/d1": makeDoc({
        status: "error",
        error_message: "Nessun testo estraibile",
        error_detail: "ExtractionError: pagina 1 senza testo",
      }),
    });
    renderApp(<DocumentDetailPage />, opts);
    expect(await screen.findByText("Nessun testo estraibile")).toBeInTheDocument();
    expect(screen.getByText("Dettaglio tecnico")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reindicizza" })).toBeInTheDocument();
  });

  it("salva le note per l'AI (FR-META-005)", async () => {
    const { calls } = mockApi({
      "GET /api/v1/auth/me": USER,
      "GET /api/v1/categories": page([CATEGORY]),
      "GET /api/v1/documents/d1/notes": page([]),
      "GET /api/v1/documents/d1": makeDoc(),
      "PATCH /api/v1/documents/d1": makeDoc({
        metadata: { ...makeDoc().metadata, ai_notes: "IVA esclusa" },
      }),
    });
    renderApp(<DocumentDetailPage />, opts);
    await userEvent.type(await screen.findByLabelText("Nota principale per l'AI"), "IVA esclusa");
    await userEvent.click(screen.getByRole("button", { name: "Salva" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ ai_notes: "IVA esclusa" }),
    );
  });
});
