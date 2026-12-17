"""Static safety checks on generated code (AST based)."""
import ast, re

ALLOWED_IMPORTS = {"logging", "random", "time", "requests", "json", "os", "sys", "unittest", "io"}
BANNED_CALLS = {"eval", "exec", "compile", "__import__", "open", "system", "popen", "Popen", "run", "call"}
WRITE_METHODS = {"post", "put", "patch", "delete"}
HOST_RE = re.compile(r"https?://([A-Za-z0-9.\-]+)")
SECRET_RE = re.compile(r"[A-Za-z0-9_\-]{32,}")

def scan(files, allowed_hosts=("api.calendly.com",)):
    res = {k: [] for k in ("Secrets", "Banned calls", "Imports", "Hosts", "Write calls")}
    for name, src in files.items():
        try:
            tree = ast.parse(src)
        except SyntaxError as e:
            res["Banned calls"].append(f"{name}: syntax error {e}"); continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    if a.name.split(".")[0] not in ALLOWED_IMPORTS: res["Imports"].append(f"{name}:{n.lineno} import {a.name}")
            elif isinstance(n, ast.ImportFrom):
                top = (n.module or "").split(".")[0]
                if top not in ALLOWED_IMPORTS and top not in {"calendly_client", "collect"}: res["Imports"].append(f"{name}:{n.lineno} from {n.module}")
            elif isinstance(n, ast.Call):
                f = n.func; fn = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
                if fn in BANNED_CALLS: res["Banned calls"].append(f"{name}:{n.lineno} {fn}()")
                if isinstance(f, ast.Attribute) and f.attr in WRITE_METHODS: res["Write calls"].append(f"{name}:{n.lineno} .{f.attr}()")
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                for h in HOST_RE.findall(n.value):
                    if h not in allowed_hosts and not h.startswith("127.0.0.1"): res["Hosts"].append(f"{name}:{n.lineno} {h}")
                if " " not in n.value and "/" not in n.value and SECRET_RE.fullmatch(n.value.strip()): res["Secrets"].append(f"{name}:{n.lineno} token-like string")
    return [{"check": k, "passed": not v, "detail": "; ".join(v) if v else {"Secrets": "No keys or tokens in source", "Banned calls": "No eval, exec, subprocess or file writes", "Imports": "Only allowlisted modules", "Hosts": "Only api.calendly.com", "Write calls": "GET only"}[k]} for k, v in res.items()]
