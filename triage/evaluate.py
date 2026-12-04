"""Repeatable synthetic benchmark and live, end-to-end verification."""
import json
from statistics import median
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .routing import keyword_route, suggest, train
from .store import Store
from .workflow import REVIEW, SEARCH, draft

QUESTIONS = (
    ("Which steps apply to a locked account and forgotten password?", "access-reset"),
    ("I lost my authenticator. How do I recover MFA access?", "access-mfa"),
    ("What should I do about an overheating laptop charger?", "device-power"),
    ("The display shows a black screen. What should the operator check?", "device-display"),
    ("How do I handle licensing before application installation?", "software-install"),
    ("An application crashes. What information should I record?", "software-crash"),
    ("Office wifi is unstable across multiple users. What next?", "network-wifi"),
    ("The remote VPN has a timeout. What should I check?", "network-vpn"),
    ("Can I use a personal card to pay for travel?", None),
    ("Please book a conference room tomorrow.", None),
    ("What is the cafeteria lunch menu?", None),
    ("Is there a new policy about annual leave?", None),
)
CHALLENGES = (
    ("My credentials keep getting rejected after changing teams.", "access"),
    ("Need approval to join the finance access group.", "access"),
    ("The sign-in keeps sending me back to verify my identity.", "access"),
    ("The monitor is dark even though the power light is on.", "device"),
    ("The battery drops to zero as soon as I unplug.", "device"),
    ("Laptop keys are physically stuck after a spill.", "device"),
    ("The editor closes whenever I open a document.", "software"),
    ("I need the approved installer for the diagram application.", "software"),
    ("The latest spreadsheet update rolls back.", "software"),
    ("Everyone at our site lost access to the internet.", "network"),
    ("The VPN times out but web browsing works.", "network"),
    ("WiFi is slow in the meeting room.", "network"),
)


def benchmark(store, endpoint):
    model, report = train()
    challenges = []
    for question, expected in CHALLENGES:
        predicted, score = suggest(model, {"text": question, "channel": "portal", "site": "central"})
        challenges.append({"text": question, "expected": expected, "model": predicted,
                           "keyword": keyword_route(question), "confidence": round(score, 3)})
    report["routing_challenges"] = challenges
    results = []
    for question, expected in QUESTIONS:
        found = store.search(question)
        start = perf_counter()
        answer = draft(store, endpoint, question)
        citations = answer["citations"]
        supported = {item["source"] for item in citations}
        if any(not any(doc["slug"] == item["source"] and doc["version"] == item["version"]
                       and item["text"] in doc["body"] for doc in found) for item in citations):
            raise AssertionError("A citation does not match retrieved evidence")
        results.append({"question": question, "expected": expected,
                        "retrieved": [item["slug"] for item in found], "search_first": found[0]["slug"] if found else None,
                        "cited": sorted(supported), "abstained": answer["abstained"], "action": answer["action"],
                        "seconds": round(perf_counter() - start, 3)})
    answerable = [row for row in results if row["expected"]]
    unsupported = [row for row in results if not row["expected"]]
    report["runbooks"] = {
        "answerable": len(answerable),
        "search_hit_at_3": sum(row["expected"] in row["retrieved"] for row in answerable),
        "search_first_source_correct": sum(row["expected"] == row["search_first"] for row in answerable),
        "draft_only_expected_source": sum(row["cited"] == [row["expected"]] for row in answerable),
        "unsupported": len(unsupported),
        "unsupported_abstained": sum(row["abstained"] for row in unsupported),
        "answerable_search_selected": sum(row["action"] == SEARCH for row in answerable),
        "unsupported_review_selected": sum(row["action"] == REVIEW for row in unsupported),
        "median_answerable_seconds": median(row["seconds"] for row in answerable),
        "cases": results,
    }
    return report


def smoke(endpoint, operator, reviewer, store):
    def request(path, status=200, token=operator, body=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = Request(endpoint + path, data=json.dumps(body).encode() if body is not None else None,
                      headers=headers)
        try:
            response = urlopen(req, timeout=40)
        except HTTPError as error:
            response = error
        with response:
            if response.status != status:
                raise AssertionError(f"{path}: expected HTTP {status}, got {response.status}: {response.read()!r}")
            content = response.read()
            return json.loads(content) if response.headers.get_content_type() == "application/json" else content

    assert b"Service Request Triage" in request("/")
    assert b"requestCard" in request("/static/app.js")
    request("/api/tickets", 401, token="")
    assert request("/api/session", token=reviewer)["role"] == "reviewer"
    ticket = request("/api/tickets", 201, body={"text": "Office wifi drops connection repeatedly."})
    assert request("/api/summary")[0]["tickets"] == 1
    base = f"/api/tickets/{ticket['id']}"
    choice = {"decision": "approved", "queue": "network"}
    request(base + "/decision", 409, token=reviewer, body=choice)
    proposed = request(base + "/draft", body={})
    assert proposed["state"] == "review" and proposed["queue"] is None
    assert proposed["draft"]["action"] == SEARCH
    assert any(citation["source"] == "network-wifi" for citation in proposed["draft"]["citations"])
    request(base + "/decision", 403, body=choice)
    approved = request(base + "/decision", token=reviewer, body=choice)
    assert approved["state"] == "approved" and approved["queue"] == "network"
    request(base + "/decision", 409, token=reviewer, body=choice)
    assert request("/api/summary")[0]["decisions"] == 1
    assert Store(store.path).get(ticket["id"])["state"] == "approved"
    with store.connect() as db:
        events = db.execute("SELECT action, actor_role FROM ticket_events ORDER BY id").fetchall()
    assert [tuple(row) for row in events] == [("created", "operator"), ("drafted", "operator"),
                                            ("approved", "reviewer")]

    unsupported = request("/api/tickets", 201, body={"text": "Can you book me a conference room?"})
    base = f"/api/tickets/{unsupported['id']}"
    manual = request(base + "/draft", body={})
    assert manual["draft"]["action"] == REVIEW
    assert manual["draft"]["abstained"] and manual["draft"]["citations"] == []
    assert request(base + "/decision", token=reviewer, body={"decision": "rejected"})["state"] == "rejected"

    redacted = request("/api/tickets", 201, body={
        "text": "Office wifi drops connection. Contact synthetic@example.test. Token: synthetic-key",
    })
    assert "synthetic@example.test" not in redacted["text"] and "synthetic-key" not in redacted["text"]
