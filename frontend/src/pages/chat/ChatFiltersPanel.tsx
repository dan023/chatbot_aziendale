import { AutoComplete } from "primereact/autocomplete";
import { Calendar } from "primereact/calendar";
import { MultiSelect } from "primereact/multiselect";
import { useRef, useState } from "react";

import type {
  Category,
  ChatFilters,
  DocumentFacets,
  DocumentItem,
  FacetValue,
  FileType,
} from "../../api/types";
import { fromIsoDate, toIsoDate } from "../../components/MetadataForm";
import { formatDate, t } from "../../i18n";

const FILE_TYPES: FileType[] = ["pdf", "docx", "xlsx", "txt"];

export const NO_FILTERS: ChatFilters = {
  document_ids: [],
  category_ids: [],
  authors: [],
  tags: [],
  file_types: [],
  date_from: null,
  date_to: null,
};

/** Filtri letti dall'URL, ad esempio `/chat?document_id=…&author=…`. */
export function filtersFromParams(params: URLSearchParams): ChatFilters {
  const types = params.getAll("file_type").filter((v): v is FileType =>
    (FILE_TYPES as string[]).includes(v),
  );
  return {
    document_ids: params.getAll("document_id"),
    category_ids: params.getAll("category_id"),
    authors: params.getAll("author"),
    tags: params.getAll("tag"),
    file_types: types,
    date_from: params.get("date_from"),
    date_to: params.get("date_to"),
  };
}

/** Quanti filtri sono impostati: l'intervallo di date conta come uno. */
export function countFilters(f: ChatFilters): number {
  return (
    f.document_ids.length +
    f.category_ids.length +
    f.authors.length +
    f.tags.length +
    f.file_types.length +
    (f.date_from || f.date_to ? 1 : 0)
  );
}

const orList = (values: string[]) => values.join(t("chat.scopeOr"));

/** "1 documento scelto, documenti di Rossi o Bianchi, solo PDF": parti vuote se non ci sono filtri. */
export function describeFilters(f: ChatFilters): string[] {
  const parts: (string | false)[] = [
    f.document_ids.length === 1
      ? t("chat.scopeDocument")
      : f.document_ids.length > 1 && t("chat.scopeDocuments", { n: f.document_ids.length }),
    f.category_ids.length === 1
      ? t("chat.scopeCategory")
      : f.category_ids.length > 1 && t("chat.scopeCategories", { n: f.category_ids.length }),
    f.authors.length > 0 && t("chat.scopeAuthors", { list: orList(f.authors) }),
    f.tags.length > 0 && t("chat.scopeTags", { list: orList(f.tags) }),
    f.file_types.length > 0 &&
      t("chat.scopeFileTypes", { list: orList(f.file_types.map((v) => v.toUpperCase())) }),
    f.date_from && f.date_to
      ? t("chat.scopeDateRange", { from: formatDate(f.date_from), to: formatDate(f.date_to) })
      : f.date_from
        ? t("chat.scopeDateFrom", { from: formatDate(f.date_from) })
        : !!f.date_to && t("chat.scopeDateTo", { to: formatDate(f.date_to) }),
  ];
  return parts.filter((p): p is string => !!p);
}

interface FacetOption {
  value: string;
  label: string;
}

/** Valori proposti mentre si scrive: quelli dei documenti che contengono il testo, più il testo
 * stesso se non corrisponde esattamente a nessuno, così si può cercare anche un valore nuovo. */
function suggest(facets: FacetValue[] | undefined, query: string, selected: string[]): FacetOption[] {
  const q = query.trim().toLowerCase();
  const taken = new Set(selected.map((v) => v.toLowerCase()));
  const matches = (facets ?? [])
    .filter((f) => !taken.has(f.value.toLowerCase()) && f.value.toLowerCase().includes(q))
    .map((f) => ({ value: f.value, label: t("chat.facetOption", { value: f.value, n: f.count }) }));
  const exact = matches.some((m) => m.value.toLowerCase() === q) || taken.has(q);
  return q && !exact
    ? [{ value: query.trim(), label: t("chat.facetUse", { value: query.trim() }) }, ...matches]
    : matches;
}

/** Autori o tag: si sceglie tra quelli dei documenti disponibili o si scrive un valore e Invio. */
function FacetPicker({
  id,
  value,
  facets,
  placeholder,
  maxLength,
  disabled,
  onChange,
}: {
  id: string;
  value: string[];
  facets: FacetValue[] | undefined;
  placeholder: string;
  maxLength: number;
  disabled: boolean;
  onChange: (value: string[]) => void;
}) {
  const [suggestions, setSuggestions] = useState<FacetOption[]>([]);
  const ref = useRef<AutoComplete>(null);

  const update = (values: string[]) => {
    const seen = new Set<string>();
    onChange(values.filter((v) => !seen.has(v.toLowerCase()) && !!seen.add(v.toLowerCase())));
  };

  /** Il testo rimasto nel campo (nessun suggerimento scelto) diventa un valore: Invio lo aggiunge
   * (uscendo dal campo no: un clic su un suggerimento passa da lì). Se coincide con un valore noto si usa la sua grafia. */
  const commitTyped = () => {
    // getInput() è tipato male in PrimeReact 10: restituisce l'elemento <input>
    const input = ref.current?.getInput() as unknown as HTMLInputElement | undefined;
    const typed = input?.value.trim();
    if (!input || !typed) return;
    const known = facets?.find((f) => f.value.toLowerCase() === typed.toLowerCase());
    update([...value, known?.value ?? typed]);
    input.value = "";
    ref.current?.hide();
  };

  return (
    <AutoComplete
      ref={ref}
      inputId={id}
      multiple
      value={value.map((v) => ({ value: v, label: v }))}
      suggestions={suggestions}
      field="label"
      dropdown
      autoHighlight
      delay={150}
      maxLength={maxLength}
      placeholder={value.length ? undefined : placeholder}
      disabled={disabled}
      completeMethod={(e) => setSuggestions(suggest(facets, e.query, value))}
      onChange={(e) => update(((e.value as FacetOption[] | null) ?? []).map((o) => o.value))}
      // keyup: se Invio ha già scelto un suggerimento, il campo è vuoto e non si aggiunge altro
      onKeyUp={(e) => e.key === "Enter" && commitTyped()}
    />
  );
}

interface Props {
  value: ChatFilters;
  onChange: (value: ChatFilters) => void;
  documents: DocumentItem[] | undefined;
  documentsLoading: boolean;
  categories: Category[] | undefined;
  categoriesLoading: boolean;
  facets: DocumentFacets | undefined;
  disabled: boolean;
}

export function ChatFiltersPanel({
  value,
  onChange,
  documents,
  documentsLoading,
  categories,
  categoriesLoading,
  facets,
  disabled,
}: Props) {
  const set = <K extends keyof ChatFilters>(key: K, v: ChatFilters[K]) =>
    onChange({ ...value, [key]: v });
  const range = [fromIsoDate(value.date_from), fromIsoDate(value.date_to)];

  return (
    <div id="chat-filters" className="chat-filters">
      <div className="field">
        <label htmlFor="filter-docs">{t("chat.filterDocuments")}</label>
        <MultiSelect
          inputId="filter-docs"
          value={value.document_ids}
          options={(documents ?? []).map((d) => ({
            label: d.metadata.title ?? d.file.original_name,
            value: d.id,
          }))}
          display="chip"
          filter
          loading={documentsLoading}
          placeholder={t("chat.documentsPlaceholder")}
          disabled={disabled}
          onChange={(e) => set("document_ids", e.value as string[])}
        />
      </div>
      <div className="field">
        <label htmlFor="filter-cats">{t("chat.filterCategories")}</label>
        <MultiSelect
          inputId="filter-cats"
          value={value.category_ids}
          options={categories ?? []}
          optionLabel="name"
          optionValue="id"
          display="chip"
          filter
          loading={categoriesLoading}
          placeholder={t("chat.categoriesPlaceholder")}
          disabled={disabled}
          onChange={(e) => set("category_ids", e.value as string[])}
        />
      </div>
      <div className="field">
        <label htmlFor="filter-authors">{t("chat.filterAuthors")}</label>
        <FacetPicker
          id="filter-authors"
          value={value.authors}
          facets={facets?.authors}
          placeholder={t("chat.authorsPlaceholder")}
          maxLength={255}
          disabled={disabled}
          onChange={(v) => set("authors", v)}
        />
      </div>
      <div className="field">
        <label htmlFor="filter-tags">{t("chat.filterTags")}</label>
        <FacetPicker
          id="filter-tags"
          value={value.tags}
          facets={facets?.tags}
          placeholder={t("chat.tagsPlaceholder")}
          maxLength={50}
          disabled={disabled}
          onChange={(v) => set("tags", v)}
        />
      </div>
      <div className="field">
        <label htmlFor="filter-types">{t("chat.filterFileTypes")}</label>
        <MultiSelect
          inputId="filter-types"
          value={value.file_types}
          options={FILE_TYPES.map((v) => ({ label: v.toUpperCase(), value: v }))}
          display="chip"
          placeholder={t("chat.fileTypesPlaceholder")}
          disabled={disabled}
          onChange={(e) => set("file_types", e.value as FileType[])}
        />
      </div>
      <div className="field">
        <label htmlFor="filter-dates">{t("chat.filterDates")}</label>
        <Calendar
          inputId="filter-dates"
          selectionMode="range"
          value={range[0] || range[1] ? range : null}
          dateFormat="dd/mm/yy"
          readOnlyInput
          showIcon
          showButtonBar
          placeholder={t("chat.datesPlaceholder")}
          aria-describedby="filter-dates-hint"
          disabled={disabled}
          onChange={(e) => {
            const [from, to] = (e.value as (Date | null)[] | null) ?? [];
            onChange({ ...value, date_from: toIsoDate(from), date_to: toIsoDate(to) });
          }}
        />
        <small id="filter-dates-hint" className="muted">
          {t("chat.datesHint")}
        </small>
      </div>
    </div>
  );
}
