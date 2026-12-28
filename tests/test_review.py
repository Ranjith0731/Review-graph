import pytest
from fastapi.testclient import TestClient

from evals.run import to_diff
from reviewgraph.api import app, get_service
from reviewgraph.critic import verify
from reviewgraph.diff import parse_diff
from reviewgraph.service import NotWaiting, ReviewService

RISKY = to_diff("pay.py", 'API_KEY = "sk-demo-123456789"\nrequests.get(url)')


def finding(**changes):
    base = {"rule": "bug", "agent": "reliability", "severity": "high", "path": "a.py", "line": 1,
            "evidence": "x = 1", "title": "t", "fix": "f", "source": "llm"}
    return {**base, **changes}


@pytest.fixture
def service(tmp_path):
    return ReviewService(str(tmp_path / "r.db"))


def test_diff_line_numbers_skip_removed_lines():
    diff = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -5,3 +5,3 @@\n keep\n-old\n+new\n keep\n+last\n"
    assert parse_diff(diff)[0]["added"] == [{"line": 6, "text": "new"}, {"line": 8, "text": "last"}]


def test_diff_keeps_added_lines_that_look_like_headers():
    diff = "diff --git a/a.sql b/a.sql\n--- a/a.sql\n+++ b/a.sql\n@@ -1 +1,2 @@\n x\n+++ counter\n"
    assert parse_diff(diff)[0]["added"] == [{"line": 2, "text": "++ counter"}]


def test_deleted_files_are_ignored():
    assert parse_diff("diff --git a/a.py b/a.py\n--- a/a.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n") == []


@pytest.mark.parametrize(("changes", "reason"), [
    ({"path": "other.py"}, "file is not in this diff"),
    ({"line": 99}, "line was not changed in this diff"),
    ({"evidence": "y = 2"}, "quoted code does not match the line"),
    ({"evidence": ""}, "quoted code does not match the line"),
])
def test_critic_drops_ungrounded_findings(changes, reason):
    kept, dropped = verify([finding(**changes)], parse_diff(to_diff("a.py", "x = 1")))
    assert kept == [] and dropped[0]["reason"] == reason


def test_critic_removes_duplicates():
    kept, dropped = verify([finding(), finding()], parse_diff(to_diff("a.py", "x = 1")))
    assert len(kept) == 1 and dropped[0]["reason"] == "duplicate"


def test_serious_finding_waits_then_requests_changes(service):
    review = service.start(RISKY)
    assert review["status"] == "waiting" and review["report"] is None
    done = service.decide(review["id"], [])
    assert done["status"] == "done" and done["report"]["verdict"] == "request_changes"


def test_dismissing_every_blocker_downgrades_to_comment(service):
    review = service.start(RISKY)
    blockers = [f["id"] for f in review["findings"] if f["severity"] in ("high", "critical")]
    done = service.decide(review["id"], blockers + ["F999"], "demo key")
    assert done["report"]["verdict"] == "comment"
    assert done["decision"] == {"dismissed": blockers, "note": "demo key"}


def test_waiting_review_survives_a_restart(tmp_path):
    path = str(tmp_path / "r.db")
    first = ReviewService(path)
    review_id = first.start(RISKY)["id"]
    first.connection.close()
    assert ReviewService(path).decide(review_id, [])["status"] == "done"


def test_review_cannot_be_decided_twice(service):
    review_id = service.start(RISKY)["id"]
    service.decide(review_id, [])
    with pytest.raises(NotWaiting):
        service.decide(review_id, [])


@pytest.mark.parametrize("diff", ["", "not a diff", to_diff("a.py", "x = 1")])
def test_nothing_to_report_is_approved(service, diff):
    review = service.start(diff)
    assert review["status"] == "done" and review["report"]["verdict"] == "approve"


def test_model_findings_go_through_the_critic(tmp_path):
    def model(agent, files):
        if agent != "reliability":
            return []
        return [finding(evidence="x = 1"), finding(line=42, evidence="made up")]

    review = ReviewService(str(tmp_path / "r.db"), model).start(to_diff("a.py", "x = 1"))
    assert [f["source"] for f in review["findings"]] == ["llm"]
    assert [d["reason"] for d in review["dropped"]] == ["line was not changed in this diff"]


def test_model_outage_keeps_rule_findings(tmp_path):
    def model(agent, files):
        raise TimeoutError

    review = ReviewService(str(tmp_path / "r.db"), model).start(RISKY)
    assert {f["rule"] for f in review["findings"]} == {"hardcoded-secret", "missing-timeout"}
    assert any("model failed (TimeoutError)" in t["detail"] for t in review["trace"])


def test_api_flow(service):
    app.dependency_overrides[get_service] = lambda: service
    client = TestClient(app)
    created = client.post("/api/reviews", json={"diff": RISKY})
    url = f"/api/reviews/{created.json()['id']}"
    assert created.status_code == 201 and client.get(url).json()["status"] == "waiting"
    assert client.post(url + "/decision", json={"dismissed": []}).status_code == 200
    assert client.post(url + "/decision", json={"dismissed": []}).status_code == 409
    assert client.get("/api/reviews/nope").status_code == 404
    assert client.post("/api/reviews", json={"diff": ""}).status_code == 422
    app.dependency_overrides.clear()
