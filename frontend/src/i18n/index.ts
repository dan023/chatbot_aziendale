import { it, type Messages } from "./it";

type Leaves<T, P extends string = ""> = {
  [K in keyof T & string]: T[K] extends string ? `${P}${K}` : Leaves<T[K], `${P}${K}.`>;
}[keyof T & string];

export type MessageKey = Leaves<Messages>;

export const LOCALE = "it-IT";
const messages: Messages = it;

/** Testo tradotto con segnaposto `{nome}` (FR-UI-008). */
export function t(key: MessageKey, vars?: Record<string, string | number>): string {
  let node: unknown = messages;
  for (const part of key.split(".")) node = (node as Record<string, unknown>)[part];
  let text = typeof node === "string" ? node : key;
  if (vars) {
    for (const [name, value] of Object.entries(vars)) {
      text = text.replaceAll(`{${name}}`, String(value));
    }
  }
  return text;
}

const dateTime = new Intl.DateTimeFormat(LOCALE, { dateStyle: "short", timeStyle: "short" });
const dateOnly = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium" });
const number = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 });

export const formatDateTime = (iso: string | null | undefined) =>
  iso ? dateTime.format(new Date(iso)) : "—";

/** Date senza ora (`YYYY-MM-DD`): interpretate come giorno locale, non UTC. */
export const formatDate = (isoDate: string | null | undefined) => {
  if (!isoDate) return "—";
  const [y, m, d] = isoDate.split("-").map(Number);
  return dateOnly.format(new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1));
};

export function formatBytes(n: number): string {
  if (n < 1024) return t("units.bytes", { n });
  if (n < 1024 * 1024) return t("units.kb", { n: number.format(n / 1024) });
  return t("units.mb", { n: number.format(n / 1024 / 1024) });
}

export const formatNumber = (n: number) => number.format(n);

const timeOnly = new Intl.DateTimeFormat(LOCALE, { timeStyle: "short" });
const dayMonth = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short" });
const dayMonthYear = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short", year: "numeric" });

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
const DAY_MS = 86_400_000;

/** Giorni di calendario tra la data e oggi (0 = oggi, 1 = ieri). */
export function daysAgo(iso: string, now: Date = new Date()): number {
  return Math.round((startOfDay(now) - startOfDay(new Date(iso))) / DAY_MS);
}

/** Ora se è di oggi, altrimenti il giorno: per le righe strette ("11:44", "12 dic"). */
export function formatShortWhen(iso: string, now: Date = new Date()): string {
  const date = new Date(iso);
  if (daysAgo(iso, now) === 0) return timeOnly.format(date);
  if (date.getFullYear() === now.getFullYear()) return dayMonth.format(date);
  return dayMonthYear.format(date);
}

/** Data per chi scorre un elenco: "oggi, 11:44", "ieri, 09:10", "12 dic, 10:00". */
export function formatWhen(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "—";
  const date = new Date(iso);
  const time = timeOnly.format(date);
  const days = daysAgo(iso, now);
  if (days === 0) return t("when.today", { time });
  if (days === 1) return t("when.yesterday", { time });
  if (date.getFullYear() === now.getFullYear()) return `${dayMonth.format(date)}, ${time}`;
  return dayMonthYear.format(date);
}
