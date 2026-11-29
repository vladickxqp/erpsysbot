import type { Locale } from "@/i18n/locales";

export type EducationLevel = "school" | "university" | "vocational" | "professional" | "independent";

export type Profile = {
  display_name: string;
  interface_locale: Locale;
  learning_locale: string | null;
  education_level: EducationLevel | null;
  goal_text: string | null;
};

export type Me = { id: string; email: string; created_at: string; profile: Profile; is_admin: boolean };

export type SessionInfo = {
  id: string;
  created_at: string;
  last_seen_at: string;
  user_agent: string | null;
  current: boolean;
};

export type AiStatus = {
  configured: boolean;
  provider: string;
  models: { smart: string; fast: string } | null;
  fallback: string | null;
  currency: string;
  month_spent: number;
  month_budget: number;
  today_used: number;
  today_limit: number;
};

export type ApiErrorBody = { error: { code: string; message: string; fields?: { field: string; type: string }[] } };
