"""Fill DockResolve with fictional demo cases by calling its own API.

Usage:  python scripts/seed_demo.py https://dockresolve.web.app
It goes through the real draft -> confirm -> review flow, so audit events are written too.
"""
import json
import sys
import urllib.error
import urllib.request
import uuid

args = [a for a in sys.argv[1:] if not a.startswith("--")]
BASE = (args[0] if args else "").rstrip("/")
if not BASE.startswith("http"):
    sys.exit("Usage: python seed_demo.py https://dockresolve.web.app [--force]")


def call(method, path, body=None):
    request = urllib.request.Request(
        BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        sys.exit(f"{method} {path} failed with {exc.code}: {exc.read().decode()[:300]}")


# (purchase order, receiver, received counts, note, supervisor decision or None to leave pending)
CASES = [
    ("PO-4712", "Anaj Rajeev", {"BX-C42": 100}, "20 cartons short. Pallet was shrink-wrapped, driver signed the shortage.", "reviewed"),
    ("PO-4712", "Anushri V", {"TAPE-48": 30, "LABEL-A6": 180}, "Two lines short on the second pallet.", "reviewed"),
    ("PO-5841", "Aditya N", {"MASK-3P": 48}, "8 boxes over. Supplier shipped a duplicate carton.", "rejected"),
    ("PO-5841", "Anushri V", {"GLV-NIT-M": 42}, "Medium gloves short by 8 boxes.", None),
    ("PO-6620", "Amogh K", {"FAST-M8": 460, "WASH-M8": 485}, "Both lines short, torn packaging on one pallet.", None),
    ("PO-6620", "Anaj Rajeev", {"WASH-M8": 520}, "20 extra washers received.", "reviewed"),
    ("PO-4712", "Aditya N", {"BX-C42": 115}, "5 cartons short, damaged ones removed.", None),
]

if "--force" not in sys.argv and call("GET", "/api/dashboard")["metrics"]["filed"] > 0:
    sys.exit("There are already cases. Run again with --force if you really want to add more.")

for order_id, receiver, received, note, decision in CASES:
    draft = call("POST", "/api/drafts", {"orderId": order_id, "receiver": receiver, "received": received, "note": note})["draft"]
    case = call("POST", "/api/drafts/confirm", {"draftId": draft["id"], "idempotencyKey": uuid.uuid4().hex, "actor": receiver})["case"]
    if decision:
        call("POST", "/api/cases/review", {"caseId": case["id"], "decision": decision, "actor": "Supervisor"})
    print(f"{case['id']}  {order_id}  {receiver:12}  {decision or 'awaiting review'}")
print("Done. Refresh the dashboard.")