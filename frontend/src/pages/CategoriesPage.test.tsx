import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { CATEGORY, page } from "../test/fixtures";
import { json, mockApi, renderApp, ADMIN } from "../test/utils";
import { CategoriesPage } from "./CategoriesPage";

describe("CategoriesPage (FR-CAT-*)", () => {
  it("crea una categoria validando il nome obbligatorio", async () => {
    const { calls } = mockApi({
      "GET /api/v1/auth/me": ADMIN,
      "GET /api/v1/categories": page([]),
      "POST /api/v1/categories": () => json(CATEGORY, 201),
    });
    renderApp(<CategoriesPage />);
    expect(await screen.findByText(/Nessuna categoria/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Nuova categoria" }));
    await userEvent.click(await screen.findByRole("button", { name: "Salva" }));
    expect(screen.getByText("Il nome è obbligatorio")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Nome *"), "  Commerciale ");
    await userEvent.click(screen.getByRole("button", { name: "Salva" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({
      name: "Commerciale",
      description: null,
    });
  });

  it("mostra nel dialogo il conflitto sul nome duplicato", async () => {
    mockApi({
      "GET /api/v1/auth/me": ADMIN,
      "GET /api/v1/categories": page([CATEGORY]),
      "POST /api/v1/categories": () =>
        json({ error: { code: "conflict", message: "Esiste già una categoria con questo nome" } }, 409),
    });
    renderApp(<CategoriesPage />);
    await screen.findByRole("link", { name: "Commerciale" });
    await userEvent.click(screen.getByRole("button", { name: "Nuova categoria" }));
    await userEvent.type(await screen.findByLabelText("Nome *"), "commerciale");
    await userEvent.click(screen.getByRole("button", { name: "Salva" }));
    expect(await screen.findByText("Esiste già una categoria con questo nome")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("collega ogni categoria all'elenco documenti filtrato (AC-004)", async () => {
    mockApi({ "GET /api/v1/auth/me": ADMIN, "GET /api/v1/categories": page([CATEGORY]) });
    renderApp(<CategoriesPage />);
    expect(await screen.findByRole("link", { name: "Commerciale" })).toHaveAttribute(
      "href",
      "/documents?category_id=c1",
    );
  });

  it("mostra quanti documenti ha ogni categoria e lo dice prima di eliminarla (FR-CAT-004)", async () => {
    const { calls } = mockApi({
      "GET /api/v1/auth/me": ADMIN,
      "GET /api/v1/categories": page([{ ...CATEGORY, document_count: 3 }]),
    });
    renderApp(<CategoriesPage />);
    expect(await screen.findByRole("link", { name: "3" })).toHaveAttribute(
      "href",
      "/documents?category_id=c1",
    );

    await userEvent.click(screen.getByRole("button", { name: "Elimina Commerciale" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/assegnata a 3 documenti/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Annulla" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  });
});
