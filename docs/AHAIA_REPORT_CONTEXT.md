# Ahaia: Project Context for Writing the Final Report

> **How to use this file:** attach it to Claude together with your report template or
> your lecturer's requirements, then ask, for example:
> *"Using the attached project context, write the final report for Ahaia following
> this structure: [paste structure]. Ask me for anything marked [FILL IN]."*
>
> Everything below was taken from the project's code, database schema, tests and git
> history on 2026-12-06. The facts are accurate as of that date. Items marked
> **[FILL IN]** are things only the team knows.

---

## 0. Instructions for Claude (when writing the report)

- The project is reviewed by a **Human-Centered Design (HCD)** lecturer. Explain every
  feature and decision **from the student's point of view**: what problem it solves for
  the learner, and why it was designed that way.
- Only describe features listed in this file as working. Section 11 lists the parts
  that are **demo-only or not finished**. Don't present those as working features;
  report them honestly as limitations or future work.
- Ask the team for anything marked [FILL IN] rather than inventing it (names, user
  testing results, numbers from interviews, dates of testing sessions).
- Don't invent evaluation results, percentages, or user quotes.

---

## 1. Project summary

| | |
|---|---|
| **Name** | Ahaia (badge: "AI STEM") |
| **One-line pitch** | Turns a student's own lecture materials into short, swipeable "reel" cards they can study in about 90 seconds, then checks and tracks their understanding. |
| **Tagline on the login page** | "Learn intuitively in 90-second streams." |
| **Target users** | University students (especially first-year STEM) who receive lecture slides and notes as PPT/PPTX, PDF and Word files. |
| **Core idea** | Use the familiar, low-effort format of social-media reels (TikTok/Instagram) for studying. Social buttons (like, share) are replaced with **learning actions** ("Got it", "Confused", "Save for revision"). |
| **Team / course / institution** | [FILL IN] |
| **Lecturer / reviewer** | [FILL IN] (HCD lecturer) |
| **Repository** | Git, main branch `main`, feature branch `ft/chunks`. [FILL IN: GitHub URL if public] |

### Problem statement (as the project defines it)
Students get long lecture decks and documents that are hard to review in short bursts.
Existing study tools either need manual flashcard creation or don't use the student's
own course material. Ahaia takes the material the student already has, splits it
into small, structured cards, explains hard parts in plain language (optionally,
with AI), and asks quick questions to check understanding.

---

## 2. Development timeline (from git history)

| Date | Milestone |
|---|---|
| 2026-09-28 | First commit |
| 2026-09-30 | Register, login and create-quiz features |
| 2026-10-20 | Login and home page redesign |
| 2026-10-24 | Rework of how documents are chunked into cards |
| 2026-10-25 | AI (LLM) layer added; study progress synced to the backend; AI source check added |
| 2026-11-03 | "Explain it simpler" endpoint with an AI-consent flow; light mode added |
| 2026-11-10 | Login page changes |
| 2026-11-18 | Further changes |
| 2026-12-06 | UI polish from lecturer feedback (see section 10) |

### The original plan (from `AHAIA_CHUNKING_PLAN.md`)
The team planned the chunking feature as 6 steps, each justified by student benefit:
1. Player controls: autoscroll toggle, navigation arrows, keyboard control.
2. Real text extraction in the backend (PPTX/PDF/DOCX), then test with ~5 students.
3. Structure-based chunking and a new card design.
4. Saving documents and progress; learning-action buttons.
5. AI (LLM) layer with fallback.
6. Retest with students, fixes, and before/after evidence for the review.

**Starting state documented in the plan (the "before"):**
- Chunking happened only in the browser.
- Every file was read as plain text, so PDF/Word uploads produced garbage.
- Each "card" was a single sentence (split with a regex), with no titles, grouping or ordering.
- Like/dislike/comment/share buttons did nothing and nothing was saved.
- No AI was used, and there were no tests.

**Agreed principles:**
1. A **no-AI foundation first**: the app must always work without AI.
2. AI **on top**, using free tiers.
3. A **fallback** to the structured non-AI cards if the AI fails.
4. **Student control**: autoscroll is optional and manual navigation is always available.
5. **Learning actions instead of social buttons.**
6. **Persistence**: progress is saved.
7. **Transparency**: tell students when their content is sent to an AI service.

[FILL IN: results of the student testing sessions in steps 2 and 6, such as the number
of students, what they said and what changed because of it.]

---

## 3. Technology stack

**Frontend**
- Next.js 15.2 (App Router), React 19, TypeScript 5
- Tailwind CSS 3.4 with a custom theme system: dark and light mode, where every color
  is a CSS variable that switches with `<html data-theme>`
- Zustand 5 for state (the auth token is kept in localStorage)
- Framer Motion 12 for animations; react-icons

**Backend**
- Python with Flask and Flask-CORS
- SQLite database (`backend/quiz_app.db`, created automatically on first run)
- Werkzeug password hashing; itsdangerous signed tokens (valid for 30 days)
- python-pptx, PyMuPDF and python-docx for reading files; LibreOffice (optional) to
  convert old .ppt/.doc files
- `requests` for AI calls (no vendor SDK); python-dotenv for configuration

**AI (optional)**
- Free tiers of **Groq** (default model `openai/gpt-oss-20b` with low reasoning effort;
  fallback chain `openai/gpt-oss-120b` → `allam-2-7b`) or **Google Gemini**
  (`gemini-2.0-flash`)
- Turned on only by setting `LLM_PROVIDER` and `LLM_API_KEY` in `backend/.env`.
  Without them, the app works exactly the same, just without the AI features.

**Testing**
- Backend: **154 pytest tests, all passing** (extraction, chunking, saving documents,
  learner topics, AI provider/service/jobs/routes, quick checks, app routes)
- Frontend: **8 Node tests, all passing** (the progress-sync queue)

---

## 4. System architecture

```
Browser (Next.js / React)
  ├── Pages: /login, /register, / (Overview), /quizzes, /quizzes/create,
  │          /progress (Knowledge Map), /library (My Materials)
  ├── Reel player (full-screen overlay) + Quick-check rounds
  └── Zustand stores: auth, reel/player state, background progress-sync queue
        │  HTTP + JSON, token sent in the "Authorization: Bearer" header
        ▼
Flask backend (single process)
  ├── extraction/   reads PDF, PPTX, DOCX, TXT/MD (+ .ppt/.doc via LibreOffice)
  ├── chunking/     turns the extracted structure into titled cards grouped into topics
  ├── documents_store.py   saves documents, cards, progress and quick-check answers
  ├── learner_topics.py    the topics each learner is "currently pursuing"
  ├── llm/          provider (Groq/Gemini), prompts, background enhancement jobs,
  │                 "explain simpler", source-grounding check
  └── SQLite database
```

### Main data flow: from an uploaded file to studying
1. The student uploads a file (or pastes notes) on the Overview page, in the
   "Micro-Learning Engine / Document Studio" section.
2. The backend checks the file's **real type from its bytes**, not just the
   extension. Maximum upload size is **25 MB**.
3. **Extraction** keeps the document's structure: slide titles, headings, bullets,
   tables and speaker notes.
   - PDF: detects headings by font size and boldness; removes repeated
     headers/footers; detects slide-style PDFs; **detects scanned PDFs with no text
     layer and tells the student clearly** instead of showing junk.
   - .ppt/.doc: converted with LibreOffice if it's installed; otherwise the student
     is asked to re-save the file as .pptx/.docx.
4. **Chunking**: one slide = one card; one heading section = one card. It removes
   noise slides ("Thank you", "Questions?", "Agenda"), merges "(cont.)" slides,
   removes duplicate text from design templates, detects sub-headings, and creates
   a fallback title when a card has none.
5. **Pagination**: a card that's too long is split into continuation parts at safe
   points ("Continues on next card"), based on how much space each block takes.
6. **Saving**: only the **chunked result** is stored, plus a **SHA-256 hash** of the
   original. The original file is never stored (a privacy decision). The hash is used
   to detect when the student uploads the same file again ("You already have this
   material": continue or start fresh).
7. **AI enhancement (optional, needs consent)**: a background thread processes topics
   **one at a time**. Each topic is saved as soon as it's done, so a crash or restart
   loses nothing already finished. Each topic gets plain-language rewrites, up to 3
   key terms, an optional example, and up to 3 quick-check questions.
8. **Study**: the reel player plays the cards, with a quick check after each topic
   and a final check at the end.

---

## 5. Features (what the student can do)

### 5.1 Accounts
- Register with email and password (minimum 6 characters, typed twice); log in.
- Passwords are hashed and tokens expire after 30 days.
- The login page has a "remember me" option and a **walkthrough video**
  (`public/Ahaia.mp4`) with a link to a written step-by-step guide (Trupeer).
- The Overview page can be used without logging in: "You can study now, but you're
  not logged in — log in to save your progress."

### 5.2 Overview dashboard (`/`)
- A "Welcome back" banner with quick actions (e.g. "Start Daily Quiz").
- Three metric cards:
  1. **Understanding level** (%): overall mastery.
  2. **Study frequency and streak**, with a weekly bar chart (see the limitations in section 11).
  3. **Quiz accuracy** (correct/total) and **total study time** (minutes).
- **Courses & Topics Currently Pursuing**: a list the learner controls. They add,
  reorder, pin and pause topics and set a target understanding level. Nothing is
  added automatically: a topic appears only because the learner chose it, or filed
  an upload under it. Removing a topic never deletes history.
- **Micro-Learning Engine**: upload a file or paste notes, preview the outline,
  then "Start Studying from the Beginning".
- **Recent Activity & Answered Questions**: the last 5 quiz answers (✓/✕, question,
  topic, date, seconds spent).

### 5.3 Reel player (the core experience)
- A full-screen card player with a progress bar and "Topic 2: X · 6 cards" screens
  between topics. Each topic has its own consistent color.
- **Navigation:** Next/Previous buttons, swiping or tapping, and the keyboard
  (← →, Space = play/pause, Esc = close). **Autoscroll is optional** and timed to
  reading speed (~200 words per minute).
- **Learning actions on each card** (with keyboard shortcuts):
  - **Got it** (G): marks the card as understood.
  - **Confused** (C): marks it for review ("No problem, we'll bring this back in your review").
  - **Save for revision** (S).
- **Lecturer's notes**: a bottom sheet showing the original text or speaker notes.
- **Explain it simpler** (AI) → **Even simpler** (level 2). Results are cached per card and level.
- Long content continues across cards ("Continued from previous card").
- **Resume where you left off**: the last position is saved for each document.
- End screen: "Review session complete" with "Quick checks: X of Y correct".

### 5.4 Quick checks (inside the player)
- After each topic: up to 3 multiple-choice questions written by the AI from that topic.
- **Graded on the server**: the browser doesn't receive the correct answer before the
  student answers, so students can't cheat by inspecting the page.
- Wrong answer: "Not quite. Have another go?"
- **Review mode**: questions the student missed are asked again.
- **Final check**: at the end of the material, across all topics, missed questions
  first (only when 2 or more topics have questions).
- **Report a question** ("What's wrong with this question?"): the question is hidden
  and the AI writes a replacement in the background.

### 5.5 Quizzes (`/quizzes`, `/quizzes/create`)
- Choose a topic and answer multiple-choice questions one at a time. Instant feedback
  shows whether the answer is correct, with an explanation. "Quiz Completed!" at the end.
- Time spent on each question is recorded.
- **Create Quiz**: add questions with a topic, 4 options, the correct answer,
  explanations, a lecture reference and an image (upload or URL).
- Demo questions come from `backend/seed_data.json` (topics such as Neural Networks &
  Latent Space, Quantum Tensor Systems, Spatial Manifolds & Topology, Cognitive Computing).

### 5.6 Knowledge Map (`/progress`)
- "See what you know and what to practice next."
- Each topic shows a status: **Not started → Learning → Improving → Mastered**, with a
  color bar (red → amber → green).
- **How mastery is calculated** (`compute_mastery` in `backend/app.py`):
  - Evidence comes from Quizzes-page answers **and** quick-check answers in uploaded
    materials (when the material is filed under a topic).
  - Only the **last 10 answers** count, and **recent answers count more**: each older
    answer is weighted 0.8× the one after it (exponential decay).
  - Status: **Mastered** = score ≥ 80% *and* at least 5 answers;
    **Improving** = score ≥ 50%; **Learning** = below 50%.
  - Topics are sorted weakest first, so the student sees what to practise next.

### 5.7 My Materials (`/library`)
- All uploaded documents, grouped by topic: open, rename, delete, or reset progress.
- AI simplification can be turned on or off here.

### 5.8 Appearance and accessibility
- **Dark and light mode** with a toggle in the header. The choice is remembered and
  applied before the page first renders, so the wrong theme never flashes. In the light
  theme, accent colors are adjusted so text stays readable.
- Keyboard shortcuts across the player; `aria-label`s on icon buttons; visible focus
  rings; screen-reader text for links that open a new tab.
- Responsive layout for mobile and desktop.

---

## 6. AI design and responsible-AI measures (important for HCD)

1. **Optional and consent-based.** The first time, the student is asked "Simplify
   your notes with AI?". The answer (`accepted`/`declined`) is saved in
   `user_settings` and can be changed at any time in My Materials. A logged-out user's
   choice lasts only for that browser session. If the student declines, they still
   get the full non-AI experience (original text and lecturer's notes).
2. **Transparency.** The student is told before any content is sent to an AI service.
3. **Grounded in the student's material.** The prompts (all in `backend/llm/prompts.py`)
   tell the model to use **only** information from the source card, write in the same
   language, choose key terms that literally appear in the card, return `null`
   instead of inventing an example, and reply with JSON only.
4. **Automatic source check** (`backend/llm/service.py`). This needs no extra AI call:
   at least **50%** of the explanation's content words must appear in the source card
   (allowing for word forms like "doubles"/"doubling"). Definitions in brackets are
   ignored, because those are meant to use new words. This catches the worst case: a
   confident explanation about the wrong card or invented material. It can't catch a
   subtly wrong fact; say so honestly in the report.
5. **Question quality filters.** Vague questions ("why is X important") are rejected,
   and students can report bad questions, which triggers a replacement.
6. **Reliability.** If the AI fails or hits rate limits, the student sees the
   structured non-AI cards. Each topic is retried 3 times, 20 seconds apart. The app
   switches to fallback models if a model is retired or rate-limited.
7. **Cost and rate limits.** Free tiers only. Topics are processed one at a time (a
   queue of one) to stay under free-tier limits. `reasoning_effort="low"` cut token use
   about 3× in testing, which was the reason the per-minute limit ran out after only
   about 3 calls.
8. **Privacy.**
   - The original uploaded file is never stored (only its hash).
   - The API key stays on the server and is never sent to the browser.
   - Only the text of a card or topic is sent to the AI.

---

## 7. Database (SQLite) summary

| Table | Purpose |
|---|---|
| `users` | email, password hash, created date |
| `topics` | shared topic catalogue |
| `user_topics` | each learner's pursued topics: state (active/paused/completed), pinned, position, target mastery, target date |
| `questions`, `options` | quiz bank (options carry `is_correct` and `explanation`; questions can have an image and a lecture reference) |
| `attempts` | each Quizzes-page answer (correct?, time spent, date) |
| `documents` | uploaded materials (title, source type, layout, content hash, card count, topic, last studied) |
| `document_cards` | chunked topics and cards stored as JSON, plus AI enhancements, quick checks and cached "explain simpler" results |
| `card_progress` | per learner, per card: status (`got_it`/`confused`) and saved flag |
| `document_position` | where each learner stopped in each document (resume) |
| `quiz_answers` | latest quick-check answer per question |
| `quick_check_attempts` | every quick-check answer, with context (`topic`/`review`/`final`) |
| `quick_check_flags` | questions reported by learners, with the reason |
| `user_settings` | AI consent |
| `user_stats` | older per-question statistics table |

**Design decision:** cards are stored as **one JSON blob per document**, not split into
separate tables. The player always loads a whole document at once and never queries
individual cards. Progress, which does need per-row queries, is stored in real tables.

---

## 8. API overview (Flask)

- **Auth:** `POST /auth/register`, `POST /auth/login`, `GET /auth/me`
- **Learning model:** `GET /knowledge-map`; `GET/POST /me/topics`,
  `PUT /me/topics/order`, `PATCH/DELETE /me/topics/<id>`
- **Quiz bank:** `GET/POST /topics`, `GET/POST /questions`, `GET /quiz/random`,
  `POST /attempts`, `GET /attempts/me`, `GET /stats`, `GET /search`
- **Documents:** `POST /api/documents/extract`, `POST /api/documents/chunk`,
  `GET/POST /api/documents`, `GET/PATCH/DELETE /api/documents/<id>`,
  `POST …/reset`, `PATCH …/progress`, `PATCH …/position`, `PATCH …/quiz-answers`,
  `POST …/quick-checks/flag`
- **AI:** `GET /api/ai/status`, `GET/PATCH /api/me/settings` (consent),
  `POST /api/documents/<id>/enhance`, `GET …/enhancement-status`,
  `POST …/cards/<group_id>/explain-simpler`, `POST /api/ai/explain-simpler`
  (for unsaved cards)

---

## 9. Design decisions in HCD terms (student benefit)

| Decision | Student benefit |
|---|---|
| Reels format, 90-second sessions | Studying feels as low-effort as scrolling and fits short gaps in the day |
| Uses the student's **own** lecture files | No manual flashcard writing; content matches their exam |
| Structure-based cards with titles (slide/heading = card) | Cards follow the lecture's logic and don't break mid-idea like single sentences did |
| Clear message for scanned PDFs | No silent garbage; the student knows what to do |
| Learning actions instead of likes | Each tap means something for learning and drives review |
| "Confused" cards come back in review | Struggling is normal, and the app helps instead of judging |
| Optional autoscroll + manual and keyboard navigation | The student controls the pace; accessibility |
| Explain simpler → Even simpler | Help on demand, at the student's level, without leaving the card |
| Lecturer's notes always available | The original source is one tap away, which builds trust in AI text |
| AI consent and the non-AI fallback | Respects privacy and choice; the app never depends on AI |
| Server-side grading of quick checks | Honest self-assessment |
| Report-a-question | Students can correct the AI, and bad questions get replaced |
| Recency-weighted mastery | Recent improvement shows quickly; old mistakes don't follow the student forever |
| Topics chosen by the learner | The dashboard shows what *they* are studying, not a fixed curriculum |
| Instant UI updates + background progress sync | Tapping "Got it" never waits for the network. A warning appears only if syncing keeps failing |
| Dark/light mode, no theme flash | Comfort in different lighting; polish |
| Duplicate-upload detection | No accidental duplicates; the student can continue where they left off |

---

## 10. Changes made after lecturer feedback (December 2026)

[FILL IN: who gave each comment and when, if you want to cite them.]
- **Navbar enlarged.** Height went from 64 to 80px, with a bigger logo and name and
  larger links, so it balances the "Welcome back" banner. The navbar now **stays fixed
  at the top while scrolling** on the home page (a CSS `overflow` bug had stopped it
  sticking). The redundant "Document Studio" tab was removed so navigation is the same
  on every page.
- **Theme toggle redesigned.** The button now has the **opposite color of the current
  theme** (light in dark mode, dark in light mode), so it stands out as a control
  (lecturer's comment).
- **Login and register branding enlarged.** The logo and "Ahaia" name are bigger.
- **Real walkthrough video on the login page.** It replaced a fake animated "player".
  There's also a "Read the step-by-step guide" link that opens a written Trupeer guide
  in a new tab.

---

## 11. Known limitations and honest notes (don't present these as features)

- **Streak is hard-coded:** "Day 4" / "4-Day Active Streak" in the header and dashboard
  is fixed text, not calculated.
- **The weekly bar chart has a fake baseline:** days with no activity show placeholder
  values (3 for Mon/Tue, 1 for other days) to look nicer. It's not real data for those days.
- **Social login (Google/GitHub/Apple) isn't real:** the buttons only fill in demo
  credentials ("OAuth simulated").
- **"Forgot password" isn't real:** it shows a confirmation, but no email is sent.
- **The "Recent Activity" list shows only Quizzes-page answers,** not quick-check answers.
- **Quiz bank content is demo data** (seeded science topics), not real course content.
- **AI job status is kept only in memory:** a server restart resets an "in progress"
  status, but finished topics are kept.
- **Single Flask process, SQLite, open CORS, and a public `/stats` endpoint:** fine for
  a prototype, not production-ready.
- **The source check can't catch subtly wrong facts,** only off-topic or invented content.
- **Old .ppt/.doc files need LibreOffice installed;** otherwise the student must re-save them.
- **Scanned PDFs (images only) aren't processed** because there's no text recognition;
  the student is told clearly.
- **The walkthrough video is about 39 MB:** heavy on slow connections. It should be compressed.

### Possible future work
- Real streaks and activity charts calculated from study data
- Real OAuth and password reset by email
- Text recognition (OCR) for scanned PDFs
- Spaced-repetition scheduling built on the "Confused" and mastery data
- Showing quick-check answers in the activity feed
- Production deployment: Postgres, a task queue, stricter CORS
- A larger user study [FILL IN]

---

## 12. How to run (for the report's appendix)

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # all values may stay blank
python seed.py                    # demo quiz content + demo accounts
python app.py                     # http://localhost:5000

# Frontend (project root)
npm install
npm run dev                       # http://localhost:3000

# Tests
cd backend && python -m pytest    # 154 tests
npm test                          # 8 tests (project root)
```
Optional AI: set `LLM_PROVIDER` (`groq` or `gemini`) and `LLM_API_KEY` in `backend/.env`.

---

## 13. Information the team must add [FILL IN]
- Team members and their roles
- Course name, lecturer, institution, submission date
- User research: interviews or surveys before building (number of students and key findings)
- Usability testing in steps 2 and 6: participants, tasks, observations, quotes, and changes made
- Personas or user journeys, if created
- Screenshots to include (suggested: login with the video, Overview dashboard, upload
  and outline preview, reel card with the action buttons, Explain simpler sheet, quick
  check, Knowledge Map, My Materials, light vs dark mode)
- Deployment URL, if any
