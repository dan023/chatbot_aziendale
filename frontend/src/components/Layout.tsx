import { Button } from "primereact/button";
import { Sidebar } from "primereact/sidebar";
import { useState } from "react";
import { NavLink, Outlet } from "react-router";

import { useAuth } from "../auth/AuthContext";
import { t, type MessageKey } from "../i18n";

const LINKS: { to: string; label: MessageKey; icon: string }[] = [
  { to: "/documents", label: "nav.documents", icon: "pi pi-file" },
  { to: "/upload", label: "nav.upload", icon: "pi pi-upload" },
  { to: "/categories", label: "nav.categories", icon: "pi pi-tags" },
  { to: "/chat", label: "nav.chat", icon: "pi pi-comments" },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <>
      {LINKS.map((link) => (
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
    </>
  );
}

export function Layout() {
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        {t("nav.skipToContent")}
      </a>
      <header className="topbar">
        <Button
          icon="pi pi-bars"
          text
          rounded
          className="menu-toggle"
          aria-label={t("nav.menu")}
          onClick={() => setMenuOpen(true)}
        />
        <span className="brand">
          <i className="pi pi-book" aria-hidden="true" /> {t("app.name")}
        </span>
        <nav className="topnav" aria-label={t("nav.menu")}>
          <NavLinks />
        </nav>
        <div className="user-box">
          <span className="user-name">
            <i className="pi pi-user" aria-hidden="true" /> {user?.username}
            {user?.role === "admin" && <small> · {t("app.roleAdmin")}</small>}
          </span>
          <Button
            icon="pi pi-sign-out"
            label={t("app.logout")}
            text
            size="small"
            onClick={logout}
          />
        </div>
      </header>
      <Sidebar visible={menuOpen} onHide={() => setMenuOpen(false)} header={t("app.name")}>
        <nav className="sidenav" aria-label={t("nav.menu")}>
          <NavLinks onNavigate={() => setMenuOpen(false)} />
        </nav>
      </Sidebar>
      <main id="main" className="content">
        <Outlet />
      </main>
    </div>
  );
}
