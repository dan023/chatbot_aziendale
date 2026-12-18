import { Button } from "primereact/button";
import { Column } from "primereact/column";
import { confirmDialog } from "primereact/confirmdialog";
import { DataTable } from "primereact/datatable";
import { Dialog } from "primereact/dialog";
import { Dropdown } from "primereact/dropdown";
import { InputText } from "primereact/inputtext";
import { Message } from "primereact/message";
import { Password } from "primereact/password";
import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router";

import * as api from "../api/endpoints";
import type { Role, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ErrorState } from "../components/ErrorState";
import { errorText, useNotify } from "../components/ToastProvider";
import { useAsync } from "../hooks/useAsync";
import { formatWhen, t } from "../i18n";

const ROLES: { value: Role; label: string }[] = [
  { value: "user", label: t("app.roleUser") },
  { value: "editor", label: t("app.roleEditor") },
  { value: "admin", label: t("app.roleAdmin") },
];
const roleLabel = (role: Role) => ROLES.find((r) => r.value === role)?.label ?? role;
const MIN_PASSWORD = 10;

/** Gestione utenti per gli amministratori (FR-AUTH-004, FR-AUTH-010). */
export function UsersPage() {
  const { user: me, impersonate } = useAuth();
  const notify = useNotify();
  const navigate = useNavigate();
  const users = useAsync(() => api.listUsers(), []);
  const [creating, setCreating] = useState<api.UserInput | null>(null);
  const [resetting, setResetting] = useState<{ user: User; password: string } | null>(null);
  const [formError, setFormError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);

  async function change(user: User, changes: api.UserChanges, message: string) {
    try {
      await api.updateUser(user.id, changes);
      notify.success(message);
      users.reload(true);
    } catch (err) {
      notify.error(err);
    }
  }

  async function submit(e: FormEvent, action: () => Promise<void>) {
    e.preventDefault();
    setSaving(true);
    setFormError(null);
    try {
      await action();
    } catch (err) {
      setFormError(err);
    } finally {
      setSaving(false);
    }
  }

  const create = (e: FormEvent) =>
    submit(e, async () => {
      if (!creating) return;
      const created = await api.createUser({ ...creating, username: creating.username.trim() });
      notify.success(t("users.created", { user: created.username }));
      setCreating(null);
      users.reload(true);
    });

  const reset = (e: FormEvent) =>
    submit(e, async () => {
      if (!resetting) return;
      await api.updateUser(resetting.user.id, { password: resetting.password });
      notify.success(t("users.passwordReset", { user: resetting.user.username }));
      setResetting(null);
    });

  function toggleActive(user: User) {
    if (!user.is_active) {
      void change(user, { is_active: true }, t("users.updated", { user: user.username }));
      return;
    }
    confirmDialog({
      header: t("users.deactivateTitle"),
      message: t("users.deactivateConfirm", { user: user.username }),
      icon: "pi pi-exclamation-triangle",
      acceptClassName: "p-button-danger",
      acceptLabel: t("users.deactivate"),
      rejectLabel: t("app.cancel"),
      defaultFocus: "reject",
      accept: () => change(user, { is_active: false }, t("users.updated", { user: user.username })),
    });
  }

  async function switchTo(user: User) {
    try {
      await impersonate(user.id);
      navigate("/chat");
    } catch (err) {
      notify.error(err);
    }
  }

  const items = users.data?.items ?? [];
  const closeForms = () => {
    if (saving) return;
    setCreating(null);
    setResetting(null);
    setFormError(null);
  };

  return (
    <section>
      <div className="page-header">
        <div className="title-block">
          <h1>{t("users.title")}</h1>
          <p className="subline">{t("users.subtitle")}</p>
        </div>
        <Button
          label={t("users.new")}
          icon="pi pi-user-plus"
          onClick={() => setCreating({ username: "", password: "", role: "user" })}
        />
      </div>
      <p className="hint">{t("users.roleHelp")}</p>

      {users.error !== null && !users.data ? (
        <ErrorState error={users.error} onRetry={users.reload} />
      ) : (
        <DataTable
          value={items}
          dataKey="id"
          loading={users.loading && !users.data}
          responsiveLayout="stack"
          breakpoint="640px"
          emptyMessage={<div className="empty-state">{t("users.empty")}</div>}
        >
          <Column
            header={t("users.username")}
            body={(u: User) => (
              <span>
                <strong>{u.username}</strong>
                {u.id === me?.id && <span className="muted small"> · {t("users.you")}</span>}
              </span>
            )}
          />
          <Column
            header={t("users.role")}
            body={(u: User) => (
              <Dropdown
                value={u.role}
                options={ROLES}
                aria-label={`${t("users.role")} ${u.username}`}
                // il proprio ruolo di admin non si toglie da qui (lo vieta anche l'API)
                disabled={u.id === me?.id}
                onChange={(e) =>
                  change(
                    u,
                    { role: e.value as Role },
                    t("users.roleChanged", { user: u.username, role: roleLabel(e.value as Role) }),
                  )
                }
              />
            )}
          />
          <Column
            header={t("users.status")}
            body={(u: User) => (
              <span className={u.is_active ? undefined : "muted"}>
                {u.is_active ? t("users.active") : t("users.inactive")}
              </span>
            )}
          />
          <Column
            header={t("users.lastLogin")}
            body={(u: User) => (
              <span className="muted">
                {u.last_login_at ? formatWhen(u.last_login_at) : t("users.never")}
              </span>
            )}
          />
          <Column
            header={<span className="sr-only">{t("documents.actions")}</span>}
            className="actions-col"
            body={(u: User) => (
              <div className="row-actions">
                {u.role !== "admin" && u.is_active && (
                  <Button
                    icon="pi pi-sign-in"
                    text
                    rounded
                    aria-label={`${t("users.impersonate")}: ${u.username}`}
                    title={t("users.impersonateHint", { user: u.username })}
                    onClick={() => switchTo(u)}
                  />
                )}
                <Button
                  icon="pi pi-key"
                  text
                  rounded
                  aria-label={`${t("users.resetPassword")}: ${u.username}`}
                  title={t("users.resetPassword")}
                  onClick={() => setResetting({ user: u, password: "" })}
                />
                {u.id !== me?.id && (
                  <Button
                    icon={u.is_active ? "pi pi-ban" : "pi pi-check-circle"}
                    text
                    rounded
                    severity={u.is_active ? "danger" : undefined}
                    aria-label={`${u.is_active ? t("users.deactivate") : t("users.activate")}: ${u.username}`}
                    title={u.is_active ? t("users.deactivate") : t("users.activate")}
                    onClick={() => toggleActive(u)}
                  />
                )}
              </div>
            )}
          />
        </DataTable>
      )}

      <Dialog
        visible={creating !== null}
        header={t("users.new")}
        onHide={closeForms}
        className="form-dialog"
        modal
      >
        {creating && (
          <form onSubmit={create} noValidate className="form-grid">
            {formError !== null && <Message severity="error" text={errorText(formError)} />}
            <div className="field">
              <label htmlFor="user-name">{t("users.username")} *</label>
              <InputText
                id="user-name"
                value={creating.username}
                maxLength={64}
                autoFocus
                autoComplete="off"
                onChange={(e) => setCreating({ ...creating, username: e.target.value })}
              />
            </div>
            <div className="field">
              <label htmlFor="user-password">{t("users.password")} *</label>
              <Password
                inputId="user-password"
                value={creating.password}
                feedback={false}
                toggleMask
                autoComplete="new-password"
                aria-describedby="user-password-hint"
                onChange={(e) => setCreating({ ...creating, password: e.target.value })}
              />
              <small id="user-password-hint" className="hint">
                {t("users.passwordHint")}
              </small>
            </div>
            <div className="field">
              <label htmlFor="user-role">{t("users.role")}</label>
              <Dropdown
                inputId="user-role"
                value={creating.role}
                options={ROLES}
                onChange={(e) => setCreating({ ...creating, role: e.value as Role })}
              />
            </div>
            <div className="form-actions">
              <Button type="button" label={t("app.cancel")} text onClick={closeForms} />
              <Button
                type="submit"
                label={t("users.new")}
                icon="pi pi-check"
                loading={saving}
                disabled={!creating.username.trim() || creating.password.length < MIN_PASSWORD}
              />
            </div>
          </form>
        )}
      </Dialog>

      <Dialog
        visible={resetting !== null}
        header={resetting ? t("users.resetTitle", { user: resetting.user.username }) : ""}
        onHide={closeForms}
        className="form-dialog"
        modal
      >
        {resetting && (
          <form onSubmit={reset} noValidate className="form-grid">
            {formError !== null && <Message severity="error" text={errorText(formError)} />}
            <div className="field">
              <label htmlFor="reset-password">{t("users.password")} *</label>
              <Password
                inputId="reset-password"
                value={resetting.password}
                feedback={false}
                toggleMask
                autoFocus
                autoComplete="new-password"
                onChange={(e) => setResetting({ ...resetting, password: e.target.value })}
              />
              <small className="hint">{t("users.passwordHint")}</small>
            </div>
            <div className="form-actions">
              <Button type="button" label={t("app.cancel")} text onClick={closeForms} />
              <Button
                type="submit"
                label={t("app.save")}
                icon="pi pi-check"
                loading={saving}
                disabled={resetting.password.length < MIN_PASSWORD}
              />
            </div>
          </form>
        )}
      </Dialog>
    </section>
  );
}
