# Smart Registration Advisor

A **3-tier, bilingual Arabic/English (`RTL`/`LTR`)** Smart Registration Advisor built with **Next.js (App Router, TypeScript, Tailwind CSS)**, **FastAPI (Python)**, and **SQLite (WAL + FTS5 hybrid RAG)** — running **100% locally offline without Ollama or external API keys**.

> **Advisory only:** This system suggests and explains conflict-free schedules grounded verbatim in the university registration guide. It never registers a student automatically (**Article 19**).

---

## Run Locally in 5 Steps (No Docker Needed)

1. **Install backend dependencies**
   ```bash
   pip install -r backend/requirements.txt
   ```
2. **Install frontend dependencies with Node.js 20.9 or later**
   ```bash
   npm ci --prefix frontend
   ```
3. **Configure environment (optional — defaults work out of the box)**
   ```bash
   cp .env.example .env
   ```
4. **Start both servers**
   - **Windows (PowerShell):**
     ```powershell
     .\scripts\start.ps1
     ```
   - **Or manually in two terminals:**
     - Terminal 1 (Backend): `cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload`
     - Terminal 2 (Frontend): `cd frontend && npm run dev`
5. **Open [http://localhost:3000](http://localhost:3000)** (API docs at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)).

---

## Demo Accounts (Explicit Opt-In)

Seeded accounts contain intentionally public demo passwords and are disabled by
default. On a trusted local/demo host only, set `ENABLE_DEMO_ACCOUNTS=true` in
the repository root `.env`, and `NEXT_PUBLIC_ENABLE_DEMO_ACCOUNTS=true` in
`frontend/.env.local`, before starting FastAPI and building or starting Next.js.
Rebuild the frontend after changing its flag. Keep both flags false in production.
Self-registration creates students only. A trusted operator must provision staff
separately. Use a separate database for demos. Disabling the flag blocks demo
logins and subsequent token checks, but leaves existing rows in place and does
not close existing socket connections. Restart the service when changing mode.

| Role | Email | Password | Profile |
|---|---|---|---|
| **Admin** | `admin@northfield.edu` | `Admin123!` | Global KB 2-stage uploads, ratings, PII logs |
| **Advisor** | `advisor@northfield.edu` | `Advisor123!` | 1-on-1 consent-gated chat (strictly **no uploads**) |
| **Student (`s1001`)** | `sara@northfield.edu` | `Student123!` | **GPA 2.87**, **50 hrs** (main dataset) |
| **Student (`s1002`)** | `laith@northfield.edu` | `Student123!` | **GPA 3.45**, **79 hrs** (eligible for 19–21 cr w/ advisor) |
| **Student (`s1003`)** | `jude@northfield.edu` | `Student123!` | **GPA 1.45**, **29 hrs** (**Probation**: max 12 cr, 1 hard) |
| **Student (`report-sample`)** | `reem@northfield.edu` | `Student123!` | **GPA 2.83**, **110 / 132 hrs** (seats + Arabic grades + `تدرس` + `مك`) |

---

## Verify Tests & Benchmarks

```bash
python -m pytest backend/tests -v
```

Covers:
- Official benchmarks: `s1001` (`2.87 / 50`), `s1002` (`3.45 / 79`), `s1003` (`1.45 / 29` probation), `report-sample` (`2.83 / 110`)
- Deterministic **R1–R9** enforcement (1-min overlap precision, seats `0` vs unknown, untimed sections preserved, completed elective buckets blocked, alternate-code course detection)
- Arabic normalization (`الإنذار` ↔ `الانذار`), English guide Q&A, out-of-scope refusal (**Art. 19**)
- **Security traps**: magic-byte PE rejection, swapped catalog/timetable Stage-2 rejection, prompt-injection override ignored, outbound AI PII-stripping leak check, cross-student **`403`**, advisor upload **`403`**, and consent-by-default advisor chat + rating flow.

---

## 4-Minute Live Demo Flow

Use the seeded demo accounts on a trusted network with synthetic data.
The host used in rehearsal was `http://192.168.100.181:3000`. Allow the
frontend origin in `CORS_ORIGINS` and keep port 8000 reachable for chat.

1. **First 90 seconds** — Sign in as Sara. In Build My Schedule, send
   `بدي أسجل 15 ساعة هالفصل، وما بدي محاضرات الساعة 8، والخميس فاضي إذا بتقدر`.
   Compare the requested conditions with Thursday as a preference. Open the timetable.
2. **Next 45 seconds** — Switch to English. Ask the Guide
   `When can I repeat a passed course?` and show the Article 12 quotation.
3. **Next 45 seconds** — Ask `وين موقف الباصات؟ Where is the bus stop?`.
   Show the refusal and referral. The guide does not invent an answer.
4. **Final minute** — Sign in as Reem. In Study Plan, compare Northfield
   (printed and computed 2.83) with Jordan (computed 2.87). The difference
   triggers manual review. Check the grading scale and OCR before drawing
   conclusions. Return to Northfield.

For a separate chat check, use two isolated browser profiles for student
and advisor. Keep both consents off, accept a new session, exchange one
message each way and complete it. Confirm receipt in WebSocket frames
because REST polling can also populate the chat.
