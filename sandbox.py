"""PROCESS-LEVEL sandbox for the prototype (NOT production isolation).
Guards: scrubbed env, temp cwd, CPU/memory/file limits, wall-clock timeout, host allowlist on sockets,
blocked subprocess/os.system, request budget. A language-level guard can be bypassed by hostile code;
production must use a container/microVM (gVisor/Firecracker) with network policy. See architecture doc."""
import json, os, subprocess, sys, tempfile, textwrap, re

RUNNER = r'''
import resource, socket, sys, os, runpy
allow = set(os.environ["SBX_ALLOW"].split(","))
budget = int(os.environ.get("SBX_BUDGET", "100"))
resource.setrlimit(resource.RLIMIT_CPU, (60, 60)); resource.setrlimit(resource.RLIMIT_AS, (1024*1024*1024,)*2)
resource.setrlimit(resource.RLIMIT_FSIZE, (5_000_000,)*2); resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))
_gai = socket.getaddrinfo
def gai(host, *a, **k):
    if host not in allow: raise PermissionError("sandbox: egress to %s blocked" % host)
    return _gai(host, *a, **k)
socket.getaddrinfo = gai
_conn = socket.socket.connect
def conn(self, addr, *a):
    if addr[0] not in allow and addr[0] not in ("127.0.0.1", "::1") : raise PermissionError("sandbox: connect to %s blocked" % (addr[0],))
    return _conn(self, addr, *a)
socket.socket.connect = conn
import subprocess
def _blocked(*a, **k): raise PermissionError("sandbox: process execution blocked")
subprocess.Popen = _blocked; os.system = _blocked; os.popen = _blocked; os.fork = _blocked
import requests
_send = requests.Session.send; n = [0]
def send(self, *a, **k):
    n[0] += 1
    if n[0] > budget: raise RuntimeError("sandbox: request budget exceeded (%d)" % budget)
    return _send(self, *a, **k)
requests.Session.send = send
sys.argv = sys.argv[1:]
sys.path.insert(0, os.getcwd())
runpy.run_path(sys.argv[0], run_name="__main__")
'''

def run(files, args, env, allow_hosts, timeout=60):
    """args: [script, *script_args], e.g. ['test_integration.py', '-v'] or ['collect.py']."""
    with tempfile.TemporaryDirectory(prefix="sbx_") as d:
        for k, v in files.items(): open(os.path.join(d, k), "w").write(v)
        open(os.path.join(d, "_runner.py"), "w").write(RUNNER)
        clean = {"PATH": "/usr/bin:/bin", "SBX_ALLOW": ",".join(allow_hosts), "PYTHONDONTWRITEBYTECODE": "1", **env}
        try:
            p = subprocess.run([sys.executable, "-I", "_runner.py"] + args, cwd=d, env=clean, capture_output=True, text=True, timeout=timeout)
            return {"code": p.returncode, "stdout": p.stdout, "stderr": p.stderr, "timeout": False}
        except subprocess.TimeoutExpired:
            return {"code": -1, "stdout": "", "stderr": "killed: timeout", "timeout": True}

def parse_tests(stderr):
    rows = []
    for m in re.finditer(r"^(test_\w+) \(.*?\) \.\.\. (ok|FAIL|ERROR)", stderr, re.M):
        rows.append({"name": m.group(1), "passed": m.group(2) == "ok"})
    fails = {}
    for m in re.finditer(r"^(?:FAIL|ERROR): (test_\w+) .*?\n-+\n(.*?)(?=\n={10,}|\n-{10,}\nRan)", stderr, re.M | re.S):
        fails[m.group(1)] = m.group(2).strip().splitlines()[-1][:300]
    for r in rows: r["error"] = fails.get(r["name"], "")
    return rows
