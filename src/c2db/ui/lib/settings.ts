const EXCLUDED_RULES_KEY = "c2db.excludedRules";

export function loadExcludedRules(): string[] {
  try {
    const raw = localStorage.getItem(EXCLUDED_RULES_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

export function saveExcludedRules(rules: string[]): void {
  localStorage.setItem(EXCLUDED_RULES_KEY, JSON.stringify(rules));
}
