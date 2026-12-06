/* Same-origin JSON client. Credentials stay in the HttpOnly session cookie; the CSRF
   token lives only in memory for the lifetime of the page. */
import { t } from "./i18n.js";

let csrfToken = "";
let unauthorizedHandler = null;

export function setCsrf(token) {
  csrfToken = token || "";
}

export function onUnauthorized(handler) {
  unauthorizedHandler = handler;
}

export class ApiError extends Error {
  constructor(message, { status = 0, code = "", offline = false, fields = [] } = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.offline = offline;
    this.fields = fields;
  }
}

function describe(detail, status) {
  if (typeof detail === "string") return { message: detail, fields: [] };
  if (Array.isArray(detail)) {
    const fields = detail.map((item) => ({ path: (item.loc || []).filter((part) => part !== "body").join("."), message: item.msg || "" }));
    return { message: t("errors.validation"), fields };
  }
  return { message: t("errors.server", { status }), fields: [] };
}

export async function api(path, { method = "GET", body, quiet = false, signal } = {}) {
  const headers = { "X-Requested-With": "LuxmedAutoBook", Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method, headers, credentials: "same-origin", cache: "no-store", signal,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError(t("errors.offline"), { offline: true });
  }
  let result = {};
  try {
    result = await response.json();
  } catch {
    result = {};
  }
  if (!response.ok) {
    const { message, fields } = describe(result.detail ?? result.message, response.status);
    const error = new ApiError(message, { status: response.status, code: result.code || "", fields });
    if (response.status === 401 && !quiet && unauthorizedHandler) unauthorizedHandler(error);
    throw error;
  }
  return result;
}
