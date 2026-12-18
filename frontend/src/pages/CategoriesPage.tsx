import { Button } from "primereact/button";
import { Column } from "primereact/column";
import { confirmDialog } from "primereact/confirmdialog";
import { DataTable } from "primereact/datatable";
import type { DataTablePageEvent } from "primereact/datatable";
import { Dialog } from "primereact/dialog";
import { IconField } from "primereact/iconfield";
import { InputIcon } from "primereact/inputicon";
import { InputText } from "primereact/inputtext";
import { InputTextarea } from "primereact/inputtextarea";
import { Message } from "primereact/message";
import { useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router";

import * as api from "../api/endpoints";
import type { Category } from "../api/types";
import { ErrorState } from "../components/ErrorState";
import { errorText, useNotify } from "../components/ToastProvider";
import { useAsync, useDebounced } from "../hooks/useAsync";
import { formatWhen, t } from "../i18n";
import { useAuth } from "../auth/AuthContext";
import { canManageCategories } from "../auth/permissions";

interface Editing {
  id: string | null;
  name: string;
  description: string;
}

export function CategoriesPage() {
  // creare, rinominare ed eliminare categorie: solo amministratori (FR-AUTH-004)
  const manage = canManageCategories(useAuth().user);
  const notify = useNotify();
  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim(), 300);
  const [paging, setPaging] = useState({ first: 0, rows: 20 });
  const list = useAsync(
    () => api.listCategories(q || undefined, { limit: paging.rows, offset: paging.first }),
    [q, paging.first, paging.rows],
  );
  const [editing, setEditing] = useState<Editing | null>(null);
  const [submitted, setSubmitted] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<unknown>(null);

  function open(category?: Category) {
    setEditing({
      id: category?.id ?? null,
      name: category?.name ?? "",
      description: category?.description ?? "",
    });
    setSubmitted(false);
    setFormError(null);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setSubmitted(true);
    const name = editing.name.trim();
    if (!name) return;
    const body = { name, description: editing.description.trim() || null };
    setSaving(true);
    setFormError(null);
    try {
      if (editing.id) await api.updateCategory(editing.id, body);
      else await api.createCategory(body);
      notify.success(t(editing.id ? "categories.updated" : "categories.created"), name);
      setEditing(null);
      list.reload();
    } catch (err) {
      setFormError(err); // es. 409 nome già esistente: resta nel dialogo
    } finally {
      setSaving(false);
    }
  }

  function confirmDelete(category: Category) {
    confirmDialog({
      header: t("categories.deleteConfirmTitle"),
      message:
        category.document_count === undefined
          ? t("categories.deleteConfirm", { name: category.name })
          : category.document_count === 0
            ? t("categories.deleteConfirmUnused", { name: category.name })
            : t(
                category.document_count === 1
                  ? "categories.deleteConfirmOne"
                  : "categories.deleteConfirmCount",
                { name: category.name, n: category.document_count },
              ),
      icon: "pi pi-exclamation-triangle",
      acceptClassName: "p-button-danger",
      acceptLabel: t("app.delete"),
      rejectLabel: t("app.cancel"),
      defaultFocus: "reject",
      accept: async () => {
        try {
          await api.deleteCategory(category.id);
          notify.success(t("categories.deleted"), category.name);
          list.reload();
        } catch (err) {
          notify.error(err);
        }
      },
    });
  }

  const nameInvalid = submitted && !editing?.name.trim();

  return (
    <section>
      <div className="page-header">
        <div className="title-block">
          <h1>{t("categories.title")}</h1>
          <p className="subline">{t("categories.subtitle")}</p>
        </div>
        {manage && <Button label={t("categories.new")} icon="pi pi-plus" onClick={() => open()} />}
      </div>
      <div className="filters" role="search">
        <IconField iconPosition="left" className="filter-search">
          <InputIcon className="pi pi-search" />
          <InputText
            value={search}
            placeholder={t("categories.search")}
            aria-label={t("categories.search")}
            maxLength={100}
            onChange={(e) => {
              setSearch(e.target.value);
              setPaging((p) => ({ ...p, first: 0 }));
            }}
          />
        </IconField>
      </div>

      {list.error !== null && !list.loading ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : (
        <DataTable
          value={list.data?.items ?? []}
          dataKey="id"
          lazy
          paginator={(list.data?.total ?? 0) > paging.rows}
          first={paging.first}
          rows={paging.rows}
          totalRecords={list.data?.total ?? 0}
          rowsPerPageOptions={[10, 20, 50, 100]}
          onPage={(e: DataTablePageEvent) => setPaging({ first: e.first, rows: e.rows })}
          loading={list.loading}
          emptyMessage={<div className="empty-state">{t("categories.empty")}</div>}
          rowHover
          responsiveLayout="stack"
          breakpoint="640px"
          aria-label={t("categories.title")}
        >
          <Column
            header={t("categories.name")}
            body={(c: Category) => (
              <Link to={`/documents?category_id=${c.id}`} className="doc-link">
                {c.name}
              </Link>
            )}
          />
          <Column
            header={t("categories.description")}
            body={(c: Category) => c.description ?? <span className="muted">—</span>}
          />
          <Column
            header={t("categories.documents")}
            className="count-col"
            headerClassName="count-col"
            body={(c: Category) =>
              c.document_count ? (
                <Link to={`/documents?category_id=${c.id}`} className="num">
                  {c.document_count}
                </Link>
              ) : (
                <span className="num zero">{c.document_count ?? "—"}</span>
              )
            }
          />
          <Column
            header={t("categories.createdAt")}
            className="date-col"
            body={(c: Category) => <span className="num">{formatWhen(c.created_at)}</span>}
          />
          {manage && (
          <Column
            header={<span className="sr-only">{t("documents.actions")}</span>}
            className="actions-col"
            body={(c: Category) => (
              <div className="row-actions">
                <Button
                  icon="pi pi-pencil"
                  text
                  rounded
                  aria-label={`${t("app.edit")} ${c.name}`}
                  onClick={() => open(c)}
                />
                <Button
                  icon="pi pi-trash"
                  text
                  rounded
                  severity="danger"
                  aria-label={`${t("app.delete")} ${c.name}`}
                  onClick={() => confirmDelete(c)}
                />
              </div>
            )}
          />
          )}
        </DataTable>
      )}

      <Dialog
        visible={editing !== null}
        header={editing?.id ? t("categories.editTitle") : t("categories.new")}
        onHide={() => !saving && setEditing(null)}
        className="form-dialog"
        modal
      >
        {editing && (
          <form onSubmit={save} noValidate className="form-grid">
            {formError !== null && <Message severity="error" text={errorText(formError)} />}
            <div className="field">
              <label htmlFor="category-name">{t("categories.name")} *</label>
              <InputText
                id="category-name"
                value={editing.name}
                maxLength={100}
                autoFocus
                invalid={nameInvalid}
                aria-describedby={nameInvalid ? "category-name-error" : undefined}
                onChange={(e) => setEditing({ ...editing, name: e.target.value })}
              />
              {nameInvalid && (
                <small id="category-name-error" className="field-error">
                  {t("categories.nameRequired")}
                </small>
              )}
            </div>
            <div className="field">
              <label htmlFor="category-description">{t("categories.description")}</label>
              <InputTextarea
                id="category-description"
                value={editing.description}
                rows={3}
                maxLength={2000}
                onChange={(e) => setEditing({ ...editing, description: e.target.value })}
              />
            </div>
            <div className="form-actions">
              <Button
                type="button"
                label={t("app.cancel")}
                text
                disabled={saving}
                onClick={() => setEditing(null)}
              />
              <Button type="submit" label={t("app.save")} icon="pi pi-check" loading={saving} />
            </div>
          </form>
        )}
      </Dialog>
    </section>
  );
}
