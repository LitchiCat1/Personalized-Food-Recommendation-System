"""Conservative identity and preparation matching for photographed foods.

Manual search may return substring suggestions. Automatic nutrition grounding
requires a name/official alias match and compatible preparation instead.
"""

import math
import re

from services.food_service import search_foods, searchable_food_aliases


SYNONYMS = {
    "白米飯": "白飯", "米飯": "白飯", "熟白飯": "白飯",
    "台式香腸": "香腸", "烤香腸": "香腸", "豬肉香腸": "香腸",
    "魯肉": "滷肉", "滷肉塊": "滷肉", "滷五花肉塊": "滷五花肉",
    "熟水餃": "水餃", "煮水餃": "水餃", "高麗菜水餃": "水餃",
    "豬肉水餃": "水餃", "豬肉高麗菜水餃": "水餃",
    "陽春麵條": "熟麵條", "白麵條": "熟麵條", "細麵條": "熟麵條",
    "熟白麵條": "熟麵條", "麵條": "熟麵條",
    "黃麵": "油麵", "熟油麵": "油麵",
    "蔥花": "青蔥", "蔥末": "青蔥",
    "滷雞蛋": "滷蛋", "魯蛋": "滷蛋",
    "蔥抓餅": "蔥油餅", "蔥油抓餅": "蔥油餅",
    "大陸妹": "福山萵苣", "小黃瓜": "花胡瓜",
    "小黃瓜片": "花胡瓜", "黃瓜片": "花胡瓜", "毛豆": "毛豆仁",
    "豆乾": "豆干", "滷豆干": "豆干", "炒豆干": "豆干",
    "泡麵(含湯)": "泡麵", "杯麵(含湯)": "杯麵", "沖泡泡麵(含湯)": "泡麵",
    "地瓜葉": "甘藷葉", "番薯葉": "甘藷葉",
    "紅蘿蔔": "胡蘿蔔", "紅蘿蔔絲": "胡蘿蔔",
    "蕃茄": "紅番茄", "番茄": "紅番茄", "牛番茄": "紅番茄",
    "豆芽菜": "綠豆芽", "豆芽": "綠豆芽",
    "黑木耳": "木耳", "木耳絲": "木耳",
    "花椰菜": "青花菜", "綠花椰菜": "青花菜", "青花椰菜": "青花菜",
    "四季豆": "敏豆莢", "敏豆": "敏豆莢",
    "油豆腐": "小三角油豆腐", "三角油豆腐": "小三角油豆腐",
    "茶碗蒸": "蒸蛋",
    "炸薯條": "薯條", "脆薯": "薯條",
    "麥克雞塊": "炸雞塊", "雞塊": "炸雞塊",
    "拿鐵咖啡": "拿鐵", "冰拿鐵": "拿鐵", "熱拿鐵": "拿鐵",
    "黑咖啡": "美式咖啡", "冰美式": "美式咖啡", "熱美式": "美式咖啡",
    "舒肥雞胸肉": "烤雞胸肉", "雞胸肉": "烤雞胸肉",
    "煎鮭魚": "烤鮭魚", "鮭魚排": "烤鮭魚",
    "白煮蛋": "水煮蛋",
    "起司披薩": "披薩", "瑪格麗特披薩": "披薩",
}
PREPARATION_PREFIX = re.compile(r"^(?:蒜香|蒜炒|清炒|清燙|汆燙|涼拌|川燙|紅燒|醬燒|炒|燙)")
EXPLICIT_TARGETS = {
    "水餃": ["熟水餃(高麗菜水餃)", "冷凍豬肉熟水餃"],
    "油麵": ["衛生油麵"],
    "滷蛋": ["雞滷蛋(市售)", "滷蛋平均值"],
    "醃小黃瓜": ["醃漬花胡瓜"],
    "醃黃瓜": ["醃漬花胡瓜"],
    "烤雞腿": ["usda_fndds:2705984"],
    "滷雞腿": ["usda_fndds:2705988"],
    "泡麵": ["usda_fndds:2709152"],
    "杯麵": ["usda_fndds:2709152"],
    "速食麵": ["usda_fndds:2709152"],
    "豆干": ["小方豆干"],
    "荷包蛋": ["荷包蛋(不加油)"],
    "茄子": ["長茄子", "圓茄子"],
    "高麗菜": ["甘藍(圓球形)", "甘藍(圓球形)(2021年取樣)"],
    "空心菜": ["水蕹菜", "蕹菜(土植)(1月取樣)"],
    "青江菜": ["青江菜(土植)(3月取樣)", "青江菜(土植)(4月取樣)"],
    "小白菜": ["小白菜(土植)(3月取樣)", "小白菜(土植)(1月取樣)"],
    "油菜": ["油菜(有機)", "油菜心"],
    "A菜": ["本島萵苣(土植)(3月取樣)", "本島萵苣(土植)(1月取樣)"],
    "萵苣": ["本島萵苣(土植)(3月取樣)", "本島萵苣(土植)(1月取樣)"],
    "青花菜": ["青花菜(2021年取樣)", "花椰菜"],
    "蒸蛋": ["蒸蛋平均值", "蒸蛋(電鍋)", "蒸蛋(市售)"],
    "苦瓜": ["苦瓜(青皮)", "苦瓜(白皮)"],
    "杏鮑菇": ["杏鮑菇平均值", "杏鮑菇(中)"],
    "海帶": ["海帶結", "海帶絲", "海帶卷"],
    # Tier-2 USDA FNDDS reviewed bilingual targets (Western, fast food, bakery, cooked meats)
    "薯條": ["usda_fndds:2709456"],
    "炸雞塊": ["usda_fndds:2706092"],
    "披薩": ["usda_fndds:2708618"],
    "可頌": ["usda_fndds:2707678"],
    "貝果": ["usda_fndds:2707684"],
    "鬆餅": ["usda_fndds:2708304"],
    "甜甜圈": ["usda_fndds:2708063"],
    "拿鐵": ["usda_fndds:2710386"],
    "美式咖啡": ["usda_fndds:2710375"],
    "烤雞胸肉": ["usda_fndds:2705956"],
    "烤鮭魚": ["usda_fndds:2706286"],
    "水煮蛋": ["usda_fndds:2707154"],
    "炒蛋": ["usda_fndds:2707198"],
    "凱撒沙拉": ["usda_fndds:2709591"],
}

# Reviewed links to individual imported records, never model translations.
AUDITED_BILINGUAL_TARGETS = {
    "全脂牛奶": ("usda_fndds:2705385", "Milk, whole"),
}
# FNDDS 2021-2023 source identities, not fuzzy translations or model aliases.
# Only raw, unbranded fruit with no separately identified variant is covered.
_REVIEWED_RAW_FNDDS_TARGETS = {
    "藍莓": (2709275, "63203010", "Blueberries, raw"),
    "黑莓": (2709273, "63201010", "Blackberries, raw"),
    "覆盆莓": (2709281, "63219000", "Raspberries, raw"),
    "覆盆子": (2709281, "63219000", "Raspberries, raw"),
}
CORE_NUTRIENTS = ("calories", "protein", "carbs", "fat", "sodium")
OPTIONAL_NUTRIENTS = ("fiber", "sugar", "saturated_fat", "trans_fat")
STATES = {"raw", "dry", "prepared"}


def _valid_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def food_identity(name):
    name = str(name or "").strip().replace("（", "(").replace("）", ")")
    # Keep fillings, flavours and brands. Only these reviewed annotations are
    # metadata; removing arbitrary parentheses erases nutritional identity.
    name = re.sub(r"\((?:USDA參考|市售|熟)\)", "", name).replace("平均值", "")
    if name in EXPLICIT_TARGETS or name in SYNONYMS:
        return SYNONYMS.get(name, name)
    name = PREPARATION_PREFIX.sub("", name)
    return SYNONYMS.get(name, name)


def _named_state(name):
    if any(token in name for token in ("乾麵條", "未沖泡", "未煮", "乾品")):
        return "dry"
    if name.startswith("生"):
        return "raw"
    if any(token in name for token in ("白飯", "米飯", "熟", "炒", "燙", "滷", "魯", "烤", "煮", "炸", "煎", "燉", "沖泡", "荷包蛋")):
        return "prepared"
    return None


def _named_method(name):
    for method, tokens in (
        ("deep_fried", ("油炸", "酥炸", "炸")),
        ("stir_fried", ("炒",)),
        ("boiled", ("清燙", "汆燙", "川燙", "燙", "水煮", "煮水餃")),
        ("pan_fried", ("煎", "荷包蛋")),
        ("roasted", ("烤",)),
        ("braised", ("滷", "魯", "燉", "紅燒", "醬燒")),
        ("steamed", ("蒸",)),
        ("mixed", ("涼拌",)),
    ):
        if any(token in name for token in tokens):
            return method
    return None


def _profile_method(food, *, record_key=None):
    method = food.get("preparation_method")
    if method and method != "unknown":
        return method
    named = _named_method(str(food.get("name_zh") or ""))
    if named:
        return named
    if food.get("name_zh") in ("熟水餃(高麗菜水餃)", "冷凍豬肉熟水餃"):
        return "boiled"
    # Existing reviewed mapping is a generic cooked pork reference, not an
    # assertion that the US recipe equals Taiwanese braised pork.
    if food.get("fdc_id") == 2705901:
        return "braised"
    # Reviewed TFDA record A0550601 is cooked white rice prepared in an
    # electric rice cooker. The dataset omits its method enum; keep this
    # equivalence tied to the exact official record and its documented basis.
    if (record_key == "白飯" and food.get("source") == "TFDA"
            and food.get("code") == "A0550601" and food.get("name_zh") == "白飯"
            and "白米加1.1倍的去離子水,用電鍋烹煮" in str(food.get("description") or "")):
        return "steamed"
    if food.get("source") == "USDA FNDDS":
        en_text = f"{food.get('name_en') or ''} {food.get('description') or ''}".lower()
        if any(tok in en_text for tok in ("french fries", "deep fried", "fried", "nugget")):
            return "deep_fried"
        if any(tok in en_text for tok in ("roasted", "baked", "broiled", "grilled")):
            return "roasted"
        if any(tok in en_text for tok in ("hard boiled", "boiled", "poached")):
            return "boiled"
        if any(tok in en_text for tok in ("scrambled", "stir-fried", "stir fried")):
            return "stir_fried"
        if any(tok in en_text for tok in ("stewed", "braised")):
            return "braised"
        if "steamed" in en_text:
            return "steamed"
    return None


def _profile_state(food):
    state = food.get("food_state")
    if isinstance(state, str) and state in STATES:
        return state
    description = str(food.get("description") or "").lower()
    if any(token in description for token in ("乾麵條", "(dry)", "uncooked", "unprepared")):
        return "dry"
    if "樣品狀態:生" in description or "樣品狀態：生" in description:
        return "raw"
    if "樣品狀態:熟" in description or any(token in description for token in ("cooked", "prepared", "roasted", "stewed")):
        return "prepared"
    named = _named_state(str(food.get("name_zh") or ""))
    if named:
        return named
    if food.get("category") in ("蔬菜類", "豆類", "肉類", "魚貝類", "蛋類"):
        if not any(token in description for token in ("醃", "泡菜", "熟", "炒", "煮")):
            return "raw"
    return None


def _matches_reviewed_raw_fndds_target(key, food, target, item):
    if target is None:
        return False
    fdc_id, food_code, english = target
    return (
        key == f"usda_fndds:{fdc_id}"
        and food.get("fdc_id") == fdc_id
        and food.get("food_code") == food_code
        and food.get("source") == "USDA FNDDS"
        and food.get("reference_only") is True
        and food.get("name_en") == english
        and food.get("description") == english
        and food.get("unit") == "per 100g"
        and food.get("food_state") in (None, "raw")
        and item.get("food_state") == "raw"
        and item.get("preparation_method") in (None, "unknown")
        and item.get("components_scope") == "food_only"
        and item.get("brand") is None
        and item.get("variant") is None
    )


def reviewed_catalog_search_terms(database):
    terms = {}
    for name, (key, english) in AUDITED_BILINGUAL_TARGETS.items():
        row = database.get(key, {})
        if row.get("source") == "USDA FNDDS" and row.get("name_en") == english:
            terms.setdefault(key, []).append(name)
    raw_item = {"food_state": "raw", "components_scope": "food_only"}
    for name, target in _REVIEWED_RAW_FNDDS_TARGETS.items():
        key = f"usda_fndds:{target[0]}"
        if _matches_reviewed_raw_fndds_target(key, database.get(key, {}), target, raw_item):
            terms.setdefault(key, []).append(name)
    return terms


def food_scope_compatible(food, name, target_scope):
    source_scope = food.get("components_scope")
    if source_scope in (None, "unknown") and "含湯" in str(food.get("name_zh") or ""):
        source_scope = "whole_dish_with_broth"
    if "含湯" in name:
        if target_scope not in (None, "unknown", "whole_dish_with_broth"):
            return False
        target_scope = "whole_dish_with_broth"
    # A combined portion needs positive evidence of the same scope in the source.
    combined_scopes = ("whole_dish_with_broth", "with_sides")
    if source_scope in combined_scopes or target_scope in combined_scopes:
        return source_scope == target_scope
    return source_scope in (None, "unknown") or target_scope in (None, "unknown", source_scope)


def _preparation_notes(food, item, *, record_key=None):
    name = str(item.get("name_zh") or "")
    combined = " ".join(str(food.get(field) or "") for field in ("name_zh", "name_en", "description"))
    state = item.get("food_state")
    if state not in (None, "unknown", "raw", "dry", "prepared"):
        return None
    if state == "unknown":
        state = None
    named_state = _named_state(name)
    if state and named_state and state != named_state:
        return None
    state = state or named_state
    profile_state = _profile_state(food)
    notes = []
    allow_raw_tfda_produce = (
        state == "prepared"
        and profile_state == "raw"
        and food.get("source", "TFDA") == "TFDA"
        and food.get("category") in ("蔬菜類", "菇類", "藻類")
    )
    if state and profile_state and state != profile_state:
        if allow_raw_tfda_produce:
            notes.append("採 TFDA 原態食材參考值，未包含烹調用油、醬料與鹽分")
        else:
            return None
    if profile_state in ("raw", "dry") and state is None:
        return None
    if food.get("food_state") is not None and (not isinstance(food["food_state"], str) or food["food_state"] not in STATES):
        return None
    method = item.get("preparation_method")
    named_method = _named_method(name)
    if method in (None, "unknown"):
        method = named_method
    elif named_method and named_method != method:
        return None
    source_method = _profile_method(food, record_key=record_key)
    is_curated_usda_target = (
        food.get("source") == "USDA FNDDS"
        and record_key in EXPLICIT_TARGETS.get(food_identity(name), [])
    )
    if method and method != source_method:
        if allow_raw_tfda_produce and method != "deep_fried" and source_method is None:
            pass
        elif is_curated_usda_target and method != "deep_fried":
            pass
        else:
            return None
    if source_method and not method and food_identity(name) not in EXPLICIT_TARGETS:
        source_names = [food.get("name_zh"), *searchable_food_aliases(food)]
        if name not in source_names:
            return None
    if not food_scope_compatible(food, name, item.get("components_scope")):
        return None
    if "水餃" in name:
        fillings = ("韭菜", "高麗菜", "玉米", "鮮蝦", "泡菜")
        target_fillings = {value for value in fillings if value in name}
        source_fillings = {value for value in fillings if value in str(food.get("name_zh") or "")}
        if target_fillings and target_fillings != source_fillings:
            return None
    if any(token in combined for token in ("醃漬", "鹽漬", "泡菜")) and not any(token in name for token in ("醃", "漬", "泡菜", "酸菜")):
        return None
    if state == "prepared":
        if any(token in combined for token in ("濃縮", "湯塊", "乾麵條", "(dry)", "uncooked")):
            return None
        if "麵" in name and _valid_number(food.get("water")) and food["water"] < 45:
            return None
    if food.get("reference_only"):
        notes.append("營養採 USDA 一般食物參考值；實際配方、含水量、油鹽與品牌可能不同，請確認")
    if food_identity(name) == "水餃" and "高麗菜" not in name:
        notes.append("照片無法確認水餃內餡，暫採熟高麗菜水餃參考值，請確認內餡與總重量")
    if food_identity(name) == "豆干":
        notes.append("採 TFDA 小方豆干參考值，未包含另外拌炒的油、醬汁或其他配料")
    if name == "荷包蛋" and food.get("name_zh") == "荷包蛋(不加油)":
        notes.append("採不加油荷包蛋參考值，不含額外煎蛋用油")
    return notes


def find_vision_food_matches(storage, database, item, user_id, build_custom_food_search_result, *, diagnostics=None):
    name = str(item.get("name_zh") or "").strip()
    identity = food_identity(name)
    # Model alternatives may contain other dishes or just one ingredient. They
    # cannot redefine a recognized food (rice is not an alias of pork rice).
    identities = {name, identity}
    explicit = EXPLICIT_TARGETS.get(identity, [])
    bilingual = AUDITED_BILINGUAL_TARGETS.get(name)
    reviewed_raw = _REVIEWED_RAW_FNDDS_TARGETS.get(name)
    candidates = []
    if user_id:
        for result in search_foods(storage, {}, name, 50, user_id, build_custom_food_search_result):
            if food_identity(result.get("name_zh")) == identity:
                candidates.append((result.get("key"), result, -1, True))
    for key, food in database.items():
        names = [food.get("name_zh", key), *searchable_food_aliases(food)]
        exact = any(value in identities for value in names)
        normalized = any(food_identity(value) == identity for value in names)
        reviewed = (bool(bilingual and key == bilingual[0] and food.get("name_en") == bilingual[1])
                    or _matches_reviewed_raw_fndds_target(key, food, reviewed_raw, item))
        if key in explicit or exact or normalized or reviewed:
            priority = 0 if key in explicit or name in names else 1 if exact else 2
            candidates.append((key, food, priority, False))

    matches = []
    rejected = {"incompatible": 0, "incomplete_profile": 0, "source_conflict": 0}
    for key, food, priority, custom in candidates:
        if food.get("nutrition_basis_status") == "conflicting":
            rejected["source_conflict"] += 1
            continue
        notes = _preparation_notes(food, item, record_key=key)
        if notes is None:
            rejected["incompatible"] += 1
            continue
        unit = food.get("unit", "per 100g")
        if unit not in ("per 100g", "per serving"):
            rejected["incomplete_profile"] += 1
            continue
        if unit == "per serving" and (not _valid_number(food.get("serving_size_g")) or food["serving_size_g"] <= 0):
            rejected["incomplete_profile"] += 1
            continue
        if not all(_valid_number(food.get(field)) for field in CORE_NUTRIENTS):
            rejected["incomplete_profile"] += 1
            continue
        if any(food.get(field) is not None and not _valid_number(food[field]) for field in OPTIONAL_NUTRIENTS):
            rejected["incomplete_profile"] += 1
            continue
        result = dict(food, key=key, source=food.get("source", "TFDA"), match_notes=notes)
        if unit == "per serving":
            scale = 100 / food["serving_size_g"]
            for field in CORE_NUTRIENTS + OPTIONAL_NUTRIENTS:
                if result.get(field) is not None:
                    result[field] *= scale
            result["unit"] = "per 100g"
            if any(result.get(field) is not None and not _valid_number(result[field]) for field in CORE_NUTRIENTS + OPTIONAL_NUTRIENTS):
                rejected["incomplete_profile"] += 1
                continue
        # TFDA is primary; USDA is used only when no compatible TFDA identity
        # remains after preparation and unit checks.
        rank = (0 if custom else 2 if food.get("source") == "USDA FNDDS" else 1, priority,
                explicit.index(key) if key in explicit else len(explicit),
                "平均值" not in food.get("name_zh", ""), len(food.get("name_zh", "")))
        matches.append((rank, result))
    if diagnostics is not None:
        status = ("matched" if matches else "source_conflict" if rejected["source_conflict"]
                  else "incomplete_profile" if rejected["incomplete_profile"]
                  else "incompatible" if candidates else "no_local_mapping")
        diagnostics.update(status=status, candidate_count=len(candidates), compatible_count=len(matches),
                           rejected_counts=rejected)
    return [result for _rank, result in sorted(matches, key=lambda row: row[0])][:5]
