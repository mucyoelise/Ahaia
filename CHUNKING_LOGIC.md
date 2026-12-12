# How Ahaia turns a document into cards

Written 2026-12-12 from the code on branch `ft/chunks`, and updated the same day for stable ids and merged cards.

## Read this first: three versions of the logic

| | `bbcf9fa`, "old" | `29565b3` | Working tree, "current" (not committed yet) |
|---|---|---|---|
| "CONT..." slides | Own card, titled "CONT..." | Merged into the previous card | Same |
| Simplified text | Squeezed into the original's parts, so it repeats | Paginated on its own | Same |
| Saved documents | Shown as stored | Re-packed on every read | Same |
| Card ids | From position | From position | **From content** (section 8) |
| Small neighbouring cards | Separate | Separate | **Shown as one card** (section 4) |

Line numbers refer to the **current** working tree unless marked "old". Documents saved earlier keep their old ids until `backend/scripts/migrate_card_ids.py --apply` is run.

Terms used below:

- **Group** (`group_id`): one logical card. Progress is stored per group.
- **Section**: one group shown on a merged card, together with one or two neighbours.
- **Part**: one screen of a group. The code and the API call each part a "card", so "card" is ambiguous.
- **Weight**: the size unit used for "how full is this card" (section 4).

---

## 1. The pipeline, step by step

| # | Step | File and function | Input → output | Called from |
|---|---|---|---|---|
| 1 | Upload / paste | `src/app/page.tsx:343` `handleFileUpload`, `:382` `handleGenerateFromText` | File or text → `POST /api/documents/chunk` | Dashboard UI |
| 2 | Chunk route | `backend/app.py:760` `chunk_document_route` | File or `{"text"}` → topics JSON plus `content_hash` | Step 1 |
| 3 | Extract | `backend/extraction/service.py:10` `extract_document` | Bytes → `{title, source_type, layout, blocks, warnings}` | Step 2 |
| 3b | Pasted notes | `backend/chunking/service.py:45` `chunk_pasted_text` | Text, parsed as Markdown → same shape as step 3 | Step 2 |
| 4 | Chunk | `backend/chunking/service.py:13` `chunk_extracted` | Blocks → topics and cards | Steps 2, 3b |
| 4a | Slides | `backend/chunking/slides.py:13` `chunk_slides` | Blocks → raw topics | Step 4, if `layout == "slides"` |
| 4b | Documents | `backend/chunking/documents.py:5` `chunk_document_blocks` | Blocks → raw topics | Step 4, otherwise |
| 5 | Clean, paginate, number | `backend/chunking/service.py:62` `_finalize_topics` | Raw topics → cards with ids and parts | Step 4 |
| 6 | Show at once | `src/app/store/useReelStore.ts:701` `loadFreshChunk` | Chunk response → playback list | `page.tsx:300` `saveChunkResult` |
| 7 | Save (logged in only) | `backend/app.py:845` `save_document` → `backend/documents_store.py:247` `create_document` | Topics sent back by the browser → database rows | `saveChunkResult` |
| 8 | AI simplification (with consent) | `backend/llm/jobs.py` `_run_job` → `backend/llm/service.py` `enhance_topic` | Stored topics → simplified text per group, plus quick checks | `POST .../enhance`, triggered at `page.tsx:140` |
| 9 | Read back and re-pack | `backend/documents_store.py:280` `get_document_detail` → `backend/chunking/packing.py:32` `pack_topics` | Stored rows → `cards` and `simplified_cards` | `GET /api/documents/<id>`, save, duplicate upload |
| 9b | Plan merged cards | `backend/chunking/merging.py:16` `merge_plan` | Packed topic → `card_merges`, lists of groups to show together | Steps 2 and 9 |
| 10 | Build the sequence | `src/app/store/useReelStore.ts:249` `buildPlaybackItems` | Topics → flat list: intro, cards, quick check | Every store update |
| 11 | Render | `src/app/components/reels/ReelPlayer.tsx:34`, `Reel.tsx:28` | Playback list → screen | `page.tsx` |

Extractors used by step 3: `pptx_extractor.py`, `pdf_extractor.py`, `docx_extractor.py`, `text_extractor.py`, and `legacy.py` (`.ppt`/`.doc`, needs LibreOffice).

Two consequences:

- The original file is never stored, only its SHA-256 hash and the chunked result. **A saved document cannot be re-chunked without uploading it again.**
- Uploading a saved file again moves its saved cards onto the new chunking and keeps the progress (section 8).
- A fresh upload is played from step 5's output. It does not go through `pack_topics` until it is reopened or AI polling refreshes it.

---

## 2. Data shapes

**Extracted blocks** (PPTX example):

```json
{"title": "Operating Systems", "source_type": "pptx", "layout": "slides", "warnings": [],
 "blocks": [
  {"type": "slide_title", "text": "Process states", "location": {"slide": 5}},
  {"type": "list_item", "level": 0, "text": "Ready: waiting", "location": {"slide": 5}},
  {"type": "table", "rows": [["State", "Meaning"]], "location": {"slide": 5}},
  {"type": "notes", "text": "Ask the class", "location": {"slide": 5}}]}
```

Documents use `heading` (with `level`), `paragraph`, `list_item` and `table`, with `location.page`.

**Raw topic**, between chunking and finalizing:

```json
{"title": "Processes", "cards": [
  {"title": "Process states", "title_source": "slide_title", "content": [],
   "notes": "Ask the class", "location": {"slide": 5}}]}
```

**Final topic and card**. One entry per part; this is what `topics_json` stores:

```json
{"id": "t-4e1f0a92b7c3", "title": "Processes", "order": 2, "cards": [
  {"id": "c-90591fab7c0d-p2", "topic_id": "t-4e1f0a92b7c3", "group_id": "c-90591fab7c0d",
   "title": "Process control block", "title_source": "slide_title", "order": 3,
   "part_number": 2, "total_parts": 3,
   "content": [{"type": "list_item", "level": 0, "text": "..."}],
   "source": {"slide": 7}, "word_count": 24, "estimated_read_seconds": 7}]}
```

**What `GET /api/documents/<id>` adds**:

```json
{"cards": [{"...": "as above", "status": "got_it", "saved": false, "enhanced": null}],
 "simplified_cards": [{"id": "c-90591fab7c0d-s1", "group_id": "c-90591fab7c0d",
   "enhanced": {"title": "...", "content": [], "key_terms": [], "example": null,
                "part_number": 1, "total_parts": 1}}],
 "quick_check": [{"index": 0, "question": "...", "options": [], "group_id": "c-90591fab7c0d"}],
 "card_merges": {"cards": [], "simplified_cards": [["c-90591fab7c0d", "c-1ce4b8d6f131"]]}}
```

**Where each field lives**

| You asked for | Field |
|---|---|
| Title | `title` (and `enhanced.title`) |
| Body | **No body field.** `content`, a list of typed blocks |
| Bullets | `content[]` with `type: "list_item"` and `level` |
| Speaker notes | `content[]` with `type: "notes"`, on the group's **last part** only |
| "Part 1 of 3" | `part_number`, `total_parts` |
| "Continued from..." / "Continues on..." | **Not stored.** Worked out in `Reel.tsx:60-61` |
| Topic id | `topic_id` on the card, `id` on the topic |
| Group id / card id | `group_id` / `id` |

**Database** (`documents_store.py:45-202`)

| Table | Holds |
|---|---|
| `documents` | `id, user_id, title, source_type, layout, content_hash, card_count, created_at, last_studied_at, topic_id` |
| `document_cards` | One row per document: `topics_json, warnings_json, enhancement_json, quick_checks_json, explain_simpler_json, question_state_json` |
| `card_progress` | `user_id, document_id, group_id, status, saved` |
| `document_position` | `last_card_index, last_anchor_json` |
| `quiz_answers`, `quick_check_attempts` | Answers keyed by `topic_id` + `question_index` |

Name clash: `documents.topic_id` is the learner's **course** topic (an integer). The card's `topic_id` is a **section** inside the document (`"t-..."`).

---

## 3. What a "topic" is, and what a "card" is

### Slides (`slides.py:136-152`)

A topic starts at a **title-only slide**: a title, no body text and no notes.

```python
if title and not content and not notes:
    raw_items.append({"kind": "section_header", "title": title.strip()})
```

Cards before the first such slide go into a topic named after the document. PowerPoint's own sections are not read, and no topic detection is based on meaning.

### Documents and notes (`documents.py:5-24`)

- Highest heading level present = topic. Second level = card.
- Deeper headings become plain paragraph lines.
- Only one heading level: every heading is a topic, and its card title comes from the first 8 words of the text.
- No headings: the whole file is one topic with one group, split into parts.
- A section lighter than 25 weight is folded **forward** into the next one (`_merge_undersized`, `:101`).

### Why the Software Engineering PPTX shows "Topic 1 of 1" with 33 cards

This is saved document 14. The old code chunked it.

- **One topic:** no title-only slide was found, so everything went under the document title, "SOFTWARE ENGINEERING".
- **33 cards:** that counts **parts**. They come from 25 groups; 4 of those groups were split, adding 8 parts.
- 8 of the 25 groups are bare "CONT" slides, which the old code did not merge.

| Same stored document | Cards shown |
|---|---|
| Old display | 33 |
| Current display, original text | 27 (17 groups) |
| Current display, simplified text | 14 (17 groups, two merged cards) |

It is still one topic in the current version.

### Is one slide always one card? No.

| Case | Result |
|---|---|
| First slide that has text | Always dropped; used for the document title only |
| Noise title ("Agenda", "Thank you") | Dropped |
| Title only | Becomes a topic, not a card |
| No extractable text (picture slide) | Dropped without a warning |
| Continuation, or same title on the next slide | Merged into the previous card |
| Too long | Split into parts |
| Title + notes, no body | Card with only a title and a notes button |
| Same body text as the card before it | Dropped |
| Topic with no cards | Dropped |

---

## 4. Card capacity and pagination

"Full" is an **estimated weight** based on word count plus a cost per block type. Characters, lines and real pixel height are not used (`blocks.py:37`).

| Block | Weight |
|---|---|
| Paragraph | words |
| List item | words + 4 |
| Subheading | words + 6 |
| Table | words + 3 per row |
| Notes | 0 |

| Constant | Value | Where | Meaning |
|---|---|---|---|
| `TARGET_MAX_WEIGHT` | 80 | `blocks.py:6` | A full card |
| `TARGET_MIN_WEIGHT` | 25 | `blocks.py:7` | Merge threshold, documents only |
| `_OVERFLOW_TOLERANCE` | 1.1 | `pagination.py:15` | Up to 88 stays on one card |
| `_TINY_PART_RATIO` | 0.25 | `pagination.py:13` | Parts under 20 are merged or topped up |
| `_SHORT_LINE_WEIGHT` | 16 | `pagination.py:19` | A lone short line never stands alone |
| `_SUBHEADING_BREAK_RATIO` | 0.85 | `pagination.py:22` | At 68+, a subheading starts a new part |
| `_LEAD_IN_MAX_WORDS` | 25 | `pagination.py:27` | Max length of a "see the figure below" line |

### Merging small neighbours (`merging.py`, after pagination)

Each topic is walked in order. Neighbouring cards share one screen when **all** of these hold:

| Rule | Where |
|---|---|
| Each card weighs less than 32 (40% of 80) | `LIGHT_CARD_RATIO` |
| The total, **including each title counted as a subheading**, is 80 or less | `titled_weight` |
| At most 3 cards | `MAX_SECTIONS` |
| Same topic, direct neighbours, order unchanged | `_plan` |
| No card that is split into parts | `total_parts == 1` |
| No card whose original content has a table | `with_table` |

- The server sends only a **plan** (`card_merges`). Stored cards stay separate, so these rules can change without touching saved data.
- `cards` and `simplified_cards` are planned separately, because their sizes differ. Switching between simplified and original can therefore change how cards are combined.
- The player builds the merged card in `src/app/store/mergedCards.ts`.

### How the split point is chosen (`paginate_card`, `pagination.py:36`)

1. Build units that stay together: a bullet with its sub-bullets, a subheading with the next block.
2. Break up single blocks over 80: text at sentence ends, tables by row with the header repeated.
3. Attach lead-in lines ending in ":" to what follows, and figure references to what comes before.
4. If the total is 88 or less, stop: one part.
5. Otherwise fill each part in order until the next unit would pass 80:

```python
if current and current_weight + unit_weight > max_weight:
    should_break = True
elif current and starts_with_subheading and current_weight >= max_weight * _SUBHEADING_BREAK_RATIO:
    should_break = True
```

6. Merge or rebalance tiny parts (`_fix_tiny_parts`, `:245`).

Limits: one very long sentence, or a bullet with many sub-bullets, is never split and can exceed 80. The fill is first-come, so a half-empty part can sit in the middle (section 9, card 4).

The old version aimed for **equal** parts instead of full ones, which produced more half-empty cards.

In the browser there is a safety net: if the content overflows, `Reel.tsx:149-168` shrinks the font, then allows scrolling. It never re-paginates.

---

## 5. Continuations and noise slides

### Current detection (`backend/chunking/continuation.py:13-24`)

```python
_MARKER = r"(?:continued|contd|cont|con['’]t)\s*(?:\.{1,3}|…)?\.?"
_BARE_RE = re.compile(rf"^[\s(\[\-–—:.]*{_MARKER}[\s)\].…\-–—]*$", re.IGNORECASE)
_SUFFIX_RE = re.compile(
    rf"(?:\s*[(\[]\s*|\s*[\-–—:,]\s*|\s+){_MARKER}\s*[)\]]?[\s.…]*$",
    re.IGNORECASE,
)
```

Merging happens in `slides.py:90` (slides), `documents.py:59` (headings) and `packing.py:145` (saved documents on read).

- Bare marker: always joins the card right before it.
- "Topic (cont.)": joins if the base title matches the previous card.
- Same plain title: joins only if the slides are consecutive.

### Why "CONT..." was not caught

Old code (`slides.py:10` at `bbcf9fa`):

```python
_CONT_SUFFIX_RE = re.compile(r"\s*\((cont\.?|continued)\)\s*$", re.IGNORECASE)
```

1. It **requires parentheses**, so "CONT...", "Cont.." and "CONT…" never match.
2. Even a bare "(cont.)" became an empty title, which did not equal the previous title, so it was not merged either.

| Title | Old | Current |
|---|---|---|
| `CONT...`, `Cont..`, `CONT…`, `Contd.` | missed | caught |
| `Topic (cont.)`, `Topic (continued)` | caught | caught |
| `Topic cont...`, `Topic - continued` | missed | caught |
| `CONT'D`, `Topic (cont. 2)`, `Topic cont 2` | missed | **still missed** |
| `Course Content` | left alone | left alone |

"CONT..." on a slide **without body text** is also still missed (section 10, item 2).

### Noise slides (`slides.py:6`)

```python
r"^(thank you!?|thanks!?|questions\??|any questions\??|q\s*&\s*a|agenda|outline|"
r"table of contents|contents)$"
```

The whole title must match. The slide is removed with everything on it.

- Not caught: "Thank you for listening", "Thank you.", "Thank you!!", "Agenda:", "Course outline", "COURSE CONTENT", "References".
- Documents and pasted notes have no such title filter.

### Are short slides merged with the previous one?

On screen, yes: light neighbours are shown as one card (section 4). In storage, no: a 6-weight slide stays its own card, with its own id. Documents also fold small sections **forward** when chunking.

---

## 6. AI simplification and cards

### Where the simplified text is stored

**Per group**, in `document_cards.enhancement_json`, keyed by `group_id`:

```json
{"card-group-26": {"title": "CONT…", "explanation": "If software processes were not...",
  "key_terms": [], "example": null, "parts": [[{"type": "paragraph", "text": "..."}]], "total_parts": 1}}
```

The AI gets one request per topic for the simplified text (questions can need more, see section 11). All parts of a group are joined first (`llm/service.py:162`), and it returns one `explanation` per group.

### Pagination happens both before and after

1. The **original** is paginated first, at upload.
2. The AI rewrites the **whole group**.
3. The **simplified** text is paginated separately (`llm/service.py:350`, and again on read at `packing.py:51`).

So the two versions can have different part counts.

### The bug: three parts, one paragraph

This is the **old** code. I replayed it on document 14's `card-group-26`, the "CONT…" slide 25.

1. The bare "CONT…" title was not recognised, so the slide became its own group.
2. Its original text was too long for one card: **3 parts**.
3. The AI wrote one shorter explanation: **1 part**.
4. On read, the old `get_document_detail` looped over the 3 original parts and looked up a simplified part for each (old `documents_store.py:312`):

```python
part_index = min(card["part_number"], enhanced["total_parts"]) - 1
...
"content": enhanced["parts"][part_index],
```

| Original part | Calculation | Simplified part shown |
|---|---|---|
| 1 of 3 | min(1, 1) − 1 | 0 |
| 2 of 3 | min(2, 1) − 1 | 0 |
| 3 of 3 | min(3, 1) − 1 | 0 |

5. The old player showed `enhanced.content` but took "Part X of Y" from the **original** card (old `Reel.tsx:357-359`). Result: "Part 1/2/3 of 3" above the same paragraph.
6. The title stayed "CONT…" because `llm/service.py:347` keeps slide titles unless they contain "(continued)" or "(part".

**Root cause:** the simplified text was attached to the original's part slots, instead of having its own list of cards.

### Current behaviour

`pack_topics` builds a separate `simplified_cards` list, and the player switches lists. On document 14, groups 25 and 26 now merge into "NEED OF SOFTWARE ENGINEERING": 3 original parts, **1** simplified card.

Cards merged only because they are small keep one explanation **per section**, each stored under that section's own id.

One limit remains: the AI still works on the **stored, unmerged** groups. A merged card's simplified text is two separately written explanations placed one after the other.

---

## 7. How the player renders a card

- **Component:** `Reel.tsx:28` renders one item. `ReelPlayer.tsx:538` mounts all items, but only the active one draws anything.
- **Which list:** `displayTopics` (`mergedCards.ts:75`) uses `simplified_cards` when simplified mode is on and the list exists; otherwise `cards`. It then applies the merge plan.
- **Which text:** `Reel.tsx:54-57`:

```tsx
const enhanced = card?.enhanced || null;
const showSimplified = simplifiedMode && (!!enhanced || !!card?.sections?.some((section) => section.enhanced));
const displayTitle = showSimplified && enhanced ? enhanced.title : card?.title;
const displayContent = showSimplified && enhanced ? enhanced.content : card?.content || [];
```

Simplified mode is on by default (`useReelStore.ts:692`) and is not remembered after a reload.

### Merged cards

A merged card has `sections`, each with its own `group_id`, title, source, text, original text and AI text.

| Part of the player | On a merged card |
|---|---|
| Text | Each title as a subheading, with its text, key terms and example; space between sections |
| Got it / Confused / Save | Set for **every** section id |
| Shown mark | Confused if any section is; Got it only if all are; Saved if any is |
| Lecturer's notes | Always available; lists each section's original text and speaker notes |
| Explain it simpler | One request and one cached answer per section, shown under its title |
| Resume, "review this card" | Opens the merged card that contains the group |

### Labels

| Label | Source |
|---|---|
| "Part X of Y" | `part_number`, `total_parts` (`Reel.tsx:334`) |
| "Continued from previous card" | `part_number > 1` (`Reel.tsx:60`, `:320`) |
| "Continues on next card" | `part_number < total_parts` (`Reel.tsx:61`, `:486`) |
| "Topic X of Y · Card X of Y" | Position in the topic, **counting parts** (`ReelPlayer.tsx:428`) |
| Topic intro "N cards" | `topic.cards.length`, also parts (`Reel.tsx:240`) |

The dashboard outline and the finish screen count cards as displayed. My Materials counts **groups** instead (`documents_store.py:432`), so its card total can differ from the player's.

---

## 8. Ids, progress and resume

### Ids come from the content (`backend/chunking/ids.py`)

| Id | Made from |
|---|---|
| `t-<12 hex>` | Normalised topic title |
| `c-<12 hex>` | Normalised card title + first 200 characters of the original text |
| `c-...-p2`, `c-...-s1` | Parent id + original / simplified part number |

- **The file's hash and the slide number are not used.** Inserting one slide changes both, so every later id would change.
- Ids are unique within one document. Identical cards get `-2`, `-3`, in order; inserting an identical copy before another one can swap those two.
- Titles made up by the code are left out of the hash, unless there is no other text.
- Editing a title, or the first 200 characters, gives a new id.

### What is linked to what

| Feature | Key |
|---|---|
| Got it / Confused / Save | `group_id`; marking one part marks them all |
| Simplified text | `group_id` |
| "Explain it simpler" cache | `group_id` + level |
| Quick checks | Topic id; each question also points to a `group_id` |
| Quiz answers | Topic id + question index |
| Resume position | `group_id` + `part_number`, then nearest part, then flat index (`useReelStore.ts:476`) |

### Moving a saved document to new cards (`backend/rechunk.py`)

`replace_cards` runs in one transaction, when:

- a saved file is uploaded again and its chunking differs, or
- `backend/scripts/migrate_card_ids.py` moves old position ids to content ids. It is a **dry run** unless `--apply` is given, and it makes a backup first.

Cards are matched by content. Marks, AI text, cached explanations, quick checks, answers and the resume position follow the matched card. Everything else is **dropped and counted in the log**, never attached to another card. Answers to dropped questions still count towards understanding.

Two things are dropped even though the card matches: cached explanations of "CONT..." cards that are now one card (they described only half of it), and AI text when only some of the joined cards had it.

"Start fresh" still replaces the cards and wipes progress, AI text, quick checks and the answers to them.

---

## 9. A real example

There is no PPTX in the project. I used two sources:

- **A:** a 20-slide sample deck run through the full current pipeline, then deleted.
- **B:** the real Software Engineering deck, from its saved cards.

"Full" is weight ÷ 80, the code's own measure.

### A. Sample deck, full pipeline (first 15 of 16 cards)

| # | Topic | Title | Part | Chars | Full |
|---|---|---|---|---|---|
| 1 | Operating Systems | What is an operating system? | 1/1 | 102 | 44% |
| 2 | Processes | Process states | 1/1 | 265 | 94% |
| 3 | Processes | Process control block | 1/3 | 449 | 95% |
| 4 | Processes | Process control block | 2/3 | 149 | 35% |
| 5 | Processes | Process control block | 3/3 | 479 | 95% |
| 6 | Processes | Context switch | 1/1 | 38 | 20% |
| 7 | Memory | Paging | 1/1 | 136 | 48% |
| 8 | Memory | Virtual memory | 1/3 | 473 | 95% |
| 9 | Memory | Virtual memory | 2/3 | 476 | 95% |
| 10 | Memory | Virtual memory | 3/3 | 159 | 35% |
| 11 | Memory | Short | 1/1 | 9 | 8% |
| 12 | Memory | Page replacement | 1/1 | 115 | 40% |
| 13 | Files | File systems | 1/1 | 131 | 51% |
| 14 | Files | Access control | 1/1 | 59 | 30% |
| 15 | Files | Journaling | 1/2 | 473 | 95% |

- Card 2 includes a merged "CONT..." slide.
- Cards 3-5 merge "Process control block" and its "(cont.)" slide.
- Card 4 is a 35% part between two full ones.
- Cards 6 and 11 are short, but each stands between heavier cards, so they are not combined.

### B. Software Engineering deck, current display, original text (first 15 of 27)

All are in the topic "SOFTWARE ENGINEERING".

| # | Title | Part | Chars | Full |
|---|---|---|---|---|
| 1 | ASSESSMENTS | 1/1 | 199 | 80% |
| 2 | COURSE CONTENT | 1/1 | 280 | 100% |
| 3 | OBJECTIVES | 1/1 | 207 | 65% |
| 4 | OVERVIEW | 1/2 | 422 | 89% |
| 5 | OVERVIEW | 2/2 | 453 | 91% |
| 6 | DEFINITION | 1/1 | 260 | 55% |
| 7 | SOFTWARE EVOLUTION | 1/3 | 302 | 57% |
| 8 | SOFTWARE EVOLUTION | 2/3 | 466 | 98% |
| 9 | SOFTWARE EVOLUTION | 3/3 | 364 | 74% |
| 10 | SOFTWARE EVOLUTION LAWS | 1/3 | 391 | 85% |
| 11 | SOFTWARE EVOLUTION LAWS | 2/3 | 247 | 54% |
| 12 | SOFTWARE EVOLUTION LAWS | 3/3 | 252 | 54% |
| 13 | E-TYPE SOFTWARE EVOLUTION | 1/4 | 336 | 82% |
| 14 | E-TYPE SOFTWARE EVOLUTION | 2/4 | 416 | 95% |
| 15 | E-TYPE SOFTWARE EVOLUTION | 3/4 | 452 | 92% |

No original-text cards are merged in this deck: only two weigh 32 or less, and one of them weighs exactly 32.

The simplified versions are much emptier: 10 of the 17 are under 50% full. Five of them now share two screens, giving **14 cards**:

| Merged card | Sections |
|---|---|
| 10 of 14 | SOFTWARE DEVELOPMENT PARADIGM, SOFTWARE DESIGN PARADIGM, PROGRAMMING PARADIGM |
| 12 of 14 | CHARACTERISTICS OF GOOD SOFTWARE, OPERATIONAL |

---

## 10. Problems noticed

Items 1-4 and 9 were reproduced by running the code. The others come from reading it.

1. **Slide-style PDFs always fail.** Landscape PDFs with little text get `layout: "slides"`, but their blocks carry `location.page` and `slides.py:62` looks for `location.slide`. Every block is skipped and the upload ends in `no_learning_content`.
2. **A "CONT..." slide with only a picture becomes a topic called "CONT...".** The title-only check (`slides.py:29`) runs before continuation detection.
3. **Short untitled content can become an empty card.** If the text is 8 words or fewer, it is used as the title and then removed from the body as a duplicate (`service.py:75-81`).
4. **The duplicate safety net ignores titles.** Two consecutive cards with the same body but different titles lose the second one, notes included (`packing.py:65`).
5. **Fixed: incomplete AI topics were redone in full.** Now only the cards without AI text are sent, and existing quick checks are kept (`llm/jobs.py`).
6. **"Start fresh" keeps old "Explain it simpler" text**, because `reset_progress` does not clear `explain_simpler_json`. With content ids this is mostly harmless: the text can only return on a card with the same title and opening text.
7. **Capacity ignores the title, key terms and example.** On simplified cards these take extra space, and they are repeated on **every** part (`packing.py:257-265`).
8. **The notes button disappears in simplified mode**, except on merged cards. `enhanced.content` has no notes block (`packing.py:260`); notes are then reachable only through "Confused" or the explain sheet.
9. **PPTX text is lost or noisy.** Text inside grouped shapes is skipped without a warning (`pptx_extractor.py:44-53`). Footers such as "page 002" become bullets, because `is_noise_block` is used only for documents.
10. **Two different merge rules.** Upload merges repeated titles only on consecutive slides (`slides.py:133`); display merges them without that check (`packing.py:142`). The same document can show fewer cards after it is reopened.

---

## 11. How quizzes are prepared

There are two kinds of questions: **written by the AI** from an uploaded document, and **hand-made** on the Create Quiz page. There is no demo content.

### When

With AI consent and a provider configured, questions are written when a document is filed under a topic, when it is opened in the player, and for all filed documents when the learner turns AI simplification on. Without either, nothing is sent and no AI questions exist.

### How many (`backend/llm/questions.py`)

One per 4 cards, rounded up, at least 4 and at most 15. A document with more sections than that gets one per section, still at most 15. So 6 cards → 4, 17 cards in one section → 5, 17 cards in 7 sections → 7, 40 cards → 10. The questions are shared out over the sections by size.

### Steps (`backend/llm/jobs.py`)

1. **Write.** The AI writes questions from the card text only.
2. **Filter** (`llm/service.py`). Dropped: wrong format, other options not confirmed wrong, vague questions, "Card 3" references. After the first request, only cards whose simplified text was accepted are used.
3. **Check.** A second AI request gets the source card text, the question and shuffled options, without the marked answer. The question is kept only if both answers agree.
4. **Top up.** If questions are missing, the AI is asked again, at most 2 more times. If there are still fewer than 4, My Materials says the material doesn't have enough content.

`question_state_json` remembers that all attempts were made, so reopening a document doesn't repeat them. If the AI couldn't be reached, the next job tries again.

### Where they are stored

`document_cards.quick_checks_json` is the source. `quiz_bank.sync_document` copies it to `questions`/`options`, with `document_id`, `section_id`, `question_index` and `group_id` (the source card), under the document's topic. The player shows the first, the Quizzes page the second. Questions are matched by text, so nothing is duplicated.

| Event | Questions | Answers given on the Quizzes page |
|---|---|---|
| Document moved to another topic | Move along | Move along |
| Document unfiled | Only in the player | Kept, not counted in the Knowledge Map |
| Document deleted, or "Start fresh" | Removed | Removed |
| Question reported | Hidden, replacement written | Removed |
| Cards re-chunked | Kept if their card still exists | Kept |

### What a learner gets (`backend/quiz_bank.py`, `question_filter`)

Only questions under topics they are **actively pursuing**, not paused or completed ones. Questions from an upload are only shown to its owner. Hand-made ones are shared by everyone pursuing the topic. The server enforces this in `/quiz/random`, `/quiz/topics`, `/questions` and `/search`. Answers from both places count in the Knowledge Map.
