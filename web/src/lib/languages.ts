// Language display helpers: short text badges (non-colour indicator) plus a categorical colour.
const LANGS: Record<string, { short: string; color: string; name: string }> = {
  python: { short: "py", color: "#7aa2f7", name: "Python" },
  typescript: { short: "ts", color: "#2ac3de", name: "TypeScript" },
  javascript: { short: "js", color: "#d4b86a", name: "JavaScript" },
  go: { short: "go", color: "#7dcfff", name: "Go" },
  rust: { short: "rs", color: "#d19a66", name: "Rust" },
  java: { short: "jv", color: "#b48ead", name: "Java" },
  kotlin: { short: "kt", color: "#c678dd", name: "Kotlin" },
  c: { short: "c", color: "#a0a8c0", name: "C" },
  cpp: { short: "c++", color: "#8f9bd6", name: "C++" },
  csharp: { short: "c#", color: "#9d7cd8", name: "C#" },
  ruby: { short: "rb", color: "#d16d9e", name: "Ruby" },
  php: { short: "php", color: "#8892bf", name: "PHP" },
  shell: { short: "sh", color: "#8b9a8b", name: "Shell" },
};

const FALLBACK = { short: "?", color: "#6b7089", name: "Other" };

export function langInfo(language: string | null | undefined) {
  if (!language) return FALLBACK;
  return LANGS[language] ?? { short: language.slice(0, 3), color: FALLBACK.color, name: language };
}

export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return "-";
  return n.toLocaleString("en-US");
}

export function formatBytes(n: number | null | undefined): string {
  if (!n) return "0 B";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
