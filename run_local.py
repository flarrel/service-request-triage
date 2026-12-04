"""Launch both local services, or run the product checks in an isolated database."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT.parent / "runtime"
APP_URL = "http://127.0.0.1:8080"
MODEL_URL = "http://127.0.0.1:8081"


def wait_ready(process, endpoint):
    deadline = monotonic() + 45
    while monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Local service exited ({process.returncode}).")
        try:
            with urlopen(endpoint + "/health", timeout=1):
                return
        except (URLError, TimeoutError):
            sleep(0.25)
    raise RuntimeError(f"Local service did not become ready at {endpoint}.")


def run(database, verify):
    env = os.environ.copy()
    env.update(TRIAGE_DB=str(database), TRIAGE_MODEL_URL=MODEL_URL,
               TRIAGE_OPERATOR_TOKEN=env.get("TRIAGE_OPERATOR_TOKEN") or token_urlsafe(24),
               TRIAGE_REVIEWER_TOKEN=env.get("TRIAGE_REVIEWER_TOKEN") or token_urlsafe(24))
    commands = [
        [str(RUNTIME / "llama/llama-server"), "--model", str(RUNTIME / "qwen2.5-0.5b-instruct-q4_k_m.gguf"),
         "--host", "127.0.0.1", "--port", "8081", "--n-gpu-layers", "0", "--ctx-size", "2048",
         "--timeout", "30", "--log-verbosity", "1"],
        [sys.executable, "-m", "uvicorn", "triage.app:create_app", "--factory", "--host", "127.0.0.1",
         "--port", "8080", "--no-access-log"],
    ]
    processes = []
    try:
        for command, url in zip(commands, (MODEL_URL, APP_URL)):
            process = subprocess.Popen(command, env=env, cwd=ROOT)
            processes.append(process)
            wait_ready(process, url)
        if verify:
            from triage.evaluate import benchmark, smoke
            from triage.store import Store
            store = Store(database)
            report = benchmark(store, MODEL_URL)
            output = RUNTIME / "evaluation.json"
            output.write_text(json.dumps(report, indent=2) + "\n")
            smoke(APP_URL, env["TRIAGE_OPERATOR_TOKEN"], env["TRIAGE_REVIEWER_TOKEN"], store)
            print(f"Smoke checks passed. Evaluation written to {output}", flush=True)
        else:
            print(f"Dashboard: {APP_URL}\nOperator token: {env['TRIAGE_OPERATOR_TOKEN']}\n"
                  f"Reviewer token: {env['TRIAGE_REVIEWER_TOKEN']}", flush=True)
            while all(process.poll() is None for process in processes):
                sleep(0.5)
            raise RuntimeError("A local service stopped.")
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true", help="Run evaluation and smoke checks, then exit.")
    options = parser.parse_args()
    try:
        if options.verify:
            with TemporaryDirectory(prefix="verify-", dir=RUNTIME) as scratch:
                run(Path(scratch) / "triage.sqlite", verify=True)
        else:
            run(RUNTIME / "triage.sqlite", verify=False)
    except KeyboardInterrupt:
        pass
