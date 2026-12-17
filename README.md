# CloudEagle Integration Builder: working prototype (DEMO mode)

Python 3.11+ required. No Node, no build step.

## Run locally (2 minutes)
    python -m venv .venv
    # Windows: .venv\Scripts\activate      Mac/Linux: source .venv/bin/activate
    pip install -r requirements.txt
    cd backend
    uvicorn app:app --port 8000
Open http://localhost:8000 and follow the 8 steps on the left.
Note: the sandbox uses Linux/macOS features (resource limits). On Windows use WSL2 or Docker.

## Run with Docker
    docker build -t integration-builder .
    docker run -p 8000:8000 integration-builder

## Run the tests (18 automated tests)
    pytest tests -q

## Optional switches
- `ANTHROPIC_API_KEY` (and optional `ANTHROPIC_MODEL`): enables LIVE AI analysis of docs other than Calendly. NOT tested by the author.
- The Live smoke test box (step 6) runs the generated code against the REAL Calendly API with YOUR token, read-only. NOT tested by the author (no network in the build environment).

## What is real and what is simulated
| Feature | Status |
|---|---|
| Spec for Calendly | Real, curated by hand from official docs (demo mode), every item has a source link |
| Docs URL fetch (SSRF-safe) | Real code; needs internet; tested only for blocking rules |
| Code generation | Real, deterministic spec-driven templates (NOT an LLM call in this prototype) |
| Static checks | Real (AST scan) |
| Tests and sandbox run | Real execution of the generated code, but against a MOCK Calendly API in a process-level sandbox |
| LLM spec extraction (non-Calendly) | Code written, untested |
| Live Calendly smoke test | Code written, untested |
| Approval, deployment, rollback, run history | SIMULATED |

## Deploying to a public URL (Render example)
1. Push this folder to a GitHub repo.
2. Render.com > New > Web Service > connect the repo > Runtime: Docker.
3. Deploy. Open the URL it gives you.
Do not expose a public instance without authentication: it accepts API tokens in the live smoke test. For an interview, run it locally or deploy privately.
