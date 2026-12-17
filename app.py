import os, re, time, uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import checks, fetcher, generator, llm, sandbox
from mock_server import Mock
from spec_calendly import SPEC

app = FastAPI(title="CloudEagle Integration Builder (prototype)")
DB = {}
FRONT = Path(__file__).resolve().parent.parent / "frontend"
LIVE_HOSTS = ["api.calendly.com"]

class NewIntegration(BaseModel):
    name: str = "Calendly"
    docs_url: str
class Select(BaseModel):
    endpoints: list[str]
class Gen(BaseModel):
    inject_defect: bool = False
class Approve(BaseModel):
    approver: str
class Smoke(BaseModel):
    token: str

def get(i):
    if i not in DB: raise HTTPException(404, "Unknown integration")
    return DB[i]

def audit(it, msg): it["audit"].append({"t": time.strftime("%H:%M:%S"), "event": msg})

@app.get("/api/info")
def info():
    return {"mode": "DEMO", "llm_configured": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "notes": ["Calendly data in tests is MOCK data", "Production deployment is SIMULATED", "Sandbox is process-level (prototype)"]}

@app.post("/api/integrations")
def create(b: NewIntegration):
    it = {"id": uuid.uuid4().hex[:8], "name": b.name, "docs_url": b.docs_url, "status": "Draft", "audit": [], "versions": [], "runs": []}
    try:
        f = fetcher.fetch(b.docs_url)
        it["fetch"] = {k: f[k] for k in ("url", "status", "bytes", "title")} | {"ok": True}
    except Exception as e:
        f = None; it["fetch"] = {"ok": False, "error": str(e)}
    host = re.sub(r"^https?://", "", b.docs_url).split("/")[0]
    if host == "developer.calendly.com":
        it["spec"] = SPEC; it["analysis_source"] = "Curated spec verified manually against the official Calendly docs (demo mode)"
    elif f and os.environ.get("ANTHROPIC_API_KEY"):
        try:
            it["spec"] = llm.analyze(f["text"], b.docs_url); it["analysis_source"] = "Live AI analysis (" + it["spec"]["source"] + ")"
        except Exception as e:
            raise HTTPException(502, "AI analysis failed: %s" % e)
    else:
        raise HTTPException(422, "Demo mode analyses the Calendly docs only. For other APIs set ANTHROPIC_API_KEY and allow outbound HTTPS. " + (it["fetch"].get("error") or ""))
    audit(it, "Created from " + b.docs_url)
    DB[it["id"]] = it
    return it

@app.get("/api/integrations/{i}")
def read(i: str): return get(i)

@app.post("/api/integrations/{i}/select")
def select(i: str, b: Select):
    it = get(i); eps = {e["id"]: e for e in it["spec"]["endpoints"]}
    bad = [e for e in b.endpoints if e not in eps or eps[e]["method"] != "GET"]
    if bad: raise HTTPException(422, "Not allowed in read-only mode: " + ", ".join(bad))
    if not b.endpoints: raise HTTPException(422, "Select at least one endpoint.")
    it["selected"] = b.endpoints; audit(it, "Spec approved: " + ", ".join(b.endpoints)); return it

@app.post("/api/integrations/{i}/generate")
def generate(i: str, b: Gen):
    it = get(i)
    if "selected" not in it: raise HTTPException(409, "Approve the spec first.")
    files = generator.generate(it["spec"], it["selected"], b.inject_defect)
    v = {"n": len(it["versions"]) + 1, "files": files, "static": checks.scan(files), "tests": None, "sandbox": None, "defect_injected": b.inject_defect}
    it["versions"].append(v); it["status"] = "Sandbox"; audit(it, "Generated version %d (static checks %s)" % (v["n"], "passed" if all(c["passed"] for c in v["static"]) else "FAILED")); return v

def cur(it):
    if not it["versions"]: raise HTTPException(409, "Generate code first.")
    return it["versions"][-1]

@app.post("/api/integrations/{i}/test")
def test(i: str):
    it = get(i); v = cur(it)
    if not all(c["passed"] for c in v["static"]): raise HTTPException(409, "Static checks failed; tests will not run.")
    m = Mock()
    try:
        r = sandbox.run(v["files"], ["test_integration.py", "-v"], {"CALENDLY_BASE_URL": m.url, "CALENDLY_TOKEN": "mock-token"}, ["127.0.0.1"])
    finally:
        m.stop()
    rows = sandbox.parse_tests(r["stderr"])
    for t in rows: t["suggested_fix"] = "" if t["passed"] else generator.FIXES.get(t["name"], "Review the failure and regenerate with feedback.")
    v["tests"] = {"rows": rows, "all_passed": bool(rows) and all(t["passed"] for t in rows), "environment": "MOCK API in process sandbox"}
    audit(it, "Mock tests: %d/%d passed" % (sum(t["passed"] for t in rows), len(rows))); return v["tests"]

@app.post("/api/integrations/{i}/sandbox-run")
def sandbox_run(i: str):
    it = get(i); v = cur(it)
    m = Mock()
    try:
        r = sandbox.run(v["files"], ["collect.py"], {"CALENDLY_BASE_URL": m.url, "CALENDLY_TOKEN": "mock-token"}, ["127.0.0.1"])
    finally:
        m.stop()
    line = next((l for l in r["stdout"].splitlines() if l.startswith("RESULT ")), "")
    v["sandbox"] = {"ok": r["code"] == 0 and bool(line), "log": r["stdout"][-1500:], "error": r["stderr"][-500:], "result": line[7:], "environment": "MOCK API in process sandbox"}
    audit(it, "Sandbox run " + ("ok" if v["sandbox"]["ok"] else "failed")); return v["sandbox"]

@app.post("/api/integrations/{i}/live-smoke")
def live_smoke(i: str, b: Smoke):
    """Optional: read-only run against the REAL Calendly API using the user's own token. Token is passed via env, never stored or logged. Not exercised in the build environment."""
    it = get(i); v = cur(it)
    r = sandbox.run(v["files"], ["collect.py"], {"CALENDLY_TOKEN": b.token}, LIVE_HOSTS, timeout=90)
    out = (r["stdout"] + r["stderr"]).replace(b.token, "***")
    line = next((l for l in out.splitlines() if l.startswith("RESULT ")), "")
    audit(it, "Live read-only smoke test " + ("ok" if line else "failed"))
    return {"ok": bool(line), "result": line[7:], "log": out[-1500:], "environment": "REAL Calendly API (read-only)"}

@app.post("/api/integrations/{i}/approve")
def approve(i: str, b: Approve):
    it = get(i); v = cur(it)
    why = []
    if not all(c["passed"] for c in v["static"]): why.append("static checks")
    if not (v["tests"] and v["tests"]["all_passed"]): why.append("tests")
    if not (v["sandbox"] and v["sandbox"]["ok"]): why.append("sandbox run")
    if why: raise HTTPException(409, "Cannot approve: " + ", ".join(why) + " not passed.")
    if not b.approver.strip(): raise HTTPException(422, "Approver name required.")
    v["approved_by"] = b.approver.strip(); audit(it, "Approved v%d by %s" % (v["n"], b.approver.strip()))
    # SIMULATED staged deployment
    it["deploy"] = {"simulated": True, "stages": [{"stage": "Canary sync (low volume)", "result": "ok (simulated)"}, {"stage": "Health gate", "result": "error rate 0% (simulated)"}, {"stage": "Full schedule every 6 h", "result": "active (simulated)"}], "version": v["n"]}
    it["status"] = "Live (simulated)"; audit(it, "Deployed v%d (SIMULATED)" % v["n"]); return it

@app.post("/api/integrations/{i}/rollback")
def rollback(i: str):
    it = get(i); prev = [v for v in it["versions"][:-1] if v.get("approved_by")]
    if not prev: it["status"] = "Paused (no earlier approved version)"; it["deploy"] = None; audit(it, "Rolled back: paused, no earlier approved version"); return it
    it["deploy"] = {"simulated": True, "stages": [{"stage": "Rollback", "result": "restored v%d (simulated)" % prev[-1]["n"]}], "version": prev[-1]["n"]}
    audit(it, "Rolled back to v%d (SIMULATED)" % prev[-1]["n"]); return it

app.mount("/", StaticFiles(directory=FRONT, html=True), name="front")
