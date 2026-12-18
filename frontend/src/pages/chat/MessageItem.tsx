import { Button } from "primereact/button";
import { Message as PrimeMessage } from "primereact/message";
import { Fragment, useState } from "react";

import type { Message, Source } from "../../api/types";
import { BrandMark } from "../../components/BrandMark";
import { formatNumber, formatWhen, t } from "../../i18n";
import { splitCitations } from "./citations";
import { sourceLabel } from "./SourceDialog";

interface Props {
  message: Message;
  streaming?: boolean;
  onOpenSource: (source: Source) => void;
  onRate?: (rating: 1 | -1 | null) => void;
}

/** Fonti raggruppate per documento, nell'ordine della prima citazione. */
function groupByDocument(sources: Source[]): Source[][] {
  const groups = new Map<string, Source[]>();
  for (const s of sources) {
    const list = groups.get(s.document_id);
    if (list) list.push(s);
    else groups.set(s.document_id, [s]);
  }
  return [...groups.values()];
}

function Evidence({ sources, onOpen }: { sources: Source[]; onOpen: (s: Source) => void }) {
  return (
    <div className="evidence">
      <div className="evidence-title">{t("chat.sources")}</div>
      {groupByDocument(sources).map((group) => (
        <div key={group[0]!.document_id} className="evidence-doc">
          <span className="evidence-doc-name" title={sourceLabel(group[0]!)}>
            {sourceLabel(group[0]!)}
          </span>
          <span className="evidence-parts">
            {group.map((s) => (
              <button
                key={s.chunk_id}
                type="button"
                className="source-link"
                title={s.location ?? sourceLabel(s)}
                onClick={() => onOpen(s)}
              >
                <span className="n">{s.n}</span>
                <span>{s.location ?? t("chat.excerpt")}</span>
              </button>
            ))}
          </span>
        </div>
      ))}
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      icon={copied ? "pi pi-check" : "pi pi-copy"}
      label={copied ? t("chat.copied") : t("chat.copy")}
      text
      size="small"
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        });
      }}
    />
  );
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
        <BrandMark size={20} />
      </div>
      <div className="msg-body">
        {waiting ? (
          <div className="typing">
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

        {sources.length > 0 && <Evidence sources={sources} onOpen={onOpenSource} />}

        {!streaming && message.status === "complete" && (
          <div className="msg-meta small">
            <span className="num">{formatWhen(message.created_at)}</span>
            {message.model && <span>· {t("chat.model", { model: message.model })}</span>}
            {message.duration_ms !== null && (
              <span className="num">
                · {t("chat.duration", { s: formatNumber(message.duration_ms / 1000) })}
              </span>
            )}
            <span className="sep" />
            <CopyButton text={message.content} />
            {onRate && (
              <>
                <Button
                  icon={message.rating === 1 ? "pi pi-thumbs-up-fill" : "pi pi-thumbs-up"}
                  text
                  size="small"
                  aria-label={t("chat.helpful")}
                  aria-pressed={message.rating === 1}
                  onClick={() => onRate(message.rating === 1 ? null : 1)}
                />
                <Button
                  icon={message.rating === -1 ? "pi pi-thumbs-down-fill" : "pi pi-thumbs-down"}
                  text
                  size="small"
                  aria-label={t("chat.notHelpful")}
                  aria-pressed={message.rating === -1}
                  onClick={() => onRate(message.rating === -1 ? null : -1)}
                />
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
