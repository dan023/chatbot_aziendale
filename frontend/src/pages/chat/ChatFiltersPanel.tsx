import { Calendar } from "primereact/calendar";
import { MultiSelect } from "primereact/multiselect";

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

/** Opzioni con il numero di documenti; un valore già scelto resta tra le opzioni anche se
 * nel frattempo non compare più nei documenti disponibili. */
function facetOptions(facets: FacetValue[] | undefined, selected: string[]) {
  const options = (facets ?? []).map((f) => ({
    label: t("chat.facetOption", { value: f.value, n: f.count }),
    value: f.value,
  }));
  const known = new Set(options.map((o) => o.value.toLowerCase()));
  for (const value of selected) {
    if (!known.has(value.toLowerCase())) options.push({ label: value, value });
  }
  return options;
}

interface Props {
  value: ChatFilters;
  onChange: (value: ChatFilters) => void;
  documents: DocumentItem[] | undefined;
  documentsLoading: boolean;
  categories: Category[] | undefined;
  categoriesLoading: boolean;
  facets: DocumentFacets | undefined;
  facetsLoading: boolean;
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
  facetsLoading,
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
        <MultiSelect
          inputId="filter-authors"
          value={value.authors}
          options={facetOptions(facets?.authors, value.authors)}
          display="chip"
          filter
          loading={facetsLoading}
          placeholder={t("chat.authorsPlaceholder")}
          disabled={disabled}
          onChange={(e) => set("authors", e.value as string[])}
        />
      </div>
      <div className="field">
        <label htmlFor="filter-tags">{t("chat.filterTags")}</label>
        <MultiSelect
          inputId="filter-tags"
          value={value.tags}
          options={facetOptions(facets?.tags, value.tags)}
          display="chip"
          filter
          loading={facetsLoading}
          placeholder={t("chat.tagsPlaceholder")}
          disabled={disabled}
          onChange={(e) => set("tags", e.value as string[])}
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
