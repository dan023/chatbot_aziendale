import type { DocumentStatus } from "../api/types";
import { t } from "../i18n";

/** Stato del documento: un segno discreto, colore pieno solo per l'errore (FR-UI-003). */
export function StatusTag({ status }: { status: DocumentStatus }) {
  return (
    <span className={`status status-${status}`}>
      {status === "processing" ? (
        <i className="pi pi-spin pi-spinner" aria-hidden="true" />
      ) : status !== "error" ? (
        <span className="status-dot" aria-hidden="true" />
      ) : null}
      {t(`status.${status}`)}
    </span>
  );
}
