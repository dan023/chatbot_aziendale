import { render } from "@testing-library/react";
import { ConfirmDialog } from "primereact/confirmdialog";
import { PrimeReactProvider } from "primereact/api";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

import { tokenStore } from "../api/client";
import type { User } from "../api/types";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/ToastProvider";

export const USER: User = {
  id: "u1",
  username: "mario",
  // editor: carica documenti e gestisce i propri (quelli delle fixture sono suoi)
  role: "editor",
  is_active: true,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
  last_login_at: null,
};

type Handler = (req: { url: URL; init: RequestInit; body: unknown }) => Response | Promise<Response>;

export const json = (data: unknown, status = 200) =>
  new Response(status === 204 ? null : JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });

/** Sostituisce fetch con risposte per "METODO /percorso" (senza query string). */
export function mockApi(routes: Record<string, Handler | unknown>) {
  const calls: { method: string; path: string; url: URL; body: unknown; init: RequestInit }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://localhost");
    const method = (init.method ?? "GET").toUpperCase();
    const key = `${method} ${url.pathname}`;
    let body: unknown = init.body;
    if (typeof init.body === "string") body = JSON.parse(init.body);
    calls.push({ method, path: url.pathname, url, body, init });
    const route = routes[key];
    if (route === undefined) return json({ error: { code: "not_found", message: key } }, 404);
    return typeof route === "function" ? (route as Handler)({ url, init, body }) : json(route);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}

export function sseResponse(events: [string, unknown][], { delayMs = 0 } = {}) {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      for (const [event, data] of events) {
        if (delayMs) await new Promise((r) => setTimeout(r, delayMs));
        controller.enqueue(encoder.encode(`event: ${event}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`));
      }
      controller.close();
    },
  });
  return new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

export function renderApp(
  ui: ReactNode,
  { route = "/", path = "/", loggedIn = true }: { route?: string; path?: string; loggedIn?: boolean } = {},
) {
  if (loggedIn) tokenStore.set("test-token");
  return render(
    <PrimeReactProvider>
      <ToastProvider>
        <ConfirmDialog />
        <AuthProvider>
          <MemoryRouter initialEntries={[route]}>
            <Routes>
              <Route path={path} element={ui} />
              <Route path="/login" element={<div>pagina login</div>} />
              <Route path="*" element={<div>altra pagina</div>} />
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </PrimeReactProvider>,
  );
}

export const ADMIN: User = { ...USER, id: "u9", username: "giulia", role: "admin" };
export const READER: User = { ...USER, id: "u8", username: "lettore", role: "user" };
