import type { DetectedFood } from '@/constants/mock-data';
import type { ApiAuth } from '@/lib/api';
import type { MealType } from '@/lib/meal';
import type { NutritionEnrichmentItem, NutritionEnrichmentResponse, NutritionScanContext } from '@/lib/nutrition-enrichment-api';
import type { NutritionFdcCandidateSnapshotResponse } from '@/lib/nutrition-fdc-candidate-api';
import type { NutritionFdcConfirmationResponse } from '@/lib/nutrition-fdc-confirmation-api';


// 後端回 401 時通知 AuthGate 帶回登入畫面（事件名稱見 lib/auth.ts 的 UNAUTHORIZED_EVENT）。
// 這個檔案會被 Node 的測試直接載入，不能 import 只有 App 裡才解析得到的模組。
function reportIfUnauthorized(resp: Response, isCurrentSession?: () => boolean) {
  if (resp.status === 401 && (!isCurrentSession || isCurrentSession())
    && typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new Event('nutrilens:unauthorized'));
  }
}

function buildHeaders(auth?: ApiAuth, contentType?: string): HeadersInit {
  const headers: Record<string, string> = {};
  if (contentType) headers['Content-Type'] = contentType;
  if (auth?.accessToken) headers.Authorization = `Bearer ${auth.accessToken}`;
  return headers;
}

// 後端逾時、502 時回的是 HTML，直接 resp.json() 會丟出 "Unexpected token '<'"，
// 畫面上只剩一句看不懂的英文。讀不到 JSON 就當作沒有內容，改用狀態碼說明。
async function readJson(resp: Response): Promise<any> {
  return resp.json().catch(() => ({}));
}

function failureMessage(resp: Response, data: any, fallback: string): string {
  return data?.error || `${fallback}（HTTP ${resp.status}）`;
}

export function normalizeImageBase64(value: string): string {
  const trimmed = value.trim();
  const dataUri = trimmed.match(/^data:image\/(?:png|jpe?g|gif|webp);base64,([\s\S]*)$/i);
  const payload = (dataUri?.[1] ?? trimmed).replace(/\s/g, '');

  if (!payload || (trimmed.startsWith('data:') && !dataUri)) {
    throw new Error('圖片資料格式不正確，請重新拍照或選擇另一張圖片');
  }

  return payload;
}

export type ScannerCatalogCandidate = {
  key: string;
  name_zh: string;
  name_en: string;
  source: 'TFDA' | 'USDA FNDDS';
};

export type RejectedDetection = {
  item_id?: string;
  label: string;
  confidence: number;
  reason: string;
  search_hints?: string[];
  catalog_candidates?: ScannerCatalogCandidate[];
  recognition_status?: 'recognized';
  nutrition_status?: 'unmatched';
};

function mapRejectedDetections(value: unknown): RejectedDetection[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item) => item && typeof item === 'object').map((item: RejectedDetection) => {
    const seen = new Set<string>();
    const candidates = Array.isArray(item.catalog_candidates) ? item.catalog_candidates : [];
    return { ...item, catalog_candidates: candidates.filter((row) => {
      if (!row || typeof row.key !== 'string' || !row.key.trim() || row.key.length > 160 ||
          typeof row.name_zh !== 'string' || typeof row.name_en !== 'string' ||
          !(row.name_zh.trim() || row.name_en.trim()) ||
          (row.source !== 'TFDA' && row.source !== 'USDA FNDDS') || seen.has(row.key)) return false;
      seen.add(row.key);
      return true;
    }).slice(0, 5) };
  });
}

export function formatReviewedNutritionReason(reason?: string): string | null {
  switch (reason) {
    case 'identity_required': return '食材身分仍需確認，暫不套用營養。';
    case 'weight_required': return '缺少可用估重，暫不套用營養。';
    case 'ambiguous_reviewed_source': return '有多筆相容參考，暫不自動選用。';
    case 'no_reviewed_source': return '未找到相容的已審查營養來源。';
    default: return null;
  }
}

export function describeScannerPendingNutrition(
  items: RejectedDetection[], snapshot: NutritionFdcCandidateSnapshotResponse | null,
  confirmation: NutritionFdcConfirmationResponse | null, confirmationEnabled: boolean, previewEnabled: boolean,
) {
  let reviewCount = 0;
  let previewCount = 0;
  if (!snapshot) return { items, reviewCount, previewCount };
  const selected = new Map(snapshot.selection?.items.map((item) => [item.item_id, item.reason]));
  const candidates = new Set(snapshot.snapshot.snapshot.items.filter((item) => item.candidates.length > 0)
    .map((item) => item.item_id));
  const completed = confirmation?.snapshot_digest === snapshot.snapshot.snapshot_digest &&
    confirmation.scan_id === snapshot.snapshot.scan_id && confirmation.scan_revision === snapshot.snapshot.scan_revision
    ? new Map(confirmation.items.map((item) => [item.item_id, item.status]))
    : null;

  const displayItems = items.map((item) => {
    if (!item.item_id) return item;
    const selectionReason = selected.get(item.item_id);
    const status = completed?.get(item.item_id);
    if (status === 'rejected') return { ...item, reason: '已標記 USDA 參考資料不相符；尚未計入營養合計。' };
    if (status === 'confirmation_required') return { ...item, reason: '參考資料已保留待處理；尚未計入營養合計。' };
    if (status === 'confirmed_pending_revision') {
      if (previewEnabled) previewCount++;
      return { ...item, reason: previewEnabled
        ? '已確認 USDA 參考來源，營養僅供預覽，尚未計入合計。'
        : '已確認 USDA 參考來源，尚未計入營養合計。', search_hints: [] };
    }
    if (candidates.has(item.item_id) && item.recognition_status === 'recognized' && item.nutrition_status === 'unmatched') {
      if (confirmationEnabled) reviewCount++;
      const source = selectionReason === 'reviewed_match' ? '已找到相容的 USDA 參考來源' : '已找到 USDA 參考候選';
      return { ...item, reason: confirmationEnabled
        ? `${source}，尚待確認，未計入營養合計。`
        : `${source}，尚未計入營養合計。`, search_hints: [] };
    }
    const reason = formatReviewedNutritionReason(selectionReason);
    return reason ? { ...item, reason } : item;
  });
  return { items: displayItems, reviewCount, previewCount };
}

export function formatScannerNutritionSummary(
  count: number, calories: number, sodium: number,
  pending: ReturnType<typeof describeScannerPendingNutrition>,
): string {
  if (pending.items.length === 0) return `估計合計 ${calories} kcal，鈉 ${sodium}mg。請確認份量後加入。`;
  const remaining = pending.items.length - pending.reviewCount - pending.previewCount;
  const categories = [
    pending.reviewCount > 0 ? `${pending.reviewCount} 項參考來源待確認` : '',
    pending.previewCount > 0 ? `${pending.previewCount} 項營養僅供預覽` : '',
    remaining > 0 ? `${remaining} 項未納入` : '',
  ].filter(Boolean).join('、');
  if (count > 0) return `已配對項目合計 ${calories} kcal，鈉 ${sodium}mg。另有 ${categories}。`;
  return `尚無已計入的營養。${categories}。`;
}

export function formatScannerSourceBadge(sources: Array<string | undefined>, pendingCount = 0): string {
  const labels = new Set<string>();
  for (const value of sources) {
    const source = String(value || '').trim().toLowerCase();
    if (!source) continue;
    if (source === 'tfda' || source === 'tfda-search') labels.add('TFDA');
    else if (source.includes('usda')) labels.add('USDA');
    else if (source === 'custom' || source === 'custom-food') labels.add('自訂');
    else if (source.startsWith('web:') || source.includes('tavily') || source.includes('網路')) labels.add('網路');
    else labels.add('其他');
  }
  if (labels.size > 0) return Array.from(labels).join(' + ');
  return pendingCount > 0 ? '尚未計入營養' : '資料來源';
}

export function formatScannerResultTitle(matchedCount: number, pendingCount: number): string | null {
  if (matchedCount > 0) return `已配對 ${matchedCount} 項營養資料`;
  if (pendingCount > 0) return `${pendingCount} 項未計入營養合計`;
  return null;
}

export function hasReviewableNutritionMiss(
  rejectedDetections: RejectedDetection[],
  scanContext: NutritionScanContext | null,
): boolean {
  if (!scanContext) return false;
  const validItemIds = new Set(scanContext.items
    .filter((item) => item.validation_issues.length === 0)
    .map((item) => item.item_id));
  return rejectedDetections.some((item) => item.recognition_status === 'recognized' &&
    item.nutrition_status === 'unmatched' && typeof item.item_id === 'string' && validItemIds.has(item.item_id));
}

export function getUserConfirmableIdentityItems(
  rejectedDetections: RejectedDetection[],
  scanContext: NutritionScanContext | null,
): NutritionEnrichmentItem[] {
  if (!scanContext) return [];
  const rejectedIds = new Set(rejectedDetections
    .map((item) => item.item_id).filter((value): value is string => typeof value === 'string'));
  const knownValues = {
    food_state: new Set(['prepared', 'raw', 'dry']),
    preparation_method: new Set(['boiled', 'stir_fried', 'pan_fried', 'deep_fried', 'roasted', 'braised', 'steamed', 'mixed']),
    components_scope: new Set(['food_only', 'noodles_only', 'whole_dish_with_broth', 'with_sides']),
  };
  return scanContext.items.filter((item) => item.identity_confirmation_required === true &&
    rejectedIds.has(item.item_id) && item.validation_issues.length === 0 &&
    knownValues.food_state.has(item.food_state || '') &&
    knownValues.preparation_method.has(item.preparation_method || '') &&
    knownValues.components_scope.has(item.components_scope || ''));
}

export function hasUserConfirmableIdentity(
  rejectedDetections: RejectedDetection[],
  scanContext: NutritionScanContext | null,
): boolean {
  return getUserConfirmableIdentityItems(rejectedDetections, scanContext).length > 0;
}

export type OCRDraft = {
  product_name?: string;
  brand?: string;
  serving_size_g?: number | null;
  servings_per_container?: number | null;
  package_net_weight_g?: number | null;
  nutrition_per_serving?: {
    calories?: number | null;
    protein?: number | null;
    carbs?: number | null;
    fat?: number | null;
    sodium?: number | null;
    fiber?: number | null;
    sugar?: number | null;
    saturated_fat?: number | null;
    trans_fat?: number | null;
  };
  nutrition_per_100g?: Record<string, number | null>;
  nutrition_per_100g_source?: 'label' | 'calculated' | null;
  nutrition_basis_conflict?: boolean;
  nutrition_basis_unverifiable?: boolean;
  ocr_text?: string;
};

type OCRSuggestedCustomFood = Omit<OCRDraft, 'product_name'> & {
  name_zh?: string;
  product_name?: string;
};

type NutritionLabelOCRResponse = OCRDraft & {
  error?: string;
  suggested_custom_food?: OCRSuggestedCustomFood;
};

export const DEFAULT_OCR_FOOD_NAME = '未命名食品';
export const FOOD_NAME_REQUIRED_MESSAGE = '請輸入食物名稱';

export function normalizeFoodName(value?: string | null): string {
  return (value || '').trim();
}

function mapApiDetections(detections: any[]): DetectedFood[] {
  return detections.map((d: any, i: number) => ({
    // Keep the server-owned item ID so a later enrichment response can be
    // joined without trusting a client-generated index or timestamp.
    id: typeof d.item_id === 'string' && d.item_id.trim() ? d.item_id : `det_${Date.now()}_${i}`,
    foodName: d.name_zh || d.label,
    confidence: Math.round((d.confidence || 0) * 1000) / 10,
    source: d.source,
    needsConfirmation: d.needs_confirmation || false,
    missingNutritionFields: d.missing_nutrition_fields || [],
    boundingBox: d.bounding_box,
    estimatedWeight: d.estimated_weight_g,
    originalEstimatedWeight: d.estimated_weight_g,
    portionRange: d.portion_range_g ? {
      minG: d.portion_range_g.min_g,
      maxG: d.portion_range_g.max_g,
      uncertaintyPercent: d.portion_range_g.uncertainty_percent,
    } : undefined,
    portionEstimationMethod: d.portion_estimation_method,
    reliability: d.reliability ? {
      level: d.reliability.level,
      score: d.reliability.score,
      reasons: d.reliability.reasons || [],
    } : undefined,
    nutrition: d.nutrition,
    originalNutrition: d.nutrition,
    gi: d.gi || 'medium',
    allergens: d.allergens || [],
    warnings: d.warnings || [],
  }));
}

function mapScanContext(value: any): NutritionScanContext | null {
  if (!value || value.status !== 'persisted' || typeof value.scan_id !== 'string'
      || !Number.isSafeInteger(value.scan_revision) || value.scan_revision < 0
      || !Array.isArray(value.items) || value.items.length === 0) {
    return null;
  }
  const items: NutritionEnrichmentItem[] = [];
  for (const item of value.items) {
    if (!item || typeof item !== 'object' || typeof item.item_id !== 'string'
        || !Number.isSafeInteger(item.item_revision) || item.item_revision < 0
        || typeof item.name_zh !== 'string' || !Array.isArray(item.validation_issues)) {
      return null;
    }
    if (item.identity_confirmation_required !== undefined
        && typeof item.identity_confirmation_required !== 'boolean') return null;
    if (item.identity_confirmation_source !== undefined && item.identity_confirmation_source !== 'user') return null;
    if (item.identity_confirmation_id !== undefined &&
        (typeof item.identity_confirmation_id !== 'string' || !item.identity_confirmation_id.trim())) return null;
    if ((item.identity_confirmation_source === 'user') !== (item.identity_confirmation_id !== undefined) ||
        (item.identity_confirmation_source === 'user' && item.identity_confirmation_required !== false)) return null;
    const numeric = (candidate: unknown): number | null =>
      candidate === null || candidate === undefined
        ? null
        : typeof candidate === 'number' && Number.isFinite(candidate) ? candidate : Number.NaN;
    const confidence = numeric(item.confidence);
    const weightConfidence = numeric(item.weight_confidence);
    const estimatedWeight = numeric(item.estimated_weight_g);
    if ([confidence, weightConfidence, estimatedWeight].some((candidate) => Number.isNaN(candidate))) {
      return null;
    }
    items.push({
      item_id: item.item_id,
      item_revision: item.item_revision,
      name_zh: item.name_zh,
      confidence,
      weight_confidence: weightConfidence,
      estimated_weight_g: estimatedWeight,
      food_state: typeof item.food_state === 'string' ? item.food_state : null,
      preparation_method: typeof item.preparation_method === 'string' ? item.preparation_method : null,
      components_scope: typeof item.components_scope === 'string' ? item.components_scope : null,
      brand: typeof item.brand === 'string' ? item.brand : null,
      variant: typeof item.variant === 'string' ? item.variant : null,
      validation_issues: item.validation_issues.filter((issue: unknown): issue is string => typeof issue === 'string'),
      ...(typeof item.identity_confirmation_required === 'boolean'
        ? { identity_confirmation_required: item.identity_confirmation_required } : {}),
      ...(item.identity_confirmation_source === 'user'
        ? { identity_confirmation_source: 'user' as const } : {}),
      ...(typeof item.identity_confirmation_id === 'string'
        ? { identity_confirmation_id: item.identity_confirmation_id } : {}),
    });
  }
  return {
    status: 'persisted',
    scan_id: value.scan_id,
    scan_revision: value.scan_revision,
    items,
    ...(typeof value.expires_at === 'string' ? { expires_at: value.expires_at } : {}),
    ...(typeof value.authority_token === 'string' && value.authority_token.trim()
      ? { authority_token: value.authority_token } : {}),
  };
}

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function enrichedFood(item: any, existing?: DetectedFood): DetectedFood | null {
  if (!item || typeof item !== 'object' || typeof item.item_id !== 'string'
      || !item.portion || typeof item.portion !== 'object') return null;
  const values = item.portion.values;
  if (!values || typeof values !== 'object'
      || !['calories', 'protein', 'carbs', 'fat', 'sodium'].every((key) => finite(values[key]))
      || (!existing && !finite(values.fiber))) {
    // A partial profile is deliberately left unresolved. The legacy scanner
    // must not turn missing point values into invented zeroes.
    return null;
  }
  const context = item.recognition_context && typeof item.recognition_context === 'object'
    ? item.recognition_context : {};
  // A nutrition profile without a server-owned positive weight cannot be
  // turned into a recordable food.  In particular, never invent 100g for a
  // missing portion because that would make the displayed nutrients look
  // precise while silently applying the wrong serving size.
  const hasPortionWeight = Object.prototype.hasOwnProperty.call(item.portion, 'weight_g')
    && item.portion.weight_g !== null && item.portion.weight_g !== undefined;
  const portionWeight = hasPortionWeight && finite(item.portion.weight_g) && item.portion.weight_g > 0
    ? item.portion.weight_g : null;
  if (hasPortionWeight && portionWeight === null) return null;
  const contextWeight = finite(context.estimated_weight_g) && context.estimated_weight_g > 0
    ? context.estimated_weight_g : null;
  const estimatedWeight = portionWeight ?? contextWeight;
  if (estimatedWeight === null) return null;
  const sourceDetails = item.nutrition_profile?.source_details;
  const sourceId = sourceDetails && typeof sourceDetails.source_id === 'string'
    ? sourceDetails.source_id : null;
  const localSource = sourceDetails && typeof sourceDetails.source === 'string' ? sourceDetails.source : null;
  const source = item.origin === 'web' ? `web:${sourceId || 'reviewed-source'}`
    : item.origin === 'local' ? (localSource || existing?.source || 'local-nutrition')
      : (existing?.source || 'nutrition-enrichment');
  const nutrition = {
    calories: values.calories,
    protein: values.protein,
    carbs: values.carbs,
    fat: values.fat,
    sodium: values.sodium,
    // Keep the existing numeric snapshot when the enrichment source omits an
    // optional field. This preserves arithmetic safety and the original
    // evidence while missingNutritionFields still tells the UI the value is
    // not supplied by the new profile.
    fiber: finite(values.fiber) ? values.fiber : existing?.nutrition.fiber,
    sugar: finite(values.sugar) ? values.sugar : existing?.nutrition.sugar,
    saturated_fat: finite(values.saturated_fat) ? values.saturated_fat : existing?.nutrition.saturated_fat,
    trans_fat: finite(values.trans_fat) ? values.trans_fat : existing?.nutrition.trans_fat,
    is_fried: existing?.nutrition.is_fried,
  };
  const missing = Array.isArray(item.portion.missing_nutrition_fields)
    ? item.portion.missing_nutrition_fields.filter((value: unknown): value is string => typeof value === 'string') : [];
  const warning = item.origin === 'web'
    ? '營養資料由已核准的網路來源補全，仍請確認食物名稱與份量'
    : '營養資料已由伺服器資料層重新計算';
  if (existing) {
    return {
      ...existing,
      source,
      nutrition,
      missingNutritionFields: missing,
      needsConfirmation: existing.needsConfirmation || item.status !== 'accepted' && item.status !== 'complete',
      warnings: [...new Set([...(existing.warnings || []), warning])],
    };
  }
  const confidence = finite(context.confidence) ? context.confidence : 0;
  return {
    id: item.item_id,
    foodName: typeof item.original_visual_name === 'string' ? item.original_visual_name : (context.name_zh || '未命名食品'),
    confidence: Math.round(confidence * 1000) / 10,
    source,
    needsConfirmation: item.status !== 'accepted' && item.status !== 'complete',
    missingNutritionFields: missing,
    boundingBox: { x: 0, y: 0, w: 0, h: 0 },
    estimatedWeight,
    originalEstimatedWeight: estimatedWeight,
    portionEstimationMethod: 'server_nutrition_enrichment',
    reliability: { level: item.origin === 'web' ? 'medium' : 'high', score: confidence, reasons: [warning] },
    nutrition,
    originalNutrition: nutrition,
    gi: 'medium',
    allergens: [],
    warnings: [warning],
  };
}

/** Merge only complete point-value portions; unresolved items remain visible. */
export function mergeNutritionEnrichmentResult(
  detections: DetectedFood[], response: NutritionEnrichmentResponse | null,
): DetectedFood[] {
  const responseItems = response?.result?.items;
  if (!Array.isArray(responseItems)) return detections;
  // Reviewed manufacturer labels are preview-only, even when a portion is present.
  const items = responseItems.filter((item) => {
    const details = (item?.nutrition_profile as { source_details?: unknown } | undefined)?.source_details;
    return !(item?.origin === 'web' && details && Object.prototype.hasOwnProperty.call(details, 'manufacturer_label'));
  });
  const existingIds = new Set(detections.map((food) => food.id));
  const merged = detections.map((food) => {
    const item = items.find((candidate) => candidate && typeof candidate === 'object' && candidate.item_id === food.id);
    return enrichedFood(item, food) || food;
  });
  for (const item of items) {
    if (!item || typeof item !== 'object' || typeof item.item_id !== 'string' || existingIds.has(item.item_id)) continue;
    const food = enrichedFood(item);
    if (food) merged.push(food);
  }
  return merged;
}

export async function runPrediction(params: {
  apiBaseUrl: string;
  imageBase64: string;
  healthConditions: string[];
  allergens: string[];
  userId?: string;
  auth?: ApiAuth;
  isCurrentSession?: () => boolean;
}): Promise<{
  detections: DetectedFood[];
  rejectedDetections: RejectedDetection[];
  mealWarnings: string[];
  scanContext: NutritionScanContext | null;
}> {
  const body = {
    image: normalizeImageBase64(params.imageBase64),
    health_conditions: params.healthConditions,
    allergens: params.allergens,
    user_id: params.userId,
  };

  const resp = await fetch(`${params.apiBaseUrl}/predict/vision-food`, {
    method: 'POST',
    headers: buildHeaders(params.auth, 'application/json'),
    body: JSON.stringify(body),
  });
  reportIfUnauthorized(resp, params.isCurrentSession);
  const data = await readJson(resp);
  if (!resp.ok) {
    throw new Error(failureMessage(resp, data, 'Gemini 食物辨識失敗'));
  }
  return {
    detections: mapApiDetections(data.detections || []),
    rejectedDetections: mapRejectedDetections(data.rejected_detections),
    // 每道菜單獨都在額度內、加起來卻超過整餐上限的提醒
    mealWarnings: data.meal_warnings || [],
    scanContext: mapScanContext(data.scan_context),
  };
}

type SaveRecordParams = {
  apiBaseUrl: string;
  userId: string;
  clientRecordId?: string;
  foods: DetectedFood[];
  source: 'camera' | 'manual' | 'nutrition-label';
  auth?: ApiAuth;
  /**
   * 這一餐是哪一餐，由呼叫端指定——這裡不自己猜。
   *
   * 原本寫死「點心」，畫面上先顯示依時間判定的「早餐」，重新同步後又變回
   * 「點心」。改成必填是因為正確答案取決於「這筆紀錄何時發生」，只有呼叫端
   * 知道：離線佇列補送時要用當初入列的時間，不是送出的時間。
   */
  mealType: MealType;
  /**
   * 這一餐吃的時間（帶時區偏移）。不帶就由後端用收到的時間。
   *
   * 離線佇列補送時一定要帶：23:50 排隊的晚餐隔天早上才送出，不帶的話會被存成
   * 隔天早上，算進隔天的熱量與鈉。
   */
  timestamp?: string;
  isCurrentSession?: () => boolean;
};

const inFlightRecordRequests = new Map<string, Promise<void>>();

export async function saveRecord(params: SaveRecordParams): Promise<void> {
  const requestKey = params.clientRecordId
    ? `${params.apiBaseUrl}:${params.userId}:${params.clientRecordId}`
    : null;
  const existingRequest = requestKey ? inFlightRecordRequests.get(requestKey) : undefined;
  if (existingRequest) return existingRequest;

  const request = performSaveRecord(params);
  if (requestKey) inFlightRecordRequests.set(requestKey, request);

  try {
    await request;
  } finally {
    if (requestKey && inFlightRecordRequests.get(requestKey) === request) {
      inFlightRecordRequests.delete(requestKey);
    }
  }
}

async function performSaveRecord(params: SaveRecordParams): Promise<void> {
  if (params.foods.length === 0) return;
  const normalizedFoods = params.foods.map((food) => ({
    ...food,
    foodName: normalizeFoodName(food.foodName),
  }));
  if (normalizedFoods.some((food) => !food.foodName)) {
    throw new Error(FOOD_NAME_REQUIRED_MESSAGE);
  }
  const totalCalories = params.foods.reduce((sum, item) => sum + item.nutrition.calories, 0);
  const totalProtein = params.foods.reduce((sum, item) => sum + item.nutrition.protein, 0);
  const totalCarbs = params.foods.reduce((sum, item) => sum + item.nutrition.carbs, 0);
  const totalSugar = params.foods.reduce((sum, item) => sum + (item.nutrition.sugar || 0), 0);
  const totalFat = params.foods.reduce((sum, item) => sum + item.nutrition.fat, 0);
  const totalSaturatedFat = params.foods.reduce((sum, item) => sum + (item.nutrition.saturated_fat || 0), 0);
  const totalTransFat = params.foods.reduce((sum, item) => sum + (item.nutrition.trans_fat || 0), 0);
  const totalSodium = params.foods.reduce((sum, item) => sum + item.nutrition.sodium, 0);
  const totalFiber = params.foods.reduce((sum, item) => sum + item.nutrition.fiber, 0);

  const resp = await fetch(`${params.apiBaseUrl}/record`, {
    method: 'POST',
    headers: buildHeaders(params.auth, 'application/json'),
    body: JSON.stringify({
      user_id: params.userId,
      client_record_id: params.clientRecordId,
      meal_type: params.mealType,
      ...(params.timestamp ? { timestamp: params.timestamp } : {}),
      foods: normalizedFoods.map((food) => ({
        name: food.foodName,
        calories: food.nutrition.calories,
        protein: food.nutrition.protein,
        carbs: food.nutrition.carbs,
        sugar: food.nutrition.sugar || 0,
        fat: food.nutrition.fat,
        saturated_fat: food.nutrition.saturated_fat || 0,
        trans_fat: food.nutrition.trans_fat || 0,
        sodium: food.nutrition.sodium,
        fiber: food.nutrition.fiber,
        is_fried: food.nutrition.is_fried === true,
        source: food.source || params.source,
        warnings: food.warnings,
      })),
      total_calories: Math.round(totalCalories),
      total_protein: Math.round(totalProtein * 10) / 10,
      total_carbs: Math.round(totalCarbs * 10) / 10,
      total_sugar: Math.round(totalSugar * 10) / 10,
      total_fat: Math.round(totalFat * 10) / 10,
      total_saturated_fat: Math.round(totalSaturatedFat * 10) / 10,
      total_trans_fat: Math.round(totalTransFat * 10) / 10,
      total_sodium: Math.round(totalSodium),
      total_fiber: Math.round(totalFiber * 10) / 10,
      source: params.source,
    }),
  });
  reportIfUnauthorized(resp, params.isCurrentSession);
  if (!resp.ok) {
    const data = await resp.json().catch(() => ({}));
    throw new Error(data.error || '飲食紀錄同步失敗');
  }
}

export async function manualSearchFood(params: {
  apiBaseUrl: string;
  keyword: string;
  limit?: number;
  userId?: string;
  auth?: ApiAuth;
  isCurrentSession?: () => boolean;
}): Promise<DetectedFood[]> {
  const query = new URLSearchParams({
    q: params.keyword,
    limit: String(params.limit || 6),
  });
  if (params.userId) query.set('user_id', params.userId);
  const resp = await fetch(`${params.apiBaseUrl}/search/food?${query.toString()}`, {
    headers: buildHeaders(params.auth),
  });
  reportIfUnauthorized(resp, params.isCurrentSession);
  const data = await readJson(resp);
  if (!resp.ok) {
    throw new Error(failureMessage(resp, data, '搜尋失敗'));
  }
  return (data.results || []).map((food: any, index: number) => ({
    id: `manual_${Date.now()}_${index}`,
    foodName: food.name_zh,
    confidence: 100,
    source: food.source || 'TFDA-search',
    needsConfirmation: false,
    boundingBox: { x: 0, y: 0, w: 0, h: 0 },
    estimatedWeight: 100,
    portionRange: { minG: 100, maxG: 100, uncertaintyPercent: 0 },
    portionEstimationMethod: 'manual_tfda_100g',
    reliability: {
      level: 'high',
      score: 1,
      reasons: ['使用者手動搜尋食品資料', '營養值以每 100g 顯示，份量仍需自行校正'],
    },
    nutrition: {
      calories: food.calories || 0,
      protein: food.protein || 0,
      carbs: food.carbs || 0,
      sugar: food.sugar || food.refined_sugar || 0,
      fat: food.fat || 0,
      saturated_fat: food.saturated_fat || 0,
      trans_fat: food.trans_fat || 0,
      sodium: food.sodium || 0,
      fiber: food.fiber || 0,
      is_fried: food.is_fried === true,
    },
    gi: 'medium',
    allergens: [],
    warnings: ['手動搜尋結果，份量暫以 100g 顯示'],
  }));
}

export async function fetchScannerCatalogCandidate(params: {
  apiBaseUrl: string;
  candidate: ScannerCatalogCandidate;
  auth?: ApiAuth;
  isCurrentSession: () => boolean;
}): Promise<DetectedFood> {
  const { candidate } = params;
  const resp = await fetch(`${params.apiBaseUrl}/food/${encodeURIComponent(candidate.key)}`, {
    headers: buildHeaders(params.auth),
  });
  reportIfUnauthorized(resp, params.isCurrentSession);
  const row = await readJson(resp);
  if (!resp.ok) throw new Error(failureMessage(resp, row, '無法查看食品資料'));
  const core = ['calories', 'protein', 'carbs', 'fat', 'sodium'] as const;
  if (row.source !== candidate.source || row.name_zh !== candidate.name_zh || row.name_en !== candidate.name_en ||
      row.unit !== 'per 100g' || core.some((key) => !finite(row[key]) || row[key] < 0)) {
    throw new Error('來源、營養資料或重量基準已變更，請重新辨識。');
  }
  const optional = ['fiber', 'sugar', 'saturated_fat', 'trans_fat'] as const;
  const missingNutritionFields = optional.filter((key) => !finite(row[key]) || row[key] < 0);
  return {
    id: `catalog_${candidate.key}`,
    foodName: row.name_zh || row.name_en,
    confidence: 0,
    source: row.source,
    needsConfirmation: true,
    missingNutritionFields,
    boundingBox: { x: 0, y: 0, w: 0, h: 0 },
    estimatedWeight: 100,
    portionEstimationMethod: 'manual_catalog_candidate_100g',
    nutrition: {
      calories: row.calories, protein: row.protein, carbs: row.carbs, fat: row.fat, sodium: row.sodium,
      fiber: missingNutritionFields.includes('fiber') ? 0 : row.fiber,
      sugar: missingNutritionFields.includes('sugar') ? undefined : row.sugar,
      saturated_fat: missingNutritionFields.includes('saturated_fat') ? undefined : row.saturated_fat,
      trans_fat: missingNutritionFields.includes('trans_fat') ? undefined : row.trans_fat,
      is_fried: row.is_fried === true,
    },
    gi: 'medium',
    allergens: Array.isArray(row.allergens) ? row.allergens : [],
    warnings: missingNutritionFields.length ? ['原始資料有缺項，未測量的營養可能低估。'] : [],
  };
}

export function parseScannerCatalogPortion(portion: string): number | null {
  return /^\d+$/.test(portion.trim()) ? parseOCRPortion(portion) : null;
}

export function confirmScannerCatalogPortion(food: DetectedFood, item: RejectedDetection, portion: string): DetectedFood {
  const grams = parseScannerCatalogPortion(portion);
  if (!item.item_id || grams === null || food.estimatedWeight !== 100) {
    throw new Error('請輸入 1 至 2,000 g 的整數食用重量。');
  }
  const nutrition = { ...food.nutrition };
  for (const key of ['calories', 'protein', 'carbs', 'fat', 'sodium', 'fiber', 'sugar', 'saturated_fat', 'trans_fat'] as const) {
    const value = nutrition[key];
    if (value !== undefined) {
      const scaled = value * (grams / 100);
      if (!Number.isFinite(scaled)) throw new Error('無法換算此食材的營養資料。');
      nutrition[key] = scaled;
    }
  }
  return { ...food, id: item.item_id, confidence: Math.round(item.confidence * 1000) / 10, estimatedWeight: grams,
    originalEstimatedWeight: grams, nutrition, originalNutrition: nutrition, needsConfirmation: false,
    portionEstimationMethod: 'user_confirmed_catalog_portion' };
}

export async function runNutritionLabelOCR(params: {
  apiBaseUrl: string;
  imageBase64: string;
  auth?: ApiAuth;
}): Promise<OCRDraft> {
  const resp = await fetch(`${params.apiBaseUrl}/ocr/nutrition-label`, {
    method: 'POST',
    // 這條會呼叫 Gemini，後端已經改成要驗證，不帶 token 會被擋
    headers: buildHeaders(params.auth, 'application/json'),
    body: JSON.stringify({ image: normalizeImageBase64(params.imageBase64) }),
  });
  reportIfUnauthorized(resp);
  const data = await readJson(resp) as NutritionLabelOCRResponse;
  if (!resp.ok) {
    throw new Error(failureMessage(resp, data, '營養標示辨識失敗'));
  }
  const suggestedFood = data.suggested_custom_food;
  const draft = suggestedFood || data;
  return {
    ...draft,
    nutrition_per_100g_source: draft.nutrition_per_100g_source ?? data.nutrition_per_100g_source,
    package_net_weight_g: draft.package_net_weight_g ?? data.package_net_weight_g,
    nutrition_basis_conflict: draft.nutrition_basis_conflict === true || data.nutrition_basis_conflict === true,
    nutrition_basis_unverifiable: draft.nutrition_basis_unverifiable === true || data.nutrition_basis_unverifiable === true,
    product_name: normalizeFoodName(
      suggestedFood?.name_zh || suggestedFood?.product_name || data.product_name
    ) || DEFAULT_OCR_FOOD_NAME,
  };
}

export async function saveCustomFood(params: {
  apiBaseUrl: string;
  userId: string;
  draft: OCRDraft;
  auth?: ApiAuth;
}) {
  if (params.draft.nutrition_basis_conflict) throw new Error(OCR_BASIS_CONFLICT_MESSAGE);
  const foodName = normalizeFoodName(params.draft.product_name);
  if (!foodName) {
    throw new Error(FOOD_NAME_REQUIRED_MESSAGE);
  }
  const resp = await fetch(`${params.apiBaseUrl}/custom-food`, {
    method: 'POST',
    headers: buildHeaders(params.auth, 'application/json'),
    body: JSON.stringify({
      user_id: params.userId,
      name_zh: foodName,
      brand: params.draft.brand,
      serving_size_g: params.draft.serving_size_g,
      servings_per_container: params.draft.servings_per_container,
      nutrition_per_serving: params.draft.nutrition_basis_unverifiable ? undefined : params.draft.nutrition_per_serving,
      nutrition_per_100g: params.draft.nutrition_per_100g,
      ocr_text: params.draft.ocr_text,
      source: 'nutrition-label-ocr',
    }),
  });
  reportIfUnauthorized(resp);
  const data = await readJson(resp);
  if (!resp.ok) {
    throw new Error(failureMessage(resp, data, '儲存自訂食品失敗'));
  }
  return data;
}

const OCR_NUTRIENTS = ['calories', 'protein', 'carbs', 'fat', 'sodium', 'fiber', 'sugar', 'saturated_fat', 'trans_fat'] as const;
type OCRNutrient = typeof OCR_NUTRIENTS[number];
export const OCR_BASIS_CONFLICT_MESSAGE = '每份與每 100 g 的讀值不一致，請核對標示後重新辨識。';
const OCR_INCOMPLETE_MESSAGE = '營養欄位不完整或缺少換算基準，無法直接加入紀錄。';
const OCR_PORTION_MESSAGE = '請輸入實際食用重量（0–2000 g，不含 0）。';

export function parseOCRPortion(value: string): number | null {
  const input = value.trim();
  if (!/^\d+(?:\.\d{1,2})?$/.test(input)) return null;
  const grams = Number(input);
  return grams > 0 && grams <= 2000 ? grams : null;
}

export function getOCRPortionPresets(draft: OCRDraft) {
  const positive = (value: unknown) => finite(value) && value > 0 ? value : null;
  const text = (value: number | null) => {
    if (!finite(value) || value <= 0 || value > 2000) return '';
    const rounded = String(Number(value.toFixed(2)));
    return parseOCRPortion(rounded) === null ? '' : rounded;
  };
  const serving = positive(draft.serving_size_g);
  const count = positive(draft.servings_per_container);
  const net = positive(draft.package_net_weight_g);
  const inferred = serving !== null && count !== null && count >= 1 ? serving * count : null;
  const packageConflict = net !== null && ((serving !== null && net < serving) ||
    (inferred !== null && Math.abs(net - inferred) > 0.010000001));
  const oneServing = text(serving);
  const printedPer100g = draft.nutrition_per_100g_source === 'label' &&
    canUseOCRNutrients(draft.nutrition_per_100g);
  const wholePackage = !packageConflict && (oneServing || printedPer100g) ? text(net ?? inferred) : '';
  return { oneServing, wholePackage, initial: oneServing || wholePackage, packageConflict };
}

export function stepOCRPortion(value: string, direction: -1 | 1): string {
  const current = parseOCRPortion(value);
  if (current === null) return value === '' && direction === 1 ? '5' : value;
  return String(Number(Math.min(2000, Math.max(0.01, current + direction * 5)).toFixed(2)));
}

function canUseOCRNutrients(values: Partial<Record<OCRNutrient, number | null>> | undefined): boolean {
  return OCR_NUTRIENTS.every((key) => {
    const value = values?.[key];
    return finite(value) && value >= 0;
  });
}

function getOCRRecordBasis(draft: OCRDraft) {
  if (draft.nutrition_per_100g_source === 'label' && canUseOCRNutrients(draft.nutrition_per_100g)) {
    return { values: draft.nutrition_per_100g, grams: 100 };
  }
  if (!draft.nutrition_basis_unverifiable && finite(draft.serving_size_g) && draft.serving_size_g > 0 &&
    canUseOCRNutrients(draft.nutrition_per_serving)) {
    return { values: draft.nutrition_per_serving, grams: draft.serving_size_g };
  }
  return null;
}

export function getOCRQuickAddIssue(draft: OCRDraft): string | null {
  if (draft.nutrition_basis_conflict) return OCR_BASIS_CONFLICT_MESSAGE;
  return getOCRRecordBasis(draft) ? null : OCR_INCOMPLETE_MESSAGE;
}

export function buildOCRDetectedFood(draft: OCRDraft, consumedGrams: number | null): DetectedFood {
  const foodName = normalizeFoodName(draft.product_name);
  if (!foodName) {
    throw new Error(FOOD_NAME_REQUIRED_MESSAGE);
  }
  if (draft.nutrition_basis_conflict) throw new Error(OCR_BASIS_CONFLICT_MESSAGE);
  const basis = getOCRRecordBasis(draft);
  if (!basis) throw new Error(OCR_INCOMPLETE_MESSAGE);
  if (!finite(consumedGrams) || consumedGrams <= 0 || consumedGrams > 2000) throw new Error(OCR_PORTION_MESSAGE);
  const nutrition = Object.fromEntries(OCR_NUTRIENTS.map((key) => {
    const value = basis.values?.[key];
    if (!finite(value)) throw new Error(OCR_INCOMPLETE_MESSAGE);
    const scaled = (value / basis.grams) * consumedGrams;
    if (!finite(scaled)) throw new Error(OCR_INCOMPLETE_MESSAGE);
    return [key, scaled];
  })) as Record<OCRNutrient, number>;
  return {
    id: `ocr_${Date.now()}`,
    foodName,
    confidence: 80,
    source: 'nutrition-label-ocr',
    needsConfirmation: false,
    boundingBox: { x: 0, y: 0, w: 0, h: 0 },
    estimatedWeight: consumedGrams,
    portionRange: { minG: consumedGrams, maxG: consumedGrams, uncertaintyPercent: 0 },
    portionEstimationMethod: 'user_confirmed_weight',
    reliability: {
      level: 'medium',
      score: 0.8,
      reasons: ['使用 Gemini OCR 讀取營養標示', '仍需人工核對包裝文字與每份重量'],
    },
    nutrition,
    gi: 'medium',
    allergens: [],
    warnings: ['營養標示 OCR 結果，建議人工核對後再長期使用'],
  };
}

export type OpenWebNutritionSource = {
  title: string;
  url: string;
};

export type OpenWebNutritionResult = {
  found: boolean;
  food?: DetectedFood;
  referenceNote?: string;
  sources: OpenWebNutritionSource[];
  cached?: boolean;
};

export async function searchOpenWebNutrition(params: {
  apiBaseUrl: string;
  accessToken?: string | null;
  foodName: string;
  grams?: number;
  healthConditions: string[];
  allergens: string[];
}): Promise<OpenWebNutritionResult> {
  const { apiBaseUrl, accessToken, foodName, grams = 100, healthConditions, allergens } = params;
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;

  const resp = await fetch(`${apiBaseUrl}/nutrition/web-search`, {
    method: 'POST',
    headers,
    body: JSON.stringify({
      food_name: foodName,
      grams,
      health_conditions: healthConditions,
      allergens,
    }),
  });
  reportIfUnauthorized(resp);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(typeof data?.error === 'string' ? data.error : `連網搜尋失敗（HTTP ${resp.status}）`);
  }

  const sources: OpenWebNutritionSource[] = Array.isArray(data?.sources)
    ? data.sources.filter((s: unknown): s is OpenWebNutritionSource =>
        Boolean(s && typeof (s as OpenWebNutritionSource).url === 'string'))
    : [];

  if (!data?.found) {
    return {
      found: false,
      referenceNote: typeof data?.reference_note === 'string'
        ? data.reference_note
        : '網路搜尋結果中未找到明確的營養標示資料。',
      sources,
      cached: Boolean(data?.cached),
    };
  }

  const rawNutrition = data.nutrition || {};
  const weight = typeof data.grams === 'number' && data.grams > 0 ? data.grams : grams;
  const warnings: string[] = Array.isArray(data.warnings) ? [...data.warnings] : [];
  const missingLabels: string[] = [];
  if (typeof rawNutrition.protein !== 'number') missingLabels.push('蛋白質');
  if (typeof rawNutrition.fat !== 'number') missingLabels.push('脂肪');
  if (typeof rawNutrition.carbs !== 'number') missingLabels.push('碳水');
  if (typeof rawNutrition.fiber !== 'number') missingLabels.push('膳食纖維');
  if (typeof rawNutrition.sodium !== 'number') missingLabels.push('鈉');
  if (missingLabels.length > 0) {
    warnings.push(`網路來源未提供：${missingLabels.join('、')}（未提供項目顯示為 0，非實測為 0）`);
  }
  if (typeof data.reference_note === 'string' && data.reference_note.trim()) {
    warnings.push(`資料基準：${data.reference_note.trim()}`);
  }
  if (sources.length > 0) {
    warnings.push(`參考來源：${sources.map((s) => s.title || s.url).join('、')}`);
  }

  const food: DetectedFood = {
    id: `tavily_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    foodName: typeof data.food_name === 'string' && data.food_name.trim() ? data.food_name.trim() : foodName,
    confidence: Math.round((typeof data.confidence === 'number' ? data.confidence : 0.65) * 100),
    source: typeof data.source === 'string' ? data.source : 'Tavily 網路參考',
    needsConfirmation: true,
    boundingBox: { x: 0, y: 0, w: 0, h: 0 },
    estimatedWeight: weight,
    portionRange: {
      minG: Math.max(1, Math.round(weight * 0.8)),
      maxG: Math.round(weight * 1.2),
      uncertaintyPercent: 20,
    },
    portionEstimationMethod: 'tavily_open_web_reference',
    reliability: {
      level: 'medium',
      score: typeof data.confidence === 'number' ? data.confidence : 0.65,
      reasons: ['Tavily 連網公開資料萃取，非 TFDA/USDA 官方資料庫'],
    },
    nutrition: {
      calories: typeof rawNutrition.calories === 'number' ? rawNutrition.calories : 0,
      protein: typeof rawNutrition.protein === 'number' ? rawNutrition.protein : 0,
      fat: typeof rawNutrition.fat === 'number' ? rawNutrition.fat : 0,
      carbs: typeof rawNutrition.carbs === 'number' ? rawNutrition.carbs : 0,
      fiber: typeof rawNutrition.fiber === 'number' ? rawNutrition.fiber : 0,
      sodium: typeof rawNutrition.sodium === 'number' ? rawNutrition.sodium : 0,
    },
    gi: 'medium',
    allergens: [],
    warnings,
  };

  return {
    found: true,
    food,
    referenceNote: typeof data.reference_note === 'string' ? data.reference_note : undefined,
    sources,
    cached: Boolean(data.cached),
  };
}
