"""產出 NutriLens 畢業專題 10 分鐘口頭報告 PPT（16:9 寬螢幕，含演講者備忘稿與壓測圖表）。"""

from __future__ import annotations

from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent.parent
RESULTS_DIR = ROOT / "k6" / "results"
OUT_PPTX = ROOT / "NutriLens_專題報告.pptx"

# 配色（NutriLens 品牌主色：深森林綠 + 柔和薄荷 + 乾淨白底）
DARK_BG = RGBColor(0x0F, 0x29, 0x22)
LIGHT_BG = RGBColor(0xF8, 0xFA, 0xFC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREEN = RGBColor(0x1F, 0x7A, 0x5A)
GREEN_LIGHT = RGBColor(0xE6, 0xF4, 0xEE)
MINT = RGBColor(0x6E, 0xE7, 0xB7)
BLUE = RGBColor(0x25, 0x63, 0xEB)
BLUE_LIGHT = RGBColor(0xEF, 0xF6, 0xFF)
AMBER = RGBColor(0xD9, 0x77, 0x06)
AMBER_LIGHT = RGBColor(0xFF, 0xFB, 0xEB)
INK = RGBColor(0x0F, 0x17, 0x2A)
BODY = RGBColor(0x33, 0x41, 0x55)
MUTED = RGBColor(0x64, 0x74, 0x8B)
BORDER = RGBColor(0xE2, 0xE8, 0xF0)

FONT = "Microsoft JhengHei"


def set_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_textbox(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    size: int = 16,
    bold: bool = False,
    color: RGBColor = INK,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    line_spacing: float = 1.25,
):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    run = p.add_run()
    run.text = text
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return box


def add_bullets(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    items: list[str],
    size: int = 15,
    color: RGBColor = BODY,
    space_after: int = 10,
):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for idx, item in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.line_spacing = 1.3
        run = p.add_run()
        run.text = f"▪  {item}"
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.color.rgb = color
    return box


def add_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    fill_color: RGBColor = WHITE,
    border_color: RGBColor = BORDER,
):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(left),
        Inches(top),
        Inches(width),
        Inches(height),
    )
    shape.adjustments[0] = 0.06
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.color.rgb = border_color
    shape.line.width = Pt(1)
    return shape


def add_circle_badge(slide, left: float, top: float, diameter: float, text: str, bg: RGBColor, fg: RGBColor = WHITE, size: int = 16):
    oval = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(left), Inches(top), Inches(diameter), Inches(diameter))
    oval.fill.solid()
    oval.fill.fore_color.rgb = bg
    oval.line.fill.background()
    tf = oval.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = fg
    return oval


def add_header(slide, section: str, title: str, page_num: int, total_pages: int) -> None:
    set_bg(slide, LIGHT_BG)
    add_textbox(slide, 0.7, 0.45, 6.0, 0.35, section, size=13, bold=True, color=GREEN)
    add_textbox(slide, 0.7, 0.82, 11.5, 0.65, title, size=30, bold=True, color=INK)
    add_textbox(slide, 11.6, 6.95, 1.1, 0.3, f"{page_num} / {total_pages}", size=11, color=MUTED, align=PP_ALIGN.RIGHT)
    add_textbox(slide, 0.7, 6.95, 5.0, 0.3, "NutriLens 個人化飲食推薦系統", size=11, color=MUTED)


def add_notes(slide, text: str) -> None:
    notes_slide = slide.notes_slide
    notes_slide.notes_text_frame.text = text


def build_deck() -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    total = 11

    # ── Slide 1: 封面（Dark） ─────────────────────────────────────────────
    s1 = prs.slides.add_slide(blank)
    set_bg(s1, DARK_BG)
    add_circle_badge(s1, 0.9, 1.35, 0.75, "NL", GREEN, WHITE, size=20)
    add_textbox(s1, 1.85, 1.5, 5.0, 0.45, "大學畢業專題口頭報告  ·  v1.0.6", size=15, bold=True, color=MINT)
    add_textbox(s1, 0.9, 2.35, 11.2, 1.1, "NutriLens", size=54, bold=True, color=WHITE)
    add_textbox(s1, 0.9, 3.45, 11.0, 0.8, "個人化飲食推薦與 AI 智慧營養辨識系統", size=28, bold=True, color=MINT)
    add_textbox(
        s1, 0.9, 4.45, 9.8, 0.9,
        "結合拍照食物辨識、台灣 TFDA / 美國 USDA / 連網三層營養查詢與慢性病過敏原把關，\n讓台灣外食族用最少的步驟完成每日飲食紀錄與健康管理。",
        size=16, color=RGBColor(0xCB, 0xD5, 0xE1), line_spacing=1.45,
    )
    add_textbox(s1, 0.9, 6.3, 11.0, 0.4, "簡報時長：約 10 分鐘　｜　技術架構：Expo React Native Web · Python Flask · SQLite · Tailscale", size=13, color=RGBColor(0x94, 0xA3, 0xB8))
    add_notes(s1, "【約 30 秒】各位評審老師大家好，今天要介紹我們的畢業專題 NutriLens——個人化飲食推薦與 AI 智慧營養辨識系統。接下來大約用 10 分鐘，從動機、核心功能、系統架構到壓力測試結果向大家報告。")

    # ── Slide 2: 研究動機與解決痛點 ───────────────────────────────────────
    s2 = prs.slides.add_slide(blank)
    add_header(s2, "01 · 研究動機", "台灣外食族與慢病族群面臨的三大飲食痛點", 2, total)
    pains = [
        ("1", "營養資訊不透明", "台灣便當、自助餐與小吃種類繁多，沒有包裝標示，很難知道一餐到底吃了多少熱量與鈉。", GREEN),
        ("2", "健康風險難即時把關", "高血壓、糖尿病、腎臟病或食物過敏族群，往往吃完才發現鈉、糖或過敏原超標。", AMBER),
        ("3", "傳統紀錄工具太繁瑣", "手動逐項搜尋並輸入克數很花時間，多數使用者記錄不到一週就放棄。", BLUE),
    ]
    for i, (num, head, desc, col) in enumerate(pains):
        x = 0.7 + i * 4.05
        add_card(s2, x, 2.0, 3.75, 4.2, WHITE, BORDER)
        add_circle_badge(s2, x + 0.35, 2.4, 0.65, num, col, WHITE, size=20)
        add_textbox(s2, x + 0.35, 3.3, 3.05, 0.5, head, size=20, bold=True, color=INK)
        add_textbox(s2, x + 0.35, 3.95, 3.05, 1.9, desc, size=15, color=BODY, line_spacing=1.45)
    add_notes(s2, "【約 1 分鐘】我們先看為什麼要做這個題目。台灣外食比例很高，第一是便當與小吃沒有營養標示；第二是慢性病或過敏族群缺乏即時提醒；第三是傳統手動輸入太麻煩，大家很難持續。因此我們希望用拍照就能自動算營養並提醒風險。")

    # ── Slide 3: 系統核心特色總覽（2×2 卡片） ─────────────────────────────
    s3 = prs.slides.add_slide(blank)
    add_header(s3, "02 · 系統特色", "NutriLens 四大核心功能模組", 3, total)
    feats = [
        ("AI 拍照多品項辨識", "一次拍下整份便當或餐點，自動拆解多道菜色與估計重量，並支援手動微調份量（-10g / +10g）。", GREEN_LIGHT, GREEN),
        ("三層權威營養查詢", "優先對照台灣 TFDA 與美國 USDA 官方資料庫，未收錄小吃再按需啟動 Tavily 連網搜尋與 AI 審核。", BLUE_LIGHT, BLUE),
        ("個人化健康安全雷達", "依身高、體重、年齡與活動量自動計算 BMR/TDEE，並依慢性病與過敏原給予紅黃綠風險警示。", AMBER_LIGHT, AMBER),
        ("本機隱私與跨裝置存取", "帳號與飲食紀錄存於本機 SQLite，搭配 Tailscale Funnel 提供免設路由器的安全 HTTPS 外部連線。", GREEN_LIGHT, GREEN),
    ]
    for idx, (head, desc, bg, col) in enumerate(feats):
        r, c = divmod(idx, 2)
        x = 0.7 + c * 6.05
        y = 1.9 + r * 2.45
        add_card(s3, x, y, 5.8, 2.15, WHITE, BORDER)
        add_circle_badge(s3, x + 0.3, y + 0.35, 0.55, str(idx + 1), col, WHITE, size=16)
        add_textbox(s3, x + 1.05, y + 0.35, 4.4, 0.45, head, size=19, bold=True, color=INK)
        add_textbox(s3, x + 0.3, y + 1.05, 5.2, 0.95, desc, size=14.5, color=BODY, line_spacing=1.35)
    add_notes(s3, "【約 1 分鐘】NutriLens 的核心可以分成四塊：AI 拍照辨識多道菜、三層營養資料庫查詢、個人化健康安全雷達，以及注重隱私的本機 SQLite 搭配 Tailscale 跨裝置架構。")

    # ── Slide 4: 系統架構與技術堆疊 ───────────────────────────────────────
    s4 = prs.slides.add_slide(blank)
    add_header(s4, "03 · 系統架構", "輕量、好部署的全端架構設計", 4, total)
    layers = [
        ("前端介面層", "Expo React Native Web + TypeScript + Zustand", "同時支援手機瀏覽器與桌面響應式畫面，打包為靜態檔直接由後端提供。", GREEN),
        ("後端服務層", "Python Flask + Waitress WSGI（port 5000）", "整合視覺辨識、三層營養匹配、健康安全規則、權限驗證與請求限流。", BLUE),
        ("資料儲存層", "本機 SQLite 單檔資料庫（自適應路徑）", "免架設資料庫伺服器，內建每 24 小時自動備份，資料保留在使用者端。", AMBER),
        ("外部連線層", "Tailscale Funnel HTTPS + start-server.bat", "不需申請網域或設定防火牆，一鍵啟動後手機掃描網址即可連線使用。", GREEN),
    ]
    for i, (name, tech, desc, col) in enumerate(layers):
        y = 1.85 + i * 1.22
        add_card(s4, 0.7, y, 11.9, 1.02, WHITE, BORDER)
        add_circle_badge(s4, 0.95, y + 0.22, 0.58, f"L{i+1}", col, WHITE, size=14)
        add_textbox(s4, 1.75, y + 0.16, 2.3, 0.4, name, size=17, bold=True, color=INK)
        add_textbox(s4, 4.1, y + 0.16, 4.1, 0.4, tech, size=14.5, bold=True, color=col)
        add_textbox(s4, 1.75, y + 0.56, 10.5, 0.35, desc, size=13.5, color=BODY)
    add_notes(s4, "【約 1 分鐘】在架構上，我們刻意選擇輕量好維護的組合：前端是 Expo React Native Web，後端用 Flask 加 Waitress，資料庫用單檔 SQLite，對外用 Tailscale Funnel。而且我們寫了自適應的 start-server.bat，換台電腦也能一鍵架好。")

    # ── Slide 5: 核心亮點（一）三層營養查詢架構 ───────────────────────────
    s5 = prs.slides.add_slide(blank)
    add_header(s5, "04 · 核心亮點（一）", "三層食物營養查詢架構：兼顧準確度與覆蓋率", 5, total)
    tiers = [
        ("第一層", "TFDA 台灣官方資料庫", "優先比對台灣常見便當主食、青菜與俗名（如花椰菜、炒蛋、高麗菜），非油炸熟菜附烹調用油提醒。", "最優先 · 本機零延遲", GREEN, GREEN_LIGHT),
        ("第二層", "USDA FNDDS 官方資料庫", "針對西式、速食、烘焙與咖啡（披薩、薯條、可頌、拿鐵等）建立精確雙語對照與烹調法判斷。", "官方補充 · 高精準度", BLUE, BLUE_LIGHT),
        ("第三層", "Tavily 連網 + AI 審核", "前兩層未收錄的台灣小吃或超商新品，按需連網搜尋並換算每 100g，內建熱量一致性防呆與 6 小時快取。", "按需補齊 · 附來源網址", AMBER, AMBER_LIGHT),
    ]
    for i, (tag, head, desc, foot, col, bg) in enumerate(tiers):
        x = 0.7 + i * 4.05
        add_card(s5, x, 1.95, 3.75, 4.45, WHITE, BORDER)
        add_card(s5, x + 0.3, 2.25, 1.25, 0.42, bg, bg)
        add_textbox(s5, x + 0.3, 2.25, 1.25, 0.42, tag, size=13, bold=True, color=col, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_textbox(s5, x + 0.3, 2.85, 3.15, 0.55, head, size=19, bold=True, color=INK)
        add_textbox(s5, x + 0.3, 3.55, 3.15, 1.9, desc, size=14.5, color=BODY, line_spacing=1.45)
        add_textbox(s5, x + 0.3, 5.75, 3.15, 0.35, foot, size=13, bold=True, color=col)
    add_notes(s5, "【約 1.5 分鐘】這是本系統最重要的技術亮點：三層營養查詢。單靠 AI 直接猜熱量容易亂編，所以我們第一層先查台灣衛福部 TFDA，第二層查美國農業部 USDA，真的查不到台灣在地小吃才讓使用者按按鈕啟動第三層 Tavily 連網搜尋，還會自動檢查三大營養素熱量是否合理。")

    # ── Slide 6: 核心亮點（二）個人化健康過濾 ─────────────────────────────
    s6 = prs.slides.add_slide(blank)
    add_header(s6, "05 · 核心亮點（二）", "個人化健康檔案與即時風險把關", 6, total)
    add_card(s6, 0.7, 1.95, 5.75, 4.45, WHITE, BORDER)
    add_textbox(s6, 1.05, 2.25, 5.0, 0.45, "個人化每日目標計算", size=20, bold=True, color=GREEN)
    add_bullets(s6, 1.05, 2.9, 5.0, 3.2, [
        "首次登入引導填寫性別、身高、體重、年齡與活動量",
        "後端自動計算 BMI、基礎代謝率（BMR）與每日總消耗（TDEE）",
        "支援依個人需求自訂每日熱量、鈉、糖、蛋白質上限",
        "所有紀錄即時累計，首頁儀表板清楚呈現剩餘額度",
    ], size=15, space_after=14)

    add_card(s6, 6.85, 1.95, 5.75, 4.45, WHITE, BORDER)
    add_textbox(s6, 7.2, 2.25, 5.0, 0.45, "疾病與過敏原安全檢查", size=20, bold=True, color=AMBER)
    add_bullets(s6, 7.2, 2.9, 5.0, 3.2, [
        "內建慢性病規則（高血壓、糖尿病、腎臟病、高血脂等）",
        "支援常見食物過敏原分類比對，誤食前立即標示警語",
        "掃描結果與連網查詢品項皆自動套用同一套安全檢查",
        "未驗證或缺少可信來源的品項不混入合計，確保數據乾淨",
    ], size=15, space_after=14)
    add_notes(s6, "【約 1 分鐘】除了算熱量，每位使用者的健康條件不同。系統會自動算 BMR 與 TDEE，也可以在個人頁自訂每日上限；每道菜不管是本機查到還是連網查到，都會經過同一套慢性病與過敏原安全檢查。")

    # ── Slide 7: 使用者介面與互動優化 ─────────────────────────────────────
    s7 = prs.slides.add_slide(blank)
    add_header(s7, "06 · 介面與體驗", "針對日常使用打造的精簡互動設計", 7, total)
    ux_cards = [
        ("掃描結果精簡化", [
            "整餐「總熱量／總蛋白質／總鈉」與加入紀錄按鈕置頂",
            "辨識到 3 道菜以上自動摺疊，點擊單品即可展開微調克數",
            "隱藏無效核對卡片，純英文 USDA 候選收合於進階選項",
        ], GREEN),
        ("儀表板與趨勢分析", [
            "今日攝取進度一目了然，紅黃綠狀態即時回饋",
            "歷史飲食紀錄支援修改與刪除，同步更新統計數據",
            "手機直式與桌面寬螢幕皆經過響應式排版驗證",
        ], BLUE),
        ("完整帳號與部署體驗", [
            "登入頁直接提供「登入 / 建立帳號」分頁與確認密碼檢查",
            "提供一鍵啟動 start-server.bat 與 SERVER_SETUP.md 教學",
            "SQLite 與 Tailscale 皆採自適應路徑，換電腦零修改啟動",
        ], AMBER),
    ]
    for i, (head, bullets, col) in enumerate(ux_cards):
        x = 0.7 + i * 4.05
        add_card(s7, x, 1.95, 3.75, 4.45, WHITE, BORDER)
        add_textbox(s7, x + 0.3, 2.3, 3.15, 0.5, head, size=19, bold=True, color=col)
        add_bullets(s7, x + 0.3, 3.0, 3.15, 3.2, bullets, size=14, space_after=12)
    add_notes(s7, "【約 1 分鐘】在介面體驗上，我們特別針對多品項便當做了精簡化：以前 5 道菜全部展開要滑很久，現在把整餐合計與儲存按鈕放最上面，單品預設收合，想調重量再點開就好。")

    # ── Slide 8: 壓力測試設計（搭配短片播放） ─────────────────────────────
    s8 = prs.slides.add_slide(blank)
    add_header(s8, "07 · 系統壓力測試", "使用 Grafana k6 進行 10 → 100 人階梯加壓測試", 8, total)
    add_card(s8, 0.7, 1.95, 5.6, 4.45, WHITE, BORDER)
    add_textbox(s8, 1.05, 2.25, 4.9, 0.45, "測試環境與工具", size=19, bold=True, color=GREEN)
    add_bullets(s8, 1.05, 2.9, 4.9, 3.2, [
        "測試工具：Grafana k6 v2.4.0（開源業界標準壓測工具）",
        "CPU：AMD Ryzen 7 6800H",
        "GPU：NVIDIA GeForce RTX 3060 Laptop",
        "記憶體：DDR5-4800 24GB",
        "受測對象：本機 Flask + Waitress + SQLite 後端",
    ], size=14.5, space_after=12)

    add_card(s8, 6.6, 1.95, 6.0, 4.45, WHITE, BORDER)
    add_textbox(s8, 6.95, 2.25, 5.3, 0.45, "模擬流程與加壓設計", size=19, bold=True, color=BLUE)
    add_bullets(s8, 6.95, 2.9, 5.3, 2.5, [
        "分四階段加壓：10 人 → 30 人 → 60 人 → 100 人同時在線",
        "模擬健康檢查、醫療規則、個人檔案、歷史紀錄讀取",
        "每 5 輪執行「新增飲食紀錄後立即刪除」，實測 SQLite 寫入鎖定且不殘留測試資料",
        "排除外部付費 AI API，專注驗證本系統自身承載力",
    ], size=14.5, space_after=10)
    add_card(s8, 6.95, 5.5, 5.3, 0.65, GREEN_LIGHT, GREEN_LIGHT)
    add_textbox(s8, 7.1, 5.5, 5.0, 0.65, "🎬 現場可播放動畫短片：k6/results/NutriLens_壓力測試動畫.mp4", size=13, bold=True, color=GREEN, valign=MSO_ANCHOR.MIDDLE)
    add_notes(s8, "【約 1 分鐘】為了確認這套系統不是只能在一個人電腦上跑，我們用 Grafana k6 在這台 Ryzen 7 6800H 筆電上做了從 10 人到 100 人同時上線的壓力測試。（此時可切換播放 17 秒的壓力測試動畫短片）")

    # ── Slide 9: 壓力測試結果與圖表 ───────────────────────────────────────
    s9 = prs.slides.add_slide(blank)
    add_header(s9, "08 · 壓測結果分析", "100 人同時上線下維持 98.66% 成功率與 8.0 ms 回應", 9, total)
    stats = [
        ("25,516", "總請求次數", GREEN),
        ("170.7", "平均每秒請求 (RPS)", BLUE),
        ("98.66%", "請求成功率 (>98%)", GREEN),
        ("8.0 ms", "P95 回應時間 (<1500ms)", AMBER),
    ]
    for i, (num, lbl, col) in enumerate(stats):
        x = 0.7 + i * 3.03
        add_card(s9, x, 1.72, 2.83, 1.2, WHITE, BORDER)
        add_textbox(s9, x + 0.15, 1.82, 2.53, 0.6, num, size=26, bold=True, color=col, align=PP_ALIGN.CENTER)
        add_textbox(s9, x + 0.15, 2.45, 2.53, 0.35, lbl, size=12, color=MUTED, align=PP_ALIGN.CENTER)

    c1 = RESULTS_DIR / "01-vus-and-latency.png"
    c2 = RESULTS_DIR / "02-endpoint-latency.png"
    if c1.exists():
        s9.shapes.add_picture(str(c1), Inches(0.7), Inches(3.15), width=Inches(5.85))
    if c2.exists():
        s9.shapes.add_picture(str(c2), Inches(6.78), Inches(3.15), width=Inches(5.85))
    add_notes(s9, "【約 1 分鐘】這是實際壓測結果：全程送出 25,516 次請求，平均每秒處理 170.7 次，成功率 98.66%，95% 的請求在 8 毫秒內完成。右圖可以看到純讀取非常快，寫入 SQLite 稍慢但依然流暢，對專題展示與小型班級同時試用綽綽有餘。")

    # ── Slide 10: 版本演進與未來展望 ──────────────────────────────────────
    s10 = prs.slides.add_slide(blank)
    add_header(s10, "09 · 成果與展望", "從 v1.0.0 到 v1.0.6 的演進與未來擴充方向", 10, total)
    add_card(s10, 0.7, 1.95, 5.75, 4.45, WHITE, BORDER)
    add_textbox(s10, 1.05, 2.25, 5.0, 0.45, "本專題已完成之關鍵升級", size=19, bold=True, color=GREEN)
    add_bullets(s10, 1.05, 2.9, 5.0, 3.2, [
        "建立 TFDA + USDA + Tavily 三層食物營養查詢管線",
        "新增自訂每日營養素上限與完整帳號建立流程",
        "重構掃描結果頁（置頂合計 + 多品項摺疊微調）",
        "完成自適應部署腳本（start-server.bat）與架設教學",
        "透過 Grafana k6 完成 100 人併發壓測與視覺化報告",
    ], size=14.5, space_after=12)

    add_card(s10, 6.85, 1.95, 5.75, 4.45, WHITE, BORDER)
    add_textbox(s10, 7.2, 2.25, 5.0, 0.45, "未來可擴充方向", size=19, bold=True, color=BLUE)
    add_bullets(s10, 7.2, 2.9, 5.0, 3.2, [
        "資料庫升級：公開多人商用時可由 SQLite 升級至 PostgreSQL",
        "行動端發佈：打包為原生 iOS / Android App 並支援離線紀錄",
        "飲食推薦深化：結合週期性飲食趨勢提供更細緻的外食替換建議",
        "營養師協作：匯出週報／月報供醫療或營養諮詢參考",
    ], size=14.5, space_after=14)
    add_notes(s10, "【約 45 秒】總結我們從 v1.0.0 到 v1.0.6 的成果，系統已經具備完整的辨識、三層查詢、健康把關、一鍵部署與壓測驗證；未來若要擴大商用，可以把 SQLite 換成 PostgreSQL 並上架原生手機 App。")

    # ── Slide 11: 結語與 Q&A（Dark） ──────────────────────────────────────
    s11 = prs.slides.add_slide(blank)
    set_bg(s11, DARK_BG)
    add_textbox(s11, 0.9, 2.1, 11.5, 0.5, "THANK YOU FOR LISTENING", size=15, bold=True, color=MINT, align=PP_ALIGN.CENTER)
    add_textbox(s11, 0.9, 2.75, 11.5, 1.1, "感謝各位老師聆聽", size=46, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    add_textbox(s11, 0.9, 4.0, 11.5, 0.7, "歡迎提問與指教  ·  現場可體驗即時拍照辨識 Demo", size=20, color=RGBColor(0xCB, 0xD5, 0xE1), align=PP_ALIGN.CENTER)
    add_textbox(s11, 0.9, 6.2, 11.5, 0.4, "NutriLens v1.0.6  ｜  GitHub: LitchiCat1/Personalized-Food-Recommendation-System", size=13, color=RGBColor(0x94, 0xA3, 0xB8), align=PP_ALIGN.CENTER)
    add_notes(s11, "【約 15 秒】以上是我們 NutriLens 專題的報告，感謝各位老師聆聽，歡迎提問，如果需要我們也可以現場操作系統 Demo。")

    prs.save(OUT_PPTX)
    print(f"Presentation generated: {OUT_PPTX} ({OUT_PPTX.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    build_deck()
