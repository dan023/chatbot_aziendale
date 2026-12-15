import { Button } from "primereact/button";
import { Column } from "primereact/column";
import { confirmDialog } from "primereact/confirmdialog";
import { DataTable } from "primereact/datatable";
import type { DataTablePageEvent } from "primereact/datatable";
import { Dropdown } from "primereact/dropdown";
import { IconField } from "primereact/iconfield";
import { InputIcon } from "primereact/inputicon";
import { InputText } from "primereact/inputtext";
import { Tag } from "primereact/tag";
import { Tooltip } from "primereact/tooltip";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import * as api from "../api/endpoints";
import type { DocumentFilters, DocumentItem, DocumentStatus, FileType } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { canManageDocument } from "../auth/permissions";
import { ErrorState } from "../components/ErrorState";
import { DocumentViews } from "../components/DocumentViews";
import { FileTypeIcon } from "../components/FileTypeIcon";
import { StatusTag } from "../components/StatusTag";
import { useNotify } from "../components/ToastProvider";
import { useAsync, useDebounced, useInterval } from "../hooks/useAsync";
import { formatBytes, formatDateTime, t } from "../i18n";

const FILE_TYPES: FileType[] = ["pdf", "docx", "xlsx", "txt"];
const POLL_MS = 3000;

export function DocumentsPage() {
  const { user } = useAuth();
  const notify = useNotify();
  const navigate = useNavigate();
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
      <div>
        <Link to={`/documents/${doc.id}`} className="doc-link">
          {doc.metadata.title ?? doc.file.original_name}
        </Link>
        {doc.metadata.title && <div className="muted small">{doc.file.original_name}</div>}
        {doc.status === "error" && doc.error_message && (
          <div className="field-error small">{doc.error_message}</div>
        )}
      </div>
    </div>
  );

  const actionsBody = (doc: DocumentItem) => (
    <div className="row-actions">
      <Button
        icon="pi pi-eye"
        text
        rounded
        aria-label={t("documents.open")}
        data-pr-tooltip={t("documents.open")}
        className="has-tooltip"
        onClick={() => navigate(`/documents/${doc.id}`)}
      />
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
      <Link to="/upload">
        <Button label={t("documents.uploadFirst")} icon="pi pi-upload" />
      </Link>
    </div>
  );

  return (
    <section>
      <Tooltip target=".has-tooltip" position="top" />
      <div className="page-header">
        <h1>{t("documents.title")}</h1>
        <Link to="/upload">
          <Button label={t("nav.upload")} icon="pi pi-upload" />
        </Link>
      </div>

      <div className="documents-layout">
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

          {pending && (
            <p className="muted small" aria-live="polite">
              <i className="pi pi-sync pi-spin" aria-hidden="true" /> {t("documents.autoRefresh")}
            </p>
          )}

          {docs.error !== null && !docs.loading ? (
            <ErrorState error={docs.error} onRetry={docs.reload} />
          ) : (
            <DataTable
              value={docs.data?.items ?? []}
              dataKey="id"
              lazy
              paginator
              first={paging.first}
              rows={paging.rows}
              totalRecords={docs.data?.total ?? 0}
              rowsPerPageOptions={[10, 20, 50, 100]}
              onPage={(e: DataTablePageEvent) => setPaging({ first: e.first, rows: e.rows })}
              loading={docs.loading}
              emptyMessage={emptyMessage}
              stripedRows
              responsiveLayout="stack"
              breakpoint="768px"
              aria-label={t("documents.title")}
            >
              <Column header={t("documents.colName")} body={nameBody} />
              <Column
                header={t("documents.colStatus")}
                body={(d: DocumentItem) => <StatusTag status={d.status} />}
              />
              <Column
                header={t("documents.colCategories")}
                body={(d: DocumentItem) => (
                  <div className="chip-list">
                    {d.metadata.categories.map((c) => (
                      <Tag key={c.id} value={c.name} severity="secondary" />
                    ))}
                  </div>
                )}
              />
              <Column
                header={t("documents.colSize")}
                body={(d: DocumentItem) => formatBytes(d.file.size_bytes)}
              />
              <Column
                header={t("documents.colUploaded")}
                body={(d: DocumentItem) => (
                  <>
                    {formatDateTime(d.created_at)}
                    {d.uploaded_by && <div className="muted small">{d.uploaded_by.username}</div>}
                  </>
                )}
              />
              <Column header={t("documents.actions")} body={actionsBody} className="actions-col" />
            </DataTable>
          )}
        </div>
      </div>
    </section>
  );
}
