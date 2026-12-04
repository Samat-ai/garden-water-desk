"""SQLite-backed reservation queue; only the operator CLI calls decide."""
import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

GARDEN = json.loads(Path(__file__).with_name("data").joinpath("garden.json").read_text(encoding="utf-8"))


class Ledger:
    def __init__(self, path):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS reservations (
                id TEXT PRIMARY KEY, zone TEXT NOT NULL, day TEXT NOT NULL,
                liters INTEGER NOT NULL CHECK (liters > 0),
                status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'denied', 'stale'))
            )""")

    @staticmethod
    def _approved(db, day, zone=None):
        query = "SELECT coalesce(sum(liters), 0) FROM reservations WHERE status='approved' AND day=?"
        params = (day,)
        if zone is not None:
            query += " AND zone=?"
            params += (zone,)
        return db.execute(query, params).fetchone()[0]

    def _balance(self, db, day):
        fixture = GARDEN["days"][day]
        return fixture["usable_liters"] - fixture["existing_liters"] - self._approved(db, day)

    def balance(self, day):
        with closing(sqlite3.connect(self.path)) as db:
            return self._balance(db, day)

    def _eligibility(self, db, zone, day, liters):
        if zone not in GARDEN["zones"] or day not in GARDEN["days"] or type(liters) is not int or liters < 1:
            raise ValueError("Use a known zone, scheduled day and positive whole liters.")
        if self._approved(db, day, zone) + liters > GARDEN["daily_zone_limit"]:
            raise ValueError("The daily zone limit would be exceeded.")
        if liters > self._balance(db, day):
            raise ValueError("There is insufficient available water.")

    def propose(self, zone, day, liters):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._eligibility(db, zone, day, liters)
            pending = db.execute(
                "SELECT id FROM reservations WHERE zone=? AND day=? AND liters=? AND status='pending'",
                (zone, day, liters),
            ).fetchone()
            if pending:
                return pending[0]
            proposal_id = "W-" + uuid.uuid4().hex[:10].upper()
            db.execute("INSERT INTO reservations VALUES (?, ?, ?, ?, 'pending')",
                       (proposal_id, zone, day, liters))
            return proposal_id

    def decide(self, proposal_id, decision):
        if decision not in {"approve", "deny"}:
            raise ValueError("Use approve or deny.")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT zone, day, liters, status FROM reservations WHERE id=?",
                             (proposal_id,)).fetchone()
            if row is None:
                return "unknown proposal"
            zone, day, liters, status = row
            if status != "pending":
                return f"already {status}"
            status = "denied"
            if decision == "approve":
                try:
                    self._eligibility(db, zone, day, liters)
                except ValueError:
                    status = "stale"
                else:
                    status = "approved"
            db.execute("UPDATE reservations SET status=? WHERE id=?", (status, proposal_id))
            return status

    def rows(self, status=None):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            if status is None:
                rows = db.execute("SELECT * FROM reservations ORDER BY rowid")
            else:
                rows = db.execute("SELECT * FROM reservations WHERE status=? ORDER BY rowid", (status,))
            return [dict(row) for row in rows]
