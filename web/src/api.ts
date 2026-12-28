export type Severity = "low" | "medium" | "high" | "critical";

export interface Finding {
  id: string;
  rule: string;
  agent: string;
  severity: Severity;
  path: string;
  line: number;
  evidence: string;
  title: string;
  fix: string;
  source: "rule" | "llm";
}

export interface Review {
  id: string;
  status: "waiting" | "done";
  agents: string[];
  findings: Finding[];
  dropped: (Omit<Finding, "id"> & { reason: string })[];
  decision: { dismissed: string[]; note: string } | null;
  report: { verdict: "approve" | "comment" | "request_changes"; active: string[]; note: string } | null;
  trace: { node: string; ms: number | null; detail: string }[];
}

export interface Sample {
  name: string;
  diff: string;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch("/api" + path, {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`The server answered ${response.status}. Try again.`);
  return response.json();
}

export const api = {
  samples: () => call<Sample[]>("/samples"),
  mode: () => call<{ model: string | null }>("/mode"),
  start: (diff: string) => call<Review>("/reviews", { diff }),
  decide: (id: string, dismissed: string[], note: string) =>
    call<Review>(`/reviews/${id}/decision`, { dismissed, note }),
};
