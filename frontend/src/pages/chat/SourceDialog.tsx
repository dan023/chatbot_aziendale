import { Button } from "primereact/button";
import { Dialog } from "primereact/dialog";
import { Link } from "react-router";

import type { Source } from "../../api/types";
import { t } from "../../i18n";

export function sourceLabel(source: Source): string {
  return source.document_title ?? source.document_name;
}

export function SourceDialog({ source, onHide }: { source: Source | null; onHide: () => void }) {
  return (
    <Dialog
      visible={source !== null}
      onHide={onHide}
      header={source ? `[${source.n}] ${sourceLabel(source)}` : ""}
      className="source-dialog"
      modal
      dismissableMask
    >
      {source && (
        <div className="form-grid">
          {source.location && <p className="muted">{source.location}</p>}
          <figure className="excerpt">
            <figcaption className="small muted">{t("chat.excerpt")}</figcaption>
            {/* testo del documento reso come testo semplice */}
            <blockquote>{source.excerpt}</blockquote>
          </figure>
          <div className="form-actions">
            <Link to={`/documents/${source.document_id}`}>
              <Button label={t("chat.openDocument")} icon="pi pi-external-link" />
            </Link>
          </div>
        </div>
      )}
    </Dialog>
  );
}
