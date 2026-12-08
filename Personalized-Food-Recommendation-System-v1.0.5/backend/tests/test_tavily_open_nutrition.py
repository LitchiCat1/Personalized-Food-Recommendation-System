import os
import sys
import unittest
from unittest.mock import patch

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from services.tavily_open_nutrition_service import (
    TavilyOpenNutritionError,
    clear_open_nutrition_cache,
    scale_nutrition_for_grams,
    search_open_web_nutrition,
)


class TavilyOpenNutritionServiceTests(unittest.TestCase):
    def setUp(self):
        clear_open_nutrition_cache()

    def test_search_and_extract_with_cache(self):
        fake_tavily = {
            "answer": "超商香草烤雞胸肉每100克熱量130大卡、蛋白質23克、脂肪2.5克、碳水3.5克、鈉480毫克。",
            "results": [
                {
                    "title": "7-11 雞胸肉營養標示",
                    "url": "https://example.com/711-chicken",
                    "content": "每份115g，每100g：熱量130大卡、蛋白質23g、脂肪2.5g、碳水3.5g、鈉480mg",
                }
            ],
        }
        fake_ai = {
            "found": True,
            "food_name": "香草烤雞胸肉",
            "nutrition_per_100g": {
                "calories": 130,
                "protein": 23.0,
                "fat": 2.5,
                "carbs": 3.5,
                "fiber": 0.0,
                "sugar": 1.0,
                "sodium": 480,
            },
            "reference_note": "依據公開營養標示每 100g 數據",
            "confidence": 0.85,
            "source_urls": ["https://example.com/711-chicken"],
        }

        with patch("services.tavily_open_nutrition_service._search_tavily_web", return_value=fake_tavily) as mock_search, \
             patch("services.tavily_open_nutrition_service._call_ai_extractor", return_value=fake_ai) as mock_ai:
            first = search_open_web_nutrition("香草烤雞胸肉", tavily_api_key="test-key")
            self.assertTrue(first["found"])
            self.assertFalse(first["cached"])
            self.assertEqual(first["nutrition_per_100g"]["calories"], 130.0)
            self.assertEqual(first["nutrition_per_100g"]["protein"], 23.0)
            self.assertEqual(len(first["sources"]), 1)
            self.assertEqual(first["sources"][0]["url"], "https://example.com/711-chicken")
            self.assertEqual(mock_search.call_count, 1)
            self.assertEqual(mock_ai.call_count, 1)

            # Second call should hit cache without calling Tavily or AI again
            second = search_open_web_nutrition("香草烤雞胸肉", tavily_api_key="test-key")
            self.assertTrue(second["cached"])
            self.assertEqual(mock_search.call_count, 1)
            self.assertEqual(mock_ai.call_count, 1)

    def test_macro_mismatch_adds_warning(self):
        fake_tavily = {
            "results": [{"title": "Blog", "url": "https://example.com/blog", "content": "..."}]
        }
        fake_ai = {
            "found": True,
            "food_name": "測試點心",
            "nutrition_per_100g": {
                "calories": 500,
                "protein": 5,
                "fat": 5,
                "carbs": 10,
                "fiber": None,
                "sugar": None,
                "sodium": 200,
            },
            "reference_note": "部落格文章",
            "confidence": 0.5,
            "source_urls": ["https://example.com/blog"],
        }
        with patch("services.tavily_open_nutrition_service._search_tavily_web", return_value=fake_tavily), \
             patch("services.tavily_open_nutrition_service._call_ai_extractor", return_value=fake_ai):
            res = search_open_web_nutrition("測試點心", tavily_api_key="test-key")
            self.assertTrue(res["found"])
            self.assertTrue(any("落差" in w for w in res["warnings"]))

    def test_not_found_returns_false_and_not_cached(self):
        fake_tavily = {"results": []}
        fake_ai = {"found": False, "nutrition_per_100g": {}}
        with patch("services.tavily_open_nutrition_service._search_tavily_web", return_value=fake_tavily), \
             patch("services.tavily_open_nutrition_service._call_ai_extractor", return_value=fake_ai):
            res = search_open_web_nutrition("不存在的神秘食物", tavily_api_key="test-key")
            self.assertFalse(res["found"])

    def test_missing_key_raises(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": ""}, clear=False):
            with self.assertRaises(TavilyOpenNutritionError) as ctx:
                search_open_web_nutrition("珍奶")
            self.assertEqual(ctx.exception.code, "not_configured")

    def test_scale_nutrition_for_grams(self):
        scaled = scale_nutrition_for_grams(
            {"calories": 200, "protein": 10.0, "fat": 5.0, "carbs": 30.0, "fiber": None, "sugar": 4.0, "sodium": 400},
            150,
        )
        self.assertEqual(scaled["calories"], 300.0)
        self.assertEqual(scaled["protein"], 15.0)
        self.assertEqual(scaled["sodium"], 600.0)
        self.assertIsNone(scaled["fiber"])


if __name__ == "__main__":
    unittest.main()
