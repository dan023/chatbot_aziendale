import {
  ApiError,
  authHeaders,
  buildUrl,
  parseApiError,
  raw,
  request,
  notifyUnauthorized,
  toApiError,
} from "./client";
import { readSse } from "./sse";
import type {
  AskInput,
  Category,
  Conversation,
  ConversationDetail,
  DocumentFacets,
  DocumentFilters,
  DocumentItem,
  DocumentNote,
  DocumentSummary,
  Health,
  Message,
  MetadataInput,
  Page,
  Source,
  TokenResponse,
  User,
  Role,
} from "./types";
import { t } from "../i18n";

export interface Paging {
  limit?: number;
  offset?: number;
}

// --- autenticazione --------------------------------------------------------
export const login = (username: string, password: string) =>
  request<TokenResponse>("/auth/login", { method: "POST", body: { username, password } });
export const me = () => request<User>("/auth/me");

// --- Utenti (solo admin, FR-AUTH-004, FR-AUTH-010) ---
export interface UserInput {
  username: string;
  password: string;
  role: Role;
}
export interface UserChanges {
  role?: Role;
  is_active?: boolean;
  password?: string;
}
export const listUsers = (paging: Paging = { limit: 100 }) =>
  request<Page<User>>("/users", { query: { ...paging } });
export const createUser = (body: UserInput) =>
  request<User>("/users", { method: "POST", body });
export const updateUser = (id: string, body: UserChanges) =>
  request<User>(`/users/${id}`, { method: "PATCH", body });
export const impersonateUser = (id: string) =>
  request<TokenResponse>(`/users/${id}/impersonate`, { method: "POST" });
export const health = () => request<Health>("/health");

// --- categorie --------------------------------------------------------------
export const listCategories = (q?: string, paging: Paging = { limit: 100 }) =>
  request<Page<Category>>("/categories", { query: { q, ...paging } });
export const createCategory = (body: { name: string; description: string | null }) =>
  request<Category>("/categories", { method: "POST", body });
export const updateCategory = (id: string, body: { name?: string; description?: string | null }) =>
  request<Category>(`/categories/${id}`, { method: "PATCH", body });
export const deleteCategory = (id: string) =>
  request<void>(`/categories/${id}`, { method: "DELETE" });

/** Tutte le categorie, per menu a tendina e filtri (pagine da 100). */
export async function allCategories(): Promise<Category[]> {
  const items: Category[] = [];
  for (let offset = 0; ; offset += 100) {
    const page = await listCategories(undefined, { limit: 100, offset });
    items.push(...page.items);
    if (items.length >= page.total || page.items.length === 0) return items;
  }
}

// --- documenti ---------------------------------------------------------------
export const listDocuments = (filters: DocumentFilters, paging: Paging) =>
  request<Page<DocumentItem>>("/documents", { query: { ...filters, ...paging } });
/** Conteggi per le viste dell'elenco: valgono gli altri filtri, non `status` e `recent_days`. */
export const documentSummary = (filters: DocumentFilters) =>
  request<DocumentSummary>("/documents/summary", {
    query: { ...filters, status: undefined, recent_days: undefined },
  });
export const getDocumentFacets = () => request<DocumentFacets>("/documents/facets");
export const getDocument = (id: string) => request<DocumentItem>(`/documents/${id}`);
export const updateDocument = (id: string, body: Partial<MetadataInput>) =>
  request<DocumentItem>(`/documents/${id}`, { method: "PATCH", body });
export const deleteDocument = (id: string) =>
  request<void>(`/documents/${id}`, { method: "DELETE" });

/** Note aggiuntive, dalla più recente. */
export const listNotes = (documentId: string, paging: Paging) =>
  request<Page<DocumentNote>>(`/documents/${documentId}/notes`, { query: { ...paging } });
export const addNote = (documentId: string, text: string) =>
  request<DocumentNote>(`/documents/${documentId}/notes`, { method: "POST", body: { text } });
export const updateNote = (documentId: string, noteId: string, text: string) =>
  request<DocumentNote>(`/documents/${documentId}/notes/${noteId}`, {
    method: "PATCH",
    body: { text },
  });
export const deleteNote = (documentId: string, noteId: string) =>
  request<void>(`/documents/${documentId}/notes/${noteId}`, { method: "DELETE" });

export const reindexDocument = (id: string) =>
  request<DocumentItem>(`/documents/${id}/reindex`, { method: "POST" });

/** Upload con avanzamento (FR-UI-003): XMLHttpRequest perché fetch non espone il progresso. */
export function uploadDocument(
  file: File,
  metadata: MetadataInput,
  opts: { allowDuplicate?: boolean; onProgress?: (fraction: number) => void } = {},
): { promise: Promise<DocumentItem>; abort: () => void } {
  const form = new FormData();
  form.append("file", file);
  for (const key of ["title", "description", "document_author", "document_date", "ai_notes"] as const) {
    const value = metadata[key];
    if (value) form.append(key, value);
  }
  metadata.tags.forEach((tag) => form.append("tags", tag));
  metadata.category_ids.forEach((id) => form.append("category_ids", id));

  const xhr = new XMLHttpRequest();
  const promise = new Promise<DocumentItem>((resolve, reject) => {
    xhr.open("POST", buildUrl("/documents", { allow_duplicate: opts.allowDuplicate || undefined }));
    for (const [k, v] of Object.entries(authHeaders())) xhr.setRequestHeader(k, v);
    xhr.setRequestHeader("Accept", "application/json");
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) opts.onProgress?.(e.loaded / e.total);
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(JSON.parse(xhr.responseText) as DocumentItem);
        return;
      }
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        // risposta non JSON (es. proxy)
      }
      reject(parseApiError(xhr.status, body, xhr.getResponseHeader("x-request-id")));
    };
    xhr.onerror = () => reject(new ApiError(0, "network_error", t("errors.network")));
    xhr.onabort = () => reject(new DOMException("Upload annullato", "AbortError"));
    xhr.send(form);
  });
  return { promise, abort: () => xhr.abort() };
}

/** Download autenticato: il file non ha un URL pubblico (AC-015). */
export async function downloadDocument(doc: DocumentItem): Promise<void> {
  const response = await raw(`/documents/${doc.id}/content`);
  const url = URL.createObjectURL(await response.blob());
  try {
    const a = document.createElement("a");
    a.href = url;
    a.download = doc.file.original_name;
    document.body.append(a);
    a.click();
    a.remove();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

// --- chat ------------------------------------------------------------------------
export const listChats = (paging: Paging = { limit: 100 }) =>
  request<Page<Conversation>>("/chats", { query: { ...paging } });
export const createChat = (title: string | null = null) =>
  request<Conversation>("/chats", { method: "POST", body: { title } });
export const getChat = (id: string) => request<ConversationDetail>(`/chats/${id}`);
export const renameChat = (id: string, title: string | null) =>
  request<Conversation>(`/chats/${id}`, { method: "PATCH", body: { title } });
export const deleteChat = (id: string) => request<void>(`/chats/${id}`, { method: "DELETE" });
export const rateMessage = (chatId: string, messageId: string, rating: 1 | -1 | null) =>
  request<Message>(`/chats/${chatId}/messages/${messageId}/feedback`, {
    method: "PUT",
    body: { rating },
  });

export type AskEvent =
  | { type: "user_message"; message: Message }
  | { type: "sources"; assistantMessageId: string; sources: Source[] }
  | { type: "token"; text: string }
  | { type: "done"; message: Message }
  | { type: "error"; code: string; message: string; assistantMessage: Message | null };

/** Domanda con risposta progressiva via Server-Sent Events (`?stream=true`). */
export async function* askStream(
  chatId: string,
  input: AskInput,
  signal?: AbortSignal,
): AsyncGenerator<AskEvent, void, undefined> {
  let response: Response;
  try {
    response = await fetch(buildUrl(`/chats/${chatId}/messages`, { stream: true }), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        ...authHeaders(),
      },
      body: JSON.stringify(input),
      signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "network_error", t("errors.network"));
  }
  if (!response.ok || !response.body) {
    if (response.status === 401) notifyUnauthorized();
    throw await toApiError(response);
  }
  for await (const { event, data } of readSse(response.body)) {
    const payload = JSON.parse(data) as Record<string, unknown>;
    switch (event) {
      case "user_message":
        yield { type: "user_message", message: payload as unknown as Message };
        break;
      case "sources":
        yield {
          type: "sources",
          assistantMessageId: String(payload.assistant_message_id),
          sources: payload.sources as Source[],
        };
        break;
      case "token":
        yield { type: "token", text: String(payload.text) };
        break;
      case "done":
        yield { type: "done", message: payload as unknown as Message };
        break;
      case "error":
        yield {
          type: "error",
          code: String(payload.code),
          message: String(payload.message),
          assistantMessage: (payload.assistant_message as Message | undefined) ?? null,
        };
        break;
    }
  }
}
