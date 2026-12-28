"""Start, resume and read reviews. The API and the CLI both use this."""

import sqlite3
import uuid

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from .graph import build_graph
from .llm import Reviewer, load_reviewer


class NotFound(LookupError):
    pass


class NotWaiting(RuntimeError):
    pass


class ReviewService:
    def __init__(self, db_path: str = "reviews.db", llm: Reviewer | None = None):
        self.connection = sqlite3.connect(db_path, check_same_thread=False)
        self.graph = build_graph(SqliteSaver(self.connection), llm)

    @classmethod
    def from_env(cls, db_path: str = "reviews.db") -> "ReviewService":
        return cls(db_path, load_reviewer())

    def start(self, diff: str) -> dict:
        review_id = uuid.uuid4().hex[:12]
        self.graph.invoke({"diff": diff}, self._config(review_id))
        return self.get(review_id)

    def decide(self, review_id: str, dismissed: list[str], note: str = "") -> dict:
        if self.get(review_id)["status"] != "waiting":
            raise NotWaiting(review_id)
        self.graph.invoke(Command(resume={"dismissed": dismissed, "note": note}), self._config(review_id))
        return self.get(review_id)

    def get(self, review_id: str) -> dict:
        snapshot = self.graph.get_state(self._config(review_id))
        if not snapshot.values:
            raise NotFound(review_id)
        values = snapshot.values
        return {
            "id": review_id,
            "status": "waiting" if snapshot.next else "done",
            "agents": values.get("agents", []),
            "findings": values.get("findings", []),
            "dropped": values.get("dropped", []),
            "decision": values.get("decision"),
            "report": values.get("report"),
            "trace": values.get("trace", []),
        }

    @staticmethod
    def _config(review_id: str) -> dict:
        return {"configurable": {"thread_id": review_id}}
