import { Button } from "primereact/button";
import { Sidebar } from "primereact/sidebar";
import { useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";

import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { canEditContent } from "../auth/permissions";
import { t, type MessageKey } from "../i18n";
import { BrandMark } from "./BrandMark";

const ROLE_LABELS = {
  user: "app.roleUser",
  editor: "app.roleEditor",
  admin: "app.roleAdmin",
} as const satisfies Record<User["role"], MessageKey>;

const LINKS: {
  to: string;
  label: MessageKey;
  icon: string;
  editorOnly?: boolean;
  adminOnly?: boolean;
}[] = [
  { to: "/chat", label: "nav.chat", icon: "pi pi-comments" },
  { to: "/categories", label: "nav.categories", icon: "pi pi-tags" },
  { to: "/documents", label: "nav.documents", icon: "pi pi-file" },
  { to: "/upload", label: "nav.upload", icon: "pi pi-upload", editorOnly: true },
  { to: "/users", label: "nav.users", icon: "pi pi-users", adminOnly: true },
];

/** Nome della schermata per la barra del telefono: la voce di menu più specifica. */
function screenName(pathname: string): string {
  const link = LINKS.find((l) => pathname === l.to || pathname.startsWith(`${l.to}/`));
  return link ? t(link.label) : t("app.name");
}

function Brand() {
  return (
    <div className="brand">
      <BrandMark />
      <div className="brand-text">
        <span className="brand-name">{t("app.name")}</span>
        <span className="brand-scope">{t("app.scope")}</span>
      </div>
    </div>
  );
}

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const { user } = useAuth();
  return (
    <nav className="nav" aria-label={t("nav.menu")}>
      {LINKS.filter(
        (link) =>
          (!link.editorOnly || canEditContent(user)) && (!link.adminOnly || user?.role === "admin"),
      ).map((link) => (
        <NavLink
          key={link.to}
          to={link.to}
          end={link.to === "/documents"}
          className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
          onClick={onNavigate}
        >
          <i className={link.icon} aria-hidden="true" />
          <span>{t(link.label)}</span>
        </NavLink>
      ))}
    </nav>
  );
}

function UserRow() {
  const { user, logout } = useAuth();
  if (!user) return null;
  return (
    <div className="user-row">
      <span className="initial" aria-hidden="true">
        {user.username.slice(0, 1).toUpperCase()}
      </span>
      <div className="user-text">
        <span className="user-name">{user.username}</span>
        <span className="user-role">
          {t(ROLE_LABELS[user.role])}
        </span>
      </div>
      <Button
        icon="pi pi-sign-out"
        text
        rounded
        size="small"
        aria-label={t("app.logout")}
        title={t("app.logout")}
        onClick={logout}
      />
    </div>
  );
}

/** Un admin sta usando l'account di un altro utente: lo si vede sempre e si torna indietro. */
function ImpersonationBar() {
  const { user, impersonator, stopImpersonating } = useAuth();
  const navigate = useNavigate();
  if (!user || !impersonator) return null;
  return (
    <div className="impersonation-bar" role="status">
      <i className="pi pi-user-edit" aria-hidden="true" />
      <span>
        {t("impersonation.banner", { user: user.username, role: t(ROLE_LABELS[user.role]) })}
      </span>
      <Button
        label={t("impersonation.back", { admin: impersonator })}
        icon="pi pi-arrow-left"
        size="small"
        severity="secondary"
        onClick={async () => {
          await stopImpersonating();
          navigate("/users");
        }}
      />
    </div>
  );
}

export function Layout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        {t("nav.skipToContent")}
      </a>
      <aside className="sidebar">
        <Brand />
        <NavLinks />
        <UserRow />
      </aside>

      <header className="mobile-bar">
        <Button
          icon="pi pi-bars"
          text
          rounded
          aria-label={t("nav.menu")}
          onClick={() => setMenuOpen(true)}
        />
        <span className="mobile-title">{screenName(pathname)}</span>
      </header>
      <Sidebar
        visible={menuOpen}
        onHide={() => setMenuOpen(false)}
        className="menu-sheet"
        header={<Brand />}
      >
        <NavLinks onNavigate={() => setMenuOpen(false)} />
        <UserRow />
      </Sidebar>

      <main id="main" className="content">
        <ImpersonationBar />
        <Outlet />
      </main>
    </div>
  );
}
