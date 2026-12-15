import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { CATEGORY, makeDoc, page } from "../test/fixtures";
import { json, mockApi, renderApp, USER } from "../test/utils";
import { DocumentsPage } from "./DocumentsPage";

const base = {
  "GET /api/v1/auth/me": USER,
  "GET /api/v1/categories": page([CATEGORY]),
  "GET /api/v1/documents/summary": {
    total: 9,
    recent: 4,
    recent_days: 7,
    by_status: { uploaded: 0, processing: 0, ready: 7, error: 2 },
  },
};

describe("DocumentsPage", () => {
  it("elenca i documenti con stato e categorie (FR-DOC-010)", async () => {
    mockApi({
      ...base,
      "GET /api/v1/documents": page([
        makeDoc(),
        makeDoc({
          id: "d2",
          status: "error",
          error_message: "Nessun testo estraibile",
          file: { ...makeDoc().file, original_name: "scansione.pdf", file_type: "pdf" },
          metadata: { ...makeDoc().metadata, title: null, categories: [] },
        }),
      ]),
    });
    renderApp(<DocumentsPage />);
    expect(await screen.findByRole("link", { name: "Listino 2026" })).toHaveAttribute(
      "href",
      "/documents/d1",
    );
    expect(screen.getByText("disponibile")).toBeInTheDocument();
    // AC-011: l'errore di un documento non blocca l'elenco
    expect(screen.getByText("errore")).toBeInTheDocument();
    expect(screen.getByText("Nessun testo estraibile")).toBeInTheDocument();
  });

  it("passa i filtri dell'URL all'API (AC-004)", async () => {
    const { calls } = mockApi({ ...base, "GET /api/v1/documents": page([]) });
    renderApp(<DocumentsPage />, { route: "/?category_id=c1&status=ready" });
    expect(await screen.findByText("Nessun documento corrisponde ai filtri.")).toBeInTheDocument();
    const docCall = calls.find((c) => c.path === "/api/v1/documents")!;
    expect(docCall.url.searchParams.get("category_id")).toBe("c1");
    expect(docCall.url.searchParams.get("status")).toBe("ready");
  });

  it("stato vuoto con invito al caricamento", async () => {
    mockApi({ ...base, "GET /api/v1/documents": page([]) });
    renderApp(<DocumentsPage />);
    expect(await screen.findByText("Nessun documento.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Carica il primo documento" })).toBeInTheDocument();
  });

  it("errore di caricamento con possibilità di riprovare (FR-UI-005)", async () => {
    mockApi({
      ...base,
      "GET /api/v1/documents": () =>
        json({ error: { code: "internal_error", message: "Errore interno", request_id: "rid-9" } }, 500),
    });
    renderApp(<DocumentsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("rid-9");
    expect(screen.getByRole("button", { name: "Riprova" })).toBeInTheDocument();
  });

  it("l'eliminazione chiede conferma prima di chiamare l'API (FR-UI-004)", async () => {
    const { calls } = mockApi({
      ...base,
      "GET /api/v1/documents": page([makeDoc()]),
      "DELETE /api/v1/documents/d1": () => json(null, 204),
    });
    renderApp(<DocumentsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Elimina" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Listino 2026/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);

    await userEvent.click(within(dialog).getByRole("button", { name: "Elimina" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
  });

  it("nasconde l'eliminazione per i documenti caricati da altri (non admin)", async () => {
    mockApi({
      ...base,
      "GET /api/v1/documents": page([makeDoc({ uploaded_by: { id: "altro", username: "anna" } })]),
    });
    renderApp(<DocumentsPage />);
    await screen.findByRole("link", { name: "Listino 2026" });
    expect(screen.queryByRole("button", { name: "Elimina" })).not.toBeInTheDocument();
  });

  it("viste laterali con conteggi, una alla volta e combinate con gli altri filtri (FR-DOC-016)", async () => {
    const { calls } = mockApi({ ...base, "GET /api/v1/documents": page([makeDoc()]) });
    renderApp(<DocumentsPage />, { route: "/?category_id=c1" });
    const views = await screen.findByRole("navigation", { name: "Viste" });
    expect(await within(views).findByRole("button", { name: "Con errori 2" })).toBeInTheDocument();
    expect(within(views).getByRole("button", { name: "Tutti 9" })).toHaveAttribute("aria-current");

    const last = (path: string) => calls.filter((c) => c.path === path).at(-1)!.url.searchParams;
    await userEvent.click(within(views).getByRole("button", { name: /Con errori/ }));
    await waitFor(() => expect(last("/api/v1/documents").get("status")).toBe("error"));
    expect(last("/api/v1/documents").get("category_id")).toBe("c1");
    // I conteggi non dipendono dalla vista scelta
    expect(last("/api/v1/documents/summary").get("status")).toBeNull();

    await userEvent.click(within(views).getByRole("button", { name: /Ultimi caricati/ }));
    await waitFor(() => expect(last("/api/v1/documents").get("recent_days")).toBe("7"));
    expect(last("/api/v1/documents").get("status")).toBeNull();
    expect(within(views).getByRole("button", { name: /Ultimi caricati/ })).toHaveAttribute(
      "aria-current",
    );
  });
});
