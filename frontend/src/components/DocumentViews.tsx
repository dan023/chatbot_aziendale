import type { DocumentStatus, DocumentSummary } from "../api/types";
import { t, type MessageKey } from "../i18n";

const RECENT_DAYS = 7;

interface View {
  status?: DocumentStatus;
  recentDays?: number;
}

const VIEWS: (View & { label: MessageKey })[] = [
  { label: "documents.viewAll" },
  { label: "documents.viewRecent", recentDays: RECENT_DAYS },
  { label: "documents.viewUploaded", status: "uploaded" },
  { label: "documents.viewProcessing", status: "processing" },
  { label: "documents.viewReady", status: "ready" },
  { label: "documents.viewError", status: "error" },
];

interface Props extends View {
  summary: DocumentSummary | undefined;
  onSelect: (view: View) => void;
}

/** Viste dell'elenco come schede sopra la tabella (FR-DOC-011): una alla volta, combinabili con gli altri filtri. */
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
