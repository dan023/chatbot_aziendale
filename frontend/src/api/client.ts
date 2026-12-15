import { t } from "../i18n";

export const API_BASE = "/api/v1";
const TOKEN_KEY = "chatbot.token";

/** Errore API nel formato `{"error": {code, message, request_id, details}}` (FR-API-004). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: unknown;

  constructor(
    status: number,
    code: string,
    message: string,
    requestId: string | null = null,
    details: unknown = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

// Token in sessionStorage: sparisce alla chiusura della scheda
export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

let onUnauthorized: (() => void) | null = null;
/** Chiamata quando una richiesta autenticata riceve 401 (token scaduto o revocato). */
export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler;
}

/** Sessione non più valida: avvisa l'app (che torna al login). */
export function notifyUnauthorized() {
  if (tokenStore.get()) onUnauthorized?.();
}

export function authHeaders(): Record<string, string> {
  const token = tokenStore.get();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/** Converte una risposta non riuscita in ApiError, con testo comprensibile anche senza JSON. */
export async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // corpo non JSON (proxy, server giù…)
  }
  return parseApiError(response.status, body, response.headers.get("x-request-id"));
}

export function parseApiError(status: number, body: unknown, requestId: string | null): ApiError {
  const err = (body as { error?: Record<string, unknown> } | null)?.error;
  if (err && typeof err.message === "string") {
    return new ApiError(
      status,
      String(err.code ?? "error"),
      err.message,
      (err.request_id as string | undefined) ?? requestId,
      err.details ?? null,
    );
  }
  const fallback =
    status === 401
      ? t("errors.unauthorized")
      : status === 403
        ? t("errors.forbidden")
        : status === 404
          ? t("errors.notFound")
          : status === 429
            ? t("errors.rateLimited")
            : status >= 502 && status <= 504
            ? t("errors.network")
            : t("errors.generic");
  return new ApiError(status, "http_error", fallback, requestId);
}

type Query = Record<string, string | number | boolean | string[] | undefined | null>;

export function buildUrl(path: string, query?: Query): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => params.append(key, v));
    else params.append(key, String(value));
  }
  const qs = params.toString();
  return `${API_BASE}${path}${qs ? `?${qs}` : ""}`;
}

interface RequestOptions {
  method?: string;
  query?: Query;
  body?: unknown;
  signal?: AbortSignal;
}

/** fetch verso l'API con token, JSON e gestione uniforme degli errori. */
export async function raw(path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json", ...authHeaders() };
  let body: BodyInit | undefined;
  if (opts.body instanceof FormData) body = opts.body;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let response: Response;
  try {
    response = await fetch(buildUrl(path, opts.query), {
      method: opts.method ?? "GET",
      headers,
      body,
      signal: opts.signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "network_error", t("errors.network"));
  }
  if (!response.ok) {
    const error = await toApiError(response);
    if (response.status === 401 && path !== "/auth/login") notifyUnauthorized();
    throw error;
  }
  return response;
}

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const response = await raw(path, opts);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
