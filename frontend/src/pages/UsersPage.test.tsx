import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { tokenStore } from "../api/client";
import { Layout } from "../components/Layout";
import { page } from "../test/fixtures";
import { ADMIN, json, mockApi, READER, renderApp } from "../test/utils";
import { UsersPage } from "./UsersPage";

const READER_TOKEN = "token-lettore";
// /auth/me risponde in base al token: così si vede il passaggio da un account all'altro
const me = ({ init }: { init: RequestInit }) =>
  json(
    (init.headers as Record<string, string>).Authorization?.includes(READER_TOKEN) ? READER : ADMIN,
  );

describe("UsersPage (FR-AUTH-004, FR-AUTH-010)", () => {
  beforeEach(() => sessionStorage.clear());

  it("crea un utente con ruolo", async () => {
    const created = { ...READER, id: "u7", username: "nuovo", role: "editor" as const };
    const { calls } = mockApi({
      "GET /api/v1/auth/me": ADMIN,
      "GET /api/v1/users": page([ADMIN, READER]),
      "POST /api/v1/users": created,
    });
    renderApp(<UsersPage />);
    expect(await screen.findByText("lettore")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Nuovo utente" }));
    await userEvent.type(screen.getByLabelText(/Nome utente/), "nuovo");
    await userEvent.type(screen.getByLabelText(/^Password/), "Password-lunga-1");
    const submit = screen.getAllByRole("button", { name: "Nuovo utente" }).at(-1)!;
    expect(submit).toBeEnabled();
    await userEvent.click(submit);
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({
      username: "nuovo",
      password: "Password-lunga-1",
      role: "user",
    });
  });

  it("niente 'usa questo account' per gli admin, sì per gli altri", async () => {
    mockApi({ "GET /api/v1/auth/me": ADMIN, "GET /api/v1/users": page([ADMIN, READER]) });
    renderApp(<UsersPage />);
    expect(
      await screen.findByRole("button", { name: "Usa questo account: lettore" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Usa questo account: giulia" })).toBeNull();
  });

  it("usa l'account di un altro utente e poi torna al proprio", async () => {
    const { calls } = mockApi({
      "GET /api/v1/auth/me": me,
      "GET /api/v1/users": page([ADMIN, READER]),
      "POST /api/v1/users/u8/impersonate": { access_token: READER_TOKEN, expires_at: "" },
    });
    renderApp(<UsersPage />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Usa questo account: lettore" }),
    );
    await waitFor(() => expect(tokenStore.get()).toBe(READER_TOKEN));
    expect(calls.some((c) => c.path.endsWith("/impersonate"))).toBe(true);
    expect(JSON.parse(sessionStorage.getItem("chatbot.admin")!)).toEqual({
      token: "test-token",
      username: "giulia",
    });
  });

  it("la barra in cima ricorda l'account in uso e riporta all'admin", async () => {
    mockApi({ "GET /api/v1/auth/me": me });
    sessionStorage.setItem("chatbot.admin", JSON.stringify({ token: "admin-token", username: "giulia" }));
    tokenStore.set(READER_TOKEN);
    renderApp(<Layout />, { loggedIn: false });
    expect(
      (await screen.findAllByText("Stai usando l'account di lettore (utente).")).length,
    ).toBeGreaterThan(0);
    await userEvent.click(screen.getAllByRole("button", { name: "Torna a giulia" })[0]!);
    await waitFor(() => expect(tokenStore.get()).toBe("admin-token"));
    expect(sessionStorage.getItem("chatbot.admin")).toBeNull();
  });
});
