import { Toast } from "primereact/toast";
import { createContext, useCallback, useContext, useMemo, useRef } from "react";
import type { ReactNode } from "react";

import { ApiError } from "../api/client";
import { t } from "../i18n";

interface Notifier {
  success: (summary: string, detail?: string) => void;
  error: (error: unknown, summary?: string) => void;
}

const ToastContext = createContext<Notifier | null>(null);

/** Messaggio leggibile per qualsiasi errore, con il codice richiesta per l'assistenza. */
export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    return error.requestId
      ? `${error.message} (${t("errors.requestId", { id: error.requestId })})`
      : error.message;
  }
  return t("errors.generic");
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const toast = useRef<Toast>(null);

  const success = useCallback((summary: string, detail?: string) => {
    toast.current?.show({ severity: "success", summary, detail, life: 3500 });
  }, []);
  const error = useCallback((err: unknown, summary?: string) => {
    toast.current?.show({
      severity: "error",
      summary: summary ?? t("errors.generic"),
      detail: errorText(err),
      life: 7000,
    });
  }, []);

  const value = useMemo(() => ({ success, error }), [success, error]);
  return (
    <ToastContext.Provider value={value}>
      <Toast ref={toast} position="top-right" />
      {children}
    </ToastContext.Provider>
  );
}

export function useNotify(): Notifier {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useNotify fuori da ToastProvider");
  return ctx;
}
