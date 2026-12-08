"""Exercise the search index against the bundled TFDA and USDA datasets."""

from pathlib import Path
import unittest

from services.food_catalog_index import FoodCatalogIndex
from services.food_service import search_foods
from services.nutrition_database_service import load_official_nutrition_dataset
from services.vision_nutrition_service import find_vision_food_matches, reviewed_catalog_search_terms


BASE = Path(__file__).resolve().parents[1]


class FoodCatalogIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tfda = load_official_nutrition_dataset(BASE, "TFDA")["foods"]
        cls.usda = load_official_nutrition_dataset(BASE, "USDA FNDDS")["foods"]
        cls.database = cls.tfda | cls.usda
        cls.index = FoodCatalogIndex(cls.database, reviewed_catalog_search_terms(cls.database))

    def keys(self, query):
        return {key for key, _row in self.index.search(query)}

    def test_both_bundled_catalogs_are_fully_indexed(self):
        self.assertEqual((len(self.tfda), len(self.usda)), (2213, 5431))
        self.assertEqual(self.index.record_count, len(self.tfda) + len(self.usda))
        unreachable = [key for key, row in self.database.items()
                       if dict(self.index.search(key)).get(key) != row]
        self.assertEqual(unreachable, [])

    def test_names_and_substrings_are_searchable_in_both_languages(self):
        self.assertIn("白飯", self.keys("白飯"))
        self.assertIn("花胡瓜(有機)", self.keys("花胡"))
        self.assertIn("usda_fndds:2709275", self.keys("Blueberries, raw"))
        self.assertIn("usda_fndds:2709275", self.keys("blueberr"))

    def test_fullwidth_query_and_case_are_normalized(self):
        self.assertEqual(self.keys("　ＢＬＵＥＢＥＲＲＩＥＳ，　ＲＡＷ　"), self.keys("Blueberries, raw"))
        self.assertEqual(self.keys("花胡瓜（有機）"), self.keys("花胡瓜(有機)"))

    def test_usda_numeric_food_id_returns_the_original_row(self):
        key = "usda_fndds:2709275"
        for query in ("2709275", "63203010"):
            with self.subTest(query=query):
                self.assertEqual(dict(self.index.search(query)), {key: self.usda[key]})
        self.assertEqual(self.keys("270927"), set())

    def test_cucumber_aliases_preserve_real_collisions_and_exclude_croaker(self):
        matches = dict(self.index.search("小黃瓜"))
        self.assertIn("花胡瓜(有機)", matches)
        self.assertIn("醃漬花胡瓜", matches)
        self.assertNotIn("小黃魚(含皮)", matches)
        self.assertNotIn("小黃魚(去皮)", matches)
        self.assertIn("小黃魚(含皮)", self.keys("黃魚"))
        self.assertIn("小黃瓜", self.tfda["小黃魚(含皮)"]["aliases"])

    def test_multiple_names_do_not_repeat_one_row(self):
        keys = [key for key, _row in self.index.search("白飯")]
        self.assertEqual(len(keys), len(set(keys)))

    def test_reviewed_names_point_to_the_same_original_row(self):
        key = "usda_fndds:2709275"
        self.assertEqual(dict(self.index.search("藍莓"))[key], self.usda[key])

    def test_pending_candidate_benchmark(self):
        cases = {
            "小黃瓜": "花胡瓜(有機)", "鷹嘴豆": "usda_fndds:2707416",
            "扁豆": "usda_fndds:2707425", "藜麥": "usda_fndds:2708400",
            "覆盆子": "usda_fndds:2709281", "蕎麥": "usda_fndds:2708362",
            "花生醬": "usda_fndds:2707537", "鳳梨": "usda_fndds:2709260",
            "茄子": "usda_fndds:2709929",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                keys = [row["key"] for row in self.index.scan_candidates(name)]
                self.assertLessEqual(len(keys), 5)
                self.assertIn(expected, keys)
        self.assertEqual(self.index.scan_candidates("魚香茄子煲"), [])
        self.assertNotIn("usda_fndds:2709260", [row["key"] for row in self.index.scan_candidates("蘋果")])

    def test_generic_raw_tomato_candidates_are_reviewed_tfda_averages(self):
        item = {"food_state": "raw", "components_scope": "food_only", "preparation_method": "unknown"}
        cases = {
            "番茄": ["E74001", "E74003", "E74004", "E74006"],
            "生蕃茄": ["E74001", "E74003", "E74004", "E74006"],
            "大番茄": ["E74001", "E74003"],
            "小蕃茄": ["E74004", "E74006"],
            "紅色小番茄": ["E74004"],
            "橙色小番茄": ["E74006"],
        }
        for name, expected_codes in cases.items():
            with self.subTest(name=name):
                rows = self.index.raw_tomato_candidates(dict(item, name_zh=name))
                self.assertEqual([self.tfda[row["key"]]["code"] for row in rows], expected_codes)
                self.assertTrue(all(set(row) == {"key", "name_zh", "name_en", "source"} for row in rows))

        for changes in ({"food_state": "prepared"}, {"components_scope": "with_sides"},
                        {"preparation_method": "boiled"}, {"brand": "Example"}, {"variant": "牛番茄"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.index.raw_tomato_candidates(dict(item, name_zh="番茄", **changes)), [])
        for name in ("牛番茄", "番茄炒蛋", "番茄醬"):
            with self.subTest(name=name):
                self.assertIsNone(self.index.raw_tomato_candidates(dict(item, name_zh=name)))

        for name, code in (("牛番茄", "E7400101"), ("聖女小番茄", "E7400401")):
            with self.subTest(name=name):
                matches = find_vision_food_matches(
                    None, self.database, dict(item, name_zh=name), None, None,
                )
                self.assertEqual(self.tfda[matches[0]["key"]]["code"], code)

    def test_scan_candidates_keep_source_food_state_and_prefer_relevant_rows(self):
        cases = (
            ("茄子", "prepared", "stir_fried", "usda_fndds:2709930",
             ("usda_fndds:2709785", "usda_fndds:2710081", "龍葵", "usda_fndds:2710049")),
            ("花胡瓜", "raw", "mixed", "花胡瓜(有機)", ("醃漬花胡瓜", "usda_fndds:2709928")),
            ("熟義大利麵", "prepared", "boiled", "usda_fndds:2708357", ("usda_fndds:2706422",)),
            ("青花菜", "prepared", "boiled", "usda_fndds:2709647",
             ("usda_fndds:2709643", "青花菜(2021年取樣)")),
            ("青花菜", "raw", "unknown", "青花菜(2021年取樣)", ("usda_fndds:2709647",)),
        )
        for name, state, method, expected, excluded in cases:
            with self.subTest(name=name, state=state):
                keys = [row["key"] for row in self.index.scan_candidates(
                    name, components_scope="food_only", food_state=state, preparation_method=method,
                )]
                self.assertIn(expected, keys)
                self.assertTrue(set(excluded).isdisjoint(keys))
                if name != "青花菜":
                    self.assertEqual(keys[0], expected)

        self.assertIn("醃漬花胡瓜", self.keys("花胡瓜"))
        self.assertIn("usda_fndds:2709785", self.keys("茄子"))

    def test_generated_chinese_terms_retrieve_original_manual_candidates(self):
        for query, key in (("鷹嘴豆", "usda_fndds:2707416"), ("扁豆", "usda_fndds:2707425")):
            with self.subTest(query=query):
                self.assertIs(dict(self.index.search(query))[key], self.usda[key])
                self.assertEqual(self.index.match_priority(query, key), 1)
                self.assertNotIn(query, self.usda[key]["aliases"])
                self.assertEqual(find_vision_food_matches(None, {key: self.usda[key]},
                                 {"name_zh": query, "food_state": "prepared"}, None, None), [])

    def test_generated_candidates_keep_source_order_and_disclose_the_original_title(self):
        key = "usda_fndds:2707416"
        tfda = {"name_zh": "鷹嘴豆", "source": "TFDA"}
        database = {"local": tfda, key: self.usda[key]}
        rows = search_foods(None, database, "鷹嘴豆", 2, None, None,
                            catalog_index=FoodCatalogIndex(database))
        self.assertEqual([row["key"] for row in rows], ["local", key])
        self.assertEqual(rows[1]["name_en"], self.usda[key]["name_en"])
        self.assertEqual(rows[1]["source"], "USDA FNDDS")
