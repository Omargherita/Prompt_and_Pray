# Hashemite University Smart Academic Advising & Registration Platform
# منصة الإرشاد الأكاديمي والتسجيل الذكي — الجامعة الهاشمية

> **Team:** Prompt & Pray (`@IbDX`, `@Abdulmuiz-Hannini`, `@Omargherita`, `@MOAHSA`)  
> **Target Institution:** The Hashemite University (`الجامعة الهاشمية`) — Admission & Registration Unit (`وحدة القبول والتسجيل`)  
> **Status:** Production-ready, code-verified (`88+` automated backend tests passing, `0` frontend lint/build errors, verified on real Hashemite University study-plan exports with **0.00 GPA delta** and **0 credit-hours delta** under `jordan_4_0`).

---

## 1. Executive Summary | الملخص التنفيذي

### English
Course registration at Jordanian universities is stressful, error-prone, and opaque: students juggle 10-digit Arabic study-plan PDFs, strict credit caps (regular vs. summer vs. probation vs. overload), prerequisite/corequisite chains, 80CH/90CH capstone gates, remedial `99` exemptions, and overcrowded advising queues.

**Prompt & Pray** is a **privacy-first, rule-deterministic, AI-assisted academic advising and registration platform** purpose-built for **The Hashemite University (HU)**:
- **Zero-PII AI Architecture**: Student names and university IDs are deterministically masked out of study-plan PDFs/images *locally* before any OCR or AI call, and every outbound AI prompt is scrubbed and audited in `outbound_ai_logs`.
- **Deterministic Rules Engine (`R1–R11`)**: LLMs never decide eligibility or invent schedules. A pure Python rules & backtracking engine enforces the official bundled Hashemite University Registration Guide (Jordanian `4.0` quarter-step scale, First/Second `9–18` cr, Summer `0–9` cr, probation `≤12` cr, overload `19–21` cr with `GPA ≥ 3.0` + advisor approval, prerequisites/corequisites, `80CH`/`90CH` gates, hard-course balance, time conflicts, seat availability, and remedial `99` exclusion) and **minimizes distinct campus days per week**.
- **Real HU Study-Plan Parser & Anti-Tampering GPA Verifier**: Parses authentic two-column Arabic HU `خطة الطالب الدراسية` PDFs (splitting PyMuPDF fused cross-column grade spans, Arabic-Indic digits `٠–٩`, Arabic decimal separator `٫`, `تدرس`, `معفى`, `مك` equivalents, multi-page `المواد المدروسة من خارج الخطة`) as well as mobile photos (Arabic + English OCR with student correction prompts for any unreadable rows). Recomputes GPA and completed hours deterministically and flags tampering/OCR drift beyond `±0.01`.
- **Full Multi-Turn AI Schedule Chatbot & Live Human Advising**: Students converse naturally in Arabic (Jordanian dialect or formal) or English to build and refine schedules, ask registration-guide questions with verbatim article citations, or escalate to a live human Academic Advisor with real-time WebSocket chat, advisor review queues, ratings, and a clickable read-only Advising Archive.

### العربية
يواجه طلبة الجامعات الأردنية تحدياً متكرراً في كل فصل دراسي عند التسجيل: خطط دراسية معقدة بصيغة PDF ثنائية الأعمدة باللغة العربية، قيود صارمة على الساعات المعتمدة (الفصل الأول/الثاني مقابل الصيفي مقابل الإنذار الأكاديمي والعبء الإضافي)، سلاسل المتطلبات السابقة والمتزامنة، شروط ساعات مشروع التخرج والتدريب الميداني (`80`/`90` ساعة)، واستثناءات المواد الاستدراكية (`99`).

تقدّم منصة **Prompt & Pray** نظام **إرشاد أكاديمي وتسجيل ذكي يحمي الخصوصية ويعتمد على محرك قواعد حتمي مدعوم بالذكاء الاصطناعي** ومصمم خصيصاً لـ **الجامعة الهاشمية**:
- **خصوصية مطلقة (Zero-PII)**: يتم حجب اسم الطالب ورقمه الجامعي محلياً من ترويسة ملف الخطة الدراسية قبل أي معالجة، وتنقية جميع رسائل الذكاء الاصطناعي من أي بيانات شخصية مع سجل تدقيق كامل.
- **محرك قواعد حتمي (`R1–R11`)**: الذكاء الاصطناعي لا يختلق مواد ولا يكسر القواعد. يطبّق المحرك الحتمي دليل التسجيل الرسمي للجامعة الهاشمية (سلم `4.0` الأردني، الأول/الثاني `9–18` ساعة، الصيفي `0–9` ساعات، الإنذار `≤12` ساعة، العبء الإضافي `19–21` بمعدل `≥3.0` وموافقة المرشد، المتطلبات السابقة والمتزامنة، بوابات `80`/`90` ساعة، توازن المواد الصعبة، منع التعارض، المقاعد، واستبعاد المواد الاستدراكية `99`) مع **تقليل عدد أيام الدوام الجامعي إلى الحد الأدنى**.
- **قارئ خطط الجامعة الهاشمية الحقيقية وكاشف التلاعب بالمعدل**: يقرأ ملفات `خطة الطالب الدراسية` الحقيقية للجامعة الهاشمية (أرقام عربية هندية `٠–٩`، فاصلة عشرية عربية `٫`، العلامات العربية `أ+`..`هـ`، حالات `تدرس` و`معفى` و`مك` والمواد من خارج الخطة) وصور الهاتف (`OCR` عربي + إنجليزي مع طلب تصحيح من الطالب للنصوص غير المقروءة)، ويتحقق من المعدل التراكمي والساعات المقطوعة بدقة `0.00` فارق.
- **محادثة ذكية لبناء الجدول وإرشاد بشري مباشر**: محادثة متعددة الأدوار بالعربية (فصحى أو عامية أردنية) والإنجليزية لبناء الجدول وتعديله، بالإضافة إلى دردشة فورية مع المرشد الأكاديمي، تقييم الجلسات، وأرشيف قابل للتصفح للجلسات السابقة.

---

## 2. System Architecture & Tech Stack | البنية التقنية

| Layer | Technology | Responsibility |
|---|---|---|
| **Frontend** | Next.js 16 (App Router, TypeScript, Tactile Minimalism UI, RTL/LTR bilingual AR/EN) | Student workspace (Study Plan Upload/Review, Multi-turn AI Schedule Chatbot + Weekly Timetable, Guide Q&A, Live Advisor Chat + Archive), Advisor Dashboard (Review Queue + Live/Archived Chat), Admin Panel (Semester Manager, Catalog/Timetable Preview & Inline Editor, 8-Agent CLI & API AI Config with Live Model Fetch) |
| **Backend API** | FastAPI + SQLite (`backend/app/`) | JWT Auth (strict XOR University ID / Email registration, Email/Username/Uni-ID login), OWASP 2025 headers & rate limiting, RBAC, WebSocket live chat, Fernet-encrypted API key storage |
| **Core Engines** | Pure Python (`rules.py`, `scheduler.py`, `plan_parser.py`, `data_loader.py`, `validator.py`) | Deterministic `R1–R11` eligibility & schedule validation, campus-day-minimizing backtracking scheduler, PyMuPDF `rawdict` HU 2-column PDF parser + OpenCV/EasyOCR/Tesseract picture OCR, anti-tampering GPA verifier |
| **AI & RAG Layer** | `ai_gateway.py`, `rag.py`, `arabic.py` | PII-stripping gateway, official HU Registration Guide RAG with verbatim article citations, 8 allowlisted local CLI agents (`t3`, `agy`, `codex`, `gemini`, `claude`, `opencode`, `t3-code`, `aider`) + Gemini/Claude/Codex APIs + live `/models` fetcher |

---

## 3. Key Features & Innovations | أبرز المزايا والابتكارات

### A. Student Journey | رحلة الطالب
1. **Strict XOR Onboarding & Flexible Login**: Register with *either* University ID *or* Email (never forced to provide both); sign in with Email, Username, or University ID.
2. **Real HU Study-Plan Upload & Verification**:
   - Drag-and-drop official HU `خطة الطالب الدراسية` PDF or mobile photo.
   - Local PII header redaction preview (`mask_header_pii_locally`).
   - Automatic HU-origin check (rejects non-HU transcripts cleanly).
   - Interactive confirmation table for any low-confidence/unreadable OCR rows with bilingual correction prompts.
   - Deterministic **Anti-Tampering GPA Verifier** (`jordan_4_0`) comparing printed vs. recomputed GPA and completed hours (separating remedial `99` and `تدرس` in-progress hours).
3. **Full Multi-Turn AI Schedule Chatbot**:
   - Natural Arabic/English conversation with clickable suggestion chips below the prompt box.
   - Grounded in deterministic `R1–R11` schedules, official HU guide rules, and anonymized eligibility/blocked-course reasons.
   - **Minimizes distinct campus days per week** (e.g., prefers 2-day Sun/Tue or Mon/Wed schedules over 4–5 day schedules) and renders interactive weekly timetable cards with campus-day counts.
4. **Live Advisor Escalation & Advising Archive**:
   - Real-time chat with University Academic Advisors, formal overload/exception requests, post-session rating, and a dedicated **Past Sessions Archive** sub-tab with clickable read-only chat history.

### B. Advisor Journey | رحلة المرشد الأكاديمي
- Unified queue of pending student review requests (e.g., `>18` credit overload approval, probation guidance) and live chat sessions.
- Full access to student standing, GPA verification status, and clickable **read-only chat history** for completed sessions.

### C. Admin Journey | رحلة المسؤول
- **Implicit Bundled HU Guide**: Official Hashemite University Registration Guide is bundled server-side (`backend/app/guides/hu_registration_guide.md`); Admin only uploads Major Catalog (`catalog.csv`) and Semester Timetable (`timetable.csv`) per semester (`First` / `Second` / `Summer`).
- **Live Catalog & Timetable Preview + Inline Editor**: Searchable, RTL-safe (`dir="ltr"` + `unicode-bidi: isolate` for course IDs/times) inline editor to add, edit, or delete courses and sections transactionally.
- **Multi-Agent AI Control Center**: Auto-detects installed local CLI agents (`t3`, `agy`, `codex`, `gemini`, `claude`, `opencode`, `t3-code`, `aider`) with Installed/Not Found badges + resolved paths, Fernet-encrypted API key storage, and live **Fetch Models** (`POST /api/admin/ai-models`) across all providers.

---

## 4. Verification & Proof Points | التحقق والنتائج

- **Automated Backend Suite**: `89 passed, 6 skipped (tesseract tessdata optional), 0 failed` covering rules `R1–R11`, security/OWASP traps, prompt-injection defense, bilingual errors, semester types, campus-day minimization, XOR auth, AI model fetching, and real HU PDF parsing (`~64 ms` on `report.pdf`, automatic `>1600px` phone-photo downscaling before OCR).
- **Real HU Study-Plan Benchmark (`report.pdf`)**: Parsed all **43** taken/in-progress/exempted courses across multi-page 2-column Arabic layout with **0 unknown grades**, **`3.60 == 3.60` GPA (`0.00` delta)**, and **`91 == 91` completed hours (`0` delta)** under `jordan_4_0`.
- **Frontend Quality**: `oxlint` **0 warnings / 0 errors**, `next build` passing cleanly, responsive AR (RTL) & EN (LTR) verified from `320px` to `1280px`, zero native browser `window.confirm`/`alert` dialogs (reusable Tactile Minimalism `ConfirmModal`), strict plan-upload confirmation gate before Schedule Builder chat, detailed bilingual error banners, and hydration-safe root layout.

---

## 5. 5-Minute Live Demo Script | سيناريو العرض المباشر (5 دقائق)

1. **[0:00–0:45] Problem & Architecture**: Show the real HU 2-column Arabic study plan (`خطة الطالب الدراسية`) and explain the Zero-PII + Deterministic `R1–R11` + AI Chatbot design.
2. **[0:45–1:45] Admin Control Panel**: Show Semester creation (`First` / `Second` / `Summer`), Catalog/Timetable Preview & Inline Editor (with clean RTL course IDs), and the AI Settings screen auto-detecting local CLI agents (`t3`, `agy`, `opencode`) + live **Fetch Models**.
3. **[1:45–3:00] Student Study-Plan Upload & Anti-Tampering Verifier**: Register with University ID only (XOR toggle), upload real HU `report.pdf`, show the locally redacted header preview (PII masked), `3.60 / 91h` verified with `0.00` delta under `jordan_4_0`, and eligible/blocked courses.
4. **[3:00–4:15] Multi-Turn AI Schedule Chatbot**: Use a suggestion chip or type in Jordanian Arabic (e.g., *"بدي 15 ساعة وما بدي محاضرات على الثمانية وبفضل أقل أيام دوام"*), show the AI reply + compact minimal-day weekly timetable card, then send a follow-up refinement turn.
5. **[4:15–5:00] Live Advisor Chat & Archive**: Open "Ask an advisor", show real-time advisor reply, submit a rating, and show the completed session moving cleanly into the read-only Advising Archive (both Student & Advisor views).
