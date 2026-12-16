export const LANGS: Record<string, { name: string; native: string }> = {
  "kn-IN": { name: "Kannada", native: "ಕನ್ನಡ" },
  "gu-IN": { name: "Gujarati", native: "ગુજરાતી" },
  "hi-IN": { name: "Hindi", native: "हिन्दी" },
  "mr-IN": { name: "Marathi", native: "मराठी" },
  "en-IN": { name: "English (India)", native: "English" },
};

export const langName = (c?: string | null) => (c ? LANGS[c]?.name ?? c : "—");

export function inr(n?: number | null, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return "₹" + n.toLocaleString("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function ms(n?: number | null): string {
  if (n === null || n === undefined) return "—";
  return n >= 1000 ? `${(n / 1000).toFixed(2)} s` : `${Math.round(n)} ms`;
}

export function dur(s?: number | null): string {
  if (s === null || s === undefined) return "—";
  const total = Math.max(0, Math.round(s));
  const m = Math.floor(total / 60);
  const r = total % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

export function dt(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
}

export function clock(iso?: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("en-IN", { hour12: false, timeZone: "Asia/Kolkata" });
}

export function utcMs(iso?: string | null): string {
  if (!iso) return "";
  return iso.replace("T", " ").replace("Z", "").slice(11, 23);
}

export const FIELD_LABELS: Record<string, string> = {
  loan_amount: "Loan amount",
  indicative_emi: "Indicative EMI",
  employment_type: "Employment type",
  monthly_income: "Monthly income",
  existing_emi: "Existing EMI",
  tenure_months: "Required tenure",
  loan_purpose: "Loan purpose",
  preferred_language: "Preferred language",
  callback_preference: "Callback preference",
  customer_intent: "Customer intent",
  competitor_rate: "Competitor rate",
  current_rate: "Current rate",
  outstanding_amount: "Outstanding amount",
  business_vintage_years: "Business vintage",
};

export function fieldValue(name: string, v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (["loan_amount", "monthly_income", "existing_emi", "outstanding_amount", "indicative_emi"].includes(name) && typeof v === "number")
    return inr(v);
  if (["competitor_rate", "current_rate"].includes(name)) return `${v}%`;
  if (name === "tenure_months") return `${v} months`;
  if (name === "callback_preference" && typeof v === "string") return dt(v);
  if (name === "preferred_language" && typeof v === "string") return langName(v);
  return String(v).replace(/_/g, " ");
}

export const humanize = (s?: string | null) => (s ? s.replace(/_/g, " ") : "—");
