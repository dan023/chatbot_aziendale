import { describe, expect, it, vi } from "vitest";

import { json, mockApi } from "../test/utils";
import { ApiError, buildUrl, parseApiError, request, setUnauthorizedHandler, tokenStore } from "./client";

describe("parseApiError (FR-API-004)", () => {
  it("usa messaggio, codice e request id del formato errore comune", () => {
    const err = parseApiError(
      409,
      { error: { code: "duplicate_document", message: "Documento già presente", request_id: "abc" } },
      null,
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 409, code: "duplicate_document", requestId: "abc" });
    expect(err.message).toBe("Documento già presente");
  });

  it("produce un messaggio comprensibile quando il corpo non è JSON", () => {
    expect(parseApiError(502, null, "rid").message).toMatch(/non raggiungibile/);
    expect(parseApiError(403, "boh", null).message).toMatch(/permessi/);
    // NFR-SEC-006: limite superato senza corpo JSON (es. da un proxy)
    expect(parseApiError(429, null, null).message).toMatch(/Troppe richieste/);
  });
});

describe("request", () => {
  it("invia il token e i parametri di query, omettendo quelli vuoti", async () => {
    tokenStore.set("tok");
    const { calls } = mockApi({ "GET /api/v1/documents": { items: [], total: 0 } });
    await request("/documents", { query: { q: "", status: "ready", tags: ["a", "b"] } });
    expect(calls[0]!.url.search).toBe("?status=ready&tags=a&tags=b");
    expect((calls[0]!.init.headers as Record<string, string>).Authorization).toBe("Bearer tok");
  });

  it("su 401 con sessione attiva avvisa l'app (token scaduto)", async () => {
    tokenStore.set("tok");
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    mockApi({ "GET /api/v1/auth/me": () => json({ error: { code: "x", message: "scaduto" } }, 401) });
    await expect(request("/auth/me")).rejects.toMatchObject({ status: 401 });
    expect(handler).toHaveBeenCalledOnce();
    setUnauthorizedHandler(null);
  });

  it("errore di rete -> ApiError con messaggio dedicato", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(request("/health")).rejects.toMatchObject({ code: "network_error" });
  });

  it("buildUrl aggiunge il prefisso /api/v1", () => {
    expect(buildUrl("/chats/1", { stream: true })).toBe("/api/v1/chats/1?stream=true");
  });
});
