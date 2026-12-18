import { Calendar } from "primereact/calendar";
import { Chips } from "primereact/chips";
import { InputText } from "primereact/inputtext";
import { InputTextarea } from "primereact/inputtextarea";
import { MultiSelect } from "primereact/multiselect";

import type { Category, MetadataInput } from "../api/types";
import { t } from "../i18n";

// Limiti allineati agli schemi del backend (FR-META-*)
export const LIMITS = { short: 255, long: 5000, notes: 2000, tag: 50, tags: 30 };

export const emptyMetadata = (): MetadataInput => ({
  title: null,
  description: null,
  document_author: null,
  document_date: null,
  ai_notes: null,
  tags: [],
  category_ids: [],
});

/** `YYYY-MM-DD` <-> Date nel fuso locale (la data del documento non ha orario). */
export function toIsoDate(date: Date | null | undefined): string | null {
  if (!date) return null;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}
export function fromIsoDate(iso: string | null): Date | null {
  if (!iso) return null;
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1);
}

interface Props {
  idPrefix: string;
  value: MetadataInput;
  categories: Category[];
  categoriesLoading?: boolean;
  disabled?: boolean;
  onChange: (value: MetadataInput) => void;
  /** Testo scritto nel campo dei tag e non ancora diventato un tag (manca Invio o virgola) */
  onPendingTagChange?: (text: string) => void;
}

const cleanTag = (tag: string) => tag.trim().slice(0, LIMITS.tag);

/** I tag con l'eventuale testo ancora da confermare, come se fosse stato premuto Invio. */
export function withPendingTag(value: MetadataInput, pending: string): MetadataInput {
  const tag = cleanTag(pending);
  if (!tag || value.tags.includes(tag) || value.tags.length >= LIMITS.tags) return value;
  return { ...value, tags: [...value.tags, tag] };
}

export function MetadataForm({
  idPrefix,
  value,
  categories,
  categoriesLoading,
  disabled,
  onChange,
  onPendingTagChange,
}: Props) {
  const set = <K extends keyof MetadataInput>(key: K, v: MetadataInput[K]) =>
    onChange({ ...value, [key]: v });
  const id = (name: string) => `${idPrefix}-${name}`;

  return (
    <div className="form-grid two-columns">
      <div className="field span-2">
        <label htmlFor={id("title")}>{t("meta.title")}</label>
        <InputText
          id={id("title")}
          value={value.title ?? ""}
          maxLength={LIMITS.short}
          disabled={disabled}
          onChange={(e) => set("title", e.target.value || null)}
        />
      </div>
      <div className="field span-2">
        <label htmlFor={id("description")}>{t("meta.description")}</label>
        <InputTextarea
          id={id("description")}
          value={value.description ?? ""}
          rows={3}
          autoResize
          maxLength={LIMITS.long}
          disabled={disabled}
          onChange={(e) => set("description", e.target.value || null)}
        />
      </div>
      <div className="field">
        <label htmlFor={id("author")}>{t("meta.author")}</label>
        <InputText
          id={id("author")}
          value={value.document_author ?? ""}
          maxLength={LIMITS.short}
          disabled={disabled}
          onChange={(e) => set("document_author", e.target.value || null)}
        />
      </div>
      <div className="field">
        <label htmlFor={id("date")}>{t("meta.date")}</label>
        <Calendar
          inputId={id("date")}
          value={fromIsoDate(value.document_date)}
          dateFormat="dd/mm/yy"
          showIcon
          showButtonBar
          maxDate={new Date()}
          disabled={disabled}
          onChange={(e) => set("document_date", toIsoDate(e.value as Date | null))}
        />
      </div>
      <div className="field span-2">
        <label htmlFor={id("categories")}>{t("meta.categories")}</label>
        <MultiSelect
          inputId={id("categories")}
          value={value.category_ids}
          options={categories}
          optionLabel="name"
          optionValue="id"
          display="chip"
          filter
          loading={categoriesLoading}
          placeholder={t("meta.categoriesPlaceholder")}
          disabled={disabled}
          onChange={(e) => set("category_ids", e.value as string[])}
        />
      </div>
      <div
        className="field span-2"
        // Chips non segnala il testo in corso: lo si legge dall'evento input che risale
        onInput={(e) => {
          const target = e.target as HTMLInputElement;
          if (target.id === id("tags")) onPendingTagChange?.(target.value);
        }}
      >
        <label htmlFor={id("tags")}>{t("meta.tags")}</label>
        <Chips
          inputId={id("tags")}
          value={value.tags}
          max={LIMITS.tags}
          separator=","
          allowDuplicate={false}
          addOnBlur
          disabled={disabled}
          aria-describedby={id("tags-hint")}
          onChange={(e) => {
            onPendingTagChange?.("");
            set("tags", (e.value ?? []).map(cleanTag).filter(Boolean));
          }}
        />
        <small id={id("tags-hint")} className="hint">
          {t("meta.tagsHint")}
        </small>
      </div>
      <div className="field span-2">
        <label htmlFor={id("ai-notes")}>{t("meta.aiNotes")}</label>
        <InputTextarea
          id={id("ai-notes")}
          value={value.ai_notes ?? ""}
          rows={3}
          autoResize
          maxLength={LIMITS.notes}
          placeholder={t("meta.aiNotesPlaceholder")}
          disabled={disabled}
          aria-describedby={id("ai-notes-hint")}
          onChange={(e) => set("ai_notes", e.target.value || null)}
        />
        <small id={id("ai-notes-hint")} className="hint">
          {t("meta.aiNotesHint")}
        </small>
      </div>
    </div>
  );
}
