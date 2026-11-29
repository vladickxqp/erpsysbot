import { describe, expect, it } from "vitest";
import de from "../../messages/de.json";
import en from "../../messages/en.json";
import ru from "../../messages/ru.json";
import { pickLocale } from "../i18n/locales";
import { errorKey, KNOWN_ERRORS } from "./errors";
import { isActive, isSection, SECTIONS } from "./nav";

function keys(obj: object, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === "object" ? keys(v as object, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

describe("locale choice", () => {
  it("prefers the cookie, then the browser, then English", () => {
    expect(pickLocale("ru", "de-DE,de;q=0.9")).toBe("ru");
    expect(pickLocale(undefined, "fr-FR, de;q=0.8")).toBe("de");
    expect(pickLocale("xx", null)).toBe("en");
  });
});

describe("messages", () => {
  it("have the same keys in every language", () => {
    const reference = keys(en).sort();
    expect(keys(de).sort()).toEqual(reference);
    expect(keys(ru).sort()).toEqual(reference);
  });

  it("cover every section and every known error", () => {
    for (const s of SECTIONS) expect(en.sections[s].title).toBeTruthy();
    for (const e of [...KNOWN_ERRORS, "unknown"]) expect((en.errors as Record<string, string>)[e]).toBeTruthy();
  });
});

describe("errors and navigation", () => {
  it("maps API codes to messages", () => {
    expect(errorKey("email_taken")).toBe("email_taken");
    expect(errorKey("invalid_input", ["password"])).toBe("password_too_short");
    expect(errorKey("something_new")).toBe("unknown");
  });

  it("knows sections and the active item", () => {
    expect(isSection("market")).toBe(true);
    expect(isSection("admin")).toBe(false);
    expect(isActive("/", "/")).toBe(true);
    expect(isActive("/market", "/")).toBe(false);
    expect(isActive("/settings/profile", "/settings")).toBe(true);
  });
});
