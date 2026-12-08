"""Open-web Tavily nutrition search (Tier 3 fallback after TFDA and USDA).

Uses Tavily Search API to retrieve public nutrition information for foods not
found in local TFDA or USDA FNDDS datasets, then uses the configured AI model
to audit and extract structured per-100g nutrition values with source citations.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Any

import requests

from services.ai_relay_service import get_relay_config, relay_chat
from services.nutrition_label_service import (
    call_gemini_with_rotation,
    gemini_generate_url,
    gemini_headers,
    get_gemini_models,
)
from services.strict_json_service import parse_strict_model_json


TAVILY_SEARCH_URL = "https://api.tavily.com/search"
CACHE_TTL_SECONDS = 6 * 60 * 60
_CACHE_LOCK = threading.Lock()
_RESULT_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

NUTRIENT_LIMITS_PER_100G = {
    "calories": 950.0,
    "protein": 100.0,
    "fat": 100.0,
    "carbs": 100.0,
    "fiber": 100.0,
    "sugar": 100.0,
    "sodium": 40000.0,
}


class TavilyOpenNutritionError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.code = code
        self.status_code = status_code
        super().__init__(message)


def _normalize_query(food_name: str) -> str:
    return " ".join(str(food_name or "").strip().split())


def _safe_number(value: Any, max_value: float, digits: int = 1) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            value = float(cleaned)
        except ValueError:
            return None
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if value < 0 or value > max_value:
        return None
    return round(float(value), digits)


def _search_tavily_web(food_name: str, api_key: str, timeout: float = 15.0) -> dict[str, Any]:
    query = f"{food_name} 營養標示 熱量 蛋白質 脂肪 碳水化合物 鈉"
    payload = {
        "query": query,
        "search_depth": "basic",
        "max_results": 5,
        "include_answer": True,
        "include_raw_content": False,
    }
    try:
        resp = requests.post(
            TAVILY_SEARCH_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout,
        )
    except requests.Timeout as exc:
        raise TavilyOpenNutritionError("timeout", "Tavily 連網搜尋逾時，請稍後再試。", 504) from exc
    except requests.RequestException as exc:
        raise TavilyOpenNutritionError("upstream_error", f"無法連線至 Tavily 搜尋服務：{exc}", 502) from exc

    if resp.status_code in (401, 403):
        raise TavilyOpenNutritionError("not_configured", "Tavily API 金鑰無效或權限不足。", 503)
    if resp.status_code == 429:
        raise TavilyOpenNutritionError("rate_limited", "Tavily 搜尋額度已達上限，請稍後再試。", 429)
    if resp.status_code >= 400:
        raise TavilyOpenNutritionError("upstream_error", f"Tavily 搜尋回傳錯誤（HTTP {resp.status_code}）。", 502)

    try:
        data = resp.json()
    except ValueError as exc:
        raise TavilyOpenNutritionError("invalid_response", "Tavily 回傳格式異常。", 502) from exc
    if not isinstance(data, dict):
        raise TavilyOpenNutritionError("invalid_response", "Tavily 回傳格式異常。", 502)
    return data


def _build_extraction_prompt(food_name: str, tavily_data: dict[str, Any]) -> str:
    answer = str(tavily_data.get("answer") or "").strip()
    results = tavily_data.get("results") or []
    snippets = []
    for idx, item in enumerate(results[:5], start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        content = str(item.get("content") or "").strip()[:1200]
        snippets.append(f"[{idx}] 標題：{title}\n網址：{url}\n摘要：{content}")

    evidence = "\n\n".join(snippets) if snippets else "（無搜尋結果）"
    return (
        "你是營養資料審核與萃取助手。請只根據下方 Tavily 搜尋到的公開網頁內容，"
        f"萃取「{food_name}」的「每 100 公克（或每 100 毫升）」營養成分。\n"
        "嚴格規則：\n"
        "1. 優先採信品牌官網、超商/連鎖餐飲營養標示、衛福部或醫療營養網站。\n"
        "2. 若網頁提供的是「每份」數據且有標示每份克數/毫升數，請換算成每 100g/100ml，並在 reference_note 說明換算方式。\n"
        "3. 若為複合家常菜（如豆干炒毛豆、番茄炒蛋等），網頁僅提供「一份料理熱量/營養」而未標示克數，或提供主要組成食材數據時，"
        "可依台灣常見便當配菜一份約 100g（主菜一份約 150g）換算為每 100g 參考值，並將 is_estimated 設為 true，在 reference_note 清楚說明換算假設。\n"
        "4. 找不到的營養素填 null，不要憑空猜測。\n"
        "5. 只有當搜尋結果完全與該食物無關、或連熱量與主要成分參考值都沒有時，才將 found 設為 false。\n"
        "6. 只回傳純 JSON，不要加任何 markdown 標記或額外說明。\n\n"
        "回傳 JSON 格式：\n"
        "{\n"
        '  "found": true,\n'
        '  "is_estimated": false,\n'
        f'  "food_name": "{food_name}",\n'
        '  "nutrition_per_100g": {\n'
        '    "calories": 數字或null,\n'
        '    "protein": 數字或null,\n'
        '    "fat": 數字或null,\n'
        '    "carbs": 數字或null,\n'
        '    "fiber": 數字或null,\n'
        '    "sugar": 數字或null,\n'
        '    "sodium": 數字或null\n'
        "  },\n"
        '  "reference_note": "簡短說明資料基準或換算方式",\n'
        '  "confidence": 0.0到1.0,\n'
        '  "source_urls": ["實際引用的網址"]\n'
        "}\n\n"
        f"Tavily 摘要：{answer or '（無）'}\n\n"
        f"搜尋結果：\n{evidence}"
    )


def _call_ai_extractor(prompt: str, api_keys: list[str] | None = None) -> dict[str, Any]:
    if get_relay_config():
        deadline = time.monotonic() + 30
        text, finish = relay_chat(prompt, deadline=deadline)
        if finish not in (None, "stop"):
            raise TavilyOpenNutritionError("invalid_output", "AI 萃取營養資料未正常完成。", 502)
        return parse_strict_model_json(text)

    if not api_keys:
        raise TavilyOpenNutritionError("not_configured", "尚未設定 AI 模型金鑰，無法解析搜尋結果。", 503)

    def _call_gemini(api_key: str, model: str) -> dict[str, Any]:
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
        resp = requests.post(
            gemini_generate_url(model),
            headers=gemini_headers(api_key),
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        body = resp.json()
        candidates = body.get("candidates") or []
        if not candidates or candidates[0].get("finishReason") != "STOP":
            raise ValueError("Gemini extraction did not finish normally")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        return parse_strict_model_json(text)

    return call_gemini_with_rotation(api_keys, _call_gemini, "tavily-nutrition")


def _validate_and_normalize_extraction(
    food_name: str,
    extracted: dict[str, Any],
    tavily_data: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(extracted, dict):
        raise TavilyOpenNutritionError("invalid_output", "AI 回傳格式異常。", 502)

    raw_results = [r for r in (tavily_data.get("results") or []) if isinstance(r, dict) and r.get("url")]
    url_to_title = {str(r["url"]).strip(): str(r.get("title") or r["url"]).strip() for r in raw_results}

    found = bool(extracted.get("found"))
    raw_nut = extracted.get("nutrition_per_100g") if isinstance(extracted.get("nutrition_per_100g"), dict) else {}

    per_100g = {
        "calories": _safe_number(raw_nut.get("calories"), NUTRIENT_LIMITS_PER_100G["calories"], 0),
        "protein": _safe_number(raw_nut.get("protein"), NUTRIENT_LIMITS_PER_100G["protein"], 1),
        "fat": _safe_number(raw_nut.get("fat"), NUTRIENT_LIMITS_PER_100G["fat"], 1),
        "carbs": _safe_number(raw_nut.get("carbs"), NUTRIENT_LIMITS_PER_100G["carbs"], 1),
        "fiber": _safe_number(raw_nut.get("fiber"), NUTRIENT_LIMITS_PER_100G["fiber"], 1),
        "sugar": _safe_number(raw_nut.get("sugar"), NUTRIENT_LIMITS_PER_100G["sugar"], 1),
        "sodium": _safe_number(raw_nut.get("sodium"), NUTRIENT_LIMITS_PER_100G["sodium"], 0),
    }

    has_any_macro = any(per_100g[k] is not None for k in ("calories", "protein", "fat", "carbs"))
    if not found or not has_any_macro:
        return {
            "found": False,
            "food_name": food_name,
            "nutrition_per_100g": per_100g,
            "warnings": [],
            "reference_note": str(extracted.get("reference_note") or "網路搜尋結果中未找到明確的營養標示資料。").strip(),
            "confidence": 0.0,
            "sources": [{"title": url_to_title[u], "url": u} for u in list(url_to_title)[:3]],
        }

    warnings: list[str] = [
        "此為 Tavily 連網搜尋之公開參考資料，非 TFDA/USDA 官方資料庫，實際數值請以包裝標示為準。"
    ]
    if bool(extracted.get("is_estimated")):
        warnings.append("此品項為複合料理或單份資料換算之估算參考值，實際油鹽與份量可能有所差異。")
    cals = per_100g["calories"]
    p, f, c = per_100g["protein"], per_100g["fat"], per_100g["carbs"]
    if cals is not None and p is not None and f is not None and c is not None:
        macro_cals = p * 4.0 + c * 4.0 + f * 9.0
        diff = abs(macro_cals - cals)
        if diff > 40.0 and cals > 0 and (diff / cals) > 0.35:
            warnings.append("三大營養素換算熱量與網頁標示熱量略有落差，建議核對原始來源。")

    cited_urls = extracted.get("source_urls") if isinstance(extracted.get("source_urls"), list) else []
    sources = []
    seen = set()
    for url in cited_urls:
        u = str(url or "").strip()
        if u in url_to_title and u not in seen:
            seen.add(u)
            sources.append({"title": url_to_title[u], "url": u})
    if not sources:
        for u, title in list(url_to_title.items())[:2]:
            sources.append({"title": title, "url": u})

    raw_conf = extracted.get("confidence")
    confidence = float(raw_conf) if isinstance(raw_conf, (int, float)) and math.isfinite(raw_conf) else 0.65
    confidence = max(0.0, min(1.0, round(confidence, 2)))

    return {
        "found": True,
        "food_name": str(extracted.get("food_name") or food_name).strip() or food_name,
        "nutrition_per_100g": per_100g,
        "warnings": warnings,
        "reference_note": str(extracted.get("reference_note") or "").strip(),
        "confidence": confidence,
        "sources": sources,
    }


def scale_nutrition_for_grams(per_100g: dict[str, float | None], grams: float) -> dict[str, float | None]:
    ratio = float(grams) / 100.0
    digits_map = {"calories": 0, "sodium": 0}
    scaled: dict[str, float | None] = {}
    for key in ("calories", "protein", "fat", "carbs", "fiber", "sugar", "sodium"):
        val = per_100g.get(key)
        if val is None:
            scaled[key] = None
        else:
            scaled[key] = round(float(val) * ratio, digits_map.get(key, 1))
    return scaled


def clear_open_nutrition_cache() -> None:
    with _CACHE_LOCK:
        _RESULT_CACHE.clear()


def search_open_web_nutrition(
    food_name: str,
    *,
    tavily_api_key: str | None = None,
    ai_api_keys: list[str] | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    normalized = _normalize_query(food_name)
    if not normalized or len(normalized) > 100:
        raise TavilyOpenNutritionError("invalid_request", "請提供有效的食物名稱（1 至 100 字）。", 400)

    api_key = (tavily_api_key if tavily_api_key is not None else os.environ.get("TAVILY_API_KEY", "")).strip()
    if not api_key:
        raise TavilyOpenNutritionError("not_configured", "尚未設定 TAVILY_API_KEY，無法啟用第三層連網搜尋。", 503)

    cache_key = normalized.lower()
    now = time.monotonic()
    if use_cache:
        with _CACHE_LOCK:
            cached = _RESULT_CACHE.get(cache_key)
            if cached and cached[0] > now:
                return {**cached[1], "cached": True}

    tavily_data = _search_tavily_web(normalized, api_key)
    prompt = _build_extraction_prompt(normalized, tavily_data)
    extracted = _call_ai_extractor(prompt, api_keys=ai_api_keys)
    result = _validate_and_normalize_extraction(normalized, extracted, tavily_data)
    result["cached"] = False

    if use_cache and result.get("found"):
        with _CACHE_LOCK:
            _RESULT_CACHE[cache_key] = (now + CACHE_TTL_SECONDS, result)

    return result
