"""The workflow: plan, review in parallel, verify, ask a person if needed, report."""

import operator
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from .critic import verify
from .diff import ChangedFile, parse_diff
from .llm import Reviewer
from .rules import run_rules

BLOCKING = ("high", "critical")


class State(TypedDict, total=False):
    diff: str
    files: list[ChangedFile]
    agents: list[str]
    raw: Annotated[list[dict], operator.add]
    findings: list[dict]
    dropped: list[dict]
    decision: dict
    report: dict
    trace: Annotated[list[dict], operator.add]


class ReviewTask(TypedDict):
    agent: str
    files: list[ChangedFile]


def _trace(node: str, started: float, detail: str) -> list[dict]:
    return [{"node": node, "ms": round((time.perf_counter() - started) * 1000, 1), "detail": detail}]


def plan(state: State) -> dict:
    """Pick reviewers from what actually changed."""
    started = time.perf_counter()
    files = [f for f in parse_diff(state["diff"]) if f["added"]]
    code = [f for f in files if f["lang"] != "other"]
    agents = ["security"] if files else []
    if code:
        agents += ["reliability", "performance"]
    if any(not f["is_test"] for f in code):
        agents.append("testing")
    detail = f"files: {len(files)}, reviewers: {len(agents)}"
    return {"files": files, "agents": agents, "trace": _trace("plan", started, detail)}


def dispatch(state: State):
    if not state["agents"]:
        return "critic"
    return [Send("review", {"agent": a, "files": state["files"]}) for a in state["agents"]]


def make_review(llm: Reviewer | None):
    def review(task: ReviewTask) -> dict:
        started = time.perf_counter()
        agent, files = task["agent"], task["files"]
        raw = run_rules(agent, files)
        detail = f"{len(raw)} from rules"
        if llm:
            try:
                extra = llm(agent, files)
                raw += extra
                detail += f", {len(extra)} from the model"
            except Exception as error:  # a model outage must not lose the rule findings
                detail += f", model failed ({type(error).__name__})"
        return {"raw": raw, "trace": _trace(agent, started, detail)}

    return review


def critic(state: State) -> dict:
    started = time.perf_counter()
    kept, dropped = verify(state.get("raw", []), state["files"])
    return {"findings": kept, "dropped": dropped,
            "trace": _trace("critic", started, f"kept {len(kept)}, dropped {len(dropped)}")}


def needs_person(state: State) -> str:
    return "human" if any(f["severity"] in BLOCKING for f in state["findings"]) else "report"


def human(state: State) -> dict:
    """Pause here. The checkpoint keeps the run alive until someone answers."""
    answer = interrupt({"question": "Serious findings need a decision.",
                        "blocking": [f["id"] for f in state["findings"] if f["severity"] in BLOCKING]})
    known = {f["id"] for f in state["findings"]}
    decision = {"dismissed": sorted(set(answer.get("dismissed", [])) & known), "note": answer.get("note", "")}
    return {"decision": decision,
            "trace": [{"node": "human", "ms": None, "detail": f"dismissed {len(decision['dismissed'])}"}]}


def report(state: State) -> dict:
    started = time.perf_counter()
    decision = state.get("decision", {"dismissed": [], "note": ""})
    active = [f for f in state["findings"] if f["id"] not in decision["dismissed"]]
    blocking = [f for f in active if f["severity"] in BLOCKING]
    verdict = "request_changes" if blocking else "comment" if active else "approve"
    result = {"verdict": verdict, "active": [f["id"] for f in active], "note": decision["note"]}
    return {"report": result, "trace": _trace("report", started, verdict)}


def build_graph(checkpointer, llm: Reviewer | None = None):
    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("review", make_review(llm))
    graph.add_node("critic", critic)
    graph.add_node("human", human)
    graph.add_node("report", report)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch, ["review", "critic"])
    graph.add_edge("review", "critic")
    graph.add_conditional_edges("critic", needs_person, ["human", "report"])
    graph.add_edge("human", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
