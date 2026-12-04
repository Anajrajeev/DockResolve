"""Local DockResolve prototype server with SQLite-backed case safety."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DOCKRESOLVE_DB", ROOT / "dockresolve.db"))
PORT = int(os.getenv("PORT", "8000"))
LOCK = threading.RLock()
SAMPLE_ORDERS = [
    {"id": "PO-4712", "supplier": "Northstar Packaging", "site": "BLR-01", "date": "2026-12-05", "items": [
        {"sku": "BX-C42", "description": "Corrugated carton, medium", "expected": 120, "unit": "cartons"},
        {"sku": "TAPE-48", "description": "Packing tape, 48 mm", "expected": 36, "unit": "rolls"},
        {"sku": "LABEL-A6", "description": "Thermal label, A6", "expected": 200, "unit": "sheets"},
    ]},
    {"id": "PO-5841", "supplier": "Kaveri Industrial Supply", "site": "BLR-01", "date": "2026-12-05", "items": [
        {"sku": "GLV-NIT-M", "description": "Nitrile gloves, medium", "expected": 50, "unit": "boxes"},
        {"sku": "MASK-3P", "description": "Three-ply masks", "expected": 40, "unit": "boxes"},
    ]},
    {"id": "PO-6620", "supplier": "Deccan Components", "site": "HYD-02", "date": "2026-12-04", "items": [
        {"sku": "FAST-M8", "description": "M8 steel fasteners", "expected": 500, "unit": "pieces"},
        {"sku": "WASH-M8", "description": "M8 washers", "expected": 500, "unit": "pieces"},
    ]},
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def db():
    connection = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    try:
        yield connection
    finally:
        connection.close()


def setup_db() -> None:
    with db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS drafts (
                id TEXT PRIMARY KEY,
                order_id TEXT NOT NULL,
                site TEXT NOT NULL,
                receiver TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('draft', 'filed', 'cancelled')),
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                filed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS draft_lines (
                draft_id TEXT NOT NULL REFERENCES drafts(id) ON DELETE CASCADE,
                sku TEXT NOT NULL,
                expected REAL NOT NULL,
                received REAL NOT NULL CHECK (received >= 0),
                unit TEXT NOT NULL,
                PRIMARY KEY (draft_id, sku)
            );
            CREATE TABLE IF NOT EXISTS cases (
                id TEXT PRIMARY KEY,
                draft_id TEXT NOT NULL UNIQUE REFERENCES drafts(id),
                idempotency_key TEXT NOT NULL UNIQUE,
                order_id TEXT NOT NULL,
                site TEXT NOT NULL,
                receiver TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('awaiting_review', 'reviewed', 'rejected')),
                note TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS case_lines (
                case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                sku TEXT NOT NULL,
                expected REAL NOT NULL,
                received REAL NOT NULL,
                variance REAL NOT NULL,
                unit TEXT NOT NULL,
                PRIMARY KEY (case_id, sku)
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT,
                draft_id TEXT,
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
        """)


def get_order(order_id: str) -> dict:
    for order in SAMPLE_ORDERS:
        if order["id"].lower() == order_id.lower():
            return order
    raise LookupError("Order not found in the local sample set.")


def read_case(case_id: str) -> dict | None:
    with db() as conn:
        row = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
        if not row:
            return None
        case = dict(row)
        case["items"] = [dict(line) for line in conn.execute(
            "SELECT sku, expected, received, variance, unit FROM case_lines WHERE case_id = ? ORDER BY sku",
            (case_id,),
        )]
        return case


def dashboard() -> dict:
    with db() as conn:
        cases = [dict(row) for row in conn.execute(
            "SELECT id, order_id, site, receiver, status, note, created_at FROM cases ORDER BY created_at DESC LIMIT 60"
        )]
        totals = conn.execute("""
            SELECT COUNT(*) AS filed,
                   SUM(CASE WHEN status = 'awaiting_review' THEN 1 ELSE 0 END) AS pending,
                   COUNT(DISTINCT order_id) AS receipts
            FROM cases
        """).fetchone()
        lines = conn.execute("SELECT COUNT(*) AS n FROM case_lines").fetchone()["n"]
        savings = conn.execute("SELECT COUNT(*) AS n FROM cases").fetchone()["n"]
        return {"cases": cases, "metrics": {
            "filed": totals["filed"] or 0, "pending": totals["pending"] or 0,
            "receipts": totals["receipts"] or 0, "lines": lines,
            "perReceiptCost": None,
            "timeSaved": None,
        }, "source": "sample"}


def parse_voice(text: str, order_id: str = "") -> dict:
    """Extract order IDs and per-SKU counts; flag any count without a clear item match."""
    raw = text.strip()
    match = re.search(r"\b(?:PO[-\s]?)?(\d{4,})\b", raw, re.IGNORECASE)
    chosen_order = order_id or (f"PO-{match.group(1)}" if match else "")
    if not chosen_order:
        raise ValueError("Say or enter the purchase order number first.")
    order = get_order(chosen_order)
    counts = {}
    unresolved = []
    lower = raw.lower()
    for item in order["items"]:
        sku = str(item["sku"])
        if sku.lower() in lower or str(item.get("description", "")).lower() in lower:
            escaped = re.escape(sku)
            near = re.search(rf"{escaped}[^0-9]{{0,32}}(\d+(?:\.\d+)?)", raw, re.IGNORECASE)
            if not near:
                near = re.search(rf"(\d+(?:\.\d+)?)[^A-Z0-9]{{0,20}}{escaped}", raw, re.IGNORECASE)
            if near:
                counts[sku] = float(near.group(1))
    if not counts:
        nums = re.findall(r"\b\d+(?:\.\d+)?\b", raw)
        order_nums = set(re.findall(r"\d+", chosen_order))
        candidates = [float(n) for n in nums if n not in order_nums]
        if len(order["items"]) == 1 and candidates:
            counts[order["items"][0]["sku"]] = candidates[-1]
        else:
            unresolved.append("Could not confidently match a received count to an order line. Review each count manually.")
    return {"order": order, "received": counts, "transcript": raw, "needsReview": bool(unresolved), "messages": unresolved}


class Handler(SimpleHTTPRequestHandler):
    server_version = "DockResolve/1.0"

    def log_message(self, fmt: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def send_json(self, status: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def read_json(self) -> dict:
        size = int(self.headers.get("Content-Length", "0"))
        if size > 1_000_000:
            raise ValueError("Request is too large.")
        return json.loads(self.rfile.read(size) or b"{}")

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            return self.send_json(200, {"ok": True, "source": "sample"})
        if path == "/api/dashboard":
            return self.send_json(200, dashboard())
        if path == "/api/orders":
            try:
                orders = [get_order(x["id"]) for x in SAMPLE_ORDERS]
                return self.send_json(200, {"orders": orders, "source": "sample"})
            except Exception as exc:
                return self.send_json(502, {"error": str(exc)})
        match = re.fullmatch(r"/api/orders/([^/]+)", path)
        if match:
            try:
                return self.send_json(200, {"order": get_order(match.group(1))})
            except LookupError as exc:
                return self.send_json(404, {"error": str(exc)})
            except Exception as exc:
                return self.send_json(502, {"error": str(exc)})
        match = re.fullmatch(r"/api/cases/([^/]+)", path)
        if match:
            case = read_case(match.group(1))
            return self.send_json(200, {"case": case}) if case else self.send_json(404, {"error": "Case not found."})
        if path == "/api/config":
            return self.send_json(200, {"source": "sample", "voiceInput": True, "speechOutput": True,
                "note": "Browser speech recognition availability varies by browser and language."})
        return super().do_GET()

    def do_POST(self) -> None:
        try:
            payload = self.read_json()
            if self.path == "/api/voice/parse":
                return self.send_json(200, parse_voice(str(payload.get("transcript", "")), str(payload.get("orderId", ""))))
            if self.path == "/api/drafts":
                return self.create_draft(payload)
            if self.path == "/api/drafts/confirm":
                return self.confirm_draft(payload)
            if self.path == "/api/cases/review":
                return self.review_case(payload)
            self.send_json(404, {"error": "Route not found."})
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_json(400, {"error": str(exc)})
        except LookupError as exc:
            self.send_json(404, {"error": str(exc)})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})

    def create_draft(self, payload: dict) -> None:
        order_id = str(payload.get("orderId", "")).strip()
        receiver = str(payload.get("receiver", "Dock associate")).strip()[:120]
        note = str(payload.get("note", "")).strip()[:1000]
        received = payload.get("received", {})
        if not isinstance(received, dict):
            raise ValueError("Received quantities must be an object keyed by item code.")
        order = get_order(order_id)
        valid = {str(item["sku"]): item for item in order["items"]}
        lines = []
        for sku, item in valid.items():
            if sku not in received or received[sku] in (None, ""):
                continue
            qty = float(received[sku])
            if qty < 0 or qty > 1_000_000_000:
                raise ValueError(f"Enter a valid non-negative quantity for {sku}.")
            if qty != float(item["expected"]):
                lines.append((sku, float(item["expected"]), qty, str(item["unit"])))
        if set(received) - set(valid):
            raise ValueError("A received quantity does not match a line on this purchase order.")
        if not lines:
            raise ValueError("No discrepancies found. Enter at least one received quantity that differs from expected.")
        draft_id = "DR-" + uuid.uuid4().hex[:8].upper()
        now = utc_now()
        with LOCK, db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT INTO drafts VALUES (?, ?, ?, ?, 'draft', ?, ?, NULL)",
                (draft_id, order["id"], order["site"], receiver or "Dock associate", note, now))
            conn.executemany("INSERT INTO draft_lines VALUES (?, ?, ?, ?, ?)",
                [(draft_id, *line) for line in lines])
            conn.execute("INSERT INTO audit_events(draft_id, action, actor, detail, created_at) VALUES (?, 'draft_created', ?, ?, ?)",
                (draft_id, receiver, json.dumps({"lines": len(lines)}), now))
            conn.commit()
        self.send_json(201, {"draft": self.read_draft(draft_id)})

    @staticmethod
    def read_draft(draft_id: str) -> dict:
        with db() as conn:
            draft = conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
            if not draft:
                raise LookupError("Draft not found.")
            result = dict(draft)
            result["items"] = [dict(row) for row in conn.execute(
                "SELECT sku, expected, received, unit FROM draft_lines WHERE draft_id = ? ORDER BY sku", (draft_id,))]
            return result

    def confirm_draft(self, payload: dict) -> None:
        draft_id = str(payload.get("draftId", ""))
        key = str(payload.get("idempotencyKey", ""))
        actor = str(payload.get("actor", "Dock associate")).strip()[:120]
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", key):
            raise ValueError("A valid confirmation key is required.")
        with LOCK, db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT id, idempotency_key FROM cases WHERE draft_id = ? OR idempotency_key = ?", (draft_id, key)).fetchone()
            if existing:
                if existing["idempotency_key"] != key:
                    conn.rollback()
                    raise ValueError("This draft has already been filed with another confirmation key.")
                case_id = existing["id"]
                conn.commit()
                return self.send_json(200, {"case": read_case(case_id), "replayed": True})
            draft = conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
            if not draft or draft["status"] != "draft":
                conn.rollback()
                raise ValueError("This draft is no longer available for filing.")
            lines = conn.execute("SELECT * FROM draft_lines WHERE draft_id = ?", (draft_id,)).fetchall()
            if not lines:
                conn.rollback()
                raise ValueError("This draft has no discrepancy lines.")
            case_id = "CASE-" + uuid.uuid4().hex[:8].upper()
            now = utc_now()
            conn.execute("INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, 'awaiting_review', ?, ?)",
                (case_id, draft_id, key, draft["order_id"], draft["site"], actor or draft["receiver"], draft["note"], now))
            conn.executemany("INSERT INTO case_lines VALUES (?, ?, ?, ?, ?, ?)", [
                (case_id, line["sku"], line["expected"], line["received"], line["expected"] - line["received"], line["unit"])
                for line in lines
            ])
            conn.execute("UPDATE drafts SET status='filed', filed_at=? WHERE id=?", (now, draft_id))
            conn.execute("INSERT INTO audit_events(case_id, draft_id, action, actor, detail, created_at) VALUES (?, ?, 'case_filed', ?, ?, ?)",
                (case_id, draft_id, actor, json.dumps({"lines": len(lines), "key": key}), now))
            conn.commit()
        self.send_json(201, {"case": read_case(case_id), "replayed": False})

    def review_case(self, payload: dict) -> None:
        case_id = str(payload.get("caseId", ""))
        decision = payload.get("decision")
        if decision not in ("reviewed", "rejected"):
            raise ValueError("Choose reviewed or rejected.")
        actor = str(payload.get("actor", "Supervisor")).strip()[:120] or "Supervisor"
        with LOCK, db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute("UPDATE cases SET status=? WHERE id=? AND status='awaiting_review'", (decision, case_id))
            if cur.rowcount != 1:
                conn.rollback()
                raise ValueError("Case is missing or has already been reviewed.")
            conn.execute("INSERT INTO audit_events(case_id, action, actor, detail, created_at) VALUES (?, 'case_reviewed', ?, ?, ?)",
                (case_id, actor, json.dumps({"decision": decision}), utc_now()))
            conn.commit()
        self.send_json(200, {"case": read_case(case_id)})

    def do_PATCH(self) -> None:
        return self.do_POST()

    def do_HEAD(self) -> None:
        return super().do_HEAD()

    def translate_path(self, path: str) -> str:
        if path == "/":
            path = "/index.html"
        path = path.split("?", 1)[0]
        resolved = (ROOT / "web" / path.lstrip("/")).resolve()
        try:
            resolved.relative_to((ROOT / "web").resolve())
        except ValueError:
            return str(ROOT / "web" / "index.html")
        return str(resolved)


class AppServer(ThreadingHTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    setup_db()
    print(f"DockResolve running at http://127.0.0.1:{PORT}")
    print("Data source: fictional local sample orders")
    AppServer(("127.0.0.1", PORT), Handler).serve_forever()
