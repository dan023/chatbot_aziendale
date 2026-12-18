import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { DocumentNote } from "../api/types";
import { page } from "../test/fixtures";
import { json, mockApi, renderApp, USER } from "../test/utils";
import { DocumentNotes } from "./DocumentNotes";

const URL = "/api/v1/documents/d1/notes";
const note = (overrides: Partial<DocumentNote> = {}): DocumentNote => ({
  id: "n1",
  text: "Sconto del 10%",
  author: { id: USER.id, username: USER.username },
  created_at: "2026-12-15T09:00:00Z",
  updated_at: "2026-12-15T09:00:00Z",
  ...overrides,
});
const foreign = note({ id: "n2", text: "Nota di Anna", author: { id: "altro", username: "anna" } });

describe("DocumentNotes", () => {
  it("mostra autore e data; modifica ed elimina solo le proprie", async () => {
    mockApi({ "GET /api/v1/auth/me": USER, [`GET ${URL}`]: page([note(), foreign]) });
    renderApp(<DocumentNotes documentId="d1" canAdd />);
    const [mine, other] = await screen.findAllByRole("listitem");
    expect(within(mine!).getByText(USER.username)).toBeInTheDocument();
    expect(within(mine!).getByText(/15\/12\/26/)).toBeInTheDocument();
    expect(await within(mine!).findByRole("button", { name: "Modifica" })).toBeInTheDocument();
    expect(within(other!).getByText("anna")).toBeInTheDocument();
    expect(within(other!).queryByRole("button")).not.toBeInTheDocument();
  });

  it("un amministratore può eliminare le note altrui ma non riscriverle", async () => {
    mockApi({
      "GET /api/v1/auth/me": { ...USER, role: "admin" },
      [`GET ${URL}`]: page([foreign]),
    });
    renderApp(<DocumentNotes documentId="d1" canAdd />);
    expect(await screen.findByRole("button", { name: "Elimina" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Modifica" })).not.toBeInTheDocument();
  });

  it("aggiunge una nota e svuota il campo", async () => {
    const saved: DocumentNote[] = [];
    const { calls } = mockApi({
      "GET /api/v1/auth/me": USER,
      [`GET ${URL}`]: () => json(page(saved)),
      [`POST ${URL}`]: () => {
        saved.push(note());
        return json(note(), 201);
      },
    });
    renderApp(<DocumentNotes documentId="d1" canAdd />);
    expect(await screen.findByText("Nessuna nota aggiuntiva.")).toBeInTheDocument();
    const add = screen.getByRole("button", { name: "Aggiungi nota" });
    expect(add).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Nuova nota"), " Sconto del 10% ");
    await userEvent.click(add);
    expect(await screen.findByRole("listitem")).toHaveTextContent("Sconto del 10%");
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ text: "Sconto del 10%" });
    expect(screen.getByLabelText("Nuova nota")).toHaveValue("");
  });

  it("se il salvataggio fallisce il testo scritto non si perde", async () => {
    mockApi({
      "GET /api/v1/auth/me": USER,
      [`GET ${URL}`]: page([]),
      [`POST ${URL}`]: () => json({ error: { code: "x", message: "Errore interno" } }, 500),
    });
    renderApp(<DocumentNotes documentId="d1" canAdd />);
    await userEvent.type(await screen.findByLabelText("Nuova nota"), "Importante");
    await userEvent.click(screen.getByRole("button", { name: "Aggiungi nota" }));
    expect(await screen.findByText(/Errore interno/)).toBeInTheDocument();
    expect(screen.getByLabelText("Nuova nota")).toHaveValue("Importante");
  });

  it("modifica la propria nota ed elimina solo dopo conferma (FR-UI-004)", async () => {
    const { calls } = mockApi({
      "GET /api/v1/auth/me": USER,
      [`GET ${URL}`]: page([note()]),
      [`PATCH ${URL}/n1`]: note({ text: "Sconto del 15%" }),
      [`DELETE ${URL}/n1`]: () => json(null, 204),
    });
    renderApp(<DocumentNotes documentId="d1" canAdd />);
    await userEvent.click(await screen.findByRole("button", { name: "Modifica" }));
    const field = screen.getByLabelText("Testo della nota");
    await userEvent.clear(field);
    await userEvent.type(field, "Sconto del 15%");
    await userEvent.click(screen.getByRole("button", { name: "Salva" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ text: "Sconto del 15%" }),
    );

    await userEvent.click(await screen.findByRole("button", { name: "Elimina" }));
    const dialog = await screen.findByRole("dialog");
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "Elimina" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
  });
});
