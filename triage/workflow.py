"""Bounded retrieval and drafting with source-controlled output."""
import json
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

ABSTAIN = "No supported response. Review this ticket manually."


class ModelUnavailable(Exception):
    pass


def select_passages(endpoint, question, candidates):
    passages = "\n".join(f"{index}: {passage['text']}" for index, passage in enumerate(candidates))
    schema = {
        "type": "object",
        "properties": {"passages": {"type": "array", "maxItems": 2, "items": {
            "type": "integer", "enum": list(range(len(candidates))),
        }}},
        "required": ["passages"],
        "additionalProperties": False,
    }
    request = Request(endpoint.rstrip("/") + "/v1/chat/completions",
                      headers={"Content-Type": "application/json"}, method="POST",
                      data=json.dumps({
                          "messages": [
                              {"role": "system", "content": "Choose up to two passage numbers that answer "
                               'the ticket. If none answer it, return an empty list. Output JSON like {"passages":[0]}.'},
                              {"role": "user", "content": f"Ticket: {json.dumps(question)}\n{passages}"},
                          ],
                          "temperature": 0, "seed": 41, "max_tokens": 96,
                          "response_format": {"type": "json_schema", "json_schema": {"schema": schema}},
                      }).encode())
    try:
        with urlopen(request, timeout=30) as response:
            output = json.load(response)
        ids = json.loads(output["choices"][0]["message"]["content"])["passages"]
    except (URLError, TimeoutError, OSError) as error:
        raise ModelUnavailable("Local model unavailable. The ticket is still open.") from error
    except (ValueError, KeyError, TypeError, IndexError):
        return []
    if (not isinstance(ids, list) or len(ids) > 2
            or any(type(index) is not int or not 0 <= index < len(candidates) for index in ids)):
        return []
    return list(dict.fromkeys(ids))


def draft(store, endpoint, question, select=select_passages):
    docs = store.search(question)
    candidates = [
        {"source": doc["slug"], "version": doc["version"], "title": doc["title"], "text": sentence}
        for doc in docs for sentence in re.split(r"(?<=\.)\s+", doc["body"])
    ]
    selected = [candidates[index] for index in select(endpoint, question, candidates)] if candidates else []
    return {"text": " ".join(passage["text"] for passage in selected) if selected else ABSTAIN,
            "citations": selected, "abstained": not selected}
