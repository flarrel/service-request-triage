"""Local API and operator dashboard."""
import json
import os
from pathlib import Path
from secrets import compare_digest
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .routing import suggest, train
from .store import StateConflict, Store, redact
from .workflow import ModelUnavailable, draft

Queue = Literal["access", "device", "software", "network"]
WEB = Path(__file__).with_name("web")


class Intake(BaseModel):
    text: str = Field(min_length=5, max_length=1200)
    channel: Literal["portal", "email", "phone"] = "portal"
    site: Literal["central", "east", "remote"] = "central"


class Decision(BaseModel):
    decision: Literal["approved", "rejected"]
    queue: Queue | None = None


def create_app():
    operator = os.environ["TRIAGE_OPERATOR_TOKEN"]
    reviewer = os.environ["TRIAGE_REVIEWER_TOKEN"]
    if not operator or not reviewer or operator == reviewer:
        raise ValueError("Set two distinct, nonempty access tokens.")
    endpoint = os.getenv("TRIAGE_MODEL_URL", "http://127.0.0.1:8081")
    url = urlsplit(endpoint)
    if url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"} or url.username:
        raise ValueError("The model endpoint must be a local HTTP URL.")
    store = Store(os.getenv("TRIAGE_DB", "../runtime/triage.sqlite"))
    router, _ = train()
    app = FastAPI(title="Service Request Triage")
    app.mount("/static", StaticFiles(directory=WEB), name="static")

    def authorize(authorization: Annotated[str, Header()] = ""):
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer":
            if compare_digest(token.encode(), reviewer.encode()):
                return "reviewer"
            if compare_digest(token.encode(), operator.encode()):
                return "operator"
        raise HTTPException(401, "Enter a valid local access token.")

    def ticket(ticket_id):
        row = store.get(ticket_id)
        if row is None:
            raise HTTPException(404, "Ticket not found.")
        return row

    def output(row):
        return {**row, "draft": json.loads(row["draft"]) if row["draft"] else None}

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(WEB / "index.html")

    @app.get("/health")
    def health():
        return {"status": "ready"}

    @app.get("/api/session")
    def session(role: str = Depends(authorize)):
        return {"role": role}

    @app.get("/api/tickets", dependencies=[Depends(authorize)])
    def list_tickets():
        return [output(row) for row in store.list()]

    @app.get("/api/summary", dependencies=[Depends(authorize)])
    def summary():
        return store.summary()

    @app.get("/api/tickets/{ticket_id}", dependencies=[Depends(authorize)])
    def get_ticket(ticket_id: int):
        return output(ticket(ticket_id))

    @app.post("/api/tickets", status_code=201)
    def create_ticket(intake: Intake, role: str = Depends(authorize)):
        row = intake.model_dump()
        row["text"] = redact(row["text"])
        if len(row["text"]) < 5:
            raise HTTPException(422, "Enter a ticket description with at least five characters.")
        queue, confidence = suggest(router, row)
        return output(store.create(row, queue, confidence, role))

    @app.post("/api/tickets/{ticket_id}/draft")
    def create_draft(ticket_id: int, role: str = Depends(authorize)):
        row = ticket(ticket_id)
        if row["state"] != "open":
            raise HTTPException(409, "Only open tickets can be drafted.")
        try:
            proposed = draft(store, endpoint, row["text"])
            return output(store.save_draft(ticket_id, json.dumps(proposed), role))
        except StateConflict as error:
            raise HTTPException(409, str(error)) from error
        except ModelUnavailable as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/api/tickets/{ticket_id}/decision")
    def decide(ticket_id: int, body: Decision, role: str = Depends(authorize)):
        if role != "reviewer":
            raise HTTPException(403, "A reviewer must decide the ticket.")
        ticket(ticket_id)
        if (body.decision == "approved") != (body.queue is not None):
            raise HTTPException(422, "Provide a queue only when approving.")
        try:
            return output(store.decide(ticket_id, body.decision, body.queue, role))
        except StateConflict as error:
            raise HTTPException(409, str(error)) from error

    return app
