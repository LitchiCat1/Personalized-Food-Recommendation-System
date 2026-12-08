"""One durable enrichment attempt per coordinated scan revision."""

import secrets
import time

from repositories.nutrition_enrichment_repository import (
    MAX_RESULT_BYTES,
    NutritionEnrichmentRepositoryError,
    _json_bytes,
    _now_seconds,
    _revision,
    _text,
)
from repositories.sqlite_db import from_json


_TABLE = """
CREATE TABLE IF NOT EXISTS nutrition_per_item_enrichment_requests (
    user_id TEXT NOT NULL,
    scan_id TEXT NOT NULL,
    scan_revision INTEGER NOT NULL,
    item_id TEXT NOT NULL,
    item_revision INTEGER NOT NULL,
    source_id TEXT NOT NULL,
    source_revision INTEGER NOT NULL,
    idempotency_key TEXT NOT NULL,
    status TEXT NOT NULL,
    attempt_expires_at REAL NOT NULL,
    result TEXT,
    PRIMARY KEY (scan_id, scan_revision),
    UNIQUE (user_id, idempotency_key),
    FOREIGN KEY (scan_id, scan_revision) REFERENCES nutrition_scan_contexts
        (scan_id, scan_revision) ON DELETE CASCADE
);
"""

_TERMINAL_STATUSES = {
    "complete", "upstream_error", "timeout", "rate_limited", "busy", "source_conflict",
    "not_found", "invalid_output", "scan_unavailable", "source_unavailable",
}
_ATTEMPT_SECONDS = 40


def _fail(code, message):
    raise NutritionEnrichmentRepositoryError(code, message)


class PerItemEnrichmentRepository:
    def __init__(self, sql, *, quota_repository, clock=time.time):
        if getattr(sql, "dialect", None) != "sqlite" or getattr(quota_repository, "sql", None) is not sql:
            _fail("unsupported_database", "Item enrichment requires shared SQLite quota storage")
        self.sql = sql
        self.quota_repository = quota_repository
        self.clock = clock
        sql.executescript(_TABLE)

    def _scope(self, user_id, scan_id, scan_revision, item_id, item_revision, source_id, source_revision):
        for field, value in (("scan_revision", scan_revision), ("item_revision", item_revision),
                             ("source_revision", source_revision)):
            if _revision(value) is None:
                _fail("invalid_request", f"{field} is required")
        return {
            "user_id": _text(user_id, "user_id"), "scan_id": _text(scan_id, "scan_id"),
            "scan_revision": scan_revision, "item_id": _text(item_id, "item_id"),
            "item_revision": item_revision, "source_id": _text(source_id, "source_id"),
            "source_revision": source_revision,
        }

    def _assert_current(self, scope):
        now = _now_seconds(self.clock)
        scan = self.sql.query_one(
            "SELECT user_id, status, expires_at, items FROM nutrition_scan_contexts "
            "WHERE scan_id = ? AND scan_revision = ?", (scope["scan_id"], scope["scan_revision"]))
        if (scan is None or scan["user_id"] != scope["user_id"] or scan["status"] != "active"
                or scan["expires_at"] <= now):
            _fail("scan_unavailable", "The scan revision is unavailable")
        if not any(item["item_id"] == scope["item_id"] and item["item_revision"] == scope["item_revision"]
                   for item in from_json(scan["items"])):
            _fail("scan_unavailable", "The scan item is unavailable")
        proof = self.sql.query_one(
            "SELECT 1 FROM nutrition_fdc_candidate_coordination c "
            "JOIN nutrition_fdc_search_no_hits h USING (scan_id, scan_revision) "
            "JOIN nutrition_fdc_candidate_snapshots s USING (scan_id, scan_revision) "
            "WHERE c.scan_id = ? AND c.scan_revision = ? AND h.item_id = ? "
            "AND s.user_id = ? AND s.status = 'active' AND s.expires_at > ?",
            (scope["scan_id"], scope["scan_revision"], scope["item_id"], scope["user_id"], now))
        if proof is None:
            _fail("official_nutrition_pending", "Current coordinated USDA evidence is required")
        source = self.sql.query_one(
            "SELECT 1 FROM nutrition_source_policies WHERE source_id = ? "
            "AND policy_revision = ? AND status = 'active'", (scope["source_id"], scope["source_revision"]))
        if source is None:
            _fail("source_unavailable", "The source policy is unavailable")

    def _row(self, scope):
        return self.sql.query_one(
            "SELECT * FROM nutrition_per_item_enrichment_requests WHERE scan_id = ? AND scan_revision = ?",
            (scope["scan_id"], scope["scan_revision"]))

    @staticmethod
    def _validate_scope(row, scope):
        if any(row[field] != value for field, value in scope.items()):
            _fail("idempotency_conflict", "The scan revision has another enrichment attempt")

    def claim(self, *, user_id, scan_id, scan_revision, item_id, item_revision, source_id,
              source_revision, idempotency_key):
        scope = self._scope(user_id, scan_id, scan_revision, item_id, item_revision, source_id, source_revision)
        idempotency_key = _text(idempotency_key, "idempotency_key")
        with self.sql.transaction():
            self._assert_current(scope)
            by_key = self.sql.query_one(
                "SELECT * FROM nutrition_per_item_enrichment_requests WHERE user_id = ? AND idempotency_key = ?",
                (user_id, idempotency_key))
            row = by_key or self._row(scope)
            if row is not None:
                self._validate_scope(row, scope)
                if row["status"] == "pending" and row["attempt_expires_at"] <= _now_seconds(self.clock):
                    self.sql.execute(
                        "UPDATE nutrition_per_item_enrichment_requests SET status = 'upstream_error' "
                        "WHERE scan_id = ? AND scan_revision = ?", (scan_id, scan_revision))
                    return {"claimed": False, "status": "upstream_error", "result": None}
                return {"claimed": False, "status": row["status"], "result": from_json(row["result"])}
            reservation_id = f"per-item-{secrets.token_urlsafe(24)}"
            self.quota_repository.reserve_in_transaction(user_id=user_id, reservation_id=reservation_id)
            # A process can stop after dispatch without learning the provider outcome.
            self.quota_repository.finish_in_transaction(
                user_id=user_id, reservation_id=reservation_id, status="provider_attempted")
            self.sql.execute(
                "INSERT INTO nutrition_per_item_enrichment_requests "
                "(user_id, scan_id, scan_revision, item_id, item_revision, source_id, source_revision, "
                "idempotency_key, status, attempt_expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
                (user_id, scan_id, scan_revision, item_id, item_revision, source_id, source_revision,
                 idempotency_key, _now_seconds(self.clock) + _ATTEMPT_SECONDS))
        return {"claimed": True, "status": "pending", "result": None}

    def finish(self, *, user_id, scan_id, scan_revision, item_id, item_revision, source_id,
               source_revision, idempotency_key, status, result):
        scope = self._scope(user_id, scan_id, scan_revision, item_id, item_revision, source_id, source_revision)
        idempotency_key = _text(idempotency_key, "idempotency_key")
        valid_result = isinstance(result, dict) if status == "complete" else result is None
        if not isinstance(status, str) or status not in _TERMINAL_STATUSES or not valid_result:
            _fail("invalid_request", "The enrichment outcome is invalid")
        encoded_result = _json_bytes(result, limit=MAX_RESULT_BYTES, field="result").decode("utf-8")
        with self.sql.transaction():
            self._assert_current(scope)
            row = self._row(scope)
            if row is None or row["idempotency_key"] != idempotency_key or row["status"] != "pending":
                _fail("idempotency_conflict", "The enrichment attempt is no longer pending")
            self._validate_scope(row, scope)
            if row["attempt_expires_at"] <= _now_seconds(self.clock):
                status, result, encoded_result = "upstream_error", None, "null"
            self.sql.execute(
                "UPDATE nutrition_per_item_enrichment_requests SET status = ?, result = ? "
                "WHERE scan_id = ? AND scan_revision = ?", (status, encoded_result, scan_id, scan_revision))
        return {"status": status, "result": result}
