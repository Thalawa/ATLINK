import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

def create_deck():
    prs = Presentation()
    # 16:9 Widescreen dimensions
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    # Color Palette
    C_BG_DARK = RGBColor(15, 23, 42)      # #0F172A Slate 900
    C_BG_LIGHT = RGBColor(248, 250, 252)  # #F8FAFC Slate 50
    C_NAVY_PRIMARY = RGBColor(30, 58, 138) # #1E3A8A Blue 900
    C_NAVY_CARD = RGBColor(30, 41, 59)    # #1E293B Slate 800
    C_NAVY_LIGHT = RGBColor(51, 65, 85)   # #334155 Slate 700
    C_ACCENT_BLUE = RGBColor(59, 130, 246)# #3B82F6 Blue 500
    C_ACCENT_CYAN = RGBColor(6, 182, 212) # #06B6D4 Cyan 500
    C_GOLD = RGBColor(245, 158, 11)       # #F59E0B Amber 500
    C_WHITE = RGBColor(255, 255, 255)
    C_TEXT_MUTED = RGBColor(148, 163, 184) # #94A3B8
    C_TEXT_DARK = RGBColor(15, 23, 42)
    C_BORDER_LIGHT = RGBColor(226, 232, 240)
    C_CARD_WHITE = RGBColor(255, 255, 255)

    # Status Colors
    C_PRESENT = RGBColor(34, 197, 94)     # #22C55E Green
    C_ABSENT = RGBColor(239, 68, 68)      # #EF4444 Red
    C_CLINIC = RGBColor(59, 130, 246)     # #3B82F6 Blue
    C_EXCUSED = RGBColor(245, 158, 11)    # #F59E0B Amber
    C_LATE = RGBColor(139, 92, 246)       # #8B5CF6 Purple

    def add_header(slide, title_ar, title_en, subtitle="", is_dark=False):
        # Header banner or container
        header_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.4), Inches(11.733), Inches(1.1))
        tf = header_box.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_top = tf.margin_right = tf.margin_bottom = 0

        p = tf.paragraphs[0]
        p.text = title_ar
        p.font.size = Pt(24)
        p.font.bold = True
        p.font.name = "Segoe UI"
        p.font.color.rgb = C_WHITE if is_dark else C_NAVY_PRIMARY

        p2 = tf.add_paragraph()
        p2.text = f"{title_en} {('— ' + subtitle) if subtitle else ''}"
        p2.font.size = Pt(13)
        p2.font.name = "Segoe UI"
        p2.font.color.rgb = C_ACCENT_CYAN if is_dark else RGBColor(100, 116, 139)

    def draw_rect(slide, left, top, width, height, fill_color, border_color=None, border_width=1):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill_color
        if border_color:
            shape.line.color.rgb = border_color
            shape.line.width = Pt(border_width)
        else:
            shape.line.fill.background()
        return shape

    def draw_rounded_rect(slide, left, top, width, height, fill_color, border_color=None, border_width=1):
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill_color
        if border_color:
            shape.line.color.rgb = border_color
            shape.line.width = Pt(border_width)
        else:
            shape.line.fill.background()
        return shape

    # -------------------------------------------------------------
    # SLIDE 1: Title Slide (Dark Hero Style)
    # -------------------------------------------------------------
    slide1 = prs.slides.add_slide(blank_layout)
    draw_rect(slide1, 0, 0, Inches(13.333), Inches(7.5), C_BG_DARK)

    # Glowing decorative cards in background
    draw_rounded_rect(slide1, Inches(0.8), Inches(0.8), Inches(11.733), Inches(5.9), C_NAVY_CARD, C_NAVY_LIGHT, 1.5)

    # Accent decorative bar
    draw_rect(slide1, Inches(0.8), Inches(0.8), Inches(11.733), Inches(0.12), C_ACCENT_BLUE)

    title_box = slide1.shapes.add_textbox(Inches(1.5), Inches(1.5), Inches(10.333), Inches(3.0))
    tf1 = title_box.text_frame
    tf1.word_wrap = True

    p_badge = tf1.paragraphs[0]
    p_badge.text = "نظام متكامل لإدارة الانضباط والتقارير الأكاديمية والعسكرية"
    p_badge.font.size = Pt(14)
    p_badge.font.bold = True
    p_badge.font.color.rgb = C_ACCENT_CYAN

    p_main = tf1.add_paragraph()
    p_main.text = "نظام تسجيل الحضور والانضباط الذكي"
    p_main.font.size = Pt(36)
    p_main.font.bold = True
    p_main.font.color.rgb = C_WHITE
    p_main.space_before = Pt(10)

    p_sub = tf1.add_paragraph()
    p_sub.text = "Smart & Portable Attendance Management System (Offline First)"
    p_sub.font.size = Pt(18)
    p_sub.font.color.rgb = C_TEXT_MUTED
    p_sub.space_before = Pt(8)

    p_desc = tf1.add_paragraph()
    p_desc.text = "حل محمول يعمل بدون إنترنت لحساب درجات الانضباط، رصد الحالات التفاعلي، وإصدار التقارير اليومية الرسمية المتوافقة مع معايير الكليات العسكرية والأكاديمية."
    p_desc.font.size = Pt(13)
    p_desc.font.color.rgb = RGBColor(203, 213, 225)
    p_desc.space_before = Pt(14)

    # Feature badges at bottom of Slide 1
    features = [
        ("⚡ Portable & Offline", "يعمل كملف تنفيذي مستقل دون الحاجة لخوادم أو إنترنت"),
        ("🎯 100 Points Rule", "نظام نقاط تراكمي واحتساب تلقائي للخصومات"),
        ("📊 Official Daily Reports", "تقارير يومية رسمية بنقرة واحدة (مصريين / وافدين)"),
        ("📂 Excel Sync", "استيراد وتصدير متكامل مع ملفات الإكسيل")
    ]
    for i, (feat_title, feat_desc) in enumerate(features):
        bx = Inches(1.5 + i * 2.65)
        by = Inches(4.8)
        draw_rounded_rect(slide1, bx, by, Inches(2.5), Inches(1.4), C_NAVY_LIGHT, C_ACCENT_BLUE, 1)
        tb = slide1.shapes.add_textbox(bx + Inches(0.1), by + Inches(0.1), Inches(2.3), Inches(1.2))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_top = tf.margin_right = tf.margin_bottom = 0
        p1 = tf.paragraphs[0]
        p1.text = feat_title
        p1.font.bold = True
        p1.font.size = Pt(12)
        p1.font.color.rgb = C_GOLD
        p2 = tf.add_paragraph()
        p2.text = feat_desc
        p2.font.size = Pt(9.5)
        p2.font.color.rgb = C_WHITE
        p2.space_before = Pt(4)

    # -------------------------------------------------------------
    # SLIDE 2: Problem & Solution (Executive Context)
    # -------------------------------------------------------------
    slide2 = prs.slides.add_slide(blank_layout)
    draw_rect(slide2, 0, 0, Inches(13.333), Inches(7.5), C_BG_LIGHT)
    add_header(slide2, "التحديات التشغيلية والحل المبتكر", "Operational Challenges vs. Smart Solution", "سياق تطوير النظام")

    # Column Left: Challenges (Red tint)
    draw_rounded_rect(slide2, Inches(0.8), Inches(1.8), Inches(5.6), Inches(5.0), C_CARD_WHITE, RGBColor(254, 202, 202), 1.5)
    header_chall = slide2.shapes.add_textbox(Inches(1.1), Inches(2.0), Inches(5.0), Inches(0.6))
    tf_c = header_chall.text_frame
    p = tf_c.paragraphs[0]
    p.text = "⚠️ التحديات في الأنظمة التقليدية (Manual / Web Only)"
    p.font.bold = True
    p.font.size = Pt(15)
    p.font.color.rgb = C_ABSENT

    challenges = [
        ("صعوبة العمل في بيئات آمنة ومغلقة", "معظم الحلول تتطلب اتصال إنترنت مستمر وسيرفرات خارجية يصعب اعتمادها في البيئات الحساسة."),
        ("استنزاف الوقت في حساب الخصومات", "الجمع اليدوي للغياب والتأخيرات والعيادات من كشوف ورقية يؤدي لأخطاء بشرية وتأخير إعداد التقارير."),
        ("تعقيد إحصائيات الوافدين والمصريين", "حاجة الإدارة إلى توزيع يومي فوري للقوة والموجود والخارج مصنفة حسب الجنسيات والأسلحة."),
        ("تشتت البيانات وغياب السجل الموحد", "صعوبة استرجاع السجل التاريخي المتكامل لدارس معين عند تقييم السلوك والانضباط النهائي.")
    ]

    for idx, (ct, cd) in enumerate(challenges):
        tb = slide2.shapes.add_textbox(Inches(1.1), Inches(2.7 + idx * 0.95), Inches(5.0), Inches(0.85))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
        p1 = tf.paragraphs[0]
        p1.text = f"• {ct}"
        p1.font.bold = True
        p1.font.size = Pt(12)
        p1.font.color.rgb = RGBColor(185, 28, 28)
        p2 = tf.add_paragraph()
        p2.text = cd
        p2.font.size = Pt(10)
        p2.font.color.rgb = RGBColor(71, 85, 105)

    # Column Right: Solutions (Green tint)
    draw_rounded_rect(slide2, Inches(6.933), Inches(1.8), Inches(5.6), Inches(5.0), C_CARD_WHITE, RGBColor(187, 247, 208), 1.5)
    header_sol = slide2.shapes.add_textbox(Inches(7.233), Inches(2.0), Inches(5.0), Inches(0.6))
    tf_s = header_sol.text_frame
    p = tf_s.paragraphs[0]
    p.text = "✅ الحل المبتكر عبر نظام الحضور الذكي"
    p.font.bold = True
    p.font.size = Pt(15)
    p.font.color.rgb = C_PRESENT

    solutions = [
        ("استقلالية تامة 100% Offline & Portable", "يعمل فوراً دون تثبيت من فلاش ميموري أو حاسب محلي بقاعدة بيانات محلية آمنة."),
        ("حساب تلقائي دقيق لنظام الـ 100 درجة", "تطبيق آلي لقواعد الخصم للعيادات والتأخير والغياب مع حساب الدرجة المتبقية فورياً."),
        ("تقرير يومي رسمي بضغطة زر", "توليد كشوف إحصائية رسمية للمصريين والوافدين والمخالفين جاهزة للطباعة والتوقيع فوراً."),
        ("سجل تاريخي وتصدير مرن للإكسيل", "ملف شامل لكل طالب وتصدير كامل لجداول الحضور مع تلوين الخلايا وحفظ الأرشيف.")
    ]

    for idx, (st, sd) in enumerate(solutions):
        tb = slide2.shapes.add_textbox(Inches(7.233), Inches(2.7 + idx * 0.95), Inches(5.0), Inches(0.85))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
        p1 = tf.paragraphs[0]
        p1.text = f"✔ {st}"
        p1.font.bold = True
        p1.font.size = Pt(12)
        p1.font.color.rgb = RGBColor(21, 128, 61)
        p2 = tf.add_paragraph()
        p2.text = sd
        p2.font.size = Pt(10)
        p2.font.color.rgb = RGBColor(71, 85, 105)

    # -------------------------------------------------------------
    # SLIDE 3: System Architecture & Tech Highlights
    # -------------------------------------------------------------
    slide3 = prs.slides.add_slide(blank_layout)
    draw_rect(slide3, 0, 0, Inches(13.333), Inches(7.5), C_BG_DARK)
    add_header(slide3, "البنية التقنية ومكونات النظام", "System Architecture & Offline Stack", "تصميم خفيف، عالي الكفاءة، وآمن", is_dark=True)

    arch_cards = [
        ("🖥️ واجهة المستخدم (UI/UX)", "Modern Web Interface", [
            "واجهة تفاعلية ديناميكية متجاوبة بالكامل",
            "دعم كامل للغة العربية (RTL First)",
            "ألوان وإشارات بصرية فورية وسهلة الاستخدام",
            "متوافقة مع جميع متصفحات الويب الحديثة"
        ]),
        ("⚙️ المحرك البرمجي (Backend)", "Flask Python Engine", [
            "معمارية سريعة وخفيفة بالاعتماد على Python",
            "إدارة جلسات المستخدمين وصلاحيات المشرفين",
            "حماية معززة وتشفير كلمات المرور (CSRF / Auth)",
            "محرك حساب وتطبيق قواعد الانضباط تلقائياً"
        ]),
        ("💾 طبقة البيانات والتخزين", "Embedded SQLite & ORM", [
            "قاعدة بيانات محلية مستقلة (instance/attendance.db)",
            "نموذج بيانات متكامل (Students, Attendance, Logs)",
            "سجل تدقيق وحماية ضد التعديلات غير المصرحة",
            "سهولة النسخ الاحتياطي بنقل مجلد واحد"
        ]),
        ("📦 التغليف والتشغيل المحمول", "PyInstaller Standalone", [
            "ملف تنفيذي واحد AttendanceSystem.exe",
            "لا يحتاج تثبيت Python أو أي برامج وسيطة",
            "تشغيل فوري عبر run.bat أو ملف الـ EXE",
            "يعمل على بيئات ويندوز المغلقة تماماً"
        ])
    ]

    for i, (atitle, asub, abullets) in enumerate(arch_cards):
        cx = Inches(0.8 + i * 2.98)
        cy = Inches(1.8)
        draw_rounded_rect(slide3, cx, cy, Inches(2.8), Inches(5.0), C_NAVY_CARD, C_ACCENT_BLUE, 1.2)

        tb = slide3.shapes.add_textbox(cx + Inches(0.15), cy + Inches(0.2), Inches(2.5), Inches(4.6))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0

        p1 = tf.paragraphs[0]
        p1.text = atitle
        p1.font.bold = True
        p1.font.size = Pt(13)
        p1.font.color.rgb = C_GOLD

        p2 = tf.add_paragraph()
        p2.text = asub
        p2.font.size = Pt(10)
        p2.font.color.rgb = C_ACCENT_CYAN
        p2.space_before = Pt(3)

        for b in abullets:
            pb = tf.add_paragraph()
            pb.text = f"• {b}"
            pb.font.size = Pt(10)
            pb.font.color.rgb = RGBColor(226, 232, 240)
            pb.space_before = Pt(8)

    # -------------------------------------------------------------
    # SLIDE 4: Discipline Scoring & Statuses (Core Logic)
    # -------------------------------------------------------------
    slide4 = prs.slides.add_slide(blank_layout)
    draw_rect(slide4, 0, 0, Inches(13.333), Inches(7.5), C_BG_LIGHT)
    add_header(slide4, "نظام الانضباط وقواعد الخصم الذكية", "Discipline Scoring Model & Point System", "مبني على معيار الـ 100 درجة")

    # Banner for 100 Points Rule
    draw_rounded_rect(slide4, Inches(0.8), Inches(1.6), Inches(11.733), Inches(1.1), C_NAVY_PRIMARY)
    rule_tb = slide4.shapes.add_textbox(Inches(1.0), Inches(1.7), Inches(11.333), Inches(0.9))
    tf_r = rule_tb.text_frame
    tf_r.word_wrap = True
    p1 = tf_r.paragraphs[0]
    p1.text = "🎯 قاعدة الـ 100 درجة: يبدأ كل طالب برصيد كامل (100 درجة)"
    p1.font.bold = True
    p1.font.size = Pt(16)
    p1.font.color.rgb = C_GOLD

    p2 = tf_r.add_paragraph()
    p2.text = "معادلة الاحتساب: الدرجة النهائية = max(0, 100 - [إجمالي خصومات الحالات + الخصم اليدوي الإضافي]) | استثناء تلقائي لأيام العطلات (الخميس والجمعة)"
    p2.font.size = Pt(11.5)
    p2.font.color.rgb = C_WHITE
    p2.space_before = Pt(3)

    # 5 Status Cards
    status_list = [
        ("حاضر (Present)", "0.0 درجة", "حضور نظامي كامل في الموعد", C_PRESENT, "#22C55E"),
        ("غائب (Absent)", "-4.0 درجات", "غياب كامل بدون إذن مسبق", C_ABSENT, "#EF4444"),
        ("عيادة (Clinic)", "-1.0 درجة", "مراجعة العيادة أو تقرير طبي", C_CLINIC, "#3B82F6"),
        ("عارضة (Excused)", "-2.0 درجتان", "إجازة عارضة مسبقة ومصدقة", C_EXCUSED, "#F59E0B"),
        ("تأخير (Late)", "-0.5 درجة", "تأخير عن طابور الصباح أو المحاضرة", C_LATE, "#8B5CF6")
    ]

    for idx, (st_name, st_pts, st_desc, st_col, _) in enumerate(status_list):
        cx = Inches(0.8 + idx * 2.38)
        cy = Inches(2.9)
        draw_rounded_rect(slide4, cx, cy, Inches(2.25), Inches(3.9), C_CARD_WHITE, st_col, 2)

        # Status badge top bar
        draw_rounded_rect(slide4, cx, cy, Inches(2.25), Inches(0.65), st_col)
        tb_top = slide4.shapes.add_textbox(cx, cy + Inches(0.08), Inches(2.25), Inches(0.5))
        p_top = tb_top.text_frame.paragraphs[0]
        p_top.text = st_name.split(" ")[0]
        p_top.alignment = PP_ALIGN.CENTER
        p_top.font.bold = True
        p_top.font.size = Pt(14)
        p_top.font.color.rgb = C_WHITE

        # Status details
        tb_body = slide4.shapes.add_textbox(cx + Inches(0.1), cy + Inches(0.8), Inches(2.05), Inches(2.9))
        tf_b = tb_body.text_frame
        tf_b.word_wrap = True
        p_pt = tf_b.paragraphs[0]
        p_pt.text = f"الخصم: {st_pts}"
        p_pt.font.bold = True
        p_pt.font.size = Pt(13)
        p_pt.font.color.rgb = st_col
        p_pt.alignment = PP_ALIGN.CENTER

        p_en = tf_b.add_paragraph()
        p_en.text = st_name.split("(")[1].replace(")", "") if "(" in st_name else ""
        p_en.font.size = Pt(10)
        p_en.font.color.rgb = RGBColor(100, 116, 139)
        p_en.alignment = PP_ALIGN.CENTER

        p_desc = tf_b.add_paragraph()
        p_desc.text = st_desc
        p_desc.font.size = Pt(10)
        p_desc.font.color.rgb = RGBColor(51, 65, 85)
        p_desc.space_before = Pt(12)
        p_desc.alignment = PP_ALIGN.CENTER

        p_extra = tf_b.add_paragraph()
        p_extra.text = "🔄 نقرة واحدة للتغيير"
        p_extra.font.size = Pt(9)
        p_extra.font.color.rgb = RGBColor(148, 163, 184)
        p_extra.space_before = Pt(14)
        p_extra.alignment = PP_ALIGN.CENTER

    # -------------------------------------------------------------
    # SLIDE 5: Interactive Grid & Workflow
    # -------------------------------------------------------------
    slide5 = prs.slides.add_slide(blank_layout)
    draw_rect(slide5, 0, 0, Inches(13.333), Inches(7.5), C_BG_LIGHT)
    add_header(slide5, "لوحة التحكم وسير العمل اليومي", "Interactive Daily Grid & Operational Flow", "تجربة استخدام سلسة وسريعة")

    flow_steps = [
        ("1️⃣ الدخول والفلترة", "Login & Filtering", "تسجيل الدخول، تحديد الجماعة (الأولى، الثانية...) واختيار النطاق الزمني المطلوب."),
        ("2️⃣ الرصد التفاعلي", "Interactive Marking", "جدول ذكي بجميع الدارسين، النقر المباشر على خلية اليوم للتبديل بين الحالات الخمس فورياً."),
        ("3️⃣ الخصم المباشر", "Instant Calculation", "تحديث درجات الخصم والمجموع النهائي من 100 بصورة لحظية مع كل نقرة دون إعادة تحميل."),
        ("4️⃣ البحث والتدقيق", "Smart Search & Audit", "شريط بحث فوري بالاسم، الرتبة، الدولة، أو الجماعة، مع تسجيل تلقائي لجميع التعديلات."),
        ("5️⃣ التصدير والطباعة", "Export & Print", "استخراج التقرير اليومي المعتمد أو تصدير ملف الإكسيل الملوّن بكامل الإحصائيات.")
    ]

    for idx, (stitle, ssub, sdesc) in enumerate(flow_steps):
        cx = Inches(0.8 + idx * 2.38)
        cy = Inches(1.8)
        draw_rounded_rect(slide5, cx, cy, Inches(2.25), Inches(5.0), C_CARD_WHITE, C_BORDER_LIGHT, 1.5)

        # Step indicator top
        draw_rounded_rect(slide5, cx, cy, Inches(2.25), Inches(0.6), C_NAVY_PRIMARY)
        tb_h = slide5.shapes.add_textbox(cx, cy + Inches(0.08), Inches(2.25), Inches(0.5))
        p = tb_h.text_frame.paragraphs[0]
        p.text = f"خطوة {idx+1}"
        p.alignment = PP_ALIGN.CENTER
        p.font.bold = True
        p.font.size = Pt(13)
        p.font.color.rgb = C_GOLD

        tb_b = slide5.shapes.add_textbox(cx + Inches(0.12), cy + Inches(0.75), Inches(2.0), Inches(4.0))
        tf = tb_b.text_frame
        tf.word_wrap = True
        p1 = tf.paragraphs[0]
        p1.text = stitle
        p1.font.bold = True
        p1.font.size = Pt(12.5)
        p1.font.color.rgb = C_NAVY_PRIMARY

        p2 = tf.add_paragraph()
        p2.text = ssub
        p2.font.size = Pt(9.5)
        p2.font.color.rgb = C_ACCENT_BLUE
        p2.space_before = Pt(2)

        p3 = tf.add_paragraph()
        p3.text = sdesc
        p3.font.size = Pt(10)
        p3.font.color.rgb = RGBColor(71, 85, 105)
        p3.space_before = Pt(12)

    # -------------------------------------------------------------
    # SLIDE 6: Official Daily Reports (Military / Academic Standard)
    # -------------------------------------------------------------
    slide6 = prs.slides.add_slide(blank_layout)
    draw_rect(slide6, 0, 0, Inches(13.333), Inches(7.5), C_BG_DARK)
    add_header(slide6, "التقرير اليومي الرسمي المعتمد", "Military & Academic Official Daily Report", "تصميم جاهز للطباعة والاعتماد الفوري", is_dark=True)

    # Left Box: Structure of Official Report
    draw_rounded_rect(slide6, Inches(0.8), Inches(1.8), Inches(6.0), Inches(5.0), C_NAVY_CARD, C_ACCENT_CYAN, 1.2)
    tb_rep_left = slide6.shapes.add_textbox(Inches(1.1), Inches(2.0), Inches(5.4), Inches(4.6))
    tf_rl = tb_rep_left.text_frame
    tf_rl.word_wrap = True

    p = tf_rl.paragraphs[0]
    p.text = "📑 مكونات التقرير اليومي المعتمد"
    p.font.bold = True
    p.font.size = Pt(15)
    p.font.color.rgb = C_GOLD

    rep_features = [
        ("الترويسة الرسمية القابلة للتخصيص", "إمكانية إدراج اسم الأكاديمية، الكلية (مثل: كلية الحرب العليا)، عنوان التقرير، والتاريخ."),
        ("جدول إحصائية القوة والموجود والخارج", "مقارنة عددية فورية بين الدارسين المصريين والوافدين مع حساب نسب التواجد والغياب بدقة."),
        ("توزيع الوافدين حسب الدول", "جدول إحصائي تفصيلي يوضح عدد الدارسين من كل دولة شقيقة وحالة حضورهم اليومية."),
        ("كشف المخالفين التفصيلي", "حصر كامل لجميع حالات الغياب أو التأخير أو العيادات مع رصد نوع المخالفة ودرجة الخصم المقررة."),
        ("منطقة التوقيعات والاعتماد", "تذييل رسمي مخصص لتوقيع ضابط النوبتجية وقائد الجناح ورئيس الفرع.")
    ]

    for title, desc in rep_features:
        p1 = tf_rl.add_paragraph()
        p1.text = f"• {title}: {desc}"
        p1.font.size = Pt(10.5)
        p1.font.color.rgb = RGBColor(226, 232, 240)
        p1.space_before = Pt(8)

    # Right Box: Visual Mockup / Table preview
    draw_rounded_rect(slide6, Inches(7.1), Inches(1.8), Inches(5.433), Inches(5.0), C_NAVY_LIGHT, C_NAVY_CARD, 1.2)
    tb_rep_right = slide6.shapes.add_textbox(Inches(7.3), Inches(2.0), Inches(5.0), Inches(4.6))
    tf_rr = tb_rep_right.text_frame
    tf_rr.word_wrap = True

    p = tf_rr.paragraphs[0]
    p.text = "📊 نموذج إحصائية اليوم (مثال حي)"
    p.font.bold = True
    p.font.size = Pt(15)
    p.font.color.rgb = C_ACCENT_CYAN

    # Summary table mockup
    table_shape = slide6.shapes.add_table(4, 4, Inches(7.3), Inches(2.6), Inches(5.0), Inches(1.6))
    table = table_shape.table
    table.columns[0].width = Inches(1.5)
    table.columns[1].width = Inches(1.1)
    table.columns[2].width = Inches(1.1)
    table.columns[3].width = Inches(1.3)

    headers = ["البيان", "القوة", "موجود", "خارج"]
    rows = [
        headers,
        ["دارسون مصريون", "120", "118", "2 (1 عارضة, 1 عيادة)"],
        ["دارسون وافدون", "35", "34", "1 (غياب)"],
        ["الإجمالي العام", "155", "152", "3 دارسين"]
    ]

    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            cell = table.cell(r_idx, c_idx)
            cell.text = val
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cp = cell.text_frame.paragraphs[0]
            cp.alignment = PP_ALIGN.CENTER
            cp.font.size = Pt(9.5 if r_idx > 0 else 10.5)
            cp.font.bold = (r_idx == 0 or r_idx == 3)
            if r_idx == 0:
                cp.font.color.rgb = C_GOLD
                cell.fill.solid()
                cell.fill.fore_color.rgb = C_NAVY_PRIMARY
            else:
                cp.font.color.rgb = C_WHITE
                cell.fill.solid()
                cell.fill.fore_color.rgb = C_NAVY_CARD

    tb_footer = slide6.shapes.add_textbox(Inches(7.3), Inches(4.5), Inches(5.0), Inches(2.0))
    tf_f = tb_footer.text_frame
    tf_f.word_wrap = True
    pf = tf_f.paragraphs[0]
    pf.text = "🖨️ ميزة الطباعة بنقرة واحدة (Print-Ready Layout)"
    pf.font.bold = True
    pf.font.size = Pt(12)
    pf.font.color.rgb = C_GOLD

    pf2 = tf_f.add_paragraph()
    pf2.text = "النظام مهيأ بأكواد CSS خاصة بالطباعة (Print Stylesheet) تضمن خروج التقرير على مقاس ورق A4 رسمي وهوامش منسقة بدون أزرار أو عناصر غير ضرورية."
    pf2.font.size = Pt(10)
    pf2.font.color.rgb = RGBColor(203, 213, 225)
    pf2.space_before = Pt(4)

    # -------------------------------------------------------------
    # SLIDE 7: Excel Integration & Student Dossier
    # -------------------------------------------------------------
    slide7 = prs.slides.add_slide(blank_layout)
    draw_rect(slide7, 0, 0, Inches(13.333), Inches(7.5), C_BG_LIGHT)
    add_header(slide7, "تكامل الإكسيل والسجل الفردي للدارس", "Excel Interoperability & Student Profile Dossier", "مرونة عالية في نقل وأرشفة البيانات")

    # Card Left: Excel Import/Export
    draw_rounded_rect(slide7, Inches(0.8), Inches(1.8), Inches(5.6), Inches(5.0), C_CARD_WHITE, C_BORDER_LIGHT, 1.5)
    tb_ex = slide7.shapes.add_textbox(Inches(1.1), Inches(2.0), Inches(5.0), Inches(4.6))
    tf_e = tb_ex.text_frame
    tf_e.word_wrap = True

    p = tf_e.paragraphs[0]
    p.text = "📊 استيراد وتصدير ملفات Excel"
    p.font.bold = True
    p.font.size = Pt(15)
    p.font.color.rgb = C_NAVY_PRIMARY

    ex_points = [
        ("الاستيراد الذكي للبيانات", "إمكانية إدخال قوائم الدارسين دفعة واحدة من ملف إكسيل (الرتبة، الاسم، الدولة/السلاح، الجماعة) مع قراءة سجلات الحضور السابقة."),
        ("تصدير شامل مع تلوين الحالات", "إنشاء ملف إكسيل متكامل يحتوي على كافة أيام الفترة، مع تلوين كل خلية بحسب حالتها (أخضر، أحمر، أزرق، برتقالي...)."),
        ("إحصائيات الخصم المباشرة في الإكسيل", "يتضمن الملف المصدر عمود خصم الفترة، وعمود الخصم الإضافي، وعمود النتيجة النهائية من 100 محسوبة تلقائياً."),
        ("سهولة المراجعة والأرشفة", "ملفات متوافقة مع كافة إصدارات Microsoft Excel وقابلة للدمج مع أرشيف الكلية السنوي.")
    ]
    for title, desc in ex_points:
        p1 = tf_e.add_paragraph()
        p1.text = f"✔ {title}:"
        p1.font.bold = True
        p1.font.size = Pt(11)
        p1.font.color.rgb = C_ACCENT_BLUE
        p1.space_before = Pt(8)
        p2 = tf_e.add_paragraph()
        p2.text = desc
        p2.font.size = Pt(10)
        p2.font.color.rgb = RGBColor(71, 85, 105)

    # Card Right: Student Dossier
    draw_rounded_rect(slide7, Inches(6.933), Inches(1.8), Inches(5.6), Inches(5.0), C_CARD_WHITE, C_BORDER_LIGHT, 1.5)
    tb_st = slide7.shapes.add_textbox(Inches(7.233), Inches(2.0), Inches(5.0), Inches(4.6))
    tf_s = tb_st.text_frame
    tf_s.word_wrap = True

    p = tf_s.paragraphs[0]
    p.text = "👤 الملف التعريفي والسجل الفردي"
    p.font.bold = True
    p.font.size = Pt(15)
    p.font.color.rgb = C_NAVY_PRIMARY

    st_points = [
        ("الوصول السريع للملف الفردي", "بمجرد النقر على اسم الدارس في أي جدول، تفتح بطاقة تفصيلية شاملة لكافة بياناته وسجلاته."),
        ("شريط المؤشر الرقمي (Score Bar)", "عرض مرئي جذاب لدرجة الطالب من 100 مع تحديد مستوى الانضباط (ممتاز / جيد جداً / منذر...)."),
        ("السجل الزمني للمخالفات (Audit History)", "قائمة مرتبة زمنياً بكل أيام الغياب، التأخيرات، مراجعات العيادة، والأعذار المقبولة."),
        ("إمكانية إضافة خصم أو حافز يدوي", "إتاحة تعديل الخصم اليدوي مع تسجيل سبب الخصم لحفظ الشفافية وحق الدارس.")
    ]
    for title, desc in st_points:
        p1 = tf_s.add_paragraph()
        p1.text = f"📌 {title}:"
        p1.font.bold = True
        p1.font.size = Pt(11)
        p1.font.color.rgb = C_GOLD
        p1.space_before = Pt(8)
        p2 = tf_s.add_paragraph()
        p2.text = desc
        p2.font.size = Pt(10)
        p2.font.color.rgb = RGBColor(71, 85, 105)

    # -------------------------------------------------------------
    # SLIDE 8: Security, Customization & Backup
    # -------------------------------------------------------------
    slide8 = prs.slides.add_slide(blank_layout)
    draw_rect(slide8, 0, 0, Inches(13.333), Inches(7.5), C_BG_DARK)
    add_header(slide8, "الأمان، التخصيص وإدارة البيانات", "Security, System Customization & Backup Strategy", "تحكم كامل ومرونة في الإعدادات", is_dark=True)

    sec_cards = [
        ("🔐 أمان وحوكمة الدخول", "Role-Based Access Control", [
            "نظام صلاحيات متقدم (مدير Admin / مستخدم User)",
            "إلزام تغيير كلمة المرور عند أول تسجيل دخول",
            "حماية ضد هجمات الويب وتأمين الجلسات (CSRF)",
            "سجل تدقيق Audit Log لتوثيق كافة التعديلات"
        ]),
        ("⚙️ تخصيص الحالات والدرجات", "Dynamic Rules & Statuses", [
            "تعديل مسميات وألوان الحالات الخمس الأساسية",
            "تغيير قيم الخصم بما يطابق اللائحة الأكاديمية",
            "إمكانية استحداث حالات جديدة (مأمورية، طوارئ...)",
            "تعديل ترويسة التقارير الرسمية والتوقيعات"
        ]),
        ("💾 النسخ الاحتياطي المحمول", "Zero-Friction Portable Backup", [
            "قاعدة بيانات SQLite متكاملة داخل مجلد instance",
            "النسخ الاحتياطي يتم بنسخ مجلد البيانات فقط",
            "إمكانية العمل من فلاش ميموري ونقلها بين الأجهزة",
            "زر إغلاق آمن يضمن حفظ البيانات دون تلف"
        ])
    ]

    for idx, (stitle, ssub, sbullets) in enumerate(sec_cards):
        cx = Inches(0.8 + idx * 3.98)
        cy = Inches(1.8)
        draw_rounded_rect(slide8, cx, cy, Inches(3.75), Inches(5.0), C_NAVY_CARD, C_NAVY_LIGHT, 1.5)

        tb = slide8.shapes.add_textbox(cx + Inches(0.2), cy + Inches(0.2), Inches(3.35), Inches(4.6))
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = stitle
        p1.font.bold = True
        p1.font.size = Pt(14)
        p1.font.color.rgb = C_GOLD

        p2 = tf.add_paragraph()
        p2.text = ssub
        p2.font.size = Pt(10.5)
        p2.font.color.rgb = C_ACCENT_CYAN
        p2.space_before = Pt(3)

        for b in sbullets:
            pb = tf.add_paragraph()
            pb.text = f"• {b}"
            pb.font.size = Pt(10.5)
            pb.font.color.rgb = RGBColor(226, 232, 240)
            pb.space_before = Pt(10)

    # -------------------------------------------------------------
    # SLIDE 9: Operational Impact & Key Metrics
    # -------------------------------------------------------------
    slide9 = prs.slides.add_slide(blank_layout)
    draw_rect(slide9, 0, 0, Inches(13.333), Inches(7.5), C_BG_LIGHT)
    add_header(slide9, "العائد التشغيلي والقيمة المضافة", "Operational Impact & Measurable Benefits", "مؤشرات الكفاءة والدقة")

    metrics = [
        ("100%", "دقة الحسابات والانضباط", "القضاء التام على أخطاء الجمع اليدوي والخصومات المتراكمة"),
        ("85%+", "توفير وقت إعداد التقارير", "إصدار التقرير اليومي وتصدير الإكسيل في ثوانٍ معدودة"),
        ("0 MB", "حاجة للإنترنت أو الخوادم", "استقلالية كاملة وتشغيل آمن في البيئات العسكرية المعزولة"),
        ("1 Click", "سهولة الاستخدام والرصد", "رصد الحالات وتغييرها بضغطة زر واحدة وسلاسة فائقة")
    ]

    for idx, (m_val, m_title, m_desc) in enumerate(metrics):
        cx = Inches(0.8 + idx * 2.98)
        cy = Inches(1.8)
        draw_rounded_rect(slide9, cx, cy, Inches(2.8), Inches(2.2), C_CARD_WHITE, C_NAVY_PRIMARY, 1.5)

        tb = slide9.shapes.add_textbox(cx + Inches(0.1), cy + Inches(0.15), Inches(2.6), Inches(1.9))
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = m_val
        p1.font.bold = True
        p1.font.size = Pt(28)
        p1.font.color.rgb = C_NAVY_PRIMARY
        p1.alignment = PP_ALIGN.CENTER

        p2 = tf.add_paragraph()
        p2.text = m_title
        p2.font.bold = True
        p2.font.size = Pt(12)
        p2.font.color.rgb = C_GOLD
        p2.alignment = PP_ALIGN.CENTER
        p2.space_before = Pt(4)

        p3 = tf.add_paragraph()
        p3.text = m_desc
        p3.font.size = Pt(9.5)
        p3.font.color.rgb = RGBColor(71, 85, 105)
        p3.alignment = PP_ALIGN.CENTER
        p3.space_before = Pt(4)

    # Bottom comparison summary
    draw_rounded_rect(slide9, Inches(0.8), Inches(4.3), Inches(11.733), Inches(2.5), C_NAVY_PRIMARY)
    tb_comp = slide9.shapes.add_textbox(Inches(1.1), Inches(4.5), Inches(11.133), Inches(2.1))
    tf_c = tb_comp.text_frame
    tf_c.word_wrap = True

    p = tf_c.paragraphs[0]
    p.text = "🌟 خلاصة التقييم والجاهزية الميدانية"
    p.font.bold = True
    p.font.size = Pt(15)
    p.font.color.rgb = C_GOLD

    points = [
        "تم اختبار النظام والتحقق من دقة خوارزميات حساب الدرجات واستثناء عطلات نهاية الأسبوع.",
        "النظام جاهز للتشغيل الفوري بصيغة EXE محمول على أجهزة القيادة وشؤون الدارسين بدون متطلبات مسبقة.",
        "قابلية التوسع مستقبلاً للربط الشبكي الداخلي (LAN) أو دعم قارئات الباركود والبصمة."
    ]
    for pt in points:
        p_pt = tf_c.add_paragraph()
        p_pt.text = f"✔ {pt}"
        p_pt.font.size = Pt(11.5)
        p_pt.font.color.rgb = C_WHITE
        p_pt.space_before = Pt(6)

    # -------------------------------------------------------------
    # SLIDE 10: Conclusion & Q&A
    # -------------------------------------------------------------
    slide10 = prs.slides.add_slide(blank_layout)
    draw_rect(slide10, 0, 0, Inches(13.333), Inches(7.5), C_BG_DARK)

    draw_rounded_rect(slide10, Inches(1.5), Inches(1.2), Inches(10.333), Inches(5.1), C_NAVY_CARD, C_ACCENT_BLUE, 1.5)

    tb_end = slide10.shapes.add_textbox(Inches(2.0), Inches(1.8), Inches(9.333), Inches(4.0))
    tf_end = tb_end.text_frame
    tf_end.word_wrap = True

    p1 = tf_end.paragraphs[0]
    p1.text = "شكراً لحسن استماعكم"
    p1.font.bold = True
    p1.font.size = Pt(36)
    p1.font.color.rgb = C_WHITE
    p1.alignment = PP_ALIGN.CENTER

    p2 = tf_end.add_paragraph()
    p2.text = "نظام تسجيل الحضور والانضباط الذكي | Portable Attendance System"
    p2.font.size = Pt(16)
    p2.font.color.rgb = C_ACCENT_CYAN
    p2.alignment = PP_ALIGN.CENTER
    p2.space_before = Pt(10)

    p3 = tf_end.add_paragraph()
    p3.text = "جاهزون لتلقي الاستفسارات ومناقشة التطبيق الميداني"
    p3.font.size = Pt(14)
    p3.font.color.rgb = C_GOLD
    p3.alignment = PP_ALIGN.CENTER
    p3.space_before = Pt(20)

    p4 = tf_end.add_paragraph()
    p4.text = "Questions & Discussion"
    p4.font.size = Pt(13)
    p4.font.color.rgb = C_TEXT_MUTED
    p4.alignment = PP_ALIGN.CENTER
    p4.space_before = Pt(6)

    # Save presentation
    # Saved next to this script (docs/), whatever the project folder is called
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Attendance_System_Presentation.pptx")
    prs.save(output_path)
    print(f"Presentation saved successfully to: {output_path}")

if __name__ == "__main__":
    create_deck()
