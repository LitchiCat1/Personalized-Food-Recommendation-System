import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet, Pressable, TextInput, ActivityIndicator } from 'react-native';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Palette, Typography, Spacing, Radius, Shadows } from '@/constants/theme';
import DataPill from '@/components/ui/data-pill';
import PrimaryButton from '@/components/ui/primary-button';
import type { DetectedFood } from '@/constants/mock-data';
import { formatFoodSourceLabel } from '@/lib/dietary-records';
import { perMealBudget } from '@/lib/meal';

type Props = {
  rs: (value: number) => number;
  wp: (value: number) => number;
  results: DetectedFood[];
  onAddRecord: () => void;
  onWeightChange: (foodId: string, nextWeight: number) => void;
  submitting?: boolean;
  disabled?: boolean;
  addDisabled?: boolean;
  /**
   * 使用者的每日鈉上限（後端已依疾病調整）。之前這裡寫死 800/1200mg，
   * 跟疾病無關——腎臟病每日上限 1500mg、單餐 500mg，掃到 700mg 的餐點
   * 會顯示成正常色。
   */
  sodiumDailyTarget?: number;
  /** 這一餐合計超過單餐上限的提醒（每道單獨看都在範圍內）。 */
  mealWarnings?: string[];
  hasUnmatchedFoods?: boolean;
};

export default function ScannerResults({ rs, wp, results, onAddRecord, onWeightChange, submitting = false, disabled = false, addDisabled = false, sodiumDailyTarget, mealWarnings = [], hasUnmatchedFoods = false }: Props) {
  const controlsDisabled = submitting || disabled;
  const sodiumMealBudget = perMealBudget(sodiumDailyTarget, 2000);
  const [weightDrafts, setWeightDrafts] = useState<Record<string, string>>({});
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  useEffect(() => {
    const defaultExpanded = results.length <= 2;
    setExpandedIds((prev) => {
      const next: Record<string, boolean> = {};
      for (const food of results) {
        next[food.id] = prev[food.id] !== undefined ? prev[food.id] : defaultExpanded;
      }
      return next;
    });
  }, [results]);

  useEffect(() => {
    setWeightDrafts((prev) => {
      const next: Record<string, string> = {};
      for (const food of results) {
        const currentWeightText = String(Math.round(food.estimatedWeight));
        const draft = prev[food.id];
        if (draft !== undefined && Number(draft) === Math.round(food.estimatedWeight)) {
          next[food.id] = draft;
        } else {
          next[food.id] = currentWeightText;
        }
      }
      return next;
    });
  }, [results]);

  if (results.length === 0) {
    return (
      <View style={styles.placeholderCard}>
        <Ionicons name="image-outline" size={rs(34)} color={Palette.text.tertiary} />
        <Text style={styles.placeholderTitle}>{hasUnmatchedFoods ? '目前沒有可記錄的營養' : '尚未產生辨識結果'}</Text>
        {hasUnmatchedFoods ? <Text style={styles.placeholderText}>待確認食材未計入營養合計。</Text> : null}
      </View>
    );
  }

  const totalCal = Math.round(results.reduce((sum, f) => sum + f.nutrition.calories, 0));
  const totalProtein = Math.round(results.reduce((s, f) => s + f.nutrition.protein, 0) * 10) / 10;
  const totalSodium = Math.round(results.reduce((sum, f) => sum + f.nutrition.sodium, 0));
  const allExpanded = results.length > 0 && results.every((f) => expandedIds[f.id] ?? results.length <= 2);

  const toggleItemExpanded = (foodId: string) => {
    setExpandedIds((prev) => ({
      ...prev,
      [foodId]: !(prev[foodId] ?? results.length <= 2),
    }));
  };

  const toggleAllExpanded = () => {
    const target = !allExpanded;
    const next: Record<string, boolean> = {};
    for (const food of results) next[food.id] = target;
    setExpandedIds(next);
  };

  return (
    <>
      {mealWarnings.length > 0 ? (
        <View style={styles.mealWarningCard}>
          <Ionicons name="alert-circle-outline" size={18} color={Palette.status.warning} />
          <View style={styles.mealWarningCopy}>
            <Text style={styles.mealWarningTitle}>這一餐加起來超過單餐上限</Text>
            {mealWarnings.map((warning) => (
              <Text key={warning} style={styles.mealWarningText}>{warning}</Text>
            ))}
          </View>
        </View>
      ) : null}

      <View style={styles.totalCard}>
        <View style={styles.totalHeader}>
          <Text accessibilityRole="header" style={styles.totalTitle}>可記錄項目合計</Text>
          <DataPill tone={totalSodium > sodiumMealBudget ? 'warning' : 'success'}>鈉 {totalSodium}mg</DataPill>
        </View>
        <View style={styles.totalRow}>
          <View style={styles.totalItem}>
            <Text style={styles.totalLabel}>熱量</Text>
            <Text style={[styles.totalValue, { color: Palette.accent.green }]}>{totalCal} kcal</Text>
          </View>
          <View style={styles.totalItem}>
            <Text style={styles.totalLabel}>蛋白質</Text>
            <Text style={[styles.totalValue, { color: Palette.accent.blue }]}>{totalProtein} g</Text>
          </View>
          <View style={styles.totalItem}>
            <Text style={styles.totalLabel}>項目</Text>
            <Text style={[styles.totalValue, { color: Palette.text.primary }]}>{results.length} 項</Text>
          </View>
        </View>
        {hasUnmatchedFoods ? <Text style={styles.totalNote}>待確認食材不會加入這筆紀錄。</Text> : null}
        <PrimaryButton
          label={submitting ? '儲存中' : '加入今日紀錄'}
          onPress={onAddRecord}
          disabled={controlsDisabled || addDisabled}
          icon={submitting
            ? <ActivityIndicator size="small" color={Palette.text.inverse} />
            : <Ionicons name="add-circle-outline" size={18} color={Palette.text.inverse} />}
        />
      </View>

      {results.length >= 2 ? (
        <View style={styles.listToolbar}>
          <Text style={styles.listToolbarTitle}>已配對品項（{results.length} 項）</Text>
          <Pressable
            onPress={toggleAllExpanded}
            accessibilityRole="button"
            accessibilityLabel={allExpanded ? '全部收合品項明細' : '全部展開品項明細'}
            style={styles.expandAllButton}
          >
            <Ionicons
              name={allExpanded ? 'chevron-up-outline' : 'chevron-down-outline'}
              size={15}
              color={Palette.accent.green}
            />
            <Text style={styles.expandAllText}>{allExpanded ? '全部收合' : '全部展開'}</Text>
          </Pressable>
        </View>
      ) : null}

      {results.map((food) => {
        const sourceLabel = formatFoodSourceLabel(food.source);
        const catalogPortion = food.portionEstimationMethod === 'user_confirmed_catalog_portion';
        const isExpanded = expandedIds[food.id] ?? results.length <= 2;
        return (
          <View key={food.id} style={[styles.foodCard, !isExpanded && styles.foodCardCompact]}>
            <Pressable
              onPress={() => toggleItemExpanded(food.id)}
              accessibilityRole="button"
              accessibilityState={{ expanded: isExpanded }}
              accessibilityLabel={`${food.foodName}，${isExpanded ? '收合' : '展開'}明細與份量調整`}
              style={styles.foodTop}
            >
              <View style={styles.foodInfo}>
                <View style={styles.foodTitleRow}>
                  <Text style={styles.foodName} numberOfLines={isExpanded ? undefined : 1}>{food.foodName}</Text>
                  {food.warnings.length > 0 || food.needsConfirmation ? (
                    <Ionicons name="warning-outline" size={15} color={Palette.status.warning} />
                  ) : null}
                </View>
                <Text style={styles.sourceLabel} numberOfLines={1}>
                  {sourceLabel || '未標示'} · 辨識 {food.confidence}%
                </Text>
              </View>
              <View style={styles.foodTopActions}>
                <DataPill tone={food.confidence >= 80 ? 'success' : 'warning'}>
                  {Math.round(food.estimatedWeight)}g · {Math.round(food.nutrition.calories)} kcal
                </DataPill>
                <View style={styles.expandChevron}>
                  <Ionicons
                    name={isExpanded ? 'chevron-up' : 'chevron-down'}
                    size={18}
                    color={Palette.text.secondary}
                  />
                </View>
              </View>
            </Pressable>

            {!isExpanded ? (
              <View style={styles.compactMetricsRow}>
                <Text style={styles.compactMetric}>
                  蛋白質 <Text style={[styles.numeric, { color: Palette.accent.blue }]}>{food.nutrition.protein}g</Text>
                </Text>
                <Text style={styles.compactDivider}>·</Text>
                <Text style={styles.compactMetric}>
                  碳水 <Text style={[styles.numeric, { color: Palette.accent.orange }]}>{food.nutrition.carbs}g</Text>
                </Text>
                <Text style={styles.compactDivider}>·</Text>
                <Text style={styles.compactMetric}>
                  脂肪 <Text style={[styles.numeric, { color: Palette.accent.purple }]}>{food.nutrition.fat}g</Text>
                </Text>
                <Text style={styles.compactDivider}>·</Text>
                <Text style={styles.compactMetric}>
                  鈉 <Text style={[styles.numeric, { color: food.nutrition.sodium > sodiumMealBudget ? Palette.status.warning : Palette.accent.pink }]}>{food.nutrition.sodium}mg</Text>
                </Text>
              </View>
            ) : null}

            {isExpanded ? (
              <>
            <View style={styles.portionSection}>
              <View style={styles.portionHeader}>
                <Ionicons name="scale-outline" size={16} color={Palette.text.secondary} />
                <Text style={styles.portionTitle}>{food.portionAdjusted ? '已調整份量' : catalogPortion ? '已確認份量' : '估算份量'}</Text>
              </View>
              <View style={styles.portionControls}>
                <Pressable
                  onPress={() => onWeightChange(food.id, food.estimatedWeight - 10)}
                  disabled={controlsDisabled}
                  accessibilityRole="button"
                  accessibilityLabel={`${food.foodName} 減少 10 克`}
                  aria-disabled={controlsDisabled}
                  style={[styles.portionButton, controlsDisabled && styles.controlDisabled]}
                >
                  <Ionicons name="remove" size={20} color={Palette.text.primary} />
                </Pressable>
                <View style={[styles.portionField, controlsDisabled && styles.controlDisabled]}>
                  <TextInput
                    value={weightDrafts[food.id] ?? String(Math.round(food.estimatedWeight))}
                    onChangeText={(value) => {
                      const digits = value.replace(/[^0-9]/g, '');
                      setWeightDrafts((prev) => ({ ...prev, [food.id]: digits }));
                      const next = Number(digits);
                      if (digits.length > 0 && Number.isFinite(next) && next > 0) {
                        onWeightChange(food.id, next);
                      }
                    }}
                    onBlur={() => {
                      const digits = (weightDrafts[food.id] ?? '').trim();
                      const next = Number(digits);
                      if (!digits || !Number.isFinite(next) || next <= 0) {
                        setWeightDrafts((prev) => ({ ...prev, [food.id]: String(Math.round(food.estimatedWeight)) }));
                      }
                    }}
                    keyboardType="numeric"
                    accessibilityLabel={`${food.foodName} 份量（克）`}
                    selectTextOnFocus
                    editable={!controlsDisabled}
                    style={styles.portionInput}
                  />
                  <Text style={styles.portionUnit}>g</Text>
                </View>
                <Pressable
                  onPress={() => onWeightChange(food.id, food.estimatedWeight + 10)}
                  disabled={controlsDisabled}
                  accessibilityRole="button"
                  accessibilityLabel={`${food.foodName} 增加 10 克`}
                  aria-disabled={controlsDisabled}
                  style={[styles.portionButton, controlsDisabled && styles.controlDisabled]}
                >
                  <Ionicons name="add" size={20} color={Palette.text.primary} />
                </Pressable>
                {food.portionAdjusted ? (
                  <Pressable
                    onPress={() => onWeightChange(food.id, food.originalEstimatedWeight || food.estimatedWeight)}
                    disabled={controlsDisabled}
                    accessibilityRole="button"
                    accessibilityLabel={`${food.foodName} 還原估算份量`}
                    aria-disabled={controlsDisabled}
                    style={[styles.resetButton, controlsDisabled && styles.controlDisabled]}
                  >
                    <Text style={styles.resetButtonText}>還原份量</Text>
                  </Pressable>
                ) : null}
              </View>
            </View>

            <View style={styles.tagsRow}>
              {!catalogPortion ? <DataPill tone={food.gi === 'high' ? 'danger' : food.gi === 'medium' ? 'warning' : 'success'}>
                GI {food.gi === 'high' ? '高' : food.gi === 'medium' ? '中' : '低'}
              </DataPill> : null}
              {food.nutrition.is_fried ? <DataPill tone="danger">油炸食物</DataPill> : null}
              {food.needsConfirmation ? <DataPill tone="warning">需人工確認</DataPill> : null}
              {food.allergens.map((a) => <DataPill key={a} tone="warning">{a}</DataPill>)}
            </View>

            {food.warnings.length > 0 ? (
              <View style={styles.warningBanner}>
                <Ionicons name="warning-outline" size={15} color={Palette.status.warning} />
                <Text style={styles.warningText}>{food.warnings.join('；')}</Text>
              </View>
            ) : null}

            <Text accessibilityRole="header" style={styles.nutritionHeading}>目前份量營養 · <Text style={styles.numeric}>{food.estimatedWeight} g</Text></Text>
            <View style={styles.nutritionGrid}>
              {[
                { key: 'calories', label: '熱量', value: food.nutrition.calories, unit: 'kcal', color: Palette.accent.green },
                { key: 'protein', label: '蛋白質', value: food.nutrition.protein, unit: 'g', color: Palette.accent.blue },
                { key: 'carbs', label: '總碳水化合物', value: food.nutrition.carbs, unit: 'g', color: Palette.accent.orange },
                { key: 'sugar', label: '總糖', value: food.nutrition.sugar ?? 0, unit: 'g', color: Palette.accent.orange },
                { key: 'fat', label: '總脂肪', value: food.nutrition.fat, unit: 'g', color: Palette.accent.purple },
                { key: 'saturated_fat', label: '飽和脂肪', value: food.nutrition.saturated_fat ?? 0, unit: 'g', color: Palette.accent.purple },
                { key: 'trans_fat', label: '反式脂肪', value: food.nutrition.trans_fat ?? 0, unit: 'g', color: Palette.status.error },
                { key: 'fiber', label: '膳食纖維', value: food.nutrition.fiber, unit: 'g', color: Palette.accent.cyan },
                { key: 'sodium', label: '鈉', value: food.nutrition.sodium, unit: 'mg', color: food.nutrition.sodium > sodiumMealBudget ? Palette.status.warning : Palette.accent.pink },
              ].map((item) => (
                <View key={item.label} style={[styles.nutritionItem, { minWidth: wp(26) }]}>
                  <Text style={styles.nutritionLabel}>{item.label}</Text>
                  <Text style={[styles.nutritionValue, { color: item.color }]}>
                    {food.missingNutritionFields?.includes(item.key) ? '未提供' : <>
                      {item.value}
                      <Text style={styles.nutritionUnit}> {item.unit}</Text>
                    </>}
                  </Text>
                </View>
              ))}
            </View>
              </>
            ) : null}
          </View>
        );
      })}
    </>
  );
}

const styles = StyleSheet.create({
  placeholderCard: {
    backgroundColor: Palette.bg.card,
    borderRadius: Radius.xl,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: Palette.border.subtle,
    gap: Spacing.sm,
    padding: Spacing['3xl'],
    marginBottom: Spacing.xl,
    ...Shadows.soft,
  },
  placeholderTitle: { ...Typography.bodyBold, color: Palette.text.primary },
  placeholderText: { ...Typography.caption, color: Palette.text.tertiary, textAlign: 'center' },
  foodCard: {
    backgroundColor: Palette.bg.card,
    borderRadius: Radius.lg,
    marginBottom: Spacing.sm,
    borderWidth: 1,
    borderColor: Palette.border.subtle,
    padding: Spacing.lg,
    gap: Spacing.md,
    ...Shadows.card,
  },
  foodCardCompact: {
    paddingVertical: Spacing.md,
    gap: Spacing.sm,
  },
  listToolbar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: Spacing.xs,
    marginBottom: Spacing.sm,
    gap: Spacing.sm,
  },
  listToolbarTitle: { ...Typography.bodyBold, color: Palette.text.secondary },
  expandAllButton: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    minHeight: 44,
    paddingHorizontal: Spacing.sm,
    justifyContent: 'center',
  },
  expandAllText: { ...Typography.caption, color: Palette.accent.green, fontWeight: '600' },
  foodTop: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: Spacing.sm, minHeight: 44 },
  foodInfo: { flexGrow: 1, flexBasis: 132, minWidth: 0, gap: 2 },
  foodTitleRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  foodTopActions: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  expandChevron: {
    width: 32,
    height: 32,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: Radius.full,
    backgroundColor: Palette.bg.elevated,
  },
  compactMetricsRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: Spacing.xs,
    borderTopWidth: 1,
    borderTopColor: Palette.border.subtle,
    paddingTop: Spacing.sm,
  },
  compactMetric: { ...Typography.small, color: Palette.text.secondary },
  compactDivider: { ...Typography.small, color: Palette.text.tertiary },
  foodName: { ...Typography.h3, color: Palette.text.primary, flexShrink: 1 },
  sourceLabel: { ...Typography.caption, color: Palette.text.secondary },
  portionSection: {
    borderTopWidth: 1,
    borderTopColor: Palette.border.subtle,
    paddingTop: Spacing.md,
    gap: Spacing.sm,
  },
  portionHeader: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  portionTitle: { ...Typography.bodyBold, color: Palette.text.secondary, flex: 1 },
  portionControls: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, flexWrap: 'wrap' },
  portionButton: {
    minHeight: 44,
    minWidth: 44,
    backgroundColor: Palette.bg.card,
    borderRadius: Radius.md,
    paddingHorizontal: Spacing.sm,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: Palette.border.subtle,
  },
  portionField: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingRight: Spacing.sm,
    minHeight: 44,
    backgroundColor: Palette.bg.card,
    borderRadius: Radius.md,
    borderWidth: 1,
    borderColor: Palette.border.subtle,
  },
  portionInput: {
    width: 60,
    minHeight: 44,
    color: Palette.text.primary,
    paddingHorizontal: Spacing.sm,
    paddingVertical: 10,
    textAlign: 'center',
    ...Typography.caption,
    ...Typography.number,
  },
  portionUnit: { ...Typography.caption, color: Palette.text.secondary },
  resetButton: { minHeight: 44, paddingHorizontal: Spacing.sm, justifyContent: 'center' },
  resetButtonText: { ...Typography.caption, color: Palette.text.secondary },
  controlDisabled: { opacity: 0.48 },
  tagsRow: { flexDirection: 'row', gap: Spacing.sm, flexWrap: 'wrap' },
  mealWarningCard: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.sm,
    backgroundColor: Palette.accent.orangeDim,
    borderRadius: Radius.lg,
    borderLeftWidth: 3,
    borderLeftColor: Palette.status.warning,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  mealWarningCopy: { flex: 1, gap: 2 },
  mealWarningTitle: { ...Typography.caption, color: Palette.text.primary, fontWeight: '700' },
  mealWarningText: { ...Typography.small, color: Palette.text.secondary },
  warningBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    backgroundColor: Palette.accent.orangeDim,
    borderRadius: Radius.md,
    padding: Spacing.md,
    borderWidth: 1,
    borderColor: 'rgba(245,158,11,0.2)',
  },
  warningText: { ...Typography.caption, color: Palette.text.secondary, flex: 1 },
  nutritionHeading: { ...Typography.bodyBold, color: Palette.text.primary },
  numeric: { ...Typography.number },
  nutritionGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
  nutritionItem: { backgroundColor: Palette.bg.elevated, borderRadius: Radius.md, padding: Spacing.sm, flex: 1 },
  nutritionLabel: { ...Typography.small, color: Palette.text.tertiary, marginBottom: 2 },
  nutritionValue: { ...Typography.caption, ...Typography.number },
  nutritionUnit: { ...Typography.small, color: Palette.text.tertiary },
  totalCard: {
    backgroundColor: Palette.bg.card,
    borderRadius: Radius.xl,
    borderWidth: 1,
    borderColor: 'rgba(31,157,114,0.18)',
    padding: Spacing.xl,
    gap: Spacing.lg,
    ...Shadows.card,
  },
  totalHeader: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: Spacing.sm },
  totalTitle: { ...Typography.h3, color: Palette.text.primary },
  totalRow: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
  totalItem: { flexGrow: 1, flexBasis: 80, backgroundColor: Palette.bg.elevated, borderRadius: Radius.sm, padding: Spacing.sm },
  totalLabel: { ...Typography.small, color: Palette.text.tertiary, marginBottom: 4 },
  totalValue: { ...Typography.bodyBold, ...Typography.number },
  totalNote: { ...Typography.caption, color: Palette.text.secondary },
});
