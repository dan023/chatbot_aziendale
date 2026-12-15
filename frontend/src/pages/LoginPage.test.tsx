import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { tokenStore } from "../api/client";
import { json, mockApi, renderApp, USER } from "../test/utils";
import { LoginPage } from "./LoginPage";

describe("LoginPage (FR-AUTH-001, FR-UI-005)", () => {
  it("valida i campi obbligatori senza chiamare il server", async () => {
    const { calls } = mockApi({});
    renderApp(<LoginPage />, { route: "/login", path: "/login", loggedIn: false });
    await userEvent.click(screen.getByRole("button", { name: "Accedi" }));
    expect(screen.getAllByText("Campo obbligatorio")).toHaveLength(2);
    expect(calls).toHaveLength(0);
  });

  it("accede con credenziali valide e salva il token per la sessione", async () => {
    const { calls } = mockApi({
      "POST /api/v1/auth/login": { access_token: "jwt", token_type: "bearer", expires_at: "" },
      "GET /api/v1/auth/me": USER,
    });
    renderApp(<LoginPage />, { route: "/login", path: "/login", loggedIn: false });
    await userEvent.type(screen.getByLabelText("Nome utente"), "mario");
    await userEvent.type(screen.getByLabelText("Password"), "segretissima");
    await userEvent.click(screen.getByRole("button", { name: "Accedi" }));
    await waitFor(() => expect(screen.getByText("altra pagina")).toBeInTheDocument());
    expect(calls[0]!.body).toEqual({ username: "mario", password: "segretissima" });
    expect(tokenStore.get()).toBe("jwt");
  });

  it("mostra l'errore del server e svuota la password (AC-013)", async () => {
    mockApi({
      "POST /api/v1/auth/login": () =>
        json({ error: { code: "invalid_credentials", message: "Credenziali non valide", request_id: "r1" } }, 401),
    });
    renderApp(<LoginPage />, { route: "/login", path: "/login", loggedIn: false });
    await userEvent.type(screen.getByLabelText("Nome utente"), "mario");
    await userEvent.type(screen.getByLabelText("Password"), "sbagliata");
    await userEvent.click(screen.getByRole("button", { name: "Accedi" }));
    expect(await screen.findByText(/Credenziali non valide/)).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(tokenStore.get()).toBeNull();
  });
});
