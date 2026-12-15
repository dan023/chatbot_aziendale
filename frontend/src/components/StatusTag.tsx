import { Tag } from "primereact/tag";

import type { DocumentStatus } from "../api/types";
import { t } from "../i18n";

const SEVERITY = {
  uploaded: "info",
  processing: "warning",
  ready: "success",
  error: "danger",
} as const;

const ICON = {
  uploaded: "pi pi-clock",
  processing: "pi pi-spin pi-spinner",
  ready: "pi pi-check",
  error: "pi pi-exclamation-triangle",
} as const;

export function StatusTag({ status }: { status: DocumentStatus }) {
  return <Tag severity={SEVERITY[status]} icon={ICON[status]} value={t(`status.${status}`)} />;
}
