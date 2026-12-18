import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { CATEGORY, SOURCE, makeDoc, makeMessage, page } from "../../test/fixtures";
import { json, mockApi, renderApp, sseResponse, USER } from "../../test/utils";
import { ChatPage } from "./ChatPage";

const CHAT = { id: "ch1", title: "Prezzi", created_at: "", updated_at: "2026-12-14T10:00:00Z" };
const base = {
  "GET /api/v1/auth/me": USER,
  "GET /api/v1/chats": page([CHAT]),
  "GET /api/v1/documents": page([]),
  "GET /api/v1/categories": page([CATEGORY]),
  "GET /api/v1/chats/ch1": { ...CHAT, messages: [] },
};
const userMsg = makeMessage({ id: "u1", role: "user", content: "Quanto costa il widget?", model: null });

describe("ChatPage (FR-AI-*, FR-UI-003)", () => {
  it("mostra la risposta in streaming con fonti apribili (AC-005)", async () => {
    const { calls } = mockApi({
      ...base,
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([
          ["user_message", userMsg],
          ["sources", { assistant_message_id: "a1", sources: [SOURCE] }],
          ["token", { text: "Costa 10 € " }],
          ["token", { text: "[1]." }],
          [
            "done",
            makeMessage({ id: "a1", content: "Costa 10 € [1].", sources: [SOURCE] }),
          ],
        ]),
    });
    renderApp(<ChatPage />, { route: "/chat/ch1", path: "/chat/:id" });

    const input = await screen.findByLabelText(/Fai una domanda/);
    await userEvent.type(input, "Quanto costa il widget?{Enter}");

    expect(await screen.findByText("Quanto costa il widget?")).toBeInTheDocument();
    expect(await screen.findByText(/Costa 10 €/)).toBeInTheDocument();
    const ask = calls.find((c) => c.method === "POST")!;
    expect(ask.url.searchParams.get("stream")).toBe("true");
    expect(ask.body).toEqual({
      content: "Quanto costa il widget?",
      document_ids: [],
      category_ids: [],
      authors: [],
      tags: [],
      file_types: [],
      date_from: null,
      date_to: null,
    });

    // riferimento [1] nel testo -> dialogo con estratto e link al documento
    await userEvent.click(screen.getByRole("button", { name: "1" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/A2=Widget/)).toBeInTheDocument();
    expect(within(dialog).getByText("foglio Listino 2026, celle A1:C4")).toBeInTheDocument();
    expect(within(dialog).getByRole("link")).toHaveAttribute("href", "/documents/d1");
  });

  it("risposta senza fonti: messaggio esplicito, nessuna fonte (AC-006)", async () => {
    const noInfo = "Non ho trovato informazioni su questo argomento nei documenti disponibili.";
    mockApi({
      ...base,
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([
          ["user_message", userMsg],
          ["done", makeMessage({ id: "a1", content: noInfo, status: "no_sources", model: null })],
        ]),
    });
    renderApp(<ChatPage />, { route: "/chat/ch1", path: "/chat/:id" });
    await userEvent.type(await screen.findByLabelText(/Fai una domanda/), "Chi è il CEO?{Enter}");
    expect(await screen.findByText(noInfo)).toBeInTheDocument();
    expect(screen.queryByText("Fonti:")).not.toBeInTheDocument();
  });

  it("errore del modello mostrato senza perdere la domanda (AC-017)", async () => {
    mockApi({
      ...base,
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([
          ["user_message", userMsg],
          [
            "error",
            {
              code: "llm_unavailable",
              message: "Il servizio AI non è raggiungibile.",
              assistant_message: makeMessage({
                id: "a1",
                status: "error",
                error_code: "llm_unavailable",
                error_message: "Il servizio AI non è raggiungibile.",
              }),
            },
          ],
        ]),
    });
    renderApp(<ChatPage />, { route: "/chat/ch1", path: "/chat/:id" });
    await userEvent.type(await screen.findByLabelText(/Fai una domanda/), "Quanto costa?{Enter}");
    expect(await screen.findByText("Il servizio AI non è raggiungibile.")).toBeInTheDocument();
    expect(screen.getByText("Quanto costa il widget?")).toBeInTheDocument();
  });

  it("il testo delle risposte non viene interpretato come HTML", async () => {
    mockApi({
      ...base,
      "GET /api/v1/chats/ch1": {
        ...CHAT,
        messages: [userMsg, makeMessage({ content: '<img src=x onerror="alert(1)"> <b>grassetto</b>' })],
      },
    });
    const { container } = renderApp(<ChatPage />, { route: "/chat/ch1", path: "/chat/:id" });
    expect(await screen.findByText(/<b>grassetto<\/b>/)).toBeInTheDocument();
    expect(container.querySelector(".messages img, .messages b")).toBeNull();
  });

  it("i filtri selezionati vengono inviati con la domanda (AC-007)", async () => {
    const { calls } = mockApi({
      ...base,
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([["user_message", userMsg], ["done", makeMessage({ id: "a1", content: "ok" })]]),
    });
    renderApp(<ChatPage />, { route: "/chat/ch1?document_id=d9", path: "/chat/:id" });
    await userEvent.type(await screen.findByLabelText(/Fai una domanda/), "Domanda{Enter}");
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ document_ids: ["d9"] });
  });

  it("autore, tag, formato e date: dall'URL alla domanda, descritti sotto il campo (FR-AI-003)", async () => {
    const { calls } = mockApi({
      ...base,
      "GET /api/v1/documents/facets": {
        authors: [{ value: "Ufficio Acquisti", count: 3 }],
        tags: [{ value: "listino", count: 2 }],
      },
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([["user_message", userMsg], ["done", makeMessage({ id: "a1", content: "ok" })]]),
    });
    renderApp(<ChatPage />, {
      route:
        "/chat/ch1?author=Ufficio%20Acquisti&tag=listino&file_type=pdf&file_type=exe&date_from=2026-01-01",
      path: "/chat/:id",
    });

    // pannello aperto, ambito descritto a parole, contatore dei filtri
    expect(await screen.findByLabelText("Autore")).toBeInTheDocument();
    expect(
      screen.getByText(/documenti di Ufficio Acquisti, con tag listino, solo PDF, datati dal/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /4 filtri attivi/ })).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/Fai una domanda/), "Domanda{Enter}");
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({
      authors: ["Ufficio Acquisti"],
      tags: ["listino"],
      file_types: ["pdf"],
      date_from: "2026-01-01",
      date_to: null,
    });
  });

  it("autore scritto a mano: si aggiunge con Invio anche se non è tra quelli proposti", async () => {
    const { calls } = mockApi({
      ...base,
      "GET /api/v1/documents/facets": {
        authors: [{ value: "Ufficio Acquisti", count: 3 }],
        tags: [],
      },
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([["user_message", userMsg], ["done", makeMessage({ id: "a1", content: "ok" })]]),
    });
    renderApp(<ChatPage />, { route: "/chat/ch1", path: "/chat/:id" });
    await userEvent.click(await screen.findByRole("button", { name: "Limita la ricerca" }));

    // il campo si apre come gli altri; nella ricerca del menu si scrive
    await userEvent.click(screen.getByLabelText("Autore").closest(".p-multiselect")!);
    // in jsdom il menu resta nascosto (animazione di apertura): si usa la casella direttamente
    const search = await screen.findByPlaceholderText(/Cerca o scrivi/);
    fireEvent.change(search, { target: { value: "acqui" } });
    expect(await screen.findByText("Ufficio Acquisti (3)")).toBeInTheDocument();
    fireEvent.change(search, { target: { value: "Mario Rossi" } });
    expect(await screen.findByText("Cerca «Mario Rossi»")).toBeInTheDocument();
    fireEvent.keyDown(search, { key: "Enter", code: "Enter" });
    expect(await screen.findByText(/documenti di Mario Rossi/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/Fai una domanda/), "Domanda{Enter}");
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ authors: ["Mario Rossi"] });
  });

  it("azzera filtri: la domanda torna a cercare in tutti i documenti", async () => {
    const { calls } = mockApi({
      ...base,
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([["user_message", userMsg], ["done", makeMessage({ id: "a1", content: "ok" })]]),
    });
    renderApp(<ChatPage />, { route: "/chat/ch1?author=Rossi&tag=hr", path: "/chat/:id" });
    await userEvent.click(await screen.findByRole("button", { name: "Azzera filtri" }));
    expect(screen.getByText(/tutti i documenti disponibili/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Fai una domanda/), "Domanda{Enter}");
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ authors: [], tags: [] });
  });

  it("prima domanda senza conversazione: la crea e poi chiede", async () => {
    const { calls } = mockApi({
      ...base,
      "POST /api/v1/chats": () => json(CHAT, 201),
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([["user_message", userMsg], ["done", makeMessage({ id: "a1", content: "Risposta" })]]),
    });
    renderApp(<ChatPage />, { route: "/chat", path: "/chat/:id?" });
    await userEvent.type(await screen.findByLabelText(/Fai una domanda/), "Quanto costa il widget?{Enter}");
    expect(await screen.findByText("Risposta")).toBeInTheDocument();
    const posts = calls.filter((c) => c.method === "POST").map((c) => c.path);
    expect(posts).toEqual(["/api/v1/chats", "/api/v1/chats/ch1/messages"]);
  });

  it("chat nuova: si parte da un documento disponibile e la domanda resta limitata a quello", async () => {
    const { calls } = mockApi({
      ...base,
      "GET /api/v1/documents": page([makeDoc()]),
      "POST /api/v1/chats": () => json(CHAT, 201),
      "POST /api/v1/chats/ch1/messages": () =>
        sseResponse([
          ["user_message", userMsg],
          ["done", makeMessage({ id: "a1", content: "Risposta", sources: [] })],
        ]),
    });
    renderApp(<ChatPage />, { route: "/chat", path: "/chat/:id?" });

    expect(await screen.findByText("l'unico documento disponibile")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: /Listino 2026/ }));
    expect(screen.getByText("1 documento scelto")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/Fai una domanda/), "Quanto costa?{Enter}");
    await waitFor(() => expect(calls.some((c) => c.url.pathname.endsWith("/messages"))).toBe(true));
    expect(calls.find((c) => c.url.pathname.endsWith("/messages"))!.body).toMatchObject({
      document_ids: ["d1"],
    });
  });
});
