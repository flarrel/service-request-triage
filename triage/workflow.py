"""Model-directed lookup and drafting with source-controlled output."""
import json
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

ABSTAIN = "No supported response. Review this ticket manually."
SEARCH = "search_runbooks"
REVIEW = "manual_review"


class ModelUnavailable(Exception):
    pass


def model_json(endpoint, system, content, properties):
    schema = {
        "type": "object", "properties": properties,
        "required": list(properties), "additionalProperties": False,
    }
    request = Request(endpoint.rstrip("/") + "/v1/chat/completions",
                      headers={"Content-Type": "application/json"}, method="POST",
                      data=json.dumps({
                          "messages": [{"role": "system", "content": system},
                                       {"role": "user", "content": content}],
                          "temperature": 0, "seed": 41, "max_tokens": 96,
                          "response_format": {"type": "json_schema", "json_schema": {"schema": schema}},
                      }).encode())
    try:
        with urlopen(request, timeout=30) as response:
            output = json.load(response)
        result = json.loads(output["choices"][0]["message"]["content"])
    except (URLError, TimeoutError, OSError) as error:
        raise ModelUnavailable("Local model unavailable. The ticket is still open.") from error
    except (ValueError, KeyError, TypeError, IndexError):
        return {}
    return result if isinstance(result, dict) else {}


def choose_action(endpoint, question):
    result = model_json(
        endpoint,
        'You classify tickets. Category 0 is out of scope: book a room, lunch, travel, annual leave. '
        'Category 1 is IT support: login, charger, software, wifi. Return the category number as JSON {"choice":0}.',
        f"Ticket: {json.dumps(question)}",
        {"choice": {"type": "integer", "enum": [0, 1]}},
    )
    choice = result.get("choice")
    return SEARCH if type(choice) is int and choice == 1 else REVIEW


def select_passages(endpoint, question, candidates):
    passages = "\n".join(f"{index}: {passage['text']}" for index, passage in enumerate(candidates))
    result = model_json(
        endpoint,
        "Choose up to two passage numbers that answer the ticket. If none answer it, return an empty list. "
        'Output JSON like {"passages":[0]}.',
        f"Ticket: {json.dumps(question)}\n{passages}",
        {"passages": {"type": "array", "maxItems": 2, "items": {
            "type": "integer", "enum": list(range(len(candidates))),
        }}},
    )
    ids = result.get("passages")
    if (not isinstance(ids, list) or len(ids) > 2
            or any(type(index) is not int or not 0 <= index < len(candidates) for index in ids)):
        return []
    return list(dict.fromkeys(ids))


def draft(store, endpoint, question):
    # The only model-controlled tool is a read-only lookup using the sanitized ticket.
    action = choose_action(endpoint, question)
    docs = store.search(question) if action == SEARCH else []
    candidates = [
        {"source": doc["slug"], "version": doc["version"], "title": doc["title"], "text": sentence}
        for doc in docs for sentence in re.split(r"(?<=\.)\s+", doc["body"])
    ]
    selected = [candidates[index] for index in select_passages(endpoint, question, candidates)] if candidates else []
    return {"text": " ".join(passage["text"] for passage in selected) if selected else ABSTAIN,
            "citations": selected, "abstained": not selected, "action": action}
