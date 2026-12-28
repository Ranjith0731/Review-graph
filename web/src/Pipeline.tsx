import type { Review } from "./api";

const REVIEWERS = ["security", "reliability", "performance", "testing"];

export function Pipeline({ review }: { review: Review | null }) {
  const step = (node: string, label: string, idle: string) => {
    const done = review?.trace.find((t) => t.node === node);
    const waiting = node === "human" && review?.status === "waiting";
    const skipped = review !== null && !done && !waiting;
    const state = waiting ? "waiting" : done ? "done" : skipped ? "skipped" : "idle";
    const detail = waiting ? "waiting for you" : done ? done.detail : skipped ? skippedText(node, review) : idle;
    return (
      <li key={node} className={`step ${state}`}>
        <strong>{label}</strong>
        <span>{detail}</span>
        {!!done?.ms && <small>{done.ms} ms</small>}
      </li>
    );
  };

  return (
    <ol className="pipeline" aria-label="Review steps">
      {step("plan", "Plan", "picks reviewers")}
      <li className="parallel">
        <ul>{REVIEWERS.map((r) => step(r, r[0].toUpperCase() + r.slice(1), "runs in parallel"))}</ul>
      </li>
      {step("critic", "Critic", "checks every claim")}
      {step("human", "Your decision", "only if serious")}
      {step("report", "Report", "gives a verdict")}
    </ol>
  );
}

function skippedText(node: string, review: Review) {
  if (node === "report" && review.status === "waiting") return "after your decision";
  return "not needed";
}
