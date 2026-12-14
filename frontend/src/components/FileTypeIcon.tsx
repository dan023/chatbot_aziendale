import type { FileType } from "../api/types";

const ICONS: Record<FileType, string> = {
  pdf: "pi pi-file-pdf",
  docx: "pi pi-file-word",
  xlsx: "pi pi-file-excel",
  txt: "pi pi-file",
};

export function FileTypeIcon({ type }: { type: FileType }) {
  return <i className={`${ICONS[type]} file-icon file-icon-${type}`} aria-hidden="true" />;
}
