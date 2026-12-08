import hashlib
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from repositories.fdc_candidate_snapshot_repository import FdcCandidateSnapshotRepository
from repositories.scan_context_repository import NutritionScanContextRepository
from repositories.sqlite_db import SqliteDatabase
from services.fdc_candidate_search_service import FdcCandidateSearchError, FdcCandidateSearchService
from services.food_query_normalization_service import build_fdc_search_query_plan
from services.fooddata_central_client import FoodDataCentralClientError
from test_api_routes import ApiTestBase


HEALTH = {source: {"status": "available"} for source in ("TFDA", "USDA FNDDS")}


def _item(index, name, **overrides):
    return {
        "item_id": f"mixed-scan:{index}", "item_revision": 0, "name_zh": name,
        "confidence": 0.94, "weight_confidence": 0.8, "estimated_weight_g": 100,
        "food_state": "prepared", "preparation_method": "steamed", "components_scope": "food_only",
        "brand": None, "variant": None, "validation_issues": [], **overrides,
    }


def _candidate(fdc_id, description):
    return {"fdcId": fdc_id, "description": description, "dataType": "Foundation",
            "brandOwner": None, "foodCategory": "Prepared foods"}


class FdcCoordinatedSearchTests(unittest.TestCase):
    def test_mixed_item_results_and_true_search_miss_survive_reopening(self):
        items = [
            _item(0, "白飯"),
            _item(1, "蘋果", food_state="raw", preparation_method="mixed", variant="with_skin"),
            _item(2, "糯米腸"),
            _item(3, "青江菜"),
            _item(4, "扁豆"),
            _item(5, "炒菜葉"),
            _item(6, "紫甘藍"),
            _item(7, "覆盆莓"),
        ]
        reviewed = _candidate("171688", "Apples, raw, with skin")
        live = _candidate("23456", "Bok choy, cooked")
        request = {"authenticated_user_id": "user-a", "scan_id": "mixed-scan", "scan_revision": 0}
        scope = {"user_id": "user-a", "scan_id": "mixed-scan", "scan_revision": 0}

        def lookup(item):
            return {"status": {"白飯": "matched", "覆盆莓": "incompatible"}.get(
                item["name_zh"], "no_local_mapping")}

        def reviewed_lookup(item):
            return {"蘋果": (True, [reviewed]), "紫甘藍": (True, [])}.get(item["name_zh"], (False, []))

        def search(query, **_kwargs):
            if query == "扁豆":
                raise FoodDataCentralClientError("upstream_error", "fixed provider failure")
            if query == "bok choy":
                return {"candidates": [live], "confirmed_no_hits": False}
            return {"candidates": [], "confirmed_no_hits": True}

        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "coordinated.sqlite3")
            sql = SqliteDatabase(path)
            try:
                scan = NutritionScanContextRepository(sql)
                snapshots = FdcCandidateSnapshotRepository(sql, scan_context_repository=scan)
                scan.save_scan_context(**scope, items=items, ttl_seconds=120)
                client = Mock()
                client.search_foods.side_effect = search
                service = FdcCandidateSearchService(
                    scan_context_repository=scan, snapshot_repository=snapshots,
                    local_lookup_factory=lambda _user_id: lookup, reviewed_lookup=reviewed_lookup,
                    client_factory=lambda: client, official_health=HEALTH,
                )
                saved = service.create_snapshot(**request)
                self.assertEqual([call.args[0] for call in client.search_foods.call_args_list], [
                    "糯米腸", "glutinous rice sausage", "Taiwanese glutinous rice sausage",
                    "青江菜", "bok choy", "扁豆",
                ])
                client.close.assert_called_once_with()
                self.assertEqual([item["status"] for item in saved["coordination"]["items"]], [
                    "local_match", "reviewed_match", "search_no_hits", "search_candidates",
                    "search_failed", "identity_required", "reviewed_unavailable", "incompatible",
                ])
                plan = build_fdc_search_query_plan(items[2], scan_revision=0)
                digest = hashlib.sha256(json.dumps(
                    plan, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                ).encode("utf-8")).hexdigest()
                self.assertEqual(saved["coordination"]["items"][2]["query_plan_digest"], digest)
                self.assertEqual([item["candidates"] for item in saved["snapshot"]["items"]],
                                 [[], [reviewed], [], [live], [], [], [], []])
            finally:
                sql.close()

            reopened = SqliteDatabase(path)
            try:
                scan = NutritionScanContextRepository(reopened)
                snapshots = FdcCandidateSnapshotRepository(reopened, scan_context_repository=scan)
                forbidden = Mock(side_effect=AssertionError("Snapshot replay called a provider or local lookup"))
                service = FdcCandidateSearchService(
                    scan_context_repository=scan, snapshot_repository=snapshots,
                    local_lookup_factory=forbidden, reviewed_lookup=forbidden,
                    client_factory=forbidden, official_health=HEALTH,
                )
                self.assertEqual(service.create_snapshot(**request), saved)
                forbidden.assert_not_called()
                self.assertEqual([item["item_id"] for item in items
                                  if snapshots.has_confirmed_search_miss(**scope, item_id=item["item_id"])],
                                 [items[2]["item_id"]])
                self.assertFalse(snapshots.has_confirmed_search_miss(
                    **(scope | {"user_id": "another-user"}), item_id=items[2]["item_id"],
                ))
                self.assertFalse(snapshots.has_confirmed_search_miss(
                    **scope, item_id=items[2]["item_id"], include_coordinated=False,
                ))
                raw = FdcCandidateSearchService(
                    scan_context_repository=scan, snapshot_repository=snapshots,
                    local_lookup_factory=forbidden, client_factory=forbidden, official_health=HEALTH,
                )
                with self.assertRaises(FdcCandidateSearchError) as failure:
                    raw.create_snapshot(**request)
                self.assertEqual(failure.exception.code, "snapshot_conflict")
                forbidden.assert_not_called()
            finally:
                reopened.close()


class FdcCoordinatedSearchHttpTests(ApiTestBase):
    def test_route_is_gated_and_projects_only_public_item_outcomes(self):
        endpoint = "/nutrition/fdc/coordinated-candidates"
        reference = {"scan_id": "mixed-scan", "scan_revision": 0}
        with closing(SqliteDatabase(":memory:")) as sql:
            scan = NutritionScanContextRepository(sql)
            snapshots = FdcCandidateSnapshotRepository(sql, scan_context_repository=scan)
            scan.save_scan_context(user_id="user-a", **reference, items=[_item(0, "香菇赤肉羹")], ttl_seconds=120)
            provider = Mock()
            provider.search_foods.return_value = {"confirmed_no_hits": True, "candidates": []}
            service = FdcCandidateSearchService(
                scan_context_repository=scan, snapshot_repository=snapshots,
                local_lookup_factory=lambda _user: lambda _item: {"status": "no_local_mapping"},
                reviewed_lookup=lambda _item: (False, []), client_factory=lambda: provider, official_health=HEALTH,
            )
            with self.mock_auth(), patch.object(self.app_module, "fdc_candidate_route_enabled", True):
                with patch.object(self.app_module, "fdc_coordinated_search_service", None):
                    disabled = self.client.post(endpoint, json=reference, headers=self.auth_headers())
                    self.assertEqual(disabled.get_json()["error"]["code"], "feature_disabled")
                with patch.object(self.app_module, "fdc_coordinated_search_service", service):
                    initial = self.client.post(endpoint, json=reference, headers=self.auth_headers())
                    replay = self.client.get(endpoint, query_string=reference, headers=self.auth_headers())
            self.assertEqual(initial.status_code, 200)
            self.assertEqual(replay.get_json(), initial.get_json())
            self.assertEqual(initial.get_json()["lookup"]["items"], [
                {"item_id": "mixed-scan:0", "item_revision": 0, "status": "search_no_hits"},
            ])
            provider.search_foods.assert_called_once()
