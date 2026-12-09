/** Error codes from the API that have their own message; everything else falls back to "unknown". */
export const KNOWN_ERRORS = [
  "invalid_credentials",
  "email_taken",
  "consent_required",
  "rate_limited",
  "registration_closed",
  "invite_required",
  "invite_invalid",
  "invalid_input",
  "password_too_short",
  "unauthenticated",
  "account_disabled",
  "network",
  "code_invalid",
  "code_expired",
  "code_locked",
  "code_wait",
  "code_too_many",
  "mail_failed",
] as const;

export type ErrorKey = (typeof KNOWN_ERRORS)[number] | "unknown";

export function errorKey(code: string, fields: string[] = []): ErrorKey {
  if (code === "invalid_input" && fields.some((f) => f.endsWith("password"))) return "password_too_short";
  return (KNOWN_ERRORS as readonly string[]).includes(code) ? (code as ErrorKey) : "unknown";
}
