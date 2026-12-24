"""Generate a clean 10-slide 16:9 bilingual (English + Arabic) Pitch Deck PDF for Prompt & Pray (HU Smart Advising)."""
from __future__ import annotations

from pathlib import Path
import arabic_reshaper
from bidi.algorithm import get_display
import pymupdf

OUT_PDF = Path(__file__).resolve().parent / "PITCH_DECK_EN_AR.pdf"
FONT_EN = "/usr/share/fonts/TTF/DejaVuSans.ttf"
FONT_EN_BOLD = "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"
FONT_AR = "/usr/share/fonts/TTF/DejaVuSans.ttf"
FONT_AR_BOLD = "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"

# Tactile Minimalism + Hashemite University palette (0..1 RGB)
BG = (0.973, 0.969, 0.957)         # Warm Alabaster #F8F7F4
CARD = (1.0, 1.0, 1.0)             # Pure Surface #FFFFFF
CARD_TINT = (0.953, 0.945, 0.929)  # Soft Warm Sand
CRIMSON = (0.478, 0.110, 0.141)    # Hashemite Burgundy #7A1C24
INK = (0.118, 0.141, 0.169)        # Slate Ink #1E242B
MUTED = (0.392, 0.427, 0.467)      # Muted Slate #646D77
BORDER = (0.878, 0.863, 0.839)     # Hairline Border
ACCENT_TEAL = (0.098, 0.420, 0.400)

W, H = 960.0, 540.0  # 16:9 widescreen slide


def ar(text: str, wrap_width: int = 0) -> str:
    """Shape and bidi-reorder Arabic text line-by-line so multi-line paragraphs stay in reading order."""
    import textwrap
    if wrap_width > 0:
        lines = textwrap.wrap(text, width=wrap_width, break_long_words=False)
        return "\n".join(get_display(arabic_reshaper.reshape(ln)) for ln in lines)
    return get_display(arabic_reshaper.reshape(text))


def draw_bg(page: pymupdf.Page, slide_num: int, total: int, dark: bool = False) -> None:
    if dark:
        page.draw_rect(pymupdf.Rect(0, 0, W, H), fill=CRIMSON, color=CRIMSON)
        page.draw_rect(pymupdf.Rect(0, H - 10, W, H), fill=(0.35, 0.07, 0.10), color=None)
    else:
        page.draw_rect(pymupdf.Rect(0, 0, W, H), fill=BG, color=BG)
        page.draw_rect(pymupdf.Rect(0, 0, W, 6), fill=CRIMSON, color=CRIMSON)
        # Footer
        page.draw_line((40, H - 30), (W - 40, H - 30), color=BORDER, width=0.8)
        page.insert_text((40, H - 14), "Prompt & Pray  |  Hashemite University Smart Academic Advising", fontsize=9, fontname="en", color=MUTED)
        page.insert_text((W - 85, H - 14), f"{slide_num:02d} / {total:02d}", fontsize=9, fontname="enb", color=CRIMSON)


def draw_header(page: pymupdf.Page, kicker: str, title_en: str, title_ar: str) -> None:
    page.insert_text((44, 34), kicker.upper(), fontsize=9.5, fontname="enb", color=CRIMSON)
    page.insert_text((44, 58), title_en, fontsize=19, fontname="enb", color=INK)
    # Right-aligned Arabic subtitle below English title (never overlaps)
    ar_rect = pymupdf.Rect(44, 64, W - 44, 92)
    page.insert_textbox(ar_rect, ar(title_ar), fontsize=13.5, fontname="arb", color=CRIMSON, align=pymupdf.TEXT_ALIGN_RIGHT)


def draw_card(page: pymupdf.Page, rect: pymupdf.Rect, fill=CARD, radius: float = 0.04) -> None:
    page.draw_rect(rect, fill=fill, color=BORDER, width=0.9, radius=radius)


def draw_bilingual_bullets(
    page: pymupdf.Page,
    en_items: list[tuple[str, str]],
    ar_items: list[tuple[str, str]],
    top_y: float = 96.0,
) -> None:
    # Left card: English
    left = pymupdf.Rect(44, top_y, 470, H - 46)
    draw_card(page, left)
    page.insert_text((62, top_y + 26), "ENGLISH", fontsize=9.5, fontname="enb", color=CRIMSON)
    y = top_y + 48
    for head, body in en_items:
        page.draw_circle((66, y - 4), 3.0, fill=CRIMSON, color=CRIMSON)
        page.insert_text((76, y), head, fontsize=11.5, fontname="enb", color=INK)
        y += 15
        tb = pymupdf.Rect(76, y - 10, 454, y + 48)
        page.insert_textbox(tb, body, fontsize=10, fontname="en", color=MUTED, lineheight=1.28)
        y += 52

    # Right card: Arabic
    right = pymupdf.Rect(490, top_y, W - 44, H - 46)
    draw_card(page, right, fill=CARD)
    page.insert_textbox(pymupdf.Rect(508, top_y + 12, W - 62, top_y + 38), ar("العربية"), fontsize=11, fontname="arb", color=CRIMSON, align=pymupdf.TEXT_ALIGN_RIGHT)
    y = top_y + 46
    for head, body in ar_items:
        page.draw_circle((W - 64, y - 4), 3.0, fill=CRIMSON, color=CRIMSON)
        page.insert_textbox(pymupdf.Rect(506, y - 14, W - 74, y + 14), ar(head), fontsize=11.5, fontname="arb", color=INK, align=pymupdf.TEXT_ALIGN_RIGHT)
        y += 16
        tb = pymupdf.Rect(506, y - 6, W - 74, y + 54)
        page.insert_textbox(tb, ar(body, wrap_width=52), fontsize=9.8, fontname="ar", color=MUTED, align=pymupdf.TEXT_ALIGN_RIGHT, lineheight=1.35)
        y += 54


def build_deck() -> None:
    doc = pymupdf.open()
    total = 10

    def new_slide(num: int, dark: bool = False) -> pymupdf.Page:
        p = doc.new_page(width=W, height=H)
        p.insert_font(fontname="en", fontfile=FONT_EN)
        p.insert_font(fontname="enb", fontfile=FONT_EN_BOLD)
        p.insert_font(fontname="ar", fontfile=FONT_AR)
        p.insert_font(fontname="arb", fontfile=FONT_AR_BOLD)
        draw_bg(p, num, total, dark=dark)
        return p

    # SLIDE 1: Cover
    p = new_slide(1, dark=True)
    p.draw_rect(pymupdf.Rect(56, 62, 236, 90), fill=(1, 1, 1), color=None, radius=0.15)
    p.insert_text((72, 81), "HACKATHON JO 2026", fontsize=11, fontname="enb", color=CRIMSON)
    p.insert_text((56, 152), "Prompt & Pray", fontsize=44, fontname="enb", color=(1, 1, 1))
    p.insert_text((56, 196), "Hashemite University Smart Academic Advising & Registration", fontsize=19, fontname="en", color=(0.96, 0.92, 0.92))
    p.insert_textbox(pymupdf.Rect(56, 226, W - 56, 276), ar("منصة الإرشاد الأكاديمي والتسجيل الذكي — الجامعة الهاشمية"), fontsize=24, fontname="arb", color=(1, 0.93, 0.82), align=pymupdf.TEXT_ALIGN_RIGHT)
    p.draw_line((56, 304), (W - 56, 304), color=(0.75, 0.45, 0.48), width=1.0)
    # 3 pillar badges
    pillars = [
        ("Zero-PII Privacy", "خصوصية كاملة بدون بيانات شخصية"),
        ("Deterministic Rules R1-R11", "محرك قواعد حتمي لدليل الجامعة الهاشمية"),
        ("AI Multi-Turn Chatbot", "محادثة ذكية لبناء الجدول بأقل أيام دوام"),
    ]
    for i, (pe, pa) in enumerate(pillars):
        x0 = 56 + i * 290
        p.draw_rect(pymupdf.Rect(x0, 330, x0 + 272, 412), fill=(0.39, 0.08, 0.11), color=(0.75, 0.45, 0.48), width=0.8, radius=0.08)
        p.insert_text((x0 + 16, 360), pe, fontsize=13, fontname="enb", color=(1, 1, 1))
        p.insert_textbox(pymupdf.Rect(x0 + 14, 372, x0 + 256, 404), ar(pa), fontsize=11, fontname="ar", color=(0.98, 0.91, 0.85), align=pymupdf.TEXT_ALIGN_RIGHT)
    p.insert_text((56, 488), "Team: Nizar Khattab (@IbDX)  •  Abdulmuiz Hannini (@Abdulmuiz-Hannini)  •  Omar (@Omargherita)  •  @MOAHSA", fontsize=10.5, fontname="en", color=(0.92, 0.86, 0.86))

    # SLIDE 2: The Problem
    p = new_slide(2)
    draw_header(p, "01 / The Problem", "Why University Registration Breaks Down", "تحديات التسجيل والإرشاد الأكاديمي")
    draw_bilingual_bullets(
        p,
        [
            ("Complex Arabic Study-Plan PDFs", "Students struggle with dense 2-column Arabic plans, 10-digit codes, equivalents, and remedial 99 rules."),
            ("Strict, Changing Credit Caps", "Regular (9-18 cr) vs. Summer (0-9 cr) vs. Probation (<=12 cr) vs. Overload (19-21 cr with GPA >= 3.0)."),
            ("Unreliable Generic Chatbots", "Plain LLMs hallucinate courses, break prerequisites, leak student PII, and ignore official university bylaws."),
            ("Overloaded Advising Queues", "Advisors repeat the same eligibility checks instead of focusing on probation and graduation exceptions."),
        ],
        [
            ("خطط دراسية معقدة باللغة العربية", "ملفات PDF ثنائية الأعمدة برموز من 10 أرقام ومواد مكافئة واستدراكية يصعب تتبعها يدوياً."),
            ("قواعد ساعات صارمة ومتغيرة", "الفصل الرئيسي (9-18 ساعة) مقابل الصيفي (0-9) مقابل الإنذار (<=12) والعبء الإضافي (19-21)."),
            ("مخاطر الذكاء الاصطناعي غير المنضبط", "النماذج العامة تختلق مواد وتخالف المتطلبات وتكشف بيانات الطالب الشخصية."),
            ("ضغط كبير على المرشدين الأكاديميين", "انشغال المرشد بالاستفسارات الروتينية بدلاً من حالات الإنذار والتخرج الحرجة."),
        ],
    )

    # SLIDE 3: Our Solution
    p = new_slide(3)
    draw_header(p, "02 / The Solution", "Deterministic Core + Privacy-First AI", "محرك قواعد حتمي + ذكاء اصطناعي يحمي الخصوصية")
    draw_bilingual_bullets(
        p,
        [
            ("Bundled Official HU Guide", "Official Hashemite University bylaws (jordan_4_0) are built into the system; admins only upload Catalog & Timetable."),
            ("Zero-PII Local Redaction", "Header name & university ID are masked locally on PDF/images before any OCR or AI call; every outbound prompt is scrubbed."),
            ("Minimal-Campus-Days Scheduler", "Deterministic backtracking engine enforces R1-R11 and ranks conflict-free schedules to minimize university days/week."),
            ("Human-in-the-Loop Advising", "Seamless live WebSocket chat with University Advisors, formal review approvals, ratings, and read-only Advising Archive."),
        ],
        [
            ("دليل الجامعة الهاشمية مدمج بالكامل", "الأنظمة الرسمية (سلم 4.0 الأردني) مدمجة في النظام؛ يرفع المسؤول دليل المواد وجدول الشعب فقط."),
            ("حجب فوري للبيانات الشخصية محلياً", "طمس اسم الطالب ورقمه الجامعي من ترويسة الملف قبل أي معالجة، مع سجل تدقيق لكل طلب ذكاء اصطناعي."),
            ("جدول مثالي بأقل أيام دوام جامعي", "خوارزمية حتمية تطبّق جميع القواعد R1-R11 وترتّب الجداول لتقليل أيام الحضور الأسبوعي."),
            ("إرشاد بشري مباشر وأرشيف موثّق", "محادثة فورية مع المرشد الأكاديمي، طلبات موافقة العبء الإضافي، تقييم الجلسات، وأرشيف قابل للمراجعة."),
        ],
    )

    # SLIDE 4: Real HU Study Plan Parser & Anti-Tampering GPA Verifier
    p = new_slide(4)
    draw_header(p, "03 / Technical Deep Dive", "Real HU PDF Parser & Anti-Tampering GPA Verifier", "قارئ خطط الجامعة الهاشمية وكاشف التلاعب بالمعدل")
    # Top metric strip
    metrics = [
        ("43 / 43", "Courses Parsed (0 Unknown)", "مادة مقروءة بدقة 100%"),
        ("0.00", "GPA Delta (3.60 == 3.60)", "فارق المعدل التراكمي"),
        ("0 hrs", "Hours Delta (91 == 91)", "فارق الساعات المقطوعة"),
        ("100%", "Header PII Masked Locally", "حجب ترويسة البيانات محلياً"),
    ]
    for i, (big, sub_e, sub_a) in enumerate(metrics):
        x0 = 44 + i * 224
        draw_card(p, pymupdf.Rect(x0, 94, x0 + 210, 184))
        p.insert_text((x0 + 16, 128), big, fontsize=22, fontname="enb", color=CRIMSON)
        p.insert_text((x0 + 16, 148), sub_e, fontsize=9.5, fontname="enb", color=INK)
        p.insert_textbox(pymupdf.Rect(x0 + 10, 154, x0 + 198, 178), ar(sub_a), fontsize=9.5, fontname="ar", color=MUTED, align=pymupdf.TEXT_ALIGN_RIGHT)
    draw_bilingual_bullets(
        p,
        [
            ("Handles Real HU Two-Column Exports", "Splits PyMuPDF fused cross-column grade spans, decodes Arabic-Indic digits (0-9) and decimal separator, multi-page plans, and equivalent courses."),
            ("Arabic + English Mobile Photo OCR", "OpenCV deskew/CLAHE + EasyOCR/Tesseract flags any unreadable row and asks the student to confirm or correct it."),
        ],
        [
            ("دعم كامل لملفات وحدة القبول والتسجيل", "فصل العلامات المدمجة بين العمودين، قراءة الأرقام العربية والفاصلة العشرية، الصفحات المتعددة، والمواد المكافئة."),
            ("قراءة صور الهاتف مع طلب تصحيح الطالب", "معالجة صور الهاتف بالعربية والإنجليزية وتنبيه الطالب لتأكيد أو تصحيح أي نص غير مقروء."),
        ],
        top_y=200.0,
    )

    # SLIDE 5: Multi-Turn AI Schedule Chatbot & Campus-Day Optimization
    p = new_slide(5)
    draw_header(p, "04 / AI Experience", "Rule-Grounded Schedule Chatbot & Min-Day Ranking", "المحادثة الذكية لبناء الجدول بأقل أيام دوام")
    draw_bilingual_bullets(
        p,
        [
            ("Natural Multi-Turn Coaching", "Students chat in Jordanian Arabic, formal Arabic, or English; follow-ups refine credits, times, and courses."),
            ("Clickable Suggestion Chips", "Clean chat-first UX with one-tap chips below the input (15 cr, no 8 AM, Thursday off) instead of cluttered forms."),
            ("Strictly Grounded in R1-R11", "The configured AI receives official HU bylaws + deterministic schedules + blocked-course reasons; never invents invalid courses."),
            ("Minimum Campus Days First", "Section selection & ranking prioritize reusing campus days (e.g. 2-day Mon/Wed beats 4-5 day schedules)."),
        ],
        [
            ("محادثة تفاعلية متعددة الأدوار", "يتحدث الطالب بالعربية (فصحى أو عامية أردنية) أو الإنجليزية ويعدّل الجدول عبر الحوار المباشر."),
            ("اقتراحات سريعة أسفل صندوق الدردشة", "أزرار اقتراح ذكية تضيف التفضيلات مباشرة للطلب دون نماذج معقدة أو حشو بصري."),
            ("التزام صارم بقواعد الجامعة الهاشمية", "يُزوَّد الوكيل الذكي بالقواعد الرسمية وأسباب منع المواد؛ لا يختلق مواد ولا يكسر أي قاعدة."),
            ("أقل عدد أيام دوام جامعي أسبوعياً", "ترتيب ذكي للشعب يفضّل تجميع المحاضرات في أقل عدد أيام ممكن (مثل يومين بدل 5 أيام)."),
        ],
    )

    # SLIDE 6: Architecture & Multi-Agent AI Control Center
    p = new_slide(6)
    draw_header(p, "05 / Architecture", "End-to-End Stack & 8-Agent CLI/API Gateway", "البنية التقنية ومركز التحكم بالوكلاء والنماذج")
    boxes = [
        ("Next.js 16 Tactile UI", "AR (RTL) / EN (LTR), dir='ltr' code isolation, Weekly Timetable, Live WS Chat, Admin Inline Editor", "واجهة تفاعلية ثنائية اللغة"),
        ("FastAPI + OWASP 2025", "Strict XOR Uni-ID/Email Auth, RBAC, Rate Limiting, Audit Logs, Fernet Encrypted Secrets", "واجهة برمجية آمنة ومعايير OWASP"),
        ("Deterministic Core", "rules.py (R1-R11), scheduler.py (Min-Days), plan_parser.py (HU PDF+OCR), data_loader.py", "محرك القواعد والجدولة الحتمي"),
        ("8-Agent AI Gateway", "Auto-detects local CLIs (t3, agy, codex, gemini, claude, opencode, aider) + Live Fetch Models", "كشف تلقائي للوكلاء وجلب النماذج"),
    ]
    for i, (t, desc, sub_a) in enumerate(boxes):
        col = i % 2
        row = i // 2
        x0 = 44 + col * 448
        y0 = 104 + row * 194
        draw_card(p, pymupdf.Rect(x0, y0, x0 + 424, y0 + 174))
        p.draw_rect(pymupdf.Rect(x0, y0, x0 + 8, y0 + 174), fill=CRIMSON if col == 0 else ACCENT_TEAL, color=None)
        p.insert_text((x0 + 22, y0 + 34), t, fontsize=15, fontname="enb", color=INK)
        p.insert_textbox(pymupdf.Rect(x0 + 22, y0 + 46, x0 + 406, y0 + 124), desc, fontsize=10.5, fontname="en", color=MUTED, lineheight=1.35)
        p.insert_textbox(pymupdf.Rect(x0 + 22, y0 + 132, x0 + 406, y0 + 162), ar(sub_a), fontsize=12, fontname="arb", color=CRIMSON, align=pymupdf.TEXT_ALIGN_RIGHT)

    # SLIDE 7: Role-Based Experience (Student / Advisor / Admin)
    p = new_slide(7)
    draw_header(p, "06 / User Journeys", "Three Purpose-Built Workspaces", "ثلاث مساحات عمل متكاملة لكل دور")
    roles = [
        ("Student | الطالب", CRIMSON, [
            "XOR Register (Uni ID or Email)",
            "Upload HU PDF / Photo + GPA Verify",
            "Multi-Turn AI Schedule Chatbot",
            "Live Advisor Chat + Rated Archive",
        ]),
        ("Advisor | المرشد", ACCENT_TEAL, [
            "Overload & Exception Review Queue",
            "Real-Time Student Chat",
            "Verified GPA & Standing Context",
            "Clickable Read-Only Past Chats",
        ]),
        ("Admin | المسؤول", INK, [
            "First / Second / Summer Semesters",
            "Catalog & Timetable Inline Editor",
            "Auto-Detected Local CLI Agents",
            "Live Fetch Models + Encrypted Keys",
        ]),
    ]
    for i, (rtitle, col_c, pts) in enumerate(roles):
        x0 = 44 + i * 298
        draw_card(p, pymupdf.Rect(x0, 102, x0 + 276, H - 52))
        p.draw_rect(pymupdf.Rect(x0, 102, x0 + 276, 148), fill=col_c, color=None)
        p.insert_text((x0 + 16, 131), rtitle.split(" | ")[0], fontsize=14, fontname="enb", color=(1, 1, 1))
        p.insert_textbox(pymupdf.Rect(x0 + 110, 114, x0 + 262, 142), ar(rtitle.split(" | ")[1]), fontsize=13, fontname="arb", color=(1, 0.95, 0.88), align=pymupdf.TEXT_ALIGN_RIGHT)
        yy = 176
        for pt in pts:
            p.draw_circle((x0 + 20, yy - 4), 3, fill=col_c, color=col_c)
            p.insert_textbox(pymupdf.Rect(x0 + 30, yy - 13, x0 + 262, yy + 32), pt, fontsize=11, fontname="en", color=INK, lineheight=1.3)
            yy += 62

    # SLIDE 8: Security, Privacy & Quality Proof
    p = new_slide(8)
    draw_header(p, "07 / Trust & Verification", "Security-First & Code-Verified", "الأمان والخصوصية والتحقق الآلي")
    draw_bilingual_bullets(
        p,
        [
            ("OWASP 2025 Hardened", "Strict security headers, login brute-force protection, JWT RBAC, Fernet-encrypted API keys, shell=False CLI allowlist."),
            ("Prompt-Injection Defense", "Automatic detection & blocking of hidden prompt injections inside uploaded study plans or student chat turns."),
            ("89+ Automated Backend Tests", "Full pytest suite covering rules R1-R11, security traps, semester caps, XOR auth, AI models, and real HU PDF verification."),
            ("Zero-Error Frontend Build", "oxlint 0 warnings/0 errors, clean Next.js 16 production build, responsive AR (RTL) & EN (LTR) at 320px-1280px."),
        ],
        [
            ("توافق مع معايير OWASP 2025", "ترويسات أمان صارمة، حماية ضد تخمين كلمات المرور، تشفير مفاتيح API بتقنية Fernet، وقائمة وكلاء محليين معتمدة."),
            ("حماية ضد حقن الأوامر (Prompt Injection)", "رصد وتحييد محاولات التلاعب المضمّنة في ملفات الخطط أو رسائل الدردشة."),
            ("أكثر من 89 اختباراً آلياً ناجحاً", "تغطية شاملة للقواعد والأمان وتقليل أيام الدوام وقارئ خطط الجامعة الهاشمية الحقيقية."),
            ("واجهة أمامية خالية من الأخطاء", "بناء إنتاجي نظيف لـ Next.js 16 ودعم متكامل للعربية (RTL) والإنجليزية (LTR) على جميع الشاشات."),
        ],
    )

    # SLIDE 9: 5-Minute Live Demo Flow
    p = new_slide(9)
    draw_header(p, "08 / Live Demo", "5-Minute Walkthrough for Judges", "خطة العرض المباشر أمام لجنة التحكيم (5 دقائق)")
    steps = [
        ("01", "Admin Setup (0:45)", "Select Semester (First/Second/Summer), inline-edit Catalog & Timetable, show auto-detected local CLI agents + Fetch Models."),
        ("02", "HU Plan Upload (1:15)", "Register with Uni ID only (XOR), upload real HU report.pdf, show masked PII header & 0.00 GPA / 0 hrs delta verification."),
        ("03", "AI Schedule Chat (1:30)", "Chat in Jordanian Arabic / tap suggestion chips -> watch minimal-day weekly timetable update across multi-turn refinements."),
        ("04", "Live Advisor & Archive (1:00)", "Escalate to Advisor, reply live, rate the session, and inspect the clickable read-only Advising Archive on both sides."),
    ]
    for i, (num, title, desc) in enumerate(steps):
        y0 = 104 + i * 96
        draw_card(p, pymupdf.Rect(44, y0, W - 44, y0 + 82))
        p.draw_rect(pymupdf.Rect(44, y0, 108, y0 + 82), fill=CRIMSON, color=None)
        p.insert_text((62, y0 + 50), num, fontsize=22, fontname="enb", color=(1, 1, 1))
        p.insert_text((126, y0 + 30), title, fontsize=14, fontname="enb", color=INK)
        p.insert_textbox(pymupdf.Rect(126, y0 + 38, W - 64, y0 + 76), desc, fontsize=10.5, fontname="en", color=MUTED, lineheight=1.3)

    # SLIDE 10: Closing / Q&A
    p = new_slide(10, dark=True)
    p.insert_text((56, 150), "Thank You — Questions?", fontsize=40, fontname="enb", color=(1, 1, 1))
    p.insert_textbox(pymupdf.Rect(56, 206, W - 56, 260), ar("شكراً لحسن استماعكم — يسعدنا استقبال أسئلتكم"), fontsize=26, fontname="arb", color=(1, 0.93, 0.82), align=pymupdf.TEXT_ALIGN_RIGHT)
    p.draw_line((56, 286), (W - 56, 286), color=(0.75, 0.45, 0.48), width=1.0)
    p.insert_text((56, 330), "Prompt & Pray — Built for The Hashemite University (الجامعة الهاشمية)"[:51], fontsize=15, fontname="enb", color=(0.98, 0.93, 0.93))
    p.insert_text((56, 366), "Zero-PII Privacy  •  Deterministic R1-R11 Rules  •  Real HU Study-Plan Verified  •  Multi-Turn AI Advising", fontsize=12, fontname="en", color=(0.93, 0.86, 0.86))
    p.insert_text((56, 444), "Repository: github.com/Omargherita/Prompt_and_Pray   |   Full Bilingual Review: docs/PROJECT_REVIEW_EN_AR.md", fontsize=10.5, fontname="en", color=(0.90, 0.82, 0.82))

    OUT_PDF.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT_PDF))
    doc.close()
    print(f"Saved {OUT_PDF} ({OUT_PDF.stat().st_size} bytes, {total} slides)")


if __name__ == "__main__":
    build_deck()
