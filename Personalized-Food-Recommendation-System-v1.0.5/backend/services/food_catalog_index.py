"""Local candidate retrieval for the bundled official food datasets."""

from collections import defaultdict
import re
import unicodedata

from services.fndds_candidate_terms import generate_fndds_candidate_terms, primary_fndds_candidate_terms
from services.food_service import searchable_food_aliases
from services.vision_nutrition_service import _profile_method, _profile_state, food_identity, food_scope_compatible


_RAW_TOMATO_CANDIDATES = {
    "番茄": ("E74001", "E74003", "E74004", "E74006"),
    "大番茄": ("E74001", "E74003"),
    "小番茄": ("E74004", "E74006"),
    "紅色小番茄": ("E74004",),
    "橙色小番茄": ("E74006",),
}
_RAW_TOMATO_ROW_NAMES = {
    "E74001": "大番茄平均值(紅色系)",
    "E74003": "大番茄平均值(綠色系)",
    "E74004": "小番茄平均值(紅色系)",
    "E74006": "小番茄平均值(橙色系)",
}
_TFDA_SAMPLE_SUFFIX = re.compile(r"\((?:有機|[0-9]{4}年取樣)\)$")


def _candidate_food_state(row):
    if row.get("source") == "USDA FNDDS":
        title = (row.get("name_en") or "").casefold()
        if re.search(r",\s*raw(?:\s*,|$)", title):
            return "raw"
        if re.match(r"(?:fried|boiled|steamed|baked|grilled)\s", title):
            return "prepared"
    return _profile_state(row)


def _is_preserved_name(value):
    return bool(re.search(r"醃|漬|泡菜|酸菜|\bpickl(?:e[ds]?|ing)\b", value, re.I))


def normalize_catalog_query(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


class FoodCatalogIndex:
    def __init__(self, database, reviewed_terms=None):
        self._database = database
        reviewed_terms = reviewed_terms or {}
        entries = defaultdict(dict)
        identifiers = defaultdict(dict)
        for key, row in database.items():
            names = (key, row.get("name_zh"), row.get("name_en"),
                     *searchable_food_aliases(row), *reviewed_terms.get(key, ()))
            for name in names:
                term = normalize_catalog_query(name) if isinstance(name, str) else ""
                if term:
                    entries[term][key] = row
            for field in ("code", "food_code", "fdc_id"):
                value = row.get(field)
                if value is not None:
                    identifiers[normalize_catalog_query(str(value))][key] = row
        self._entries = dict(entries)
        self._identifiers = dict(identifiers)
        candidate_entries = defaultdict(dict)
        for key, terms in generate_fndds_candidate_terms(database).items():
            for term in terms:
                candidate_entries[normalize_catalog_query(term)][key] = database[key]
        self._candidate_entries = dict(candidate_entries)
        self.record_count = len(database)

    def raw_tomato_candidates(self, item, *, limit=5):
        """Return reviewed references, or None for an unrelated scan name."""
        name = normalize_catalog_query(item.get("name_zh") or "").replace("蕃茄", "番茄").removeprefix("生")
        codes = _RAW_TOMATO_CANDIDATES.get(name)
        if codes is None:
            return None
        if (item.get("food_state") != "raw" or item.get("components_scope") != "food_only"
                or item.get("preparation_method") not in (None, "unknown", "mixed")
                or item.get("brand") is not None or item.get("variant") is not None):
            return []
        rows = []
        for code in codes:
            for key, row in self._identifiers.get(code.casefold(), {}).items():
                if (row.get("source") == "TFDA" and row.get("code") == code
                        and row.get("name_zh") == _RAW_TOMATO_ROW_NAMES[code]
                        and "樣品狀態:生" in (row.get("description") or "")):
                    rows.append((key, row))
        return self._references(rows[:limit])

    def match_priority(self, query, key):
        term = normalize_catalog_query(query)
        if key in self._identifiers.get(term, {}) or key in self._entries.get(term, {}):
            return 0
        if key in self._candidate_entries.get(term, {}):
            return 1
        return 2

    def search(self, query):
        term = normalize_catalog_query(query)
        if not term:
            return []
        matches = dict(self._identifiers.get(term, {}))
        matches.update(self._entries.get(term, {}))
        matches.update(self._candidate_entries.get(term, {}))
        if not term.isdecimal():
            for name, rows in self._entries.items():
                if term in name:
                    matches.update(rows)
        return list(matches.items())

    def scan_candidates(self, name, *, components_scope=None, food_state=None, preparation_method=None,
                        matched_keys=None, limit=5):
        """Provide source references for manual review, never nutrition values."""
        if matched_keys is None:
            query = normalize_catalog_query(name)
            queries = [query]
            base_name = food_identity(query)
            if food_state == "raw":
                base_name = base_name.removeprefix("生")
            elif food_state == "prepared":
                base_name = base_name.removeprefix("熟")
            if base_name and base_name != query:
                queries.append(base_name)
            rows = {}
            for term in queries:
                rows.update(self.search(term))

            def rank(key, row):
                name_zh = normalize_catalog_query(row.get("name_zh") or key)
                if row.get("source") == "TFDA" and _TFDA_SAMPLE_SUFFIX.sub("", name_zh) in queries:
                    identity_rank = 0
                else:
                    identity_rank = min(self.match_priority(term, key) for term in queries)
                primary_terms = primary_fndds_candidate_terms(row.get("name_en") or "")
                source_state = _candidate_food_state(row)
                return (identity_rank, source_state != food_state if food_state else False,
                        identity_rank == 1 and not any(term in primary_terms for term in queries),
                        row.get("source") != "TFDA",
                        normalize_catalog_query(row.get("name_en") or "").count(",") if food_state else 0,
                        len(name_zh), key)

            has_state = food_state in ("raw", "prepared", "dry")
            eligible = []
            for key, row in rows.items():
                source_state = _candidate_food_state(row)
                source_method = _profile_method(row, record_key=key)
                source_label = " ".join(str(row.get(field) or "") for field in ("name_zh", "name_en", "description"))
                if has_state and source_state and source_state != food_state:
                    continue
                if has_state and not _is_preserved_name(name) and _is_preserved_name(source_label):
                    continue
                if preparation_method not in (None, "unknown") and source_method and preparation_method != source_method:
                    continue
                name_zh = normalize_catalog_query(row.get("name_zh") or key)
                name_en = normalize_catalog_query(row.get("name_en") or "")
                identity_rank = min(self.match_priority(term, key) for term in queries)
                if (identity_rank == 2 and not any(term in name_zh or term in name_en for term in queries)):
                    continue
                if (components_scope == "food_only" and row.get("source") == "USDA FNDDS"
                        and identity_rank == 1 and not set(queries).intersection(primary_fndds_candidate_terms(name_en))):
                    continue
                eligible.append((key, row))
            rows = sorted(eligible, key=lambda entry: rank(*entry))
        else:
            rows = [(key, self._database[key]) for key in matched_keys if key in self._database]
        rows = [(key, row) for key, row in rows if food_scope_compatible(row, name, components_scope)]
        return self._references(rows[:limit])

    @staticmethod
    def _references(rows):
        return [{"key": key, "name_zh": row.get("name_zh") or key,
                 "name_en": row.get("name_en") or "", "source": row.get("source", "TFDA")}
                for key, row in rows]
