    # Ahaia – Chunking Feature Plan (context for Claude Code)

## Project context
Ahaia is an AI study app that helps students learn in a fun way. It will be reviewed by a
Human-Centered Design (HCD) lecturer in ~5 weeks, so every change must be justified from the
student's point of view. Students mostly upload lecture materials as PPT/PPTX, PDF, and Word (DOC/DOCX).

## Current state (from investigation, Oct 2026)
- Chunking is 100% client-side. No backend route, no persistence.
- `handleFileUpload` in `src/app/page.tsx` uses `FileReader.readAsText()` for every file type,
  so PDF/DOC uploads produce garbage text.
- Chunks = one sentence each, via regex `/(?<=[.!?])\s+/`, duplicated in
  `src/app/page.tsx` (`chunksPreview`) and `src/app/store/useReelStore.ts` (`splitContentIntoReels`).
- No titles, no grouping, no ordering logic, no min/max length, no error handling.
- `ReelPlayer.tsx` + `Reel.tsx`: full-screen overlay, auto-advance timer (3–8s), tap zones.
- Like/dislike/comment/share buttons do nothing and don't persist. No progress tracking.
- Backend: Flask + SQLite (`backend/app.py`) with auth, topics, questions, attempts, mastery.
- No LLM is used anywhere. No tests exist.

## Agreed direction
1. **No-LLM foundation first** (always works):
   - Real extraction in the Flask backend: python-pptx (PPTX), PyMuPDF (PDF), python-docx (DOCX).
     Old .ppt/.doc: convert via LibreOffice or ask the student to re-save.
   - Detect scanned PDFs (no text layer) and tell the student clearly. Never show junk silently.
   - Chunk by document structure: one slide = one card; one heading section = one card.
     Merge tiny chunks, split oversized ones at safe sentence boundaries.
   - Each card has a title (slide title / heading), content, and position (topic X, card Y of Z).
2. **LLM layer on top** (free tier: Gemini Flash or Groq): rewrite cards in plain language,
   generate titles when missing, quick-check questions, "explain simpler" on demand.
3. **Fallback:** if the LLM fails or hits limits, show the structured no-LLM cards.
4. **Student control:** autoscroll is optional; manual navigation always available.
5. **Learning actions instead of social buttons:** "Got it", "Confused", "Save for review".
6. **Persistence:** save documents, cards and progress; link cards to existing quiz topics.
7. **Transparency:** tell students when content is sent to an AI service.

## Build order (one step at a time, each done via its own prompt)
1. Player controls: autoscroll toggle, navigation arrows, keyboard control, design polish.
2. Backend extraction (PPTX/PDF/DOCX) + test current version with ~5 students.
3. Structure-based chunking + new card design.
4. Persistence, progress, learning-action buttons.
5. LLM layer with fallback.
6. Retest with students, fixes, before/after evidence for the review.

Only build the step the current prompt asks for. The final HCD review is in ~5 weeks,
and the team is building other features in parallel.

## Working rules for Claude Code
- Keep changes focused on the task in the prompt; don't refactor unrelated code.
- Explain each UX decision in terms of student benefit (HCD).
- After each task, report: files changed, what to test manually, and any open questions.