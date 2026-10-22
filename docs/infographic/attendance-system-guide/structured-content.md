# كيفية استخدام نظام تسجيل الحضور — دليل المستخدم الكامل

## Overview
دليل مرئي شامل يشرح 10 وظائف أساسية لنظام تسجيل الحضور المصمم لكلية الحرب العليا. من تشغيل النظام إلى إصدار التقارير اليومية الرسمية وتصدير البيانات.

## Learning Objectives
The viewer will understand:
1. كيفية تشغيل النظام وتسجيل الدخول وإضافة الطلاب
2. كيفية تسجيل الحضور اليومي والبحث والفلترة
3. كيفية إصدار التقارير اليومية الرسمية وتصدير البيانات إلى Excel

---

## Section 1: تشغيل النظام وتسجيل الدخول (Launch & Login)

**Key Concept**: تشغيل النظام يتم بنقرة واحدة — لا يحتاج إنترنت أو تثبيت معقد.

**Content**:
- شغّل `run.bat` (للمطورين) أو `AttendanceSystem.exe` (للمستخدم العادي)
- افتح المتصفح على `http://localhost:5000`
- أدخل اسم المستخدم وكلمة المرور
- الحساب الافتراضي: admin / admin
- يمكن إنشاء حسابات جديدة من صفحة التسجيل

**Visual Element**:
- Type: illustration
- Subject: شاشة تسجيل دخول بسيطة + أيقونة تشغيل
- Treatment: كرتونة مرسومة باليد (hand-drawn paper cutout style)

**Text Labels**:
- Headline: "① تشغيل النظام وتسجيل الدخول"
- Subhead: "شغّل — افتح المتصفح — سجّل الدخول"
- Labels: "run.bat", "AttendanceSystem.exe", "admin / admin"

---

## Section 2: إضافة الطلاب (Add Students)

**Key Concept**: إدخال بيانات الدارسين يدوياً أو استيرادها من ملف Excel دفعة واحدة.

**Content**:
- اضغط زر "إضافة طالب" في الشريط العلوي
- أدخل: الرتبة، الاسم، الدولة/السلاح، الجماعة
- أو استخدم زر "استيراد" لتحميل ملف Excel
- النظام يقرأ الأعمدة: رتبة، اسم، دولة/سلاح، جماعة
- يستورد أيضاً سجلات الحضور من أعمدة التاريخ

**Visual Element**:
- Type: illustration
- Subject: أيقونة طالب مع سهم من ملف Excel
- Treatment: hand-drawn paper cutout with pastel accents

**Text Labels**:
- Headline: "② إضافة الطلاب"
- Subhead: "يدوياً أو استيراد من Excel"
- Labels: "رتبة", "اسم", "دولة/سلاح", "جماعة", "استيراد Excel"

---

## Section 3: تسجيل الحضور اليومي (Mark Attendance)

**Key Concept**: جدول تفاعلي — اضغط على أي خلية للتنقل بين حالات الحضور الخمس.

**Content**:
- يظهر جدول بجميع الطلاب وأعمدة التواريخ
- كل طالب يبدأ افتراضياً كـ "حاضر" (أخضر)
- اضغط على خلية أي طالب/يوم للتنقل بين الحالات
- النقر المتكرر يدوّر بين جميع الحالات

**Visual Element**:
- Type: illustrated table snippet
- Subject: خلايا ملونة تمثل الحالات الخمس مع الأسهم الدوارة
- Treatment: hand-drawn grid cells in 5 colors with cycle arrow

**Text Labels**:
- Headline: "③ تسجيل الحضور اليومي"
- Subhead: "اضغط على الخلية للتنقل بين الحالات"
- Labels: "حاضر (0)", "غائب (4)", "عيادة (1)", "عارضة (2)", "تأخير (0.5)"

---

## Section 4: الحالات والخصم — نظام النقاط (Statuses & Points)

**Key Concept**: كل طالب يبدأ من 100 درجة — كل مخالفة تخصم حسب وزنها. الدرجة النهائية = 100 - إجمالي الخصم.

**Content**:
- حاضر = أخضر #22c55e — خصم 0.0
- غائب = أحمر #ef4444 — خصم 4.0
- عيادة = أزرق #3b82f6 — خصم 1.0
- عارضة = برتقالي #f59e0b — خصم 2.0
- تأخير = بنفسجي #8b5cf6 — خصم 0.5
- يوجد خصم إضافي يدوي لكل طالب

**Visual Element**:
- Type: color-coded list + number line
- Subject: 5 colored badges with deduction values, then 100 → minus deductions → final score
- Treatment: hand-drawn paper labels with colored badges, hand-drawn number line

**Text Labels**:
- Headline: "نظام النقاط — 100 درجة لكل طالب"
- Labels: "-0", "-4", "-1", "-2", "-0.5", "الدرجة النهائية = 100 - الخصم"

---

## Section 5: البحث والفلترة (Search & Filter)

**Key Concept**: ابحث بأي كلمة أو فلتر بالجماعة ونطاق التاريخ.

**Content**:
- شريط البحث: ابحث بالاسم، الرتبة، الدولة، أو الجماعة
- تبويبات الجماعات: تصفية مجموعة محددة (الأولى، الثانية...)
- نطاق التواريخ: اختر (من — إلى) ثم اضغط "تحديث"
- يستثني أيام الخميس والجمعة تلقائياً

**Visual Element**:
- Type: illustration
- Subject: magnifying glass + group tabs + date picker
- Treatment: hand-drawn UI elements

**Text Labels**:
- Headline: "④ البحث والفلترة"
- Labels: "بحث", "الجماعة", "من تاريخ — إلى تاريخ", "تحديث"

---

## Section 6: التقرير اليومي الرسمي (Daily Report)

**Key Concept**: تقرير عسكري رسمي مطبوع — إحصائيات، كشف مخالفين، وجدول مصريين/وافدين.

**Content**:
- اضغط زر "التقرير اليومي" — اختر التاريخ
- يعرض: إحصائيات الحضور + كشف المخالفين مع الخصم والملاحظات
- جدول ملخص: مصريين / وافدين (القوة، موجود، خارج)
- توزيع الوافدين حسب الدولة
- يمكن تخصيص ترويسة التقرير: اسم الأكاديمية، الكلية، عنوان التقرير، التوقيع
- زر "طباعة" ينتج تقريراً رسمياً بصيغة الأكاديمية العسكرية

**Visual Element**:
- Type: illustrated document
- Subject: report page with header (أكاديمية + كلية حرب عليا), summary table (مصريين/وافدين), signature block
- Treatment: hand-drawn official document with Arabic text, paper texture

**Text Labels**:
- Headline: "⑤ التقرير اليومي الرسمي"
- Subhead: "للطباعة والتقديم — متوافق مع معايير كلية الحرب العليا"
- Labels: "مصريين", "وافدين", "القوة", "موجود", "خارج", "طباعة"

---

## Section 7: تصدير البيانات إلى Excel (Export)

**Key Concept**: صدر ملف Excel كامل — جميع الطلاب، كل الأيام، الخصم، والدرجة النهائية من 100.

**Content**:
- اضغط زر "تصدير" — اختر نطاق التواريخ
- يصدر ملف Excel يحتوي على:
  - جميع الطلاب مع الرتبة، الاسم، الدولة، الجماعة
  - حالة كل يوم (مع تلوين الخلايا حسب الحالة)
  - عمود خصم الفترة + عمود الخصم الإضافي اليدوي
  - العمود النهائي: الدرجة من 100

**Visual Element**:
- Type: illustration
- Subject: Excel file icon with colored cells flowing out
- Treatment: hand-drawn file export, arrow to Excel sheet

**Text Labels**:
- Headline: "⑥ تصدير Excel"
- Subhead: "ملف كامل — تلوين الحالات — الدرجة النهائية"
- Labels: "خصم الفترة", "خصم إضافي", "الدرجة من 100"

---

## Section 8: تقرير الطالب الفردي (Student Report)

**Key Concept**: اضغط على اسم أي طالب لعرض سجله التاريخي الكامل.

**Content**:
- اضغط على اسم الطالب في الجدول
- يعرض: الرتبة، السلاح، الجماعة
- إجمالي الخصم الكلي + الدرجة النهائية من 100
- سجل تاريخي بكل أيام الغياب والمخالفات

**Visual Element**:
- Type: illustration
- Subject: student profile card with infraction history list
- Treatment: hand-drawn card with timeline dots

**Text Labels**:
- Headline: "⑦ تقرير الطالب — سجل تاريخي"
- Labels: "إجمالي الخصم", "الدرجة النهائية", "سجل المخالفات"

---

## Section 9: الإعدادات — تخصيص الحالات (Settings)

**Key Concept**: عدّل الألوان والأسماء وقيم الخصم — أضف حالات مخصصة جديدة.

**Content**:
- اضغط زر "إعدادات" (الترس)
- يمكن تعديل: ألوان الحالات، أسماء العرض، قيم الخصم
- الحالات الأساسية (5) لا يمكن حذفها — لكن يمكن تعديلها
- يمكن إضافة حالات جديدة مخصصة: مأمورية، مهمة، إجازة...

**Visual Element**:
- Type: illustration
- Subject: settings gear + color palette + editable fields
- Treatment: hand-drawn settings panel with lock icons on core statuses

**Text Labels**:
- Headline: "⑧ الإعدادات — تخصيص الحالات"
- Labels: "تعديل اللون", "تعديل الاسم", "تعديل الخصم", "إضافة حالة جديدة", "🔒 أساسي"

---

## Section 10: النسخ الاحتياطي وإغلاق النظام (Backup & Shutdown)

**Key Concept**: انسخ مجلد `instance` للنسخ الاحتياطي — البيانات محمولة بالكامل.

**Content**:
- قاعدة البيانات: `instance/attendance.db` بجانب ملف التشغيل
- للنسخ الاحتياطي: انسخ مجلد `instance` أو ملف `attendance.db`
- عند نقل الملف EXE لجهاز جديد: انقل معه مجلد `instance`
- اضغط زر "خروج" الأحمر لإغلاق النظام بأمان

**Visual Element**:
- Type: illustration
- Subject: folder copy icon + USB drive/shutdown icon
- Treatment: hand-drawn backup folder with arrow to new device, red power button

**Text Labels**:
- Headline: "⑨ النسخ الاحتياطي وإغلاق النظام"
- Labels: "انسخ مجلد instance", "انسخ attendance.db", "خروج آمن"

---

## Data Points (Verbatim)

### Statistics
- "كل طالب يبدأ بـ 100 درجة"
- "الدرجة النهائية = max(0, 100 - إجمالي الخصم)"
- "يستثني أيام الخميس والجمعة"
- "5 حالات أساسية: حاضر (0)، غائب (4)، عيادة (1)، عارضة (2)، تأخير (0.5)"

### Key Terms
- **Offline/بدون إنترنت**: "عمل كامل بدون إنترنت"
- **Portable/محمول**: "نقل ملف EXE لأي جهاز ويندوز وتشغيله مباشرة"
- **الحساب الافتراضي**: "admin / admin"
- **Excel Import/Export**: استيراد وتصدير ملفات Excel

### Colors
- حاضر: "#22c55e" (أخضر)
- غائب: "#ef4444" (أحمر)
- عيادة: "#3b82f6" (أزرق)
- عارضة: "#f59e0b" (برتقالي)
- تأخير: "#8b5cf6" (بنفسجي)

---

## Design Instructions

### Style Preferences
- Arabic-first design (RTL-friendly visual flow)
- Military/government professional tone but hand-drawn warmth
- Cairo Arabic font style
- Navy blue (#1e3a8a) accents for headers — matches the actual dashboard theme

### Layout Preferences
- Bento-grid (شبكة منظمة متعددة الأقسام)
- 10 functions organized as modular cards flowing left-to-right, top-to-bottom
- Top section: big hero card (Launch + Login + System overview)
- Middle grid: workflow functions (Add → Mark → Search → Report → Export)
- Bottom grid: utilities (Student Report, Settings, Backup/Shutdown)

### Other Requirements
- Include the 5 status colors visually as a legend/key
- Show the point system: 100 → deductions → final score
- Keep it practical — this is a user manual, not conceptual art