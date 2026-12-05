/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** URL publik backend (opsional). BUKAN tempat untuk rahasia. */
  readonly VITE_API_BASE_URL?: string;
}
