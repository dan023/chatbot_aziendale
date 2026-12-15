import type { DocumentItem, User } from "../api/types";

/** Eliminazione e reindicizzazione: chi ha caricato il documento oppure un amministratore. */
export const canManageDocument = (user: User | null, doc: DocumentItem) =>
  !!user && (user.role === "admin" || doc.uploaded_by?.id === user.id);
