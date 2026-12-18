import { Button } from "primereact/button";
import { Card } from "primereact/card";
import { confirmDialog } from "primereact/confirmdialog";
import { Message } from "primereact/message";
import { ProgressBar } from "primereact/progressbar";
import { useRef, useState } from "react";
import type { ChangeEvent, DragEvent, FormEvent } from "react";
import { useNavigate } from "react-router";

import { ApiError } from "../api/client";
import * as api from "../api/endpoints";
import type { MetadataInput } from "../api/types";
import { FileTypeIcon } from "../components/FileTypeIcon";
import { StatusTag } from "../components/StatusTag";
import { MetadataForm, emptyMetadata } from "../components/MetadataForm";
import { errorText, useNotify } from "../components/ToastProvider";
import { useAsync } from "../hooks/useAsync";
import { formatBytes, t } from "../i18n";

export const MAX_UPLOAD_MB = Number(import.meta.env.VITE_MAX_UPLOAD_MB ?? 50);
const ACCEPT = ".pdf,.docx,.xlsx,.txt";

const extensionType = (name: string) => {
  const ext = name.split(".").pop()?.toLowerCase();
  return ext === "pdf" || ext === "docx" || ext === "xlsx" || ext === "txt" ? ext : null;
};

export function UploadPage() {
  const navigate = useNavigate();
  const notify = useNotify();
  const categories = useAsync(api.allCategories, []);
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<(() => void) | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [metadata, setMetadata] = useState<MetadataInput>(emptyMetadata);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [submitted, setSubmitted] = useState(false);
  const [dragging, setDragging] = useState(false);

  const uploading = progress !== null;
  const tooLarge = !!file && file.size > MAX_UPLOAD_MB * 1024 * 1024;

  function pick(selected: File | undefined | null) {
    setError(null);
    setFile(selected ?? null);
  }

  async function send(allowDuplicate: boolean) {
    if (!file) return;
    setError(null);
    setProgress(0);
    const { promise, abort } = api.uploadDocument(file, metadata, {
      allowDuplicate,
      onProgress: setProgress,
    });
    abortRef.current = abort;
    try {
      const doc = await promise;
      notify.success(t("upload.done"), doc.file.original_name);
      navigate(`/documents/${doc.id}`);
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      if (e instanceof ApiError && e.status === 409) {
        confirmDialog({
          header: t("upload.duplicateTitle"),
          message: t("upload.duplicate"),
          icon: "pi pi-copy",
          acceptLabel: t("upload.uploadAnyway"),
          rejectLabel: t("app.cancel"),
          accept: () => void send(true),
        });
      } else {
        setError(e);
      }
    } finally {
      abortRef.current = null;
      setProgress(null);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitted(true);
    if (!file || tooLarge) return;
    void send(false);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    if (!uploading) pick(e.dataTransfer.files[0]);
  }

  const type = file ? extensionType(file.name) : null;

  return (
    <section>
      <div className="page-header">
        <div className="title-block">
          <h1>{t("upload.title")}</h1>
          <p className="subline">{t("upload.subtitle")}</p>
        </div>
      </div>
      <form onSubmit={onSubmit} noValidate className="upload-layout">
        <div className="form-grid">
          <div
            className={`dropzone${dragging ? " dragging" : ""}${submitted && !file ? " invalid" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <input
              ref={inputRef}
              id="upload-file"
              type="file"
              accept={ACCEPT}
              hidden
              onChange={(e: ChangeEvent<HTMLInputElement>) => pick(e.target.files?.[0])}
            />
            {file ? (
              <div className="picked-file">
                {type && <FileTypeIcon type={type} />}
                <div>
                  <strong>{file.name}</strong>
                  <div className="muted small">{formatBytes(file.size)}</div>
                </div>
                <Button
                  type="button"
                  icon="pi pi-times"
                  text
                  rounded
                  aria-label={t("app.cancel")}
                  disabled={uploading}
                  onClick={() => {
                    pick(null);
                    if (inputRef.current) inputRef.current.value = "";
                  }}
                />
              </div>
            ) : (
              <>
                <i className="pi pi-upload dropzone-icon" aria-hidden="true" />
                <span className="dropzone-title">{t("upload.drop")}</span>
                <span className="muted">{t("upload.or")}</span>
              </>
            )}
            <Button
              type="button"
              label={file ? t("upload.chooseOther") : t("upload.choose")}
              icon="pi pi-folder-open"
              severity="secondary"
              disabled={uploading}
              onClick={() => inputRef.current?.click()}
            />
            <div className="formats" aria-label={t("upload.formats")}>
              {["PDF", "DOCX", "XLSX", "TXT"].map((f) => (
                <span key={f} className="chip">
                  {f}
                </span>
              ))}
            </div>
            <small className="hint">{t("upload.hint", { mb: MAX_UPLOAD_MB })}</small>
          </div>
          {submitted && !file && <small className="field-error">{t("upload.fileRequired")}</small>}
          {tooLarge && <Message severity="error" text={t("upload.tooLarge")} />}
          <div className="upload-after">
            <p className="small muted">{t("upload.after")}</p>
            <div className="upload-states">
              <StatusTag status="uploaded" />
              <i className="pi pi-arrow-right muted" aria-hidden="true" />
              <StatusTag status="processing" />
              <i className="pi pi-arrow-right muted" aria-hidden="true" />
              <StatusTag status="ready" />
            </div>
          </div>
        </div>

        <Card title={t("detail.metaSection")}>
          <div className="form-grid">
            <MetadataForm
              idPrefix="upload"
              value={metadata}
              categories={categories.data ?? []}
              categoriesLoading={categories.loading}
              disabled={uploading}
              onChange={setMetadata}
            />

            {error !== null && <Message severity="error" text={errorText(error)} />}
            {uploading && (
              <div aria-live="polite">
                <span className="small">{t("upload.uploading")}</span>
                <ProgressBar value={Math.round((progress ?? 0) * 100)} />
              </div>
            )}
            <div className="form-actions">
              {uploading ? (
                <Button
                  type="button"
                  label={t("app.cancel")}
                  severity="secondary"
                  onClick={() => abortRef.current?.()}
                />
              ) : (
                <Button type="button" label={t("app.back")} text onClick={() => navigate(-1)} />
              )}
              <Button
                type="submit"
                label={t("upload.submit")}
                icon="pi pi-upload"
                loading={uploading}
                disabled={tooLarge}
              />
            </div>
          </div>
        </Card>
      </form>
    </section>
  );
}
