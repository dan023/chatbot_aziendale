import type { DocumentItem, DocumentNote, User } from "../api/types";

/* Le stesse regole del backend (services/permissions.py, FR-AUTH-004): qui servono solo a
 * nascondere le azioni non consentite, il controllo vero lo fa l'API. */

const isAdmin = (user: User | null) => user?.role === "admin";

/** Caricare documenti e scrivere note: editor e amministratori. */
export const canEditContent = (user: User | null) =>
  user?.role === "editor" || user?.role === "admin";

/** Modificare, eliminare, reindicizzare e annotare: admin su tutti, editor sui propri. */
export const canManageDocument = (user: User | null, doc: DocumentItem) =>
  isAdmin(user) || (user?.role === "editor" && doc.uploaded_by?.id === user.id);

/** Creare, rinominare ed eliminare categorie. */
export const canManageCategories = isAdmin;

/** Il testo di una nota lo cambia solo chi l'ha scritta, se può ancora scrivere. */
export const canEditNote = (user: User | null, note: DocumentNote) =>
  canEditContent(user) && note.author?.id === user?.id;
export const canDeleteNote = (user: User | null, note: DocumentNote) =>
  canEditNote(user, note) || isAdmin(user);
