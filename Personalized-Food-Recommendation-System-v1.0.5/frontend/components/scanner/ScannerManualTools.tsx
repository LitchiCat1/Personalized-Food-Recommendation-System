import React, { useState } from 'react';
import { View, Text, StyleSheet, Pressable, TextInput, ActivityIndicator } from 'react-native';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Palette, Typography, Spacing, Radius } from '@/constants/theme';
import type { DetectedFood } from '@/constants/mock-data';
import type { NutritionEnrichmentItem } from '@/lib/nutrition-enrichment-api';
import { parseScannerCatalogPortion, type RejectedDetection, type ScannerCatalogCandidate } from '@/lib/scanner';

type Props = {
  manualQuery: string;
  onManualQueryChange: (value: string) => void;
  manualSearching: boolean;
  onManualSearch: () => void;
};

export function ScannerPendingFoods({
  rs, items, identityItems = [], identityEnabled = false, identityDrafts = {}, identityPending = {},
  identityErrors = {}, identityLocked = false, identitySubmitting = false,
  onIdentityDraftChange, onConfirmIdentity, onOpenCatalogCandidate,
  catalogDraft, onCatalogGramsChange, onConfirmCatalogCandidate, catalogConfirmationDisabled = false,
  onWebSearchFood, webSearchingKey = null, webSearchErrors = {},
}: {
  rs: (value: number) => number;
  items: RejectedDetection[];
  identityItems?: NutritionEnrichmentItem[];
  identityEnabled?: boolean;
  identityDrafts?: Record<string, string>;
  identityPending?: Record<string, { name_zh: string }>;
  identityErrors?: Record<string, string>;
  identityLocked?: boolean;
  identitySubmitting?: boolean;
  onIdentityDraftChange?: (itemId: string, value: string) => void;
  onConfirmIdentity?: (itemId: string) => void;
  onOpenCatalogCandidate?: (itemId: string, candidate: ScannerCatalogCandidate) => void;
  catalogDraft?: { itemId: string; candidateKey: string; grams: string; food?: DetectedFood; error?: string } | null;
  onCatalogGramsChange?: (grams: string) => void;
  onConfirmCatalogCandidate?: () => void;
  catalogConfirmationDisabled?: boolean;
  onWebSearchFood?: (item: RejectedDetection, itemKey: string) => void;
  webSearchingKey?: string | null;
  webSearchErrors?: Record<string, string>;
}) {
  const [showEnglishCandidates, setShowEnglishCandidates] = useState<Record<string, boolean>>({});
  if (items.length === 0) return null;
  const hasChinese = (value: string) => /[\u4e00-\u9fff]/.test(value);
  return (
        <View style={styles.rejectedCard}>
          <View style={styles.rejectedHeader}>
            <Ionicons name="alert-circle-outline" size={rs(16)} color={Palette.status.warning} />
            <Text style={styles.rejectedTitle}>尚未納入營養合計的食物（{items.length} 項）</Text>
          </View>
          {items.map((item, index) => (
            <View key={item.item_id ?? `${item.label}_${index}`} style={styles.rejectedItem}>
              <View style={styles.rejectedItemHeader}>
                <Text style={styles.rejectedItemName} selectable>{item.label}</Text>
                <Text style={styles.rejectedItemConfidence}>辨識 {Math.round(item.confidence * 100)}%</Text>
              </View>
              <Text style={styles.rejectedText} selectable>{item.reason}</Text>
              {(item.search_hints || []).length > 0 ? (
                <Text style={styles.searchHintText}>建議搜尋：{(item.search_hints || []).join('、')}</Text>
              ) : null}
              {onOpenCatalogCandidate && item.item_id && item.catalog_candidates?.length ? (() => {
                const itemKey = item.item_id!;
                const zhCandidates = item.catalog_candidates.filter((c) => hasChinese(c.name_zh || ''));
                const enCandidates = item.catalog_candidates.filter((c) => !hasChinese(c.name_zh || ''));
                const enExpanded = Boolean(showEnglishCandidates[itemKey]);
                const visibleCandidates = enExpanded ? [...zhCandidates, ...enCandidates] : zhCandidates;
                return (
                <View style={styles.catalogSection}>
                  {visibleCandidates.length > 0 ? <Text style={styles.identityConfirmLabel}>本機食品候選</Text> : null}
                  {visibleCandidates.map((candidate) => (
                    <React.Fragment key={candidate.key}>
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={`選擇 ${candidate.name_zh || candidate.name_en}（${candidate.source}）`}
                      disabled={catalogConfirmationDisabled}
                      onPress={() => onOpenCatalogCandidate(item.item_id!, candidate)}
                      accessibilityState={{ expanded: catalogDraft?.itemId === item.item_id && catalogDraft?.candidateKey === candidate.key }}
                      style={styles.catalogCandidate}
                    >
                      <View style={styles.catalogCopy}>
                        <Text style={styles.catalogName}>{candidate.name_zh || candidate.name_en}</Text>
                        <Text style={styles.catalogSource}>{candidate.source}</Text>
                      </View>
                      <Ionicons name="chevron-forward" size={17} color={Palette.text.secondary} />
                    </Pressable>
                  {catalogDraft && catalogDraft.itemId === item.item_id && candidate.key === catalogDraft.candidateKey ? (
                    <View style={styles.catalogPreview}>
                      {catalogDraft.food ? (
                        <>
                          <Text style={styles.catalogName}>{catalogDraft.food.foodName}</Text>
                          <Text style={styles.catalogSource}>每 100 g · {catalogDraft.food.nutrition.calories} kcal · {catalogDraft.food.source}</Text>
                          <Text style={styles.catalogSource}>蛋白質 {catalogDraft.food.nutrition.protein} g · 碳水 {catalogDraft.food.nutrition.carbs} g · 脂肪 {catalogDraft.food.nutrition.fat} g · 鈉 {catalogDraft.food.nutrition.sodium} mg</Text>
                          {catalogDraft.food.warnings.map((warning) => (
                            <Text key={warning} style={styles.identityConfirmHint}>{warning}</Text>
                          ))}
                          <Text style={styles.identityConfirmLabel}>食用重量（g）</Text>
                          <TextInput
                            accessibilityLabel={`${item.label} 的食用重量（g）`}
                            inputMode="numeric"
                            value={catalogDraft.grams}
                            onChangeText={onCatalogGramsChange}
                            editable={!catalogConfirmationDisabled}
                            maxLength={10}
                            style={styles.identityConfirmInput}
                          />
                          {catalogDraft.grams.trim() && parseScannerCatalogPortion(catalogDraft.grams) === null ? (
                            <Text accessibilityRole="alert" style={styles.identityError}>請輸入 1 至 2,000 g 的整數食用重量。</Text>
                          ) : null}
                          <Pressable accessibilityRole="button" onPress={onConfirmCatalogCandidate}
                            disabled={catalogConfirmationDisabled || parseScannerCatalogPortion(catalogDraft.grams) === null}
                            style={[styles.identityConfirmButton, (catalogConfirmationDisabled || parseScannerCatalogPortion(catalogDraft.grams) === null) && styles.identityDisabled]}>
                            <Text style={styles.identityConfirmButtonText}>確認食材及份量</Text>
                          </Pressable>
                        </>
                      ) : catalogDraft.error ? null : <ActivityIndicator accessibilityLabel="載入食品資料" color={Palette.accent.green} />}
                      {catalogDraft.error ? <Text accessibilityRole="alert" style={styles.identityError}>{catalogDraft.error}</Text> : null}
                    </View>
                  ) : null}
                    </React.Fragment>
                  ))}
                  {enCandidates.length > 0 ? (
                    <Pressable
                      accessibilityRole="button"
                      accessibilityState={{ expanded: enExpanded }}
                      onPress={() => setShowEnglishCandidates((prev) => ({ ...prev, [itemKey]: !prev[itemKey] }))}
                      style={styles.englishToggle}
                    >
                      <Ionicons
                        name={enExpanded ? 'chevron-up-outline' : 'chevron-down-outline'}
                        size={14}
                        color={Palette.text.tertiary}
                      />
                      <Text style={styles.englishToggleText}>
                        {enExpanded
                          ? '隱藏英文 USDA 參考候選'
                          : `進階：查看英文 USDA 參考候選（${enCandidates.length} 筆）`}
                      </Text>
                    </Pressable>
                  ) : null}
                </View>
                );
              })() : null}
              {identityEnabled && item.item_id ? (() => {
                const identity = identityItems.find((candidate) => candidate.item_id === item.item_id &&
                  candidate.identity_confirmation_required === true && candidate.validation_issues.length === 0);
                if (!identity) return null;
                const pending = identityPending[item.item_id];
                const value = pending?.name_zh ?? identityDrafts[item.item_id] ?? identity.name_zh;
                return (
                  <View style={styles.identityConfirmSection}>
                    <Text style={styles.identityConfirmLabel}>確認食材名稱</Text>
                    <TextInput
                      accessibilityLabel={`${item.label} 的食材名稱`}
                      value={value}
                      onChangeText={(next) => onIdentityDraftChange?.(item.item_id!, next)}
                      maxLength={120}
                      editable={!identityLocked}
                      autoCorrect={false}
                      style={[styles.identityConfirmInput, identityLocked && styles.identityDisabled]}
                    />
                    <Text style={styles.identityConfirmHint}>只確認名稱；不會提高影像信心或修改估計份量。</Text>
                    {identityErrors[item.item_id] ? (
                      <Text accessibilityRole="alert" style={styles.identityError}>{identityErrors[item.item_id]}</Text>
                    ) : null}
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={pending ? '以相同名稱重試' : '確認食材名稱並重新查找'}
                      onPress={() => onConfirmIdentity?.(item.item_id!)}
                      disabled={identitySubmitting || (identityLocked && !pending)}
                      style={[styles.identityConfirmButton,
                        (identitySubmitting || (identityLocked && !pending)) && styles.identityDisabled]}
                    >
                      {identitySubmitting ? <ActivityIndicator size="small" color={Palette.text.inverse} /> : (
                        <>
                          <Ionicons name="checkmark-circle-outline" size={17} color={Palette.text.inverse} />
                          <Text style={styles.identityConfirmButtonText}>{pending ? '以相同名稱重試' : '確認並重新查找'}</Text>
                        </>
                      )}
                    </Pressable>
                  </View>
                );
              })() : null}
              {onWebSearchFood ? (() => {
                const itemKey = item.item_id ?? `${item.label}_${index}`;
                const isSearching = webSearchingKey === itemKey;
                const disabled = webSearchingKey !== null || catalogConfirmationDisabled;
                return (
                  <View style={styles.webSearchSection}>
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={`使用 Tavily 連網搜尋 ${item.label} 的營養資料`}
                      onPress={() => onWebSearchFood(item, itemKey)}
                      disabled={disabled}
                      style={[styles.webSearchButton, disabled && styles.identityDisabled]}
                    >
                      {isSearching ? (
                        <ActivityIndicator size="small" color={Palette.text.inverse} />
                      ) : (
                        <>
                          <Ionicons name="globe-outline" size={16} color={Palette.text.inverse} />
                          <Text style={styles.webSearchButtonText}>連網搜尋營養（Tavily）</Text>
                        </>
                      )}
                    </Pressable>
                    {webSearchErrors[itemKey] ? (
                      <Text accessibilityRole="alert" style={styles.identityError}>{webSearchErrors[itemKey]}</Text>
                    ) : null}
                  </View>
                );
              })() : null}
            </View>
          ))}
        </View>
  );
}

export default function ScannerManualTools({
  manualQuery,
  onManualQueryChange,
  manualSearching,
  onManualSearch,
}: Props) {
  return (
      <View style={styles.manualCard}>
        <View style={styles.manualSearchRow}>
          <TextInput
            accessibilityLabel="搜尋食品名稱"
            value={manualQuery}
            onChangeText={onManualQueryChange}
            onSubmitEditing={manualSearching ? undefined : onManualSearch}
            returnKeyType="search"
            placeholder="輸入食品名稱，例如：白飯"
            placeholderTextColor={Palette.text.muted}
            style={styles.manualInput}
          />
          <Pressable accessibilityRole="button" accessibilityLabel="搜尋" aria-busy={manualSearching} disabled={manualSearching} onPress={onManualSearch} style={styles.manualButton}>
            {manualSearching ? (
              <ActivityIndicator size="small" color={Palette.text.inverse} />
            ) : (
              <Text style={styles.manualButtonText}>搜尋</Text>
            )}
          </Pressable>
        </View>
      </View>
  );
}

const styles = StyleSheet.create({
  rejectedCard: {
    backgroundColor: Palette.accent.orangeDim,
    borderRadius: Radius.lg,
    marginBottom: Spacing.lg,
    borderWidth: 1,
    borderColor: 'rgba(245,158,11,0.22)',
    padding: Spacing.md,
  },
  rejectedHeader: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginBottom: Spacing.sm },
  rejectedTitle: { ...Typography.bodyBold, color: Palette.status.warning },
  rejectedItem: {
    marginBottom: Spacing.sm,
    paddingTop: Spacing.sm,
    borderTopWidth: 1,
    borderTopColor: 'rgba(245,158,11,0.18)',
    gap: 4,
  },
  rejectedItemHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
  },
  rejectedItemName: { ...Typography.bodyBold, color: Palette.text.primary, flex: 1 },
  rejectedItemConfidence: { ...Typography.small, ...Typography.number, color: Palette.text.tertiary },
  rejectedText: { ...Typography.small, color: Palette.text.secondary },
  searchHintText: { ...Typography.small, color: Palette.accent.blue, marginTop: 2 },
  catalogSection: { marginTop: Spacing.sm, gap: Spacing.xs },
  catalogCandidate: {
    minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    borderRadius: Radius.sm, backgroundColor: Palette.bg.card, padding: Spacing.sm,
  },
  catalogCopy: { flex: 1, minWidth: 0 },
  catalogName: { ...Typography.bodyBold, color: Palette.text.primary },
  catalogSource: { ...Typography.small, color: Palette.text.secondary },
  englishToggle: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    minHeight: 36,
    paddingVertical: 4,
  },
  englishToggleText: { ...Typography.small, color: Palette.text.tertiary },
  catalogPreview: { marginTop: Spacing.xs, gap: Spacing.xs },
  webSearchSection: { marginTop: Spacing.sm, gap: Spacing.xs },
  webSearchButton: {
    minHeight: 44,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: Spacing.xs,
    borderRadius: Radius.sm,
    backgroundColor: Palette.accent.blue,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.xs,
  },
  webSearchButtonText: { ...Typography.bodyBold, color: Palette.text.inverse },
  identityConfirmSection: { marginTop: Spacing.sm, gap: Spacing.xs },
  identityConfirmLabel: { ...Typography.caption, color: Palette.text.primary },
  identityConfirmInput: {
    minHeight: 46, borderWidth: 1, borderColor: Palette.border.subtle,
    borderRadius: Radius.md, backgroundColor: Palette.bg.card, color: Palette.text.primary,
    paddingHorizontal: Spacing.sm, ...Typography.body,
  },
  identityConfirmHint: { ...Typography.caption, color: Palette.text.secondary },
  identityError: { ...Typography.caption, color: Palette.status.error },
  identityConfirmButton: {
    minHeight: 46, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.xs,
    borderRadius: Radius.md, backgroundColor: Palette.accent.green, paddingHorizontal: Spacing.md,
  },
  identityConfirmButtonText: { ...Typography.bodyBold, color: Palette.text.inverse },
  identityDisabled: { opacity: 0.55 },
  manualCard: {
    marginTop: Spacing.md,
    marginBottom: Spacing.xl,
  },
  manualSearchRow: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'center' },
  manualInput: {
    flex: 1,
    minWidth: 0,
    minHeight: 48,
    backgroundColor: Palette.bg.elevated,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: Palette.border.subtle,
    color: Palette.text.primary,
    paddingHorizontal: Spacing.md,
    ...Typography.caption,
  },
  manualButton: {
    minHeight: 48,
    minWidth: 72,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: Palette.accent.green,
    borderRadius: Radius.lg,
    paddingHorizontal: Spacing.md,
  },
  manualButtonText: { ...Typography.bodyBold, color: Palette.text.inverse },
});
