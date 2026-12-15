import { Button } from "primereact/button";
import { Message as PrimeMessage } from "primereact/message";
import { Fragment } from "react";

import type { Message, Source } from "../../api/types";
import { formatNumber, t } from "../../i18n";
import { splitCitations } from "./citations";
import { sourceLabel } from "./SourceDialog";

interface Props {
  message: Message;
  streaming?: boolean;
  onOpenSource: (source: Source) => void;
  onRate?: (rating: 1 | -1 | null) => void;
}

export function MessageItem({ message, streaming, onOpenSource, onRate }: Props) {
  if (message.role === "user") {
    return (
      <div className="msg msg-user">
        <div className="bubble">{message.content}</div>
      </div>
    );
  }

  const sources = message.sources ?? [];
  const byNumber = new Map(sources.map((s) => [s.n, s]));
  const parts = splitCitations(message.content, new Set(byNumber.keys()));
  const waiting = streaming && !message.content;

  return (
    <div className={`msg msg-assistant status-${message.status}`}>
      <div className="avatar" aria-hidden="true">
        <i className="pi pi-sparkles" />
      </div>
      <div className="msg-body">
        {waiting ? (
          <div className="typing muted">
            <i className="pi pi-spin pi-spinner" aria-hidden="true" />{" "}
            {message.sources ? t("chat.generating") : t("chat.searching")}
          </div>
        ) : (
          <div className={`bubble${message.status === "no_sources" ? " info" : ""}`}>
            {parts.map((part, i) =>
              part.kind === "text" ? (
                <Fragment key={i}>{part.text}</Fragment>
              ) : (
                <button
                  key={i}
                  type="button"
                  className="cite"
                  title={sourceLabel(byNumber.get(part.n)!)}
                  onClick={() => onOpenSource(byNumber.get(part.n)!)}
                >
                  {part.n}
                </button>
              ),
            )}
            {streaming && <span className="cursor" aria-hidden="true" />}
          </div>
        )}

        {message.status === "error" && (
          <PrimeMessage
            severity="error"
            text={message.error_message ?? t("errors.generic")}
            className="msg-error"
          />
        )}

        {sources.length > 0 && (
          <div className="sources">
            <span className="small muted">{t("chat.sources")}:</span>
            {sources.map((s) => (
              <button
                key={s.chunk_id}
                type="button"
                className="source-chip"
                onClick={() => onOpenSource(s)}
              >
                <strong>{s.n}</strong> {sourceLabel(s)}
                {s.location && <span className="muted"> · {s.location}</span>}
              </button>
            ))}
          </div>
        )}

        {!streaming && message.status === "complete" && (
          <div className="msg-meta small muted">
            {onRate && (
              <>
                <Button
                  icon={message.rating === 1 ? "pi pi-thumbs-up-fill" : "pi pi-thumbs-up"}
                  text
                  rounded
                  size="small"
                  aria-label={t("chat.helpful")}
                  aria-pressed={message.rating === 1}
                  onClick={() => onRate(message.rating === 1 ? null : 1)}
                />
                <Button
                  icon={message.rating === -1 ? "pi pi-thumbs-down-fill" : "pi pi-thumbs-down"}
                  text
                  rounded
                  size="small"
                  aria-label={t("chat.notHelpful")}
                  aria-pressed={message.rating === -1}
                  onClick={() => onRate(message.rating === -1 ? null : -1)}
                />
              </>
            )}
            {message.model && <span>{t("chat.model", { model: message.model })}</span>}
            {message.duration_ms !== null && (
              <span>{t("chat.duration", { s: formatNumber(message.duration_ms / 1000) })}</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
