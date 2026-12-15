import type { DocumentStatus, DocumentSummary } from "../api/types";
import { t, type MessageKey } from "../i18n";

const RECENT_DAYS = 7;

interface View {
  status?: DocumentStatus;
  recentDays?: number;
}

const VIEWS: (View & { label: MessageKey; icon: string })[] = [
  { label: "documents.viewAll", icon: "pi pi-list" },
  { label: "documents.viewRecent", icon: "pi pi-clock", recentDays: RECENT_DAYS },
  { label: "documents.viewUploaded", icon: "pi pi-hourglass", status: "uploaded" },
  { label: "documents.viewProcessing", icon: "pi pi-cog", status: "processing" },
  { label: "documents.viewReady", icon: "pi pi-check-circle", status: "ready" },
  { label: "documents.viewError", icon: "pi pi-exclamation-circle", status: "error" },
];

interface Props extends View {
  summary: DocumentSummary | undefined;
  onSelect: (view: View) => void;
}

/** Viste laterali dell'elenco (FR-DOC-016): una alla volta, combinabili con gli altri filtri. */
export function DocumentViews({ status, recentDays, summary, onSelect }: Props) {
  const count = (view: View) => {
    if (!summary) return undefined;
    if (view.status) return summary.by_status[view.status];
    return view.recentDays ? summary.recent : summary.total;
  };

  return (
    <nav className="doc-views" aria-label={t("documents.views")}>
      {VIEWS.map((view) => {
        const active = view.status === status && view.recentDays === recentDays;
        const n = count(view);
        return (
          <button
            key={view.label}
            type="button"
            className={`doc-view${active ? " active" : ""}`}
            aria-current={active ? "true" : undefined}
            title={
              view.recentDays ? t("documents.viewRecentHint", { days: view.recentDays }) : undefined
            }
            onClick={() => onSelect({ status: view.status, recentDays: view.recentDays })}
          >
            <i className={view.icon} aria-hidden="true" />
            <span>{t(view.label)}</span>{" "}
            {n !== undefined && (
              <span className={`doc-view-count${view.status === "error" && n > 0 ? " alert" : ""}`}>
                {n}
              </span>
            )}
          </button>
        );
      })}
    </nav>
  );
}
