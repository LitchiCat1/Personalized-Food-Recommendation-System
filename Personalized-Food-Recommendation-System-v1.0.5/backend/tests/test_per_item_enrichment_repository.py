import pytest

from repositories.fdc_candidate_snapshot_repository import FdcCandidateSnapshotRepository
from repositories.nutrition_enrichment_repository import NutritionEnrichmentRepositoryError
from repositories.nutrition_profile_repository import NutritionProfileSourceRepository
from repositories.nutrition_quota_repository import NutritionQuotaRepository, NutritionQuotaRepositoryError
from repositories.per_item_enrichment_repository import PerItemEnrichmentRepository
from repositories.scan_context_repository import NutritionScanContextRepository
from repositories.sqlite_db import SqliteDatabase
from test_fdc_candidate_snapshot_repository import ITEM
from test_nutrition_profile_repository import policy


@pytest.fixture
def repositories():
    sql = SqliteDatabase(":memory:")
    clock = lambda: 1000.0
    scans = NutritionScanContextRepository(sql, clock=clock)
    snapshots = FdcCandidateSnapshotRepository(sql, scan_context_repository=scans, clock=clock)
    profiles = NutritionProfileSourceRepository(sql)
    quota = NutritionQuotaRepository(sql, per_user_limit=1, clock=clock)
    enrichment = PerItemEnrichmentRepository(sql, quota_repository=quota, clock=clock)
    profiles.save_source_policy(policy())
    scope = dict(user_id="u1", scan_id="scan-1", scan_revision=0)
    item_ids = [ITEM["item_id"], "scan-1:1"]
    scans.save_scan_context(**scope, items=[{**ITEM, "item_id": item_id} for item_id in item_ids], ttl_seconds=120)
    snapshots.save_candidates(
        **scope, candidates_by_item={item_id: [] for item_id in item_ids}, no_hit_item_ids=item_ids,
        coordination={"items": [dict(item_id=item_id, item_revision=0, status="search_no_hits",
                                     query_plan_digest="a" * 64) for item_id in item_ids]},
    )
    claim = dict(scope, item_id=ITEM["item_id"], item_revision=0, source_id="source-1",
                 source_revision=0, idempotency_key="first-attempt")
    try:
        yield sql, scans, quota, enrichment, claim
    finally:
        sql.close()


def test_replays_without_consuming_the_scan_or_spending_again(repositories):
    sql, scans, quota, enrichment, claim = repositories
    assert enrichment.claim(**claim)["claimed"] is True
    assert quota.quota_snapshot("u1")["user_consumed"] == 1
    reopened = PerItemEnrichmentRepository(sql, quota_repository=quota, clock=lambda: 1000.0)
    assert reopened.claim(**claim) == {"claimed": False, "status": "pending", "result": None}
    with pytest.raises(NutritionEnrichmentRepositoryError, match="another enrichment attempt"):
        reopened.claim(**{**claim, "item_id": "scan-1:1", "idempotency_key": "second-attempt"})
    assert enrichment.finish(**claim, status="complete", result={"preview": True})["status"] == "complete"
    assert reopened.claim(**claim)["result"] == {"preview": True}
    assert quota.quota_snapshot("u1")["user_consumed"] == 1
    assert scans.get_scan_context(user_id="u1", scan_id="scan-1", scan_revision=0)["status"] == "active"


def test_quota_failure_does_not_claim_and_stale_scan_cannot_store_result(repositories):
    sql, scans, quota, enrichment, claim = repositories
    quota.reserve(user_id="u1", reservation_id="other-request")
    with pytest.raises(NutritionQuotaRepositoryError, match="quota is exhausted"):
        enrichment.claim(**claim)
    quota.release(user_id="u1", reservation_id="other-request")
    assert enrichment.claim(**claim)["claimed"] is True
    scope = dict(user_id="u1", scan_id="scan-1")
    current = scans.get_scan_context(**scope, scan_revision=0)
    scans.save_scan_context(**scope, scan_revision=1, items=current["items"], ttl_seconds=120)
    with pytest.raises(NutritionEnrichmentRepositoryError, match="scan revision is unavailable"):
        enrichment.finish(**claim, status="complete", result={"preview": True})
    assert sql.query_one("SELECT result FROM nutrition_per_item_enrichment_requests")["result"] is None
    assert quota.quota_snapshot("u1")["user_consumed"] == 1


def test_expired_attempt_becomes_terminal_without_dispatching_again(repositories):
    sql, _, quota, enrichment, claim = repositories
    assert enrichment.claim(**claim)["claimed"] is True
    reopened = PerItemEnrichmentRepository(sql, quota_repository=quota, clock=lambda: 1041.0)
    expired = {"claimed": False, "status": "upstream_error", "result": None}
    assert reopened.claim(**claim) == expired
    assert reopened.claim(**{**claim, "idempotency_key": "second-attempt"}) == expired
    assert quota.quota_snapshot("u1")["user_consumed"] == 1


def test_source_revision_must_still_be_current_when_result_arrives(repositories):
    sql, _, quota, enrichment, claim = repositories
    assert enrichment.claim(**claim)["claimed"] is True
    profiles = NutritionProfileSourceRepository(sql)
    profiles.save_source_policy(policy(), expected_revision=0)
    with pytest.raises(NutritionEnrichmentRepositoryError, match="source policy is unavailable"):
        enrichment.finish(**claim, status="complete", result={"preview": True})
    assert sql.query_one("SELECT result FROM nutrition_per_item_enrichment_requests")["result"] is None
    assert quota.quota_snapshot("u1")["user_consumed"] == 1
