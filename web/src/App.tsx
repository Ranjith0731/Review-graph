import { useEffect, useState } from "react";
import { api, type Finding, type Review, type Sample } from "./api";
import { Pipeline } from "./Pipeline";

const VERDICTS = { approve: "Approve", comment: "Comment only", request_changes: "Request changes" };
const isBlocking = (f: Finding) => f.severity === "high" || f.severity === "critical";
const label = (name: string) => name.replace(/^\d+-/, "").replace(/-/g, " ");

export function App() {
  const [samples, setSamples] = useState<Sample[]>([]);
  const [model, setModel] = useState<string | null>(null);
  const [diff, setDiff] = useState("");
  const [review, setReview] = useState<Review | null>(null);
  const [dismissed, setDismissed] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    run(async () => {
      const [list, mode] = await Promise.all([api.samples(), api.mode()]);
      setSamples(list);
      setModel(mode.model);
      setDiff((current) => current || (list[0]?.diff ?? ""));
    });
  }, []);

  const load = (text: string) => {
    setDiff(text);
    setReview(null);
    setDismissed([]);
    setNote("");
  };

  const start = () =>
    run(async () => {
      setDismissed([]);
      setNote("");
      setReview(await api.start(diff));
    });

  const decide = () => run(async () => setReview(await api.decide(review!.id, dismissed, note)));
  const toggle = (id: string) =>
    setDismissed((list) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]));

  const waiting = review?.status === "waiting";
  const blocking = review?.findings.filter((f) => isBlocking(f) && !dismissed.includes(f.id)).length ?? 0;

  return (
    <>
      <header>
        <h1>ReviewGraph</h1>
        <p>Four reviewers, one critic, and you.</p>
        <span className="mode">{model ? `Rules + ${model}` : "Rules only, no model connected"}</span>
      </header>

      <main>
        <section className="input" aria-labelledby="diff-title">
          <div className="bar">
            <h2 id="diff-title">Diff</h2>
            {samples.map((s) => (
              <button key={s.name} className="sample" aria-pressed={s.diff === diff} onClick={() => load(s.diff)}>
                {label(s.name)}
              </button>
            ))}
          </div>
          <textarea
            aria-labelledby="diff-title"
            spellCheck={false}
            value={diff}
            onChange={(e) => load(e.target.value)}
            placeholder="Paste the output of git diff"
          />
          <button className="primary" onClick={start} disabled={busy || !diff.trim()}>
            Review this diff
          </button>
          {error && <p role="alert" className="error">{error}</p>}
        </section>

        <section className="result" aria-live="polite">
          <Pipeline review={review} />

          {review?.report && (
            <div className={`verdict ${review.report.verdict}`}>
              <strong>{VERDICTS[review.report.verdict]}</strong>
              <span>
                {review.report.active.length} open, {review.decision?.dismissed.length ?? 0} dismissed
                {review.report.note && `. Note: ${review.report.note}`}
              </span>
            </div>
          )}

          {!review && <p className="empty">Pick a sample or paste a diff, then run the review.</p>}
          {review && review.findings.length === 0 && <p className="empty">No problems found in the changed lines.</p>}

          <ul className="findings">
            {review?.findings.map((f) => {
              const off = waiting ? dismissed.includes(f.id) : review.decision?.dismissed.includes(f.id);
              return (
                <li key={f.id} className={off ? "off" : ""}>
                  <span className={`severity ${f.severity}`}>{f.severity}</span>
                  <div>
                    <h3>{f.title}</h3>
                    <p className="where">{f.path}:{f.line} · {f.agent}{f.source === "llm" && " · model"}</p>
                    <code>{f.evidence}</code>
                    <p>{f.fix}</p>
                  </div>
                  {waiting && (
                    <label>
                      <input type="checkbox" checked={!!off} onChange={() => toggle(f.id)} /> Dismiss
                    </label>
                  )}
                </li>
              );
            })}
          </ul>

          {!!review?.dropped.length && (
            <details>
              <summary>Critic dropped {review.dropped.length}</summary>
              <ul>
                {review.dropped.map((d, i) => (
                  <li key={i}>
                    <code>{d.evidence}</code> {d.title}: {d.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}

          {waiting && (
            <div className="decision">
              <input
                aria-label="Note"
                placeholder="Why? (optional note)"
                value={note}
                maxLength={2000}
                onChange={(e) => setNote(e.target.value)}
              />
              <button className="primary" onClick={decide} disabled={busy}>
                {blocking ? `Request changes (${blocking} serious)` : "Finish without blocking"}
              </button>
            </div>
          )}
        </section>
      </main>
    </>
  );
}
