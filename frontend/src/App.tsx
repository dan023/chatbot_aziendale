import { ConfirmDialog } from "primereact/confirmdialog";
import { Button } from "primereact/button";
import { ProgressSpinner } from "primereact/progressspinner";
import { lazy, Suspense } from "react";
import type { ComponentType, ReactNode } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useParams } from "react-router";

import { AuthProvider, useAuth } from "./auth/AuthContext";
import { canEditContent } from "./auth/permissions";
import { Layout } from "./components/Layout";
import { RequireAuth } from "./components/RequireAuth";
import { ToastProvider } from "./components/ToastProvider";
import { t } from "./i18n";
import { LoginPage } from "./pages/LoginPage";

// Pagine caricate su richiesta: il primo avvio scarica solo login e layout
const page = <K extends string>(load: () => Promise<Record<K, ComponentType>>, name: K) =>
  lazy(() => load().then((m) => ({ default: m[name] })));
const DocumentsPage = page(() => import("./pages/DocumentsPage"), "DocumentsPage");
const DocumentDetailPage = page(() => import("./pages/DocumentDetailPage"), "DocumentDetailPage");
const UploadPage = page(() => import("./pages/UploadPage"), "UploadPage");
const UsersPage = page(() => import("./pages/UsersPage"), "UsersPage");
const CategoriesPage = page(() => import("./pages/CategoriesPage"), "CategoriesPage");
const ChatPage = page(() => import("./pages/chat/ChatPage"), "ChatPage");

// Una nuova istanza per documento: il modulo dei metadati riparte dai dati salvati
function DocumentDetailRoute() {
  const { id } = useParams();
  return <DocumentDetailPage key={id} />;
}

function NotFound() {
  return (
    <div className="empty-state">
      <p>{t("app.notFound")}</p>
      <Link to="/chat">
        <Button label={t("app.goHome")} text />
      </Link>
    </div>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <Suspense
              fallback={
                <div className="center-screen">
                  <ProgressSpinner aria-label={t("app.loading")} />
                </div>
              }
            >
              <Layout />
            </Suspense>
          </RequireAuth>
        }
      >
        <Route index element={<Navigate to="/chat" replace />} />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="documents/:id" element={<DocumentDetailRoute />} />
        <Route path="upload" element={<EditorOnly><UploadPage /></EditorOnly>} />
        <Route path="categories" element={<CategoriesPage />} />
        <Route path="users" element={<AdminOnly><UsersPage /></AdminOnly>} />
        <Route path="chat" element={<ChatPage />} />
        <Route path="chat/:id" element={<ChatPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <ToastProvider>
      <ConfirmDialog />
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  );
}

/** Il caricamento è per editor e amministratori (FR-AUTH-004): gli altri tornano ai documenti. */
function EditorOnly({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return canEditContent(user) ? children : <Navigate to="/documents" replace />;
}

/** Gestione utenti: solo amministratori. */
function AdminOnly({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user?.role === "admin" ? children : <Navigate to="/chat" replace />;
}
