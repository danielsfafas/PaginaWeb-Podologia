"""One-off: extract clinical module Write payloads from agent transcript."""
import json
from pathlib import Path

TRANSCRIPT = Path(
    r"C:\Users\user\.cursor\projects\c-Shared\agent-transcripts"
    r"\fce3dc02-8a9b-4401-a96e-74f6e7585564\fce3dc02-8a9b-4401-a96e-74f6e7585564.jsonl"
)
BASE = Path(__file__).resolve().parents[1]

KEYS = (
    "clinical",
    "Clinical",
    "PatientRecord",
    "consent",
    "clinicTime",
    "adminRoles",
    "imageUpload",
    "FontScale",
    "components/ui",
    "AuthContext",
    "useClinical",
    "frontend/src/lib/api",
    "frontend/src/App",
    "AdminLayout",
    "AdminDashboard",
    "AdminLogin",
    "adminPendingAlert",
    "package.json",
    "vite.config",
    "index.html",
    "main.jsx",
    "App.css",
    "tailwind",
    "components.json",
    "lib/utils",
    "hooks/",
    "pages/Products",
    "pages/Booking",
    "pages/Reviews",
)

written: dict[str, int] = {}
with TRANSCRIPT.open(encoding="utf-8") as f:
    for line in f:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        for block in (obj.get("message") or {}).get("content") or []:
            if block.get("type") != "tool_use" or block.get("name") != "Write":
                continue
            inp = block.get("input") or {}
            path = str(inp.get("path", ""))
            if "PaginaWeb-Podologia" not in path.replace("\\", "/"):
                continue
            rel = path.split("PaginaWeb-Podologia")[-1].lstrip("\\/").replace("\\", "/")
            if not any(k in rel for k in KEYS):
                continue
            body = inp.get("contents") or ""
            if not body:
                continue
            out = BASE / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(body, encoding="utf-8", newline="\n")
            written[rel] = len(body)

print(f"Written {len(written)} files")
for k in sorted(written):
    print(f"  {k}: {written[k]}")
