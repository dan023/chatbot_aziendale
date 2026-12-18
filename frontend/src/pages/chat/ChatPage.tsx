import { Button } from "primereact/button";
import { confirmDialog } from "primereact/confirmdialog";
import { Dialog } from "primereact/dialog";
import { InputText } from "primereact/inputtext";
import { InputTextarea } from "primereact/inputtextarea";
import { MultiSelect } from "primereact/multiselect";
import { ProgressSpinner } from "primereact/progressspinner";
import { Sidebar } from "primereact/sidebar";
import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import * as api from "../../api/endpoints";
import type { Category, Conversation, DocumentItem, Message, Source } from "../../api/types";
import { ErrorState } from "../../components/ErrorState";
import { useNotify } from "../../components/ToastProvider";
import { useAsync } from "../../hooks/useAsync";
import { FileTypeIcon } from "../../components/FileTypeIcon";
import { daysAgo, formatShortWhen, t } from "../../i18n";
import type { MessageKey } from "../../i18n";
import { MessageItem } from "./MessageItem";
import { SourceDialog } from "./SourceDialog";

const MAX_QUESTION = 4000;
const DRAFT_ID = "draft";
const NO_MESSAGES: Message[] = [];

interface LoadedChat {
  chatId: string;
  messages: Message[];
  error: unknown;
}

const now = () => new Date().toISOString();
const draftMessage = (role: Message["role"], content: string): Message => ({
  id: role === "user" ? "pending-user" : DRAFT_ID,
  role,
  content,
  status: role === "user" ? "complete" : "generating",
  created_at: now(),
  sources: null,
  filters: null,
  model: null,
  error_code: null,
  error_message: null,
  rating: null,
  duration_ms: null,
});

const GROUPS: { label: MessageKey; upTo: number }[] = [
  { label: "chat.groupToday", upTo: 0 },
  { label: "chat.groupYesterday", upTo: 1 },
  { label: "chat.groupWeek", upTo: 7 },
  { label: "chat.groupOlder", upTo: Infinity },
];

/** Conversazioni divise per giorno dell'ultimo messaggio, come in una casella di posta. */
function groupChats(chats: Conversation[]) {
  const now = new Date();
  return GROUPS.map((g, i) => ({
    label: g.label,
    chats: chats.filter((c) => {
      const days = daysAgo(c.updated_at, now);
      return days <= g.upTo && (i === 0 || days > GROUPS[i - 1]!.upTo);
    }),
  })).filter((g) => g.chats.length > 0);
}

/** Chat nuova: i documenti e le categorie da cui si può partire. */
function ChatStart({
  documents,
  categories,
  onLimitDocument,
  onLimitCategory,
}: {
  documents: DocumentItem[] | undefined;
  categories: Category[] | undefined;
  onLimitDocument: (id: string) => void;
  onLimitCategory: (id: string) => void;
}) {
  const usable = (categories ?? []).filter((c) => (c.document_count ?? 1) > 0).slice(0, 6);
  return (
    <div className="chat-start">
      <div>
        <h2>{t("chat.startTitle")}</h2>
        <p>{t("chat.welcome")}</p>
      </div>
      {documents && documents.length === 0 ? (
        <div>
          <p>{t("chat.startEmpty")}</p>
          <Link to="/upload" tabIndex={-1}>
            <Button label={t("chat.startUpload")} icon="pi pi-upload" />
          </Link>
        </div>
      ) : (
        documents && (
          <div>
            <div className="start-list-title">{t("chat.startDocuments")}</div>
            <ul className="start-list">
              {documents.slice(0, 6).map((d) => (
                <li key={d.id}>
                  <button type="button" className="start-item" onClick={() => onLimitDocument(d.id)}>
                    <FileTypeIcon type={d.file.file_type} />
                    <span className="start-name">{d.metadata.title ?? d.file.original_name}</span>
                    <span className="start-action">{t("chat.startLimit")}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )
      )}
      {usable.length > 0 && (
        <div>
          <div className="start-list-title">{t("chat.startCategories")}</div>
          <ul className="start-list">
            {usable.map((c) => (
              <li key={c.id}>
                <button type="button" className="start-item" onClick={() => onLimitCategory(c.id)}>
                  <i className="pi pi-tag muted" aria-hidden="true" />
                  <span className="start-name">{c.name}</span>
                  {c.document_count !== undefined && (
                    <span className="muted small num">
                      {t("chat.startCount", { n: c.document_count })}
                    </span>
                  )}
                  <span className="start-action">{t("chat.startLimit")}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function ConversationList({
  chats,
  loading,
  activeId,
  onSelect,
  onNew,
  onRename,
  onDelete,
}: {
  chats: Conversation[];
  loading: boolean;
  activeId: string | undefined;
  onSelect: (id: string) => void;
  onNew: () => void;
  onRename: (chat: Conversation) => void;
  onDelete: (chat: Conversation) => void;
}) {
  return (
    <div className="chat-list">
      <Button
        label={t("chat.newChat")}
        icon="pi pi-plus"
        severity="secondary"
        className="w-full"
        onClick={onNew}
      />
      {loading && chats.length === 0 ? (
        <ProgressSpinner style={{ width: 32, height: 32 }} aria-label={t("app.loading")} />
      ) : chats.length === 0 ? (
        <p className="muted small">{t("chat.noConversations")}</p>
      ) : (
        groupChats(chats).map((group) => (
          <div key={group.label} className="chat-group">
            <h2>{t(group.label)}</h2>
            <ul>
              {group.chats.map((c) => (
                <li key={c.id} className={c.id === activeId ? "active" : undefined}>
                  <button
                    type="button"
                    className="chat-item"
                    aria-current={c.id === activeId ? "page" : undefined}
                    onClick={() => onSelect(c.id)}
                  >
                    <span className="chat-title">{c.title ?? t("chat.untitled")}</span>
                    <span className="chat-time">{formatShortWhen(c.updated_at)}</span>
                  </button>
                  <div className="chat-item-actions">
                    <Button
                      icon="pi pi-pencil"
                      text
                      rounded
                      size="small"
                      aria-label={t("chat.rename")}
                      onClick={() => onRename(c)}
                    />
                    <Button
                      icon="pi pi-trash"
                      text
                      rounded
                      size="small"
                      severity="danger"
                      aria-label={t("app.delete")}
                      onClick={() => onDelete(c)}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ))
      )}
    </div>
  );
}

export function ChatPage() {
  const { id: chatId } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const notify = useNotify();

  const chats = useAsync(() => api.listChats(), []);
  const readyDocs = useAsync(() => api.listDocuments({ status: "ready" }, { limit: 100 }), []);
  const categories = useAsync(api.allCategories, []);

  // Storico della conversazione caricata; quella aperta nell'URL può essere ancora in arrivo
  const [loaded, setLoaded] = useState<LoadedChat | null>(null);
  const [question, setQuestion] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [documentIds, setDocumentIds] = useState<string[]>(() => params.getAll("document_id"));
  const [categoryIds, setCategoryIds] = useState<string[]>(() => params.getAll("category_id"));
  const [showFilters, setShowFilters] = useState(() => params.has("document_id"));
  const [source, setSource] = useState<Source | null>(null);
  const [listOpen, setListOpen] = useState(false);
  const [renaming, setRenaming] = useState<{ chat: Conversation; title: string } | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const isCurrent = !!chatId && loaded?.chatId === chatId;
  const messages = isCurrent ? loaded.messages : NO_MESSAGES;
  const chatError = isCurrent ? loaded.error : null;
  const loadingChat = !!chatId && !isCurrent;
  const setMessages = (update: (list: Message[]) => Message[]) =>
    setLoaded((prev) => (prev ? { ...prev, messages: update(prev.messages) } : prev));

  const abortRef = useRef<AbortController | null>(null);
  const loadedId = useRef<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Cambio di conversazione: carica lo storico (salvo quella appena creata qui)
  useEffect(() => {
    if (!chatId || loadedId.current === chatId) return;
    let cancelled = false;
    api.getChat(chatId).then(
      (detail) => {
        if (cancelled) return;
        loadedId.current = chatId;
        setLoaded({ chatId, messages: detail.messages, error: null });
      },
      (error: unknown) => {
        if (cancelled) return;
        loadedId.current = chatId;
        setLoaded({ chatId, messages: [], error });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [chatId, reloadTick]);

  // Interrompe lo streaming se si lascia la pagina
  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages]);

  const updateDraft = (patch: (m: Message) => Message) =>
    setMessages((list) => list.map((m) => (m.id === DRAFT_ID ? patch(m) : m)));

  async function ask(e?: FormEvent) {
    e?.preventDefault();
    const content = question.trim();
    if (!content || streaming) return;

    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;
    let targetId = chatId;
    try {
      if (!targetId) {
        const chat = await api.createChat(content.slice(0, 80));
        targetId = chat.id;
        loadedId.current = chat.id;
        setLoaded({ chatId: chat.id, messages: [], error: null });
        navigate(`/chat/${chat.id}`, { replace: true });
      }
      setQuestion("");
      setMessages((list) => [
        ...list,
        draftMessage("user", content),
        draftMessage("assistant", ""),
      ]);

      const events = api.askStream(
        targetId,
        { content, document_ids: documentIds, category_ids: categoryIds },
        controller.signal,
      );
      for await (const event of events) {
        switch (event.type) {
          case "user_message":
            setMessages((list) => list.map((m) => (m.id === "pending-user" ? event.message : m)));
            break;
          case "sources":
            updateDraft((m) => ({ ...m, sources: event.sources }));
            break;
          case "token":
            updateDraft((m) => ({ ...m, content: m.content + event.text }));
            break;
          case "done":
            updateDraft(() => event.message);
            break;
          case "error":
            updateDraft((m) =>
              event.assistantMessage ?? {
                ...m,
                status: "error",
                error_code: event.code,
                error_message: event.message,
              },
            );
            break;
        }
      }
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        updateDraft((m) => ({ ...m, status: "error", error_message: t("chat.interrupted") }));
      } else {
        // Domanda rifiutata prima di essere salvata (es. filtri non validi): si può riprovare
        setMessages((list) => list.filter((m) => m.id !== "pending-user" && m.id !== DRAFT_ID));
        setQuestion(content);
        notify.error(err);
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      chats.reload(true);
      inputRef.current?.focus();
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void ask();
    }
  }

  async function rate(message: Message, rating: 1 | -1 | null) {
    if (!chatId) return;
    try {
      const updated = await api.rateMessage(chatId, message.id, rating);
      setMessages((list) => list.map((m) => (m.id === updated.id ? updated : m)));
    } catch (err) {
      notify.error(err);
    }
  }

  function select(id: string) {
    setListOpen(false);
    if (id !== chatId && !streaming) navigate(`/chat/${id}`);
  }

  function newChat() {
    setListOpen(false);
    if (streaming) return;
    navigate("/chat");
    inputRef.current?.focus();
  }

  function confirmDelete(chat: Conversation) {
    confirmDialog({
      header: t("chat.deleteConfirmTitle"),
      message: t("chat.deleteConfirm"),
      icon: "pi pi-exclamation-triangle",
      acceptClassName: "p-button-danger",
      acceptLabel: t("app.delete"),
      rejectLabel: t("app.cancel"),
      defaultFocus: "reject",
      accept: async () => {
        try {
          await api.deleteChat(chat.id);
          chats.reload(true);
          if (chat.id === chatId) navigate("/chat");
        } catch (err) {
          notify.error(err);
        }
      },
    });
  }

  async function saveRename(e: FormEvent) {
    e.preventDefault();
    if (!renaming) return;
    try {
      await api.renameChat(renaming.chat.id, renaming.title.trim() || null);
      setRenaming(null);
      chats.reload(true);
    } catch (err) {
      notify.error(err);
    }
  }

  const list = (
    <ConversationList
      chats={chats.data?.items ?? []}
      loading={chats.loading}
      activeId={chatId}
      onSelect={select}
      onNew={newChat}
      onRename={(chat) => setRenaming({ chat, title: chat.title ?? "" })}
      onDelete={confirmDelete}
    />
  );
  const activeFilters = documentIds.length + categoryIds.length;
  const readyCount = readyDocs.data?.total;
  const scopeParts = [
    documentIds.length === 1
      ? t("chat.scopeDocument")
      : documentIds.length > 1 && t("chat.scopeDocuments", { n: documentIds.length }),
    categoryIds.length === 1
      ? t("chat.scopeCategory")
      : categoryIds.length > 1 && t("chat.scopeCategories", { n: categoryIds.length }),
  ].filter(Boolean);
  const scope = scopeParts.length
    ? scopeParts.join(", ")
    : readyCount === 1
      ? t("chat.scopeOnly")
      : readyCount
        ? t("chat.scopeAllCount", { n: readyCount })
        : t("chat.scopeAll");

  function limitTo(kind: "document" | "category", id: string) {
    if (kind === "document") setDocumentIds([id]);
    else setCategoryIds([id]);
    setShowFilters(true);
    inputRef.current?.focus();
  }
  const title = chats.data?.items.find((c) => c.id === chatId)?.title;

  return (
    <section className="chat-page">
      <aside className="chat-aside">{list}</aside>
      <Sidebar
        visible={listOpen}
        onHide={() => setListOpen(false)}
        header={t("chat.conversations")}
        className="menu-sheet"
      >
        {list}
      </Sidebar>

      <div className="chat-main">
        <div className="chat-header">
          <Button
            icon="pi pi-list"
            text
            rounded
            className="chat-list-toggle"
            aria-label={t("chat.conversations")}
            onClick={() => setListOpen(true)}
          />
          <h1>{chatId ? (title ?? t("chat.untitled")) : t("chat.newChat")}</h1>
          <Button
            icon="pi pi-sliders-h"
            label={activeFilters ? t("chat.filtersActive", { n: activeFilters }) : t("chat.filters")}
            text={!activeFilters}
            severity={activeFilters ? "secondary" : undefined}
            size="small"
            aria-expanded={showFilters}
            aria-controls="chat-filters"
            onClick={() => setShowFilters((v) => !v)}
          />
        </div>

        {showFilters && (
          <div id="chat-filters" className="chat-filters">
            <div className="field">
              <label htmlFor="filter-docs">{t("chat.filterDocuments")}</label>
              <MultiSelect
                inputId="filter-docs"
                value={documentIds}
                options={(readyDocs.data?.items ?? []).map((d) => ({
                  label: d.metadata.title ?? d.file.original_name,
                  value: d.id,
                }))}
                display="chip"
                filter
                loading={readyDocs.loading}
                placeholder={t("chat.documentsPlaceholder")}
                disabled={streaming}
                onChange={(e) => setDocumentIds(e.value as string[])}
              />
            </div>
            <div className="field">
              <label htmlFor="filter-cats">{t("chat.filterCategories")}</label>
              <MultiSelect
                inputId="filter-cats"
                value={categoryIds}
                options={categories.data ?? []}
                optionLabel="name"
                optionValue="id"
                display="chip"
                filter
                loading={categories.loading}
                placeholder={t("chat.categoriesPlaceholder")}
                disabled={streaming}
                onChange={(e) => setCategoryIds(e.value as string[])}
              />
            </div>
          </div>
        )}

        <div className="messages" role="log" aria-live="polite" aria-busy={streaming}>
          <div className="messages-column">
            {loadingChat ? (
              <div className="center-block">
                <ProgressSpinner aria-label={t("app.loading")} />
              </div>
            ) : chatError !== null ? (
              <ErrorState error={chatError} onRetry={() => {
                  loadedId.current = null;
                  setLoaded(null);
                  setReloadTick((n) => n + 1);
                }} />
            ) : messages.length === 0 ? (
              <ChatStart
                documents={readyDocs.data?.items}
                categories={categories.data}
                onLimitDocument={(id) => limitTo("document", id)}
                onLimitCategory={(id) => limitTo("category", id)}
              />
            ) : (
              messages.map((m) => (
                <MessageItem
                  key={m.id}
                  message={m}
                  streaming={streaming && m.id === DRAFT_ID}
                  onOpenSource={setSource}
                  onRate={m.role === "assistant" ? (r) => rate(m, r) : undefined}
                />
              ))
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        <form className="composer" onSubmit={ask}>
          <div className="composer-box">
            <InputTextarea
              ref={inputRef}
              value={question}
              rows={1}
              autoResize
              maxLength={MAX_QUESTION}
              placeholder={t("chat.placeholder")}
              aria-label={t("chat.placeholder")}
              disabled={loadingChat}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={onKeyDown}
            />
            {streaming ? (
              <Button
                type="button"
                icon="pi pi-stop-circle"
                label={t("chat.stop")}
                severity="secondary"
                onClick={() => abortRef.current?.abort()}
              />
            ) : (
              <Button
                type="submit"
                icon="pi pi-arrow-up"
                aria-label={t("chat.send")}
                disabled={!question.trim() || loadingChat}
              />
            )}
          </div>
          <div className="composer-foot">
            <button
              type="button"
              className="scope-button"
              aria-expanded={showFilters}
              aria-controls="chat-filters"
              onClick={() => setShowFilters((v) => !v)}
            >
              {t("chat.scope")} <strong>{scope}</strong>
            </button>
            <span className="kbd-hint">{t("chat.keys")}</span>
          </div>
        </form>
      </div>

      <SourceDialog source={source} onHide={() => setSource(null)} />

      <Dialog
        visible={renaming !== null}
        header={t("chat.renameTitle")}
        onHide={() => setRenaming(null)}
        className="form-dialog"
        modal
      >
        {renaming && (
          <form onSubmit={saveRename} className="form-grid">
            <InputText
              value={renaming.title}
              maxLength={200}
              autoFocus
              aria-label={t("chat.renameTitle")}
              onChange={(e) => setRenaming({ ...renaming, title: e.target.value })}
            />
            <div className="form-actions">
              <Button type="button" label={t("app.cancel")} text onClick={() => setRenaming(null)} />
              <Button type="submit" label={t("app.save")} icon="pi pi-check" />
            </div>
          </form>
        )}
      </Dialog>
    </section>
  );
}
