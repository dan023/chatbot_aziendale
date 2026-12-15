import type { Category, DocumentItem, Message, Source } from "../api/types";
import { USER } from "./utils";

export function makeDoc(overrides: Partial<DocumentItem> = {}): DocumentItem {
  return {
    id: "d1",
    status: "ready",
    error_message: null,
    error_detail: null,
    file: {
      original_name: "listino.xlsx",
      file_type: "xlsx",
      mime_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      size_bytes: 2048,
      content_hash: "a".repeat(64),
    },
    metadata: {
      title: "Listino 2026",
      description: null,
      document_author: null,
      document_date: null,
      ai_notes: null,
      tags: [],
      categories: [{ id: "c1", name: "Commerciale" }],
    },
    uploaded_by: { id: USER.id, username: USER.username },
    created_at: "2026-12-10T09:00:00Z",
    updated_at: "2026-12-10T09:00:00Z",
    metadata_updated_at: null,
    metadata_updated_by: null,
    ...overrides,
  };
}

export const CATEGORY: Category = {
  id: "c1",
  name: "Commerciale",
  description: "Listini e offerte",
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

export const page = <T>(items: T[]) => ({ items, total: items.length, limit: 20, offset: 0 });

export const SOURCE: Source = {
  n: 1,
  chunk_id: "k1",
  document_id: "d1",
  document_name: "listino.xlsx",
  document_title: "Listino 2026",
  page: null,
  sheet: "Listino 2026",
  section: null,
  cell_range: "A1:C4",
  line_range: null,
  location: "foglio Listino 2026, celle A1:C4",
  excerpt: "A1=Prodotto | B1=Prezzo\nA2=Widget | B2=10",
  score: 0.5,
};

export function makeMessage(overrides: Partial<Message> = {}): Message {
  return {
    id: "m1",
    role: "assistant",
    content: "",
    status: "complete",
    created_at: "2026-12-14T10:00:00Z",
    sources: null,
    filters: null,
    model: "qwen3.5:latest",
    error_code: null,
    error_message: null,
    rating: null,
    duration_ms: 1200,
    ...overrides,
  };
}
