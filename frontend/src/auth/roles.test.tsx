import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Layout } from "../components/Layout";
import { CategoriesPage } from "../pages/CategoriesPage";
import { DocumentDetailPage } from "../pages/DocumentDetailPage";
import { CATEGORY, makeDoc, page } from "../test/fixtures";
import { ADMIN, mockApi, READER, renderApp, USER } from "../test/utils";

/** FR-AUTH-004: l'interfaccia nasconde le azioni che il ruolo non consente
 * (il controllo vero è nell'API, verificato in tests/integration/test_roles.py). */
describe("ruoli utente, editor, admin", () => {
  it("utente: niente Carica nel menu, ruolo mostrato", async () => {
    mockApi({ "GET /api/v1/auth/me": READER });
    renderApp(<Layout />);
    const nav = await screen.findByRole("navigation", { name: "Menu" });
    expect(within(nav).getAllByRole("link").map((a) => a.textContent)).toEqual([
      "Chat",
      "Categorie",
      "Documenti",
    ]);
    expect(screen.getAllByText("utente").length).toBeGreaterThan(0);
  });

  const detail = (me: typeof USER) =>
    mockApi({
      "GET /api/v1/auth/me": me,
      "GET /api/v1/categories": page([CATEGORY]),
      "GET /api/v1/documents/d1/notes": page([]),
      // documento caricato da USER (mario)
      "GET /api/v1/documents/d1": makeDoc(),
    });
  const opts = { route: "/documents/d1", path: "/documents/:id" };

  it("utente: dettaglio in sola lettura, senza Salva né nuove note", async () => {
    detail(READER);
    renderApp(<DocumentDetailPage />, opts);
    expect(await screen.findByLabelText("Titolo")).toBeDisabled();
    expect(screen.getByText(/Sola lettura/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Salva" })).toBeNull();
    expect(screen.queryByLabelText("Nuova nota")).toBeNull();
  });

  it("editor: il documento di un altro è in sola lettura", async () => {
    detail({ ...USER, id: "u2", username: "anna" });
    renderApp(<DocumentDetailPage />, opts);
    expect(await screen.findByLabelText("Titolo")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Salva" })).toBeNull();
  });

  it("admin: modifica anche i documenti degli altri", async () => {
    detail(ADMIN);
    renderApp(<DocumentDetailPage />, opts);
    expect(await screen.findByLabelText("Titolo")).toBeEnabled();
    expect(screen.getByRole("button", { name: "Salva" })).toBeInTheDocument();
    expect(screen.getByLabelText("Nuova nota")).toBeInTheDocument();
  });

  it("editor: vede le categorie ma non le crea né le modifica", async () => {
    mockApi({ "GET /api/v1/auth/me": USER, "GET /api/v1/categories": page([CATEGORY]) });
    renderApp(<CategoriesPage />);
    expect(await screen.findByText(CATEGORY.name)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Nuova categoria" })).toBeNull();
    expect(screen.queryByRole("button", { name: new RegExp(`Elimina ${CATEGORY.name}`) })).toBeNull();
  });
});
