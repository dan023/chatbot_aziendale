import { Button } from "primereact/button";
import { Card } from "primereact/card";
import { confirmDialog } from "primereact/confirmdialog";
import { Message } from "primereact/message";
import { ProgressSpinner } from "primereact/progressspinner";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import * as api from "../api/endpoints";
import type { DocumentItem, MetadataInput } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { canManageDocument } from "../auth/permissions";
import { DocumentNotes } from "../components/DocumentNotes";
import { ErrorState } from "../components/ErrorState";
import { FileTypeIcon } from "../components/FileTypeIcon";
import { MetadataForm, withPendingTag } from "../components/MetadataForm";
import { StatusTag } from "../components/StatusTag";
import { useNotify } from "../components/ToastProvider";
import { useAsync, useInterval } from "../hooks/useAsync";
import { formatBytes, formatDateTime, formatWhen, t } from "../i18n";

const toInput = (doc: DocumentItem): MetadataInput => ({
  title: doc.metadata.title,
  description: doc.metadata.description,
  document_author: doc.metadata.document_author,
  ai_notes: doc.metadata.ai_notes,
  document_date: doc.metadata.document_date,
  tags: doc.metadata.tags,
  category_ids: doc.metadata.categories.map((c) => c.id),
});

export function DocumentDetailPage() {
  const { id = "" } = useParams();
  const { user } = useAuth();
  const notify = useNotify();
  const navigate = useNavigate();
  const doc = useAsync(() => api.getDocument(id), [id]);
  const categories = useAsync(api.allCategories, []);
  // Modifiche non ancora salvate (null = si mostrano i dati salvati, anche durante il polling)
  const [edits, setEdits] = useState<MetadataInput | null>(null);
  const [pendingTag, setPendingTag] = useState("");
  // cambia per ricreare il modulo e svuotare il testo rimasto nel campo dei tag
  const [formKey, setFormKey] = useState(0);
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState(false);

  const current = doc.data;

  const processing = current?.status === "uploaded" || current?.status === "processing";
  useInterval(() => doc.reload(true), 3000, processing);

  if (doc.loading && !current) {
    return (
      <div className="center-block" aria-busy="true">
        <ProgressSpinner aria-label={t("app.loading")} />
      </div>
    );
  }
  if (doc.error !== null && !current) return <ErrorState error={doc.error} onRetry={doc.reload} />;
  if (!current) return null;

  const editable = canManageDocument(user, current);
  const form = edits ?? toInput(current);
  const saved = JSON.stringify(toInput(current));
  // un tag scritto ma non confermato con Invio è già una modifica
  const dirty = JSON.stringify(withPendingTag(form, pendingTag)) !== saved;

  function reset() {
    setEdits(null);
    setPendingTag("");
    setFormKey((k) => k + 1);
  }

  async function save() {
    setSaving(true);
    try {
      const updated = await api.updateDocument(id, withPendingTag(form, pendingTag));
      doc.setData(updated);
      reset();
      notify.success(t("detail.saved"));
    } catch (e) {
      notify.error(e);
    } finally {
      setSaving(false);
    }
  }

  async function reindex() {
    setBusy(true);
    try {
      doc.setData(await api.reindexDocument(id));
      notify.success(t("detail.reindexed"));
    } catch (e) {
      notify.error(e);
    } finally {
      setBusy(false);
    }
  }

  function confirmDelete(d: DocumentItem) {
    confirmDialog({
      header: t("documents.deleteConfirmTitle"),
      message: t("documents.deleteConfirm", { name: d.metadata.title ?? d.file.original_name }),
      icon: "pi pi-exclamation-triangle",
      acceptClassName: "p-button-danger",
      acceptLabel: t("app.delete"),
      rejectLabel: t("app.cancel"),
      defaultFocus: "reject",
      accept: async () => {
        try {
          await api.deleteDocument(d.id);
          notify.success(t("documents.deleted"));
          navigate("/documents");
        } catch (e) {
          notify.error(e);
        }
      },
    });
  }

  const name = current.metadata.title ?? current.file.original_name;

  return (
    <section>
      <div className="page-header">
        <div className="title-block">
          <Link to="/documents" className="back-link small">
            <i className="pi pi-arrow-left" aria-hidden="true" /> {t("nav.documents")}
          </Link>
          <div className="title-row">
            <FileTypeIcon type={current.file.file_type} />
            <h1>{name}</h1>
            <StatusTag status={current.status} />
          </div>
          <p className="subline">
            {[
              current.file.file_type.toUpperCase(),
              formatBytes(current.file.size_bytes),
              current.uploaded_by?.username,
              formatWhen(current.created_at),
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        <div className="header-actions">
          {canManageDocument(user, current) && (
            <Button
              label={t("app.delete")}
              icon="pi pi-trash"
              severity="danger"
              text
              onClick={() => confirmDelete(current)}
            />
          )}
          {!processing && (
            <Button
              label={t("detail.reindex")}
              icon="pi pi-refresh"
              severity="secondary"
              loading={busy}
              onClick={reindex}
            />
          )}
          <Button
            label={t("documents.download")}
            icon="pi pi-download"
            severity="secondary"
            onClick={() => api.downloadDocument(current).catch(notify.error)}
          />
          {current.status === "ready" && (
            <Link to={`/chat?document_id=${current.id}`} tabIndex={-1}>
              <Button label={t("detail.askAbout")} icon="pi pi-comments" />
            </Link>
          )}
        </div>
      </div>

      {processing && (
        <Message
          severity="info"
          className="block-message"
          text={t("detail.processingNote")}
          aria-live="polite"
        />
      )}
      {current.status === "error" && (
        <div className="block-message" role="alert">
          <Message severity="error" text={current.error_message ?? t("errors.generic")} />
          {current.error_detail && (
            <details className="diagnostic">
              <summary>{t("detail.errorDiagnostic")}</summary>
              <pre>{current.error_detail}</pre>
            </details>
          )}
        </div>
      )}

      <div className="detail-grid">
        <div className="detail-side">
          <Card title={t("detail.metaSection")}>
            <MetadataForm
              key={formKey}
              idPrefix="detail"
              value={form}
              categories={categories.data ?? []}
              categoriesLoading={categories.loading}
              disabled={saving || !editable}
              onChange={setEdits}
              onPendingTagChange={setPendingTag}
            />
            <div className="form-actions">
              {!editable && <span className="form-meta muted small">{t("detail.readOnly")}</span>}
              {current.metadata_updated_by && (
                <span className="form-meta muted small">
                  {t("detail.updatedBy")} {current.metadata_updated_by.username},{" "}
                  {formatWhen(current.metadata_updated_at)}
                </span>
              )}
              {editable && (
                <>
                  <Button
                    label={t("app.cancel")}
                    text
                    disabled={!dirty || saving}
                    onClick={reset}
                  />
                  <Button
                    label={t("app.save")}
                    icon="pi pi-save"
                    loading={saving}
                    disabled={!dirty}
                    onClick={save}
                  />
                </>
              )}
            </div>
          </Card>
        </div>

        <div className="detail-side">
          <DocumentNotes documentId={current.id} canAdd={editable} />
          <Card title={t("detail.fileSection")}>
            <dl className="info-list">
              <dt>{t("detail.originalName")}</dt>
              <dd>{current.file.original_name}</dd>
              <dt>{t("detail.type")}</dt>
              <dd>{current.file.file_type.toUpperCase()}</dd>
              <dt>{t("detail.size")}</dt>
              <dd>{formatBytes(current.file.size_bytes)}</dd>
              <dt>{t("detail.uploadedBy")}</dt>
              <dd>{current.uploaded_by?.username ?? "—"}</dd>
              <dt>{t("detail.uploadedAt")}</dt>
              <dd>{formatDateTime(current.created_at)}</dd>
              <dt>{t("detail.hash")}</dt>
              <dd className="hash">
                <code className="break">{current.file.content_hash}</code>
                <Button
                  icon="pi pi-copy"
                  text
                  size="small"
                  aria-label={t("detail.copyHash")}
                  onClick={() =>
                    void navigator.clipboard
                      ?.writeText(current.file.content_hash)
                      .then(() => notify.success(t("detail.hashCopied")))
                  }
                />
              </dd>
            </dl>
          </Card>
        </div>
      </div>
    </section>
  );
}
