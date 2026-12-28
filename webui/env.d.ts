/// <reference types="vite/client" />

interface ImportMetaEnv {
  // Build identity, baked at image-build time (module-github-link,
  // module-release-metadata). All optional — each governed UI element is
  // hidden when its variable is absent.
  readonly VITE_GITHUB_REPO_URL?: string
  readonly VITE_APP_COMMIT?: string
  readonly VITE_APP_BUILD_TIME?: string
  // Release version, baked from the git tag at image-build time (same value
  // the backend reports as service.version / X-Quartermaster-Version).
  readonly VITE_APP_VERSION?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<object, object, unknown>
  export default component
}
