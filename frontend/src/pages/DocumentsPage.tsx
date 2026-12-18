import { Button } from "primereact/button";
import { Column } from "primereact/column";
import { confirmDialog } from "primereact/confirmdialog";
import { DataTable } from "primereact/datatable";
import type { DataTablePageEvent } from "primereact/datatable";
import { Dropdown } from "primereact/dropdown";
import { IconField } from "primereact/iconfield";
import { InputIcon } from "primereact/inputicon";
import { InputText } from "primereact/inputtext";
import { Tooltip } from "primereact/tooltip";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import * as api from "../api/endpoints";
import type { DocumentFilters, DocumentItem, DocumentStatus, FileType } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { canEditContent, canManageDocument } from "../auth/permissions";
import { ErrorState } from "../components/ErrorState";
import { DocumentViews } from "../components/DocumentViews";
import { FileTypeIcon } from "../components/FileTypeIcon";
import { StatusTag } from "../components/StatusTag";
import { useNotify } from "../components/ToastProvider";
import { useAsync, useDebounced, useInterval } from "../hooks/useAsync";
import { formatBytes, formatWhen, t } from "../i18n";

const FILE_TYPES: FileType[] = ["pdf", "docx", "xlsx", "txt"];

/** "7 disponibili · 1 con errori · 1 in attesa": solo le voci che contano qualcosa. */
function summaryLine(counts: Record<DocumentStatus, number>): string {
  const parts = [t("documents.summaryReady", { n: counts.ready })];
  if (counts.error) parts.push(t("documents.summaryError", { n: counts.error }));
  if (counts.uploaded + counts.processing)
    parts.push(t("documents.summaryPending", { n: counts.uploaded + counts.processing }));
  return parts.join(" · ");
}
const POLL_MS = 3000;

export function DocumentsPage() {
  const { user } = useAuth();
  const notify = useNotify();
  const [params, setParams] = useSearchParams();
  const [paging, setPaging] = useState({ first: 0, rows: 20 });
  const [search, setSearch] = useState(params.get("q") ?? "");
  const q = useDebounced(search.trim(), 300);

  // I filtri stanno nell'URL: si possono condividere e la pagina categorie vi rimanda
  const filters: DocumentFilters = {
    q: q || undefined,
    category_id: params.get("category_id") ?? undefined,
    file_type: (params.get("file_type") as FileType | null) ?? undefined,
    status: (params.get("status") as DocumentStatus | null) ?? undefined,
    tag: params.get("tag") ?? undefined,
    recent_days: Number(params.get("recent_days")) || undefined,
  };
  const filterKey = JSON.stringify(filters);
  const hasFilters = Object.values(filters).some(Boolean);

  const categories = useAsync(api.allCategories, []);
  const docs = useAsync(
    () => api.listDocuments(filters, { limit: paging.rows, offset: paging.first }),
    [filterKey, paging.first, paging.rows],
  );

  const summary = useAsync(() => api.documentSummary(filters), [filterKey]);

  // FR-UI-003: lo stato si aggiorna da solo finché c'è qualcosa in elaborazione, anche
  // se la vista scelta non lo mostra (i conteggi e le altre viste cambiano comunque)
  const counts = summary.data?.by_status;
  const pending =
    (counts ? counts.uploaded + counts.processing > 0 : false) ||
    !!docs.data?.items.some((d) => d.status === "uploaded" || d.status === "processing");
  function refresh() {
    docs.reload(true);
    summary.reload(true);
  }
  useInterval(refresh, POLL_MS, pending);

  function setFilter(name: keyof DocumentFilters, value: string | null | undefined) {
    setFilters({ [name]: value });
  }

  function setFilters(changes: Partial<Record<keyof DocumentFilters, string | null>>) {
    const next = new URLSearchParams(params);
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    setParams(next, { replace: true });
    setPaging((p) => ({ ...p, first: 0 }));
  }

  function clearFilters() {
    setSearch("");
    setParams(new URLSearchParams(), { replace: true });
    setPaging((p) => ({ ...p, first: 0 }));
  }

  function confirmDelete(doc: DocumentItem) {
    confirmDialog({
      header: t("documents.deleteConfirmTitle"),
      message: t("documents.deleteConfirm", { name: doc.metadata.title ?? doc.file.original_name }),
      icon: "pi pi-exclamation-triangle",
      acceptClassName: "p-button-danger",
      acceptLabel: t("app.delete"),
      rejectLabel: t("app.cancel"),
      defaultFocus: "reject",
      accept: async () => {
        try {
          await api.deleteDocument(doc.id);
          notify.success(t("documents.deleted"));
          docs.reload();
          summary.reload(true);
        } catch (e) {
          notify.error(e);
        }
      },
    });
  }

  async function download(doc: DocumentItem) {
    try {
      await api.downloadDocument(doc);
    } catch (e) {
      notify.error(e);
    }
  }

  const nameBody = (doc: DocumentItem) => (
    <div className="doc-name">
      <FileTypeIcon type={doc.file.file_type} />
      <div className="doc-name-text">
        <Link to={`/documents/${doc.id}`} className="doc-link">
          {doc.metadata.title ?? doc.file.original_name}
        </Link>
        <div className="muted small">
          {doc.metadata.title && `${doc.file.original_name} · `}
          {formatBytes(doc.file.size_bytes)}
        </div>
        {doc.status === "error" && doc.error_message && (
          <div className="small row-error">{doc.error_message}</div>
        )}
      </div>
    </div>
  );

  const actionsBody = (doc: DocumentItem) => (
    <div className="row-actions">
      <Button
        icon="pi pi-download"
        text
        rounded
        aria-label={t("documents.download")}
        data-pr-tooltip={t("documents.download")}
        className="has-tooltip"
        onClick={() => download(doc)}
      />
      {canManageDocument(user, doc) && (
        <Button
          icon="pi pi-trash"
          text
          rounded
          severity="danger"
          aria-label={t("app.delete")}
          data-pr-tooltip={t("app.delete")}
          className="has-tooltip"
          onClick={() => confirmDelete(doc)}
        />
      )}
    </div>
  );

  const emptyMessage = hasFilters ? (
    <div className="empty-state">
      <p>{t("documents.emptyFiltered")}</p>
      <Button label={t("documents.clearFilters")} text onClick={clearFilters} />
    </div>
  ) : (
    <div className="empty-state">
      <i className="pi pi-inbox" aria-hidden="true" />
      <p>{t("documents.empty")}</p>
      {canEditContent(user) && (
        <Link to="/upload">
          <Button label={t("documents.uploadFirst")} icon="pi pi-upload" />
        </Link>
      )}
    </div>
  );

  return (
    <section>
      <Tooltip target=".has-tooltip" position="top" />
      <div className="page-header">
        <div className="title-block">
          <h1>{t("documents.title")}</h1>
          <p className="subline" aria-live="polite">
            {counts ? summaryLine(counts) : "\u00a0"}
            {pending && (
              <span className="muted">
                {" · "}
                <i className="pi pi-sync pi-spin" aria-hidden="true" /> {t("documents.autoRefresh")}
              </span>
            )}
          </p>
        </div>
        <Link to="/upload" tabIndex={-1}>
          <Button label={t("documents.uploadAction")} icon="pi pi-upload" />
        </Link>
      </div>

      <DocumentViews
        status={filters.status}
        recentDays={filters.recent_days}
        summary={summary.data}
        onSelect={(view) =>
          setFilters({
            status: view.status ?? null,
            recent_days: view.recentDays ? String(view.recentDays) : null,
          })
        }
      />

      <div className="documents-main">
          <div className="filters" role="search">
            <IconField iconPosition="left" className="filter-search">
              <InputIcon className="pi pi-search" />
              <InputText
                value={search}
                placeholder={t("documents.search")}
                aria-label={t("documents.search")}
                maxLength={200}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setFilter("q", e.target.value.trim());
                }}
              />
            </IconField>
            <Dropdown
              value={filters.category_id ?? null}
              options={categories.data ?? []}
              optionLabel="name"
              optionValue="id"
              placeholder={t("documents.allCategories")}
              aria-label={t("documents.colCategories")}
              loading={categories.loading}
              filter
              showClear
              onChange={(e) => setFilter("category_id", e.value as string | null)}
            />
            <Dropdown
              value={filters.file_type ?? null}
              options={FILE_TYPES.map((v) => ({ label: v.toUpperCase(), value: v }))}
              placeholder={t("documents.allTypes")}
              aria-label={t("documents.colType")}
              showClear
              onChange={(e) => setFilter("file_type", e.value as string | null)}
            />
            <InputText
              value={params.get("tag") ?? ""}
              placeholder={t("documents.tagFilter")}
              aria-label={t("documents.tagFilter")}
              maxLength={50}
              className="filter-tag"
              onChange={(e) => setFilter("tag", e.target.value.trim())}
            />
            {hasFilters && (
              <Button label={t("documents.clearFilters")} icon="pi pi-filter-slash" text onClick={clearFilters} />
            )}
          </div>

          {docs.error !== null && !docs.loading ? (
            <ErrorState error={docs.error} onRetry={docs.reload} />
          ) : (
            <DataTable
              value={docs.data?.items ?? []}
              dataKey="id"
              lazy
              paginator={(docs.data?.total ?? 0) > paging.rows}
              first={paging.first}
              rows={paging.rows}
              totalRecords={docs.data?.total ?? 0}
              rowsPerPageOptions={[10, 20, 50, 100]}
              onPage={(e: DataTablePageEvent) => setPaging({ first: e.first, rows: e.rows })}
              loading={docs.loading}
              emptyMessage={emptyMessage}
              rowHover
              responsiveLayout="stack"
              breakpoint="640px"
              aria-label={t("documents.title")}
            >
              <Column header={t("documents.colName")} body={nameBody} />
              <Column
                header={t("documents.colCategories")}
                className="categories-col"
                body={(d: DocumentItem) =>
                  d.metadata.categories.length ? (
                    <div className="chip-list">
                      {d.metadata.categories.map((c) => (
                        <span key={c.id} className="chip">
                          {c.name}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <span className="muted">—</span>
                  )
                }
              />
              <Column
                header={t("documents.colStatus")}
                className="status-col"
                body={(d: DocumentItem) => <StatusTag status={d.status} />}
              />
              <Column
                header={t("documents.colUploaded")}
                className="date-col"
                body={(d: DocumentItem) => (
                  <>
                    <div className="num">{formatWhen(d.created_at)}</div>
                    {d.uploaded_by && <div className="muted small">{d.uploaded_by.username}</div>}
                  </>
                )}
              />
              <Column
                header={<span className="sr-only">{t("documents.actions")}</span>}
                body={actionsBody}
                className="actions-col"
              />
            </DataTable>
          )}
      </div>
    </section>
  );
}
