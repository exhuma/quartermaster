// Central HTTP client (module-vue-vuetify). All API calls go through here.
// Vanilla fetch — no axios. Sends the vendor media type the server's strict
// content negotiation requires on both Accept and Content-Type.
//
// The browser is signed in with a session cookie that scripts cannot read. It
// goes along with every request by itself, so no token appears here.

export const VENDOR_MEDIA_TYPE = 'application/vnd.instructions+json; v=1'

export class ApiError extends Error {
  status: number
  data: unknown

  constructor(status: number, data: unknown, message?: string) {
    super(message ?? `Request failed with status ${status}`)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

/** Return the text to show the user for a failed call. */
export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

let unauthorizedHandler: () => void = () => {}

export function setUnauthorizedHandler(handler: () => void): void {
  unauthorizedHandler = handler
}

// Symmetric to the unauthorized handler: invoked on every successful response.
// It resets the re-authentication loop guard.
let authSuccessHandler: () => void = () => {}

export function setAuthSuccessHandler(handler: () => void): void {
  authSuccessHandler = handler
}

export interface RequestOptions {
  /**
   * Whether the answer says something about the session (the default). The
   * calls that check or end the session opt out.
   */
  trackAuth?: boolean
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  { trackAuth = true }: RequestOptions = {}
): Promise<T> {
  const headers: Record<string, string> = { Accept: VENDOR_MEDIA_TYPE }
  if (method !== 'GET') {
    // The server only accepts changes with this header. A form on another
    // website cannot send it.
    headers['X-CSRF-Protection'] = '1'
  }
  const init: RequestInit = { method, headers }
  if (body !== undefined) {
    headers['Content-Type'] = VENDOR_MEDIA_TYPE
    init.body = JSON.stringify(body)
  }

  const response = await fetch(path, init)

  if (trackAuth && response.status === 401) {
    unauthorizedHandler()
  } else if (trackAuth && response.ok) {
    authSuccessHandler()
  }

  const data = await parseBody(response)
  if (!response.ok) {
    throw new ApiError(response.status, data, errorText(data))
  }
  return data as T
}

/** The text of an error: `detail`, or `message` from the routes of /auth. */
function errorText(data: unknown): string | undefined {
  if (!data || typeof data !== 'object') return undefined
  const { detail, message } = data as { detail?: unknown; message?: unknown }
  // A list of wrong fields, when a request does not match the schema.
  const text = Array.isArray(detail)
    ? detail.map(({ loc, msg }) => `${loc?.at(-1)}: ${msg}`).join('. ')
    : (detail ?? message)
  return text === undefined ? undefined : String(text)
}

async function parseBody(response: Response): Promise<unknown> {
  if (response.status === 204) {
    return null
  }
  const text = await response.text()
  if (!text) {
    return null
  }
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export const api = {
  get: <T>(path: string, options?: RequestOptions) =>
    request<T>('GET', path, undefined, options),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>('POST', path, body, options),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, body),
  delete: <T>(path: string) => request<T>('DELETE', path),
}
