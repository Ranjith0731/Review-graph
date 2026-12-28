# ReviewGraph

Multi-agent code review built with LangGraph. Four reviewers read a git diff in parallel, a critic throws out any claim it cannot find in the code, and serious findings wait for a person to decide.

[![CI](https://github.com/Ranjith0731/review-graph/actions/workflows/ci.yml/badge.svg)](https://github.com/Ranjith0731/review-graph/actions/workflows/ci.yml)

**[Watch the demo video](docs/demo.mp4)**

![A review waiting for a decision](docs/demo.gif)

## How it works

```mermaid
flowchart LR
  D[git diff] --> P[Plan]
  P --> S[Security]
  P --> R[Reliability]
  P --> F[Performance]
  P --> T[Testing]
  S --> C[Critic]
  R --> C
  F --> C
  T --> C
  C -- high or critical --> H[Your decision]
  C -- nothing serious --> O[Report]
  H --> O
```

1. **Plan** parses the diff and picks reviewers. A docs-only change skips the code reviewers.
2. **Reviewers** run in parallel with LangGraph's `Send`. Each one runs fixed rules, plus a language model if you connect one.
3. **Critic** checks every finding against the diff. The file, the line and the quoted code must all match, or the finding is dropped with a reason.
4. **Your decision** uses `interrupt()`. The run is saved in SQLite, so it can wait for days and survive a restart.
5. **Report** gives a verdict: approve, comment, or request changes.

## Run it

```bash
git clone https://github.com/Ranjith0731/review-graph && cd review-graph
docker build -t review-graph . && docker run -p 8000:8000 review-graph
```

Then open http://localhost:8000. No API key is needed.

Without Docker (Python 3.11+ and Node 22):

```bash
pip install -e ".[dev]"
(cd web && npm ci && npm run build)
uvicorn reviewgraph.api:app
```

From the terminal, or as a CI step that fails on serious findings:

```bash
git diff main | python -m reviewgraph
```

### Connect a model

```bash
pip install -e ".[llm]"
export REVIEWGRAPH_MODEL=anthropic:<model>   # or openai:<model>, google:<model>
export ANTHROPIC_API_KEY=...                 # or OPENAI_API_KEY, GOOGLE_API_KEY
```

If the model fails, the review carries on with the rules and says so.

## Evaluation

`python -m evals.run` scores the reviewers on 35 hand-labelled snippets, including look-alikes that should not be flagged.

| Reviewers | Precision | Recall |
|---|---|---|
| Rules only | 0.95 | 0.83 |

This set is small and was written alongside the rules, so treat it as a regression check, not proof of accuracy on real projects. The misses are left in on purpose: null access, division by zero, a race condition, and SQL built with `.format()`. These need reasoning about the code, which is the job of the model reviewers. I have not measured those yet.

## Design choices

- **Why a critic?** Models can invent line numbers. Checking the quoted code is cheap, needs no second model call, and gives a reason for every drop.
- **Why keep rules next to the model?** They are fast, free and predictable, and they still work when the model is down.
- **Why ask a person only for serious findings?** Asking every time trains people to click through.
- **Why SQLite?** One file is enough for one server. LangGraph has a Postgres checkpointer for more.

## Limits

- It reads only the changed lines, not the whole repository.
- The rules cover Python, Java and JavaScript or TypeScript best.
- There is no login. Do not put it on the public internet as it is.

## Tests

```bash
pytest -q
```

They cover diff parsing, the critic, pausing and resuming, a restart in the middle of a review, model failure and the API.

## License

MIT
