import { Button } from "primereact/button";
import { Card } from "primereact/card";
import { confirmDialog } from "primereact/confirmdialog";
import { InputTextarea } from "primereact/inputtextarea";
import { Paginator } from "primereact/paginator";
import { ProgressSpinner } from "primereact/progressspinner";
import { useState } from "react";

import * as api from "../api/endpoints";
import type { DocumentNote } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { canDeleteNote, canEditNote } from "../auth/permissions";
import { useAsync } from "../hooks/useAsync";
import { formatDateTime, t } from "../i18n";
import { ErrorState } from "./ErrorState";
import { LIMITS } from "./MetadataForm";
import { useNotify } from "./ToastProvider";

const PAGE_SIZE = 10;

/** Note aggiuntive di un documento, ognuna con autore e data. */
export function DocumentNotes({ documentId, canAdd }: { documentId: string; canAdd: boolean }) {
  const { user } = useAuth();
  const notify = useNotify();
  const [first, setFirst] = useState(0);
  const [draft, setDraft] = useState("");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const notes = useAsync(
    () => api.listNotes(documentId, { limit: PAGE_SIZE, offset: first }),
    [documentId, first],
  );
  const items = notes.data?.items ?? [];
  const total = notes.data?.total ?? 0;

  async function run(action: () => Promise<unknown>, message: string): Promise<boolean> {
    setBusy(true);
    try {
      await action();
      notify.success(message);
      return true;
    } catch (e) {
      notify.error(e);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function add() {
    if (!(await run(() => api.addNote(documentId, draft.trim()), t("notes.added")))) return;
    setDraft("");
    setFirst(0); // la nuova nota è la prima dell'elenco
    notes.reload(true);
  }

  async function saveEdit(id: string, text: string) {
    if (!(await run(() => api.updateNote(documentId, id, text.trim()), t("notes.updated")))) return;
    setEditing(null);
    notes.reload(true);
  }

  function confirmDelete(note: DocumentNote) {
    confirmDialog({
      header: t("notes.deleteConfirmTitle"),
      message: t("notes.deleteConfirm"),
      icon: "pi pi-exclamation-triangle",
      acceptClassName: "p-button-danger",
      acceptLabel: t("app.delete"),
      rejectLabel: t("app.cancel"),
      defaultFocus: "reject",
      accept: async () => {
        if (!(await run(() => api.deleteNote(documentId, note.id), t("notes.deleted")))) return;
        // Eliminata l'ultima della pagina: si torna alla precedente
        if (items.length === 1 && first > 0) setFirst(first - PAGE_SIZE);
        notes.reload(true);
      },
    });
  }

  return (
    <Card title={total > 0 ? `${t("notes.title")} (${total})` : t("notes.title")}>
      <p className="hint notes-hint">{t("notes.hint")}</p>
      {canAdd && (
        <>
          <div className="field">
            <label htmlFor="new-note">{t("notes.newLabel")}</label>
            <InputTextarea
              id="new-note"
              value={draft}
              rows={2}
              autoResize
              maxLength={LIMITS.notes}
              placeholder={t("notes.placeholder")}
              onChange={(e) => setDraft(e.target.value)}
            />
          </div>
          <div className="form-actions">
            <Button
              label={t("notes.add")}
              icon="pi pi-plus"
              disabled={!draft.trim() || busy}
              onClick={add}
            />
          </div>
        </>
      )}

      {notes.error !== null && !notes.data ? (
        <ErrorState error={notes.error} onRetry={notes.reload} />
      ) : notes.loading && !notes.data ? (
        <ProgressSpinner aria-label={t("app.loading")} className="notes-loading" />
      ) : items.length === 0 ? (
        <p className="muted">{t("notes.empty")}</p>
      ) : (
        <ul className="notes-list">
          {items.map((note) => (
            <li key={note.id} className="note">
              <div className="note-header">
                <span className="small muted">
                  <strong>{note.author?.username ?? t("notes.deletedAuthor")}</strong> ·{" "}
                  <time dateTime={note.created_at}>{formatDateTime(note.created_at)}</time>
                  {note.updated_at !== note.created_at && (
                    <> · {t("notes.edited", { date: formatDateTime(note.updated_at) })}</>
                  )}
                </span>
                <span className="row-actions">
                  {canEditNote(user, note) && editing?.id !== note.id && (
                    <Button
                      icon="pi pi-pencil"
                      text
                      rounded
                      size="small"
                      aria-label={t("app.edit")}
                      onClick={() => setEditing({ id: note.id, text: note.text })}
                    />
                  )}
                  {canDeleteNote(user, note) && (
                    <Button
                      icon="pi pi-trash"
                      text
                      rounded
                      size="small"
                      severity="danger"
                      aria-label={t("app.delete")}
                      onClick={() => confirmDelete(note)}
                    />
                  )}
                </span>
              </div>
              {editing?.id === note.id ? (
                <>
                  <InputTextarea
                    value={editing.text}
                    rows={2}
                    autoResize
                    autoFocus
                    maxLength={LIMITS.notes}
                    aria-label={t("notes.editLabel")}
                    className="note-edit"
                    onChange={(e) => setEditing({ id: note.id, text: e.target.value })}
                  />
                  <div className="form-actions">
                    <Button
                      label={t("app.cancel")}
                      text
                      size="small"
                      onClick={() => setEditing(null)}
                    />
                    <Button
                      label={t("app.save")}
                      size="small"
                      disabled={!editing.text.trim() || editing.text === note.text || busy}
                      onClick={() => saveEdit(note.id, editing.text)}
                    />
                  </div>
                </>
              ) : (
                <p className="note-text">{note.text}</p>
              )}
            </li>
          ))}
        </ul>
      )}
      {total > PAGE_SIZE && (
        <Paginator
          first={first}
          rows={PAGE_SIZE}
          totalRecords={total}
          onPageChange={(e) => {
            setEditing(null);
            setFirst(e.first);
          }}
        />
      )}
    </Card>
  );
}
