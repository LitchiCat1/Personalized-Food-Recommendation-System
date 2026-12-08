import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from repositories.fdc_candidate_confirmation_repository import FdcCandidateConfirmationRepository
from repositories.fdc_candidate_snapshot_repository import FdcCandidateSnapshotRepository
from repositories.nutrition_enrichment_repository import NutritionEnrichmentRepositoryError
from repositories.nutrition_profile_repository import NutritionProfileSourceRepository
from repositories.nutrition_quota_repository import NutritionQuotaRepository
from repositories.per_item_enrichment_repository import PerItemEnrichmentRepository
from repositories.scan_context_repository import NutritionScanContextRepository
from repositories.sqlite_db import SqliteDatabase
from services.fooddata_central_selection_service import CONFIRMATION_SCHEMA_VERSION
from services.nutrition_enrichment_route_service import (
    NutritionEnrichmentRouteError,
    process_coordinated_enrichment,
)
from services.nutrition_profile_service import calculate_portion, profile_from_local_food
from services.web_nutrition_service import NutritionSourceRegistry

from test_web_nutrition import HEALTH, fixture


class CoordinatedEnrichmentIntegrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "coordinated-enrichment.sqlite3")
        self.scope = {"user_id": "reviewer", "scan_id": "mixed-scan", "scan_revision": 0}
        self.body = {"scan_id": "mixed-scan", "scan_revision": 0, "idempotency_key": "preview-1"}
        item, self.policy, _ = fixture()
        self.target = dict(item, item_id="mixed-scan:2")
        self.items = [dict(item, item_id="mixed-scan:0", name_zh="白飯"),
                      dict(item, item_id="mixed-scan:1", name_zh="蘋果"), self.target]
        self.candidate = {"fdcId": "171688", "description": "Apples, raw, with skin",
                          "dataType": "Foundation", "brandOwner": None, "foodCategory": "Fruits"}
        self._open()
        self.profiles.save_source_policy(self.policy)
        self.scan.save_scan_context(**self.scope, items=self.items, ttl_seconds=120)
        lease = self.snapshots.reserve_search(**self.scope, lease_owner="fixture-lease")
        self.assertTrue(lease["owner"])
        self.snapshot = self.snapshots.save_candidates(
            **self.scope, reservation_owner="fixture-lease", no_hit_item_ids=[self.target["item_id"]],
            candidates_by_item={self.items[0]["item_id"]: [], self.items[1]["item_id"]: [self.candidate],
                                self.target["item_id"]: []},
            coordination={"items": [
                {"item_id": self.items[0]["item_id"], "item_revision": 0, "status": "local_match"},
                {"item_id": self.items[1]["item_id"], "item_revision": 0, "status": "reviewed_match"},
                {"item_id": self.target["item_id"], "item_revision": 0, "status": "search_no_hits",
                 "query_plan_digest": "a" * 64},
            ]},
        )
        self.provider = Mock(side_effect=self._provider_output)
        self.provider_factory = Mock(return_value=self.provider)

    def _open(self):
        sql = SqliteDatabase(self.path)
        self.addCleanup(sql.close)
        self.sql = sql
        self.scan = NutritionScanContextRepository(sql)
        self.snapshots = FdcCandidateSnapshotRepository(sql, scan_context_repository=self.scan)
        self.profiles = NutritionProfileSourceRepository(sql)
        self.repository = PerItemEnrichmentRepository(sql, quota_repository=NutritionQuotaRepository(
            sql, per_user_limit=1, global_limit=1))

    def _provider_output(self, payload):
        self.assertEqual(payload["items"], [self.target])
        profile = profile_from_local_food({
            "unit": "per 100g", "calories": 120, "protein": 5, "fat": 3, "carbs": 15, "sodium": 50,
        })
        spec = self.policy["source_spec"]
        profile["source_details"].update(
            source_id=spec["source_id"], source_policy_revision=0, policy_id=self.policy["policy_id"],
            source_url=spec["source_url"], adapter_version=spec["adapter_version"],
        )
        weight = self.target["estimated_weight_g"]
        return {"items": [{
            "item_id": self.target["item_id"], "item_revision": 0, "status": "accepted", "origin": "web",
            "recognition_context": {"name_zh": self.target["name_zh"], "estimated_weight_g": weight},
            "nutrition_profile": profile, "portion": calculate_portion(profile, weight, portion_source="vision_estimate"),
        }]}

    def _request(self, body=None, **overrides):
        params = {
            "authenticated_user_id": self.scope["user_id"], "scan_context_repository": self.scan,
            "snapshot_repository": self.snapshots, "profile_repository": self.profiles,
            "source_registry": NutritionSourceRegistry([self.policy]), "repository": self.repository,
            "local_lookup": Mock(return_value={"status": "no_local_mapping"}),
            "reviewed_lookup": Mock(return_value=False), "provider_factory": self.provider_factory,
            "official_health": HEALTH,
        }
        return process_coordinated_enrichment(self.body if body is None else body, **(params | overrides))

    def _confirm_other_item(self):
        confirmations = FdcCandidateConfirmationRepository(self.sql, snapshot_repository=self.snapshots)
        return confirmations.record_confirmation(
            authenticated_user_id=self.scope["user_id"], actor_id=self.scope["user_id"],
            scan_id=self.scope["scan_id"], scan_revision=0, idempotency_key="confirm-1",
            confirmation={
                "schema_version": CONFIRMATION_SCHEMA_VERSION,
                "snapshot_digest": self.snapshot["snapshot_digest"], "scan_revision": 0,
                "items": [{"item_id": item["item_id"], "decision": "confirm" if index == 1 else "defer",
                           "candidate_fdc_id": "171688" if index == 1 else None}
                          for index, item in enumerate(self.items)],
            },
        )

    def test_only_proven_miss_spends_quota_and_preview_replays_after_reopen(self):
        response = self._request()
        self.assertEqual(response["status"], "complete")
        self.assertFalse(response["replayed"])
        self.assertEqual(response["item_id"], self.target["item_id"])
        self.assertEqual([entry["item_id"] for entry in response["result"]["items"]], [self.target["item_id"]])
        self.assertEqual(self.provider_factory.call_args.args, ([self.target], []))
        self.sql.close()
        self._open()
        self.assertEqual(self._request(), dict(response, replayed=True))
        self.assertEqual(self._request(self.body | {"idempotency_key": "new-click"}), dict(response, replayed=True))
        self.provider_factory.assert_called_once()
        self.provider.assert_called_once()
        self.assertEqual(self._confirm_other_item()["issued_scan_revision"], 1)
        with self.assertRaises(NutritionEnrichmentRouteError) as stale:
            self._request()
        self.assertEqual(stale.exception.code, "scan_unavailable")
        self.provider.assert_called_once()

    def test_change_in_local_authority_or_client_item_override_cannot_spend_quota(self):
        for body, overrides, code in (
            (self.body | {"item_id": self.items[1]["item_id"]}, {}, "invalid_request"),
            (self.body, {"local_lookup": Mock(return_value={"status": "matched"})}, "official_nutrition_pending"),
            (self.body, {"reviewed_lookup": Mock(return_value=True)}, "official_nutrition_pending"),
        ):
            with self.subTest(code=code, fields=tuple(overrides)), self.assertRaises(NutritionEnrichmentRouteError) as error:
                self._request(body, **overrides)
            self.assertEqual(error.exception.code, code)
        self.provider_factory.assert_not_called()
        self.assertEqual(self._request()["status"], "complete")

    def test_confirmation_during_provider_request_invalidates_the_preview(self):
        def confirm_during_provider(payload):
            self.assertEqual(self._confirm_other_item()["issued_scan_revision"], 1)
            return self._provider_output(payload)

        self.provider.side_effect = confirm_during_provider
        with self.assertRaises(NutritionEnrichmentRepositoryError) as stale:
            self._request()
        self.assertEqual(stale.exception.code, "scan_unavailable")
        self.assertIsNotNone(self.scan.get_scan_context(**(self.scope | {"scan_revision": 1})))
        self.provider.assert_called_once()

    def test_confirmation_first_requires_fresh_evidence_for_the_new_scan_revision(self):
        self.assertEqual(self._confirm_other_item()["issued_scan_revision"], 1)
        for revision, code in ((0, "scan_unavailable"), (1, "official_nutrition_pending")):
            with self.subTest(revision=revision), self.assertRaises(NutritionEnrichmentRouteError) as error:
                self._request(self.body | {"scan_revision": revision})
            self.assertEqual(error.exception.code, code)
        self.provider_factory.assert_not_called()

    def test_coordinated_http_routes_authentication_and_replay(self):
        with patch.dict(os.environ, {"NUTRILENS_SKIP_LOCAL_ENV": "1", "DATABASE_PATH": ""}):
            app = importlib.import_module("app")
        client = app.app.test_client()
        path = "/nutrition/enrichment/coordinated"
        headers = {"Authorization": "Bearer integration-test"}
        with patch.multiple(
            app, nutrition_scan_context_repository=self.scan, fdc_candidate_snapshot_repository=self.snapshots,
            nutrition_profile_repository=self.profiles, coordinated_enrichment_repository=self.repository,
            PRODUCTION_SOURCE_REGISTRY=NutritionSourceRegistry([self.policy]), NUTRITION_DATASET_HEALTH=HEALTH,
            make_local_nutrition_lookup=Mock(return_value=Mock(return_value={"status": "no_local_mapping"})),
            fdc_reviewed_selection_service=Mock(registry=Mock(compatible=Mock(return_value=[]))),
            nutrition_enrichment_provider_factory=self.provider_factory,
        ), patch.object(app, "require_authenticated_user", return_value=None) as authenticate:
            self.assertEqual(client.post(path, json=self.body).status_code, 401)
            authenticate.return_value = self.scope["user_id"]
            with patch.object(app, "coordinated_enrichment_repository", None):
                response = client.post(path, json=self.body, headers=headers)
                self.assertEqual(response.get_json()["error"]["code"], "feature_disabled")
                self.provider_factory.assert_not_called()
            for index in range(2):
                response = client.post(path, json=self.body, headers=headers)
                self.assertEqual(response.status_code, 200)
                body = response.get_json()
                self.assertEqual(body["status"], "complete")
                self.assertEqual(body["replayed"], index == 1)
        self.provider.assert_called_once()
