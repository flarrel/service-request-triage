# Service Request Triage

A local service desk application for routing incoming IT requests and reviewing runbook-backed replies. Operators submit requests and prepare drafts. Reviewers approve or reject a draft and choose the assigned queue. The dashboard shows current queue activity.

## Run locally

The setup script uses Python 3.12 and supports Apple Silicon macOS. Allow about 550 MB for downloads. Model weights, the environment, the SQLite database, and generated evaluation results live beside this checkout in the project folder.

```sh
./setup_local.sh
../.venv/bin/python run_local.py
```

Open [the dashboard](http://127.0.0.1:8080) and enter the operator or reviewer token printed by the launcher. Tokens rotate on restart unless you supply distinct `TRIAGE_OPERATOR_TOKEN` and `TRIAGE_REVIEWER_TOKEN` values. The [API contract](http://127.0.0.1:8080/docs) is available while the app is running. Stop the services with Ctrl-C.

For another platform, install the pinned Python dependencies into a sibling `.venv`, obtain a compatible llama.cpp server, and put it under `../runtime/llama/` along with its runtime libraries. Place the GGUF file under `../runtime/` with the filename listed in the setup script. The pinned distribution was verified on Apple Silicon macOS. [llama.cpp runtime](https://github.com/ggml-org/llama.cpp/releases/tag/b12977) · [Model weights](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF)

## Walk through a request

1. Connect as an operator. Submit “Office wifi drops connection repeatedly.”
2. Open **Draft response**. Check the response against the runbook source and version shown on the card.
3. Disconnect and reconnect as a reviewer. Choose **network** and approve. Check the assignment and decision count in **Queue activity**.
4. Submit “Can you book me a conference room?” and request a draft. Confirm that the app directs the operator to manual review.

## Verify

```sh
../.venv/bin/python run_local.py --verify
```

Run verification while the demo is stopped. It launches the app and model over loopback and uses a disposable SQLite database. It checks intake, citations, redaction, role permissions, approval, rejection, and saved state. Detailed synthetic benchmark results are written to `../runtime/evaluation.json`. See [method, results, and limitations](docs/evaluation.md).

## How it works

- **Intake and routing.** FastAPI validates the request. A redactor removes email addresses, phone-like numbers, and common credential fields before storing or processing the description. A trained classifier suggests a queue using text and request metadata. Low-confidence suggestions go to manual triage.
- **Drafting.** The local language model chooses between a read-only runbook search and manual review. If it chooses search, SQLite retrieves up to three versioned runbooks and the model selects up to two passages. The service constructs a draft from the selected source text and attaches its provenance, or abstains when no validated selection is available.
- **Review.** A SQLite transaction applies the reviewer’s decision and records only the ticket ID, action, role, and timestamp in the event record. The model and operator cannot assign the final queue.

The tickets and runbooks are fictional. The loopback service uses two shared role tokens and a small redaction rule set for a local demo. Real service desk use would require identity integration, stronger redaction and retention controls, and evaluation against representative tickets and governed runbooks.
