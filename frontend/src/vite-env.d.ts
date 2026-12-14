/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Deve coincidere con MAX_UPLOAD_MB del backend (solo per il controllo preventivo) */
  readonly VITE_MAX_UPLOAD_MB?: string;
}
