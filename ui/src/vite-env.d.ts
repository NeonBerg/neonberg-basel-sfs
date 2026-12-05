/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "1" switches the UI to synthetic mock fixtures (development only). */
  readonly VITE_MOCK?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
