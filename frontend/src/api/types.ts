// Allineati agli schemi Pydantic del backend (/api/v1/openapi.json)
/** FR-AUTH-004: `user` consulta, `editor` gestisce i propri documenti, `admin` tutto. */
export type Role = "user" | "editor" | "admin";
export type DocumentStatus = "uploaded" | "processing" | "ready" | "error";
export type FileType = "pdf" | "docx" | "xlsx" | "txt";
export type MessageStatus = "complete" | "generating" | "no_sources" | "error";

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
}

export interface User {
  id: string;
  username: string;
  role: Role;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  last_login_at: string | null;
}

export interface Ref {
  id: string;
  username: string;
}

export interface CategoryRef {
  id: string;
  name: string;
}

export interface Category {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  /** Solo nell'elenco: documenti associati (FR-CAT-004). */
  document_count?: number;
}

export interface DocumentMetadata {
  title: string | null;
  description: string | null;
  document_author: string | null;
  document_date: string | null;
  ai_notes: string | null;
  tags: string[];
  categories: CategoryRef[];
}

export interface MetadataInput {
  title: string | null;
  description: string | null;
  document_author: string | null;
  document_date: string | null;
  ai_notes: string | null;
  tags: string[];
  category_ids: string[];
}

export interface DocumentItem {
  id: string;
  status: DocumentStatus;
  error_message: string | null;
  error_detail: string | null;
  file: {
    original_name: string;
    file_type: FileType;
    mime_type: string;
    size_bytes: number;
    content_hash: string;
  };
  metadata: DocumentMetadata;
  uploaded_by: Ref | null;
  created_at: string;
  updated_at: string;
  metadata_updated_at: string | null;
  metadata_updated_by: Ref | null;
}

/** Nota aggiuntiva di un documento: autore e date li assegna il backend. */
export interface DocumentNote {
  id: string;
  text: string;
  author: Ref | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentFilters {
  q?: string;
  category_id?: string;
  file_type?: FileType;
  status?: DocumentStatus;
  tag?: string;
  recent_days?: number;
}

export interface DocumentSummary {
  total: number;
  recent: number;
  recent_days: number;
  by_status: Record<DocumentStatus, number>;
}

export interface Conversation {
  id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface Source {
  n: number;
  chunk_id: string;
  document_id: string;
  document_name: string;
  document_title: string | null;
  page: number | null;
  sheet: string | null;
  section: string | null;
  cell_range: string | null;
  line_range: string | null;
  location: string | null;
  excerpt: string;
  score: number;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: MessageStatus;
  created_at: string;
  sources: Source[] | null;
  filters: { document_ids?: string[]; category_ids?: string[] } | null;
  model: string | null;
  error_code: string | null;
  error_message: string | null;
  rating: number | null;
  duration_ms: number | null;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

/** Filtri della chat (FR-AI-003): tipi diversi in AND, valori dello stesso tipo in OR. */
export interface ChatFilters {
  document_ids: string[];
  category_ids: string[];
  authors: string[];
  tags: string[];
  file_types: FileType[];
  /** Data del documento, `YYYY-MM-DD` */
  date_from: string | null;
  date_to: string | null;
}

export interface AskInput extends ChatFilters {
  content: string;
}

export interface FacetValue {
  value: string;
  count: number;
}

/** Autori e tag dei documenti disponibili, da proporre nei filtri della chat. */
export interface DocumentFacets {
  authors: FacetValue[];
  tags: FacetValue[];
}

export interface Health {
  status: "ok" | "degraded" | "error";
  checks: { database: string; storage: string; ollama: string };
}
