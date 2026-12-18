import type { DocumentItem, DocumentNote, User } from "../api/types";

/** Eliminazione e reindicizzazione: chi ha caricato il documento oppure un amministratore. */
export const canManageDocument = (user: User | null, doc: DocumentItem) =>
  !!user && (user.role === "admin" || doc.uploaded_by?.id === user.id);

/** Il testo di una nota lo cambia solo chi l'ha scritta. */
export const canEditNote = (user: User | null, note: DocumentNote) =>
  !!user && note.author?.id === user.id;
export const canDeleteNote = (user: User | null, note: DocumentNote) =>
  canEditNote(user, note) || user?.role === "admin";
