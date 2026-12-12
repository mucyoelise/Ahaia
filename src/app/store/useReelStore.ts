import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import { useAuthStore } from './useAuthStore';
import { CardSection, cardGroupIds, displayTopics } from './mergedCards';
import { createProgressSyncQueue, SendResult, SyncPayload } from './progressSync';

// Mirrors the backend's /api/documents/chunk and /api/documents/:id responses
// (backend/chunking, backend/documents_store.py). There is exactly one chunking
// implementation and one persistence implementation — the Flask backend — so
// nothing here re-derives content or progress; this file only models the shape
// and drives the player.

export interface CardContentBlock {
  type: 'paragraph' | 'list_item' | 'table' | 'notes' | 'subheading';
  text?: string;
  level?: number;
  rows?: string[][];
}

export type CardStatus = 'got_it' | 'confused' | null;

export interface ExplainTarget {
  groupId: string;
  title: string;
}

export interface ExplainLevel {
  level: 1 | 2;
  groupId: string;
  simple_explanation: string;
  analogy: string | null;
  main_idea: string;
}

// Why the explain sheet is asking before it sends anything to the AI:
// never asked yet, chose "original text only" earlier, or logged out (no account
// to remember a choice on — consent then lasts for this browser session).
export type ExplainConsentPrompt = 'never_asked' | 'declined' | 'logged_out';

export interface ExplainSheetState {
  open: boolean;
  // What to explain: one card, or each section of a merged card.
  targets: ExplainTarget[];
  loading: boolean;
  error: string | null;
  levels: ExplainLevel[];
  consentPrompt: ExplainConsentPrompt | null;
  // "Not now" on a card with no lecturer's notes — show a gentle next step instead.
  notNow: boolean;
}

const CLOSED_EXPLAIN_SHEET: ExplainSheetState = {
  open: false,
  targets: [],
  loading: false,
  error: null,
  levels: [],
  consentPrompt: null,
  notNow: false,
};

const SESSION_AI_CONSENT_KEY = 'ahaia-ai-session-consent';

function readSessionAiConsent(): boolean {
  if (typeof window === 'undefined') return false;
  try {
    return window.sessionStorage.getItem(SESSION_AI_CONSENT_KEY) === 'accepted';
  } catch {
    return false;
  }
}

export interface KeyTerm {
  term: string;
  definition: string;
}

// The AI-simplified version of one logical card (group_id), already re-paginated
// server-side — `content`/`part_number`/`total_parts` here describe the SAME part
// slot as the original card they're attached to, just with simplified text.
export interface EnhancedCard {
  title: string;
  content: CardContentBlock[];
  key_terms: KeyTerm[];
  example: string | null;
  part_number: number;
  total_parts: number;
}

export interface StudyCard {
  id: string;
  topic_id: string;
  title: string;
  order: number;
  content: CardContentBlock[];
  source: { slide?: number; page?: number };
  word_count: number;
  estimated_read_seconds: number;
  title_source: 'slide_title' | 'heading' | 'generated_fallback';
  part_number: number;
  total_parts: number;
  group_id: string;
  status: CardStatus;
  saved: boolean;
  enhanced?: EnhancedCard | null;
  // Only on a card made of several small ones (built for display, see mergedCards.ts).
  sections?: CardSection[];
}

// What the browser gets before answering: no correct answer, no explanation.
// `index` is the question's stored position; it never shifts when another
// question in the topic is reported and removed.
export interface QuickCheckQuestion {
  index: number;
  question: string;
  options: string[];
  group_id: string | null;
}

// Returned by the server once the learner has answered.
export interface QuizResult {
  selected_index: number;
  correct: boolean;
  correct_index: number;
  explanation: string;
}

// Latest answer per question: {topic_id: {question index: result}}.
export type QuizResults = Record<string, Record<string, QuizResult>>;

// Where a quick-check question is being answered.
export type QuizContext = 'topic' | 'review' | 'final';

// Anchor id for the Final check at the end of a material (it isn't one topic).
export const FINAL_CHECK_ID = '__final__';
// The Final check asks at most this many questions, missed ones first.
export const FINAL_CHECK_MAX_QUESTIONS = 10;

export interface Topic {
  id: string;
  title: string;
  order: number;
  cards: StudyCard[];
  // The same content packed from the AI-simplified text (server-side, same card
  // capacity as `cards`), or null when nothing in the topic has been simplified.
  // Simplified mode plays these; the lecturer's original plays `cards`.
  simplified_cards?: StudyCard[] | null;
  // Small neighbouring cards to show as one, as lists of group ids, for each of the
  // two card lists above.
  card_merges?: { cards: string[][]; simplified_cards: string[][] };
  quick_check?: QuickCheckQuestion[] | null;
}

export interface DocumentWarning {
  code: string;
  message: string;
}

export interface ChunkedDocumentMeta {
  title: string;
  source_type: string;
  layout: string;
}

export interface ChunkResponse {
  document: ChunkedDocumentMeta;
  warnings: DocumentWarning[];
  topics: Topic[];
  content_hash: string;
}

export interface SavedDocumentDetail {
  id: number;
  title: string;
  source_type: string;
  layout: string;
  created_at: string;
  last_studied_at: string | null;
  card_count: number;
  topic_id?: number | null;
  topic_name?: string | null;
  topics: Topic[];
  warnings: DocumentWarning[];
  last_card_index: number;
  last_position: PositionAnchor | null;
  quiz_results: QuizResults;
}

// The playable sequence is topics and cards flattened together, with a short
// "Topic 2: X · 6 cards" interstitial inserted before each topic's first card.
// Keeping this as one flat list (rather than nested topic/card indices) is what
// makes "Card 3 of 8" position math and next/prev navigation simple.
export type PlaybackItem =
  | { kind: 'topic_intro'; id: string; topic: Topic; topicIndex: number; totalTopics: number }
  | {
      kind: 'card';
      id: string;
      card: StudyCard;
      topic: Topic;
      topicIndex: number;
      totalTopics: number;
      cardIndexInTopic: number;
      totalCardsInTopic: number;
    }
  // mode 'topic': after that topic's cards. 'review': missed questions again in Review.
  // 'final': once at the end of the material, across all topics (topic = the last one).
  | { kind: 'quiz_check'; id: string; mode: QuizContext; topic: Topic; topicIndex: number; totalTopics: number };

export const TOPIC_INTRO_SECONDS = 4;

// Fixed pixel heights for the player's top/bottom zones, shared by Reel.tsx and
// ReelPlayer.tsx so the scrollable card-content area always has the exact right
// top/bottom offset and never slides under the header, action-button row, or
// bottom zone (Finish button / continuation hint).
export const HEADER_ZONE_HEIGHT = 96;
export const BOTTOM_ACTIONS_HEIGHT = 64;
export const BOTTOM_ZONE_HEIGHT = 72;

// A small, fixed palette so each topic gets a consistent (not random) color —
// random-per-card styling was the exact thing step 1 removed for readability.
export const TOPIC_COLOR_CLASSES = [
  { text: 'text-sky-300', bg: 'bg-sky-500/15', border: 'border-sky-500/30' },
  { text: 'text-violet-300', bg: 'bg-violet-500/15', border: 'border-violet-500/30' },
  { text: 'text-amber-300', bg: 'bg-amber-500/15', border: 'border-amber-500/30' },
  { text: 'text-emerald-300', bg: 'bg-emerald-500/15', border: 'border-emerald-500/30' },
  { text: 'text-rose-300', bg: 'bg-rose-500/15', border: 'border-rose-500/30' },
  { text: 'text-cyan-300', bg: 'bg-cyan-500/15', border: 'border-cyan-500/30' },
];

export function topicColor(topicIndex: number) {
  return TOPIC_COLOR_CLASSES[topicIndex % TOPIC_COLOR_CLASSES.length];
}

// Simplified mode as currently set; builders default to it so every rebuild shows
// the card list that matches what the learner has chosen to see.
function currentSimplifiedMode(): boolean {
  return useReelStore.getState().simplifiedMode;
}

// Applies a change to every card of a topic, in both packings.
function mapTopicCards(topic: Topic, fn: (card: StudyCard) => StudyCard): Topic {
  return {
    ...topic,
    cards: topic.cards.map(fn),
    simplified_cards: topic.simplified_cards ? topic.simplified_cards.map(fn) : topic.simplified_cards,
  };
}

function buildPlaybackItems(allTopics: Topic[], simplified: boolean = currentSimplifiedMode()): PlaybackItem[] {
  const topics = displayTopics(allTopics, simplified);
  const items: PlaybackItem[] = [];
  topics.forEach((topic, topicIndex) => {
    items.push({ kind: 'topic_intro', id: `intro-${topic.id}`, topic, topicIndex, totalTopics: topics.length });
    topic.cards.forEach((card, cardIndexInTopic) => {
      items.push({
        kind: 'card',
        id: card.id,
        card,
        topic,
        topicIndex,
        totalTopics: topics.length,
        cardIndexInTopic,
        totalCardsInTopic: topic.cards.length,
      });
    });
    if (topic.quick_check && topic.quick_check.length > 0) {
      items.push({ kind: 'quiz_check', id: `quiz-${topic.id}`, mode: 'topic', topic, topicIndex, totalTopics: topics.length });
    }
  });
  // Final check: asks again the questions from the whole material, missed ones
  // first. Only when 2+ topics have questions; with one, it would just repeat the
  // quick check the learner finished a moment ago.
  if (topics.filter((t) => (t.quick_check?.length ?? 0) > 0).length >= 2) {
    const last = topics.length - 1;
    items.push({ kind: 'quiz_check', id: 'quiz-final', mode: 'final', topic: topics[last], topicIndex: last, totalTopics: topics.length });
  }
  return items;
}

// Topics with at least one quick-check question whose latest answer is wrong.
export function topicsWithMissedQuestions(topics: Topic[], quizResults: QuizResults): string[] {
  return topics
    .filter((topic) =>
      (topic.quick_check || []).some((q) => quizResults[topic.id]?.[String(q.index)]?.correct === false)
    )
    .map((topic) => topic.id);
}

// Review mode (no topic intros): every part of every logical card (group_id) that
// is marked Confused or Saved, in document order, and after each topic's cards its
// missed quick-check questions again. `missedQuizTopics` is fixed when Review
// starts, so answering one correctly doesn't pull the screen out from under them.
function buildReviewItems(
  allTopics: Topic[],
  missedQuizTopics: string[] = [],
  simplified: boolean = currentSimplifiedMode()
): PlaybackItem[] {
  const topics = displayTopics(allTopics, simplified);
  const qualifyingGroups = new Set<string>();
  topics.forEach((topic) => {
    topic.cards.forEach((card) => {
      if (card.status === 'confused' || card.saved) qualifyingGroups.add(card.group_id);
    });
  });

  const items: PlaybackItem[] = [];
  topics.forEach((topic, topicIndex) => {
    topic.cards.forEach((card, cardIndexInTopic) => {
      if (!qualifyingGroups.has(card.group_id)) return;
      items.push({
        kind: 'card',
        id: card.id,
        card,
        topic,
        topicIndex,
        totalTopics: topics.length,
        cardIndexInTopic,
        totalCardsInTopic: topic.cards.length,
      });
    });
    if (missedQuizTopics.includes(topic.id) && (topic.quick_check?.length ?? 0) > 0) {
      items.push({ kind: 'quiz_check', id: `review-quiz-${topic.id}`, mode: 'review', topic, topicIndex, totalTopics: topics.length });
    }
  });
  return items;
}

function withEmptyProgress(topics: Topic[]): Topic[] {
  return topics.map((topic) =>
    mapTopicCards(topic, (card) => ({
      ...card,
      status: card.status ?? null,
      saved: card.saved ?? false,
    }))
  );
}

// Pass displayTopics() to count cards the way the learner sees them.
export function countLogicalCards(topics: Topic[], predicate: (card: StudyCard) => boolean): number {
  const seen = new Set<string>();
  topics.forEach((topic) =>
    topic.cards.forEach((card) => {
      if (predicate(card)) seen.add(card.group_id);
    })
  );
  return seen.size;
}

// --- Background sync of study actions (card marks + quiz answers) ----------
// Got it / Confused / Save → PATCH .../progress, quick-check answers →
// PATCH .../quiz-answers. Both go through one retrying queue (progressSync.ts).

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';
const SYNC_REQUEST_TIMEOUT_MS = 10000;

async function sendSyncPayload(documentId: number, payload: SyncPayload): Promise<SendResult> {
  const token = useAuthStore.getState().token;
  if (!token) return 'drop'; // logged out since the change — nowhere to save it

  const [path, body] =
    payload.kind === 'card'
      ? ['progress', { group_id: payload.groupId, status: payload.status, saved: payload.saved }]
      : [
          'quiz-answers',
          { topic_id: payload.topicId, question_index: payload.questionIndex, selected_index: payload.selectedIndex },
        ];

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), SYNC_REQUEST_TIMEOUT_MS);
  try {
    const response = await fetch(`${API_URL}/api/documents/${documentId}/${path}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
    if (response.ok) return 'ok';
    if (response.status >= 500 || response.status === 408 || response.status === 429) return 'retry';
    console.warn(`Saving ${path} for document ${documentId} was rejected (${response.status}); not retrying.`);
    return 'drop';
  } catch {
    return 'retry';
  } finally {
    clearTimeout(timer);
  }
}

const progressQueue = createProgressSyncQueue({
  send: sendSyncPayload,
  onFailingChange: (failing) => useReelStore.setState({ progressSyncFailing: failing }),
});

// Cards marked before the document has a server id (the save request right after
// upload is still in flight) — sent from attachSavedDocumentId once it arrives.
const unsavedChangedGroups = new Set<string>();

function snapshotForGroup(topics: Topic[], groupId: string) {
  for (const topic of topics) {
    const card = topic.cards.find((c) => c.group_id === groupId);
    if (card) return { status: card.status, saved: card.saved };
  }
  return null;
}

function localProgressByGroup(topics: Topic[]) {
  const result = new Map<string, { status: CardStatus; saved: boolean }>();
  topics.forEach((topic) =>
    topic.cards.forEach((card) => result.set(card.group_id, { status: card.status, saved: card.saved }))
  );
  return result;
}

function pendingCardProgress(documentId: number) {
  const result = new Map<string, { status: CardStatus; saved: boolean }>();
  progressQueue.pendingFor(documentId).forEach((payload) => {
    if (payload.kind === 'card') result.set(payload.groupId, { status: payload.status, saved: payload.saved });
  });
  return result;
}

function overlayProgress(topics: Topic[], progress: Map<string, { status: CardStatus; saved: boolean }>): Topic[] {
  if (progress.size === 0) return topics;
  return topics.map((topic) =>
    mapTopicCards(topic, (card) => {
      const local = progress.get(card.group_id);
      return local ? { ...card, status: local.status, saved: local.saved } : card;
    })
  );
}

function queueProgressSync(documentId: number | null, topics: Topic[], groupId: string) {
  const snapshot = snapshotForGroup(topics, groupId);
  if (!snapshot) return;
  if (documentId) {
    progressQueue.enqueue(documentId, { kind: 'card', groupId, ...snapshot });
  } else {
    unsavedChangedGroups.add(groupId);
  }
}

// Waits (up to timeoutMs) for queued changes to reach the server — used before
// reading progress back (My Materials counts, reopening a document) so a student
// who taps "Got it" and immediately leaves doesn't see a stale count.
export function flushPendingSync(timeoutMs = 3000): Promise<void> {
  return Promise.race([progressQueue.flush(), new Promise<void>((resolve) => setTimeout(resolve, timeoutMs))]);
}

// Before "Reset my progress" resets a document on the server: drop its unsent
// changes and let any request already in flight finish first, so neither can land
// after the reset and quietly re-mark a card the student just cleared.
export async function discardPendingSync(documentId: number): Promise<void> {
  progressQueue.discard(documentId);
  lastSavedPositionKey = null;
  await flushPendingSync();
}

// --- Reading position -------------------------------------------------------
// Saved by identity (which card part / topic intro / quick check), with the flat
// index only as a fallback: AI quick-check items get inserted between topics after
// enhancement finishes, which shifts every later index by one per topic.

export type PositionAnchor =
  | { kind: 'card'; group_id: string; part_number: number }
  | { kind: 'topic_intro' | 'quiz_check'; topic_id: string };

function anchorTopicId(item: Exclude<PlaybackItem, { kind: 'card' }>) {
  return item.kind === 'quiz_check' && item.mode === 'final' ? FINAL_CHECK_ID : item.topic.id;
}

function positionAnchor(item: PlaybackItem | undefined): PositionAnchor | null {
  if (!item) return null;
  if (item.kind === 'card') return { kind: 'card', group_id: item.card.group_id, part_number: item.card.part_number };
  return { kind: item.kind, topic_id: anchorTopicId(item) };
}

function resolvePositionIndex(items: PlaybackItem[], anchor: PositionAnchor | null | undefined, fallbackIndex: number) {
  if (anchor) {
    const index = items.findIndex((item) =>
      anchor.kind === 'card'
        ? item.kind === 'card' && cardGroupIds(item.card).includes(anchor.group_id) && item.card.part_number === anchor.part_number
        : item.kind !== 'card' && item.kind === anchor.kind && anchorTopicId(item) === anchor.topic_id
    );
    if (index >= 0) return index;
    if (anchor.kind === 'card') {
      // Packing changed (simplified vs original, or re-packed document): the same
      // logical card, at the nearest part that still exists.
      const parts = items
        .map((item, i) => ({ item, i }))
        .filter(({ item }) => item.kind === 'card' && cardGroupIds(item.card).includes(anchor.group_id));
      if (parts.length > 0) return parts[Math.min(anchor.part_number, parts.length) - 1].i;
    }
  }
  return Math.min(Math.max(0, fallbackIndex), Math.max(0, items.length - 1));
}

function withSimplifiedMode(state: ReelStore, simplifiedMode: boolean) {
  if (state.topics.length === 0) return { simplifiedMode };
  const playbackItems = buildPlaybackItems(state.topics, simplifiedMode);
  const reviewPlaybackItems = state.reviewMode
    ? buildReviewItems(state.topics, state.reviewQuizTopics, simplifiedMode)
    : state.reviewPlaybackItems;
  const activeItems = state.reviewMode ? state.reviewPlaybackItems : state.playbackItems;
  const anchor = positionAnchor(activeItems[state.currentIndex]);
  const currentIndex = resolvePositionIndex(
    state.reviewMode ? reviewPlaybackItems : playbackItems,
    anchor,
    state.currentIndex
  );
  return { simplifiedMode, playbackItems, reviewPlaybackItems, currentIndex };
}

// Last position actually sent, so closing the player right after the debounced
// save (or pagehide right after close) doesn't send the same thing twice.
let lastSavedPositionKey: string | null = null;

// Saves where the student is in the document. `keepalive` lets the request finish
// even while the page is being hidden or unloaded (tab closed, phone locked).
// Review mode and the "finished" screen never overwrite the real reading position.
export function saveReadingPosition(options: { keepalive?: boolean } = {}) {
  const { documentId, reviewMode, finished, isPlayerOpen, currentIndex, playbackItems } = useReelStore.getState();
  const token = useAuthStore.getState().token;
  if (!documentId || !token || reviewMode || finished || !isPlayerOpen) return;

  const anchor = positionAnchor(playbackItems[currentIndex]);
  const key = `${documentId}:${currentIndex}:${JSON.stringify(anchor)}`;
  if (key === lastSavedPositionKey) return;
  lastSavedPositionKey = key;

  fetch(`${API_URL}/api/documents/${documentId}/position`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ last_card_index: currentIndex, position: anchor }),
    keepalive: !!options.keepalive,
  })
    .then((response) => {
      if (!response.ok && lastSavedPositionKey === key) lastSavedPositionKey = null;
    })
    .catch(() => {
      // A convenience resume point — not worth a warning. Clearing the key lets the
      // next navigation or close try again.
      if (lastSavedPositionKey === key) lastSavedPositionKey = null;
    });
}

interface ReelStore {
  inputContent: string;
  documentMeta: ChunkedDocumentMeta | null;
  documentId: number | null;
  contentHash: string | null;
  topics: Topic[];
  playbackItems: PlaybackItem[];
  warnings: DocumentWarning[];
  welcomeBackMessage: string | null;

  reviewMode: boolean;
  reviewPlaybackItems: PlaybackItem[];

  currentIndex: number;
  isPlaying: boolean;
  finished: boolean;
  autoscroll: boolean;
  hasSeenNavHint: boolean;
  isPlayerOpen: boolean;
  notesSheetOpen: boolean;

  // Step 5: LLM layer
  aiAvailable: boolean;
  aiConsent: 'accepted' | 'declined' | null;
  // False until /api/me/settings has answered — `aiConsent: null` alone can't tell
  // "never asked" apart from "not loaded yet".
  aiConsentLoaded: boolean;
  // Logged-out students' "yes" for this browser session only (sessionStorage).
  sessionAiConsent: boolean;
  simplifiedMode: boolean;
  enhancementStatus: { status: string; total_topics: number; completed_topics: number };
  quizResults: QuizResults;
  // Topics whose missed questions are part of the current Review session.
  reviewQuizTopics: string[];
  explainSheet: ExplainSheetState;

  // True once a Got it / Confused / Save change has failed to reach the server
  // twice in a row; cleared as soon as a background retry succeeds.
  progressSyncFailing: boolean;

  // Actions
  setInputContent: (content: string) => void;
  loadFreshChunk: (response: ChunkResponse) => void;
  attachSavedDocumentId: (id: number) => void;
  loadSavedDocument: (detail: SavedDocumentDetail, startIndex?: number) => void;
  dismissWelcomeBack: () => void;
  clearChunkedDocument: () => void;
  startPlayer: (startIndex?: number) => void;
  startFromTopic: (topicId: string) => void;
  closePlayer: () => void;
  nextItem: () => void;
  prevItem: () => void;
  togglePlayback: () => void;
  restart: () => void;
  finish: () => void;
  setAutoscroll: (value: boolean) => void;
  toggleAutoscroll: () => void;
  markNavHintSeen: () => void;
  openNotesSheet: () => void;
  closeNotesSheet: () => void;
  // All sections of a merged card are marked together, each under its own id.
  setCardStatus: (groupIds: string[], status: CardStatus) => void;
  setCardSaved: (groupIds: string[], saved: boolean) => void;
  enterReviewMode: () => void;
  exitReviewMode: () => void;
  activeItems: () => PlaybackItem[];

  setAiAvailable: (available: boolean) => void;
  setAiConsent: (consent: 'accepted' | 'declined' | null) => void;
  clearAiConsent: () => void;
  grantSessionAiConsent: () => void;
  setSimplifiedMode: (value: boolean) => void;
  toggleSimplifiedMode: () => void;
  setEnhancementStatus: (status: { status: string; total_topics: number; completed_topics: number }) => void;
  mergeEnhancedTopics: (topics: Topic[]) => void;
  // Sends the answer to be checked by the server (it alone has the correct answer)
  // and returns the result, or null if it couldn't be checked (offline, etc.).
  submitQuizAnswer: (topicId: string, questionIndex: number, selectedIndex: number, context: QuizContext) => Promise<QuizResult | null>;
  // Reports a question as wrong or confusing; it disappears from this material.
  reportQuizQuestion: (topicId: string, questionIndex: number, reason: string | null) => Promise<boolean>;
  jumpToCardByGroupId: (groupId: string) => void;

  openExplainSheet: (targets: ExplainTarget[]) => void;
  closeExplainSheet: () => void;
  setExplainSheetLoading: (loading: boolean) => void;
  setExplainSheetError: (error: string | null) => void;
  addExplainLevel: (level: ExplainLevel) => void;
  setExplainConsentPrompt: (prompt: ExplainConsentPrompt | null) => void;
  setExplainNotNow: () => void;
}

// localStorage can throw (private browsing, disabled storage, blocked cookies) — a
// preference toggle should never crash the player because of it.
const safeStorage = {
  getItem: (name: string): string | null => {
    if (typeof window === 'undefined') return null;
    try {
      return window.localStorage.getItem(name);
    } catch {
      return null;
    }
  },
  setItem: (name: string, value: string) => {
    if (typeof window === 'undefined') return;
    try {
      window.localStorage.setItem(name, value);
    } catch {
      // storage unavailable — preference just won't persist this session
    }
  },
  removeItem: (name: string) => {
    if (typeof window === 'undefined') return;
    try {
      window.localStorage.removeItem(name);
    } catch {
      // ignore
    }
  },
};

export const useReelStore = create<ReelStore>()(
  persist(
    (set, get) => ({
      inputContent: '',
      documentMeta: null,
      documentId: null,
      contentHash: null,
      topics: [],
      playbackItems: [],
      warnings: [],
      welcomeBackMessage: null,

      reviewMode: false,
      reviewPlaybackItems: [],

      currentIndex: 0,
      isPlaying: false,
      finished: false,
      autoscroll: false, // students read at their own pace by default; auto-advance is opt-in
      hasSeenNavHint: false,
      isPlayerOpen: false,
      notesSheetOpen: false,

      aiAvailable: false,
      aiConsent: null,
      aiConsentLoaded: false,
      sessionAiConsent: readSessionAiConsent(),
      simplifiedMode: true, // "By default, show the simplified version" once it exists
      enhancementStatus: { status: 'not_started', total_topics: 0, completed_topics: 0 },
      quizResults: {},
      reviewQuizTopics: [],
      explainSheet: CLOSED_EXPLAIN_SHEET,
      progressSyncFailing: false,

      setInputContent: (content) => set({ inputContent: content }),

      loadFreshChunk: (response) => {
        unsavedChangedGroups.clear();
        const topics = withEmptyProgress(response.topics);
        set({
          documentMeta: response.document,
          documentId: null,
          contentHash: response.content_hash,
          topics,
          playbackItems: buildPlaybackItems(topics),
          warnings: response.warnings || [],
          welcomeBackMessage: null,
          currentIndex: 0,
          finished: false,
          isPlaying: false,
          notesSheetOpen: false,
          reviewMode: false,
          explainSheet: CLOSED_EXPLAIN_SHEET,
          enhancementStatus: { status: 'not_started', total_topics: 0, completed_topics: 0 },
          quizResults: {},
        });
      },

      // Anything the student marked while the save request was still in flight is
      // sent now that there's a document to attach it to.
      attachSavedDocumentId: (id) => {
        set({ documentId: id });
        const { topics } = get();
        unsavedChangedGroups.forEach((groupId) => {
          const snapshot = snapshotForGroup(topics, groupId);
          if (snapshot) progressQueue.enqueue(id, { kind: 'card', groupId, ...snapshot });
        });
        unsavedChangedGroups.clear();
      },

      // Statuses come from the server (detail.topics), except for changes still
      // waiting to be sent — those overlay it, so a reload mid-retry never shows
      // the older server value.
      loadSavedDocument: (detail, startIndex) => {
        unsavedChangedGroups.clear();
        const topics = overlayProgress(withEmptyProgress(detail.topics), pendingCardProgress(detail.id));
        const playbackItems = buildPlaybackItems(topics);
        const resumeIndex =
          startIndex !== undefined
            ? resolvePositionIndex(playbackItems, null, startIndex)
            : resolvePositionIndex(playbackItems, detail.last_position, detail.last_card_index ?? 0);
        lastSavedPositionKey = null;
        const resumeItem = playbackItems[resumeIndex];
        const welcomeBackMessage =
          resumeIndex > 0 && resumeItem
            ? resumeItem.kind === 'card'
              ? `Welcome back, continuing from Topic ${resumeItem.topicIndex + 1} · Card ${resumeItem.cardIndexInTopic + 1}`
              : `Welcome back, continuing from Topic ${resumeItem.topicIndex + 1}`
            : null;

        set({
          documentMeta: { title: detail.title, source_type: detail.source_type, layout: detail.layout },
          documentId: detail.id,
          contentHash: null,
          topics,
          playbackItems,
          warnings: detail.warnings || [],
          welcomeBackMessage,
          currentIndex: resumeIndex,
          finished: false,
          isPlaying: false,
          notesSheetOpen: false,
          reviewMode: false,
          explainSheet: CLOSED_EXPLAIN_SHEET,
          enhancementStatus: { status: 'not_started', total_topics: 0, completed_topics: 0 },
          quizResults: detail.quiz_results || {},
        });
      },

      dismissWelcomeBack: () => set({ welcomeBackMessage: null }),

      clearChunkedDocument: () => {
        unsavedChangedGroups.clear();
        set({
          documentMeta: null,
          documentId: null,
          contentHash: null,
          topics: [],
          playbackItems: [],
          warnings: [],
          welcomeBackMessage: null,
          currentIndex: 0,
          finished: false,
          isPlayerOpen: false,
          notesSheetOpen: false,
          reviewMode: false,
          explainSheet: CLOSED_EXPLAIN_SHEET,
          reviewPlaybackItems: [],
          enhancementStatus: { status: 'not_started', total_topics: 0, completed_topics: 0 },
          quizResults: {},
        });
      },

      startPlayer: (startIndex = 0) => {
        const { autoscroll, playbackItems } = get();
        const clamped = Math.min(Math.max(0, startIndex), Math.max(0, playbackItems.length - 1));
        set({ currentIndex: clamped, isPlayerOpen: true, finished: false, isPlaying: autoscroll, notesSheetOpen: false, explainSheet: CLOSED_EXPLAIN_SHEET });
      },

      startFromTopic: (topicId) => {
        const { playbackItems, startPlayer } = get();
        const index = playbackItems.findIndex((item) => item.kind === 'topic_intro' && item.topic.id === topicId);
        startPlayer(index >= 0 ? index : 0);
      },

      // Position is saved right here, before reviewMode/isPlayerOpen are reset — not
      // left to the player's 1.5s debounce, which closing would cancel.
      closePlayer: () => {
        saveReadingPosition();
        set({ isPlayerOpen: false, isPlaying: false, notesSheetOpen: false, reviewMode: false, explainSheet: CLOSED_EXPLAIN_SHEET });
      },

      activeItems: () => {
        const { reviewMode, reviewPlaybackItems, playbackItems } = get();
        return reviewMode ? reviewPlaybackItems : playbackItems;
      },

      // Bounded, like prevItem — stops at the last item instead of wrapping. Reaching
      // the actual end is a deliberate action (see `finish`), not an accidental
      // side effect of tapping "next" one too many times.
      nextItem: () => {
        const { currentIndex, autoscroll, activeItems } = get();
        const items = activeItems();
        if (currentIndex < items.length - 1) {
          set({ currentIndex: currentIndex + 1, isPlaying: autoscroll, notesSheetOpen: false, explainSheet: CLOSED_EXPLAIN_SHEET });
        }
      },

      prevItem: () => {
        const { currentIndex, autoscroll } = get();
        if (currentIndex > 0) {
          set({ currentIndex: currentIndex - 1, isPlaying: autoscroll, notesSheetOpen: false, explainSheet: CLOSED_EXPLAIN_SHEET });
        }
      },

      // Only meaningful while autoscroll is on — with it off there is no timer to pause.
      togglePlayback: () => {
        if (!get().autoscroll) return;
        set((state) => ({ isPlaying: !state.isPlaying }));
      },

      restart: () => {
        set((state) => ({ currentIndex: 0, finished: false, isPlaying: state.autoscroll, notesSheetOpen: false, explainSheet: CLOSED_EXPLAIN_SHEET }));
      },

      finish: () => set({ finished: true, isPlaying: false, notesSheetOpen: false, explainSheet: CLOSED_EXPLAIN_SHEET }),

      openNotesSheet: () => set({ notesSheetOpen: true, isPlaying: false }),
      closeNotesSheet: () => set({ notesSheetOpen: false }),

      setAutoscroll: (value) => {
        set((state) => ({
          autoscroll: value,
          isPlaying: value && state.activeItems().length > 0 && !state.finished,
        }));
      },

      toggleAutoscroll: () => {
        get().setAutoscroll(!get().autoscroll);
      },

      markNavHintSeen: () => set({ hasSeenNavHint: true }),

      // Status/saved apply to the whole logical card (group_id) — every continuation
      // part shares one status, so a change here touches all of them at once.
      // The UI updates immediately; syncing to the server happens in the background.
      setCardStatus: (groupIds, status) => {
        set((state) => {
          const topics = state.topics.map((topic) =>
            mapTopicCards(topic, (card) => (groupIds.includes(card.group_id) ? { ...card, status } : card))
          );
          return {
            topics,
            playbackItems: buildPlaybackItems(topics),
            reviewPlaybackItems: state.reviewMode ? buildReviewItems(topics, state.reviewQuizTopics) : state.reviewPlaybackItems,
          };
        });
        groupIds.forEach((groupId) => queueProgressSync(get().documentId, get().topics, groupId));
      },

      setCardSaved: (groupIds, saved) => {
        set((state) => {
          const topics = state.topics.map((topic) =>
            mapTopicCards(topic, (card) => (groupIds.includes(card.group_id) ? { ...card, saved } : card))
          );
          return {
            topics,
            playbackItems: buildPlaybackItems(topics),
            reviewPlaybackItems: state.reviewMode ? buildReviewItems(topics, state.reviewQuizTopics) : state.reviewPlaybackItems,
          };
        });
        groupIds.forEach((groupId) => queueProgressSync(get().documentId, get().topics, groupId));
      },

      enterReviewMode: () => {
        set((state) => {
          const reviewQuizTopics = topicsWithMissedQuestions(state.topics, state.quizResults);
          return {
          reviewMode: true,
          reviewQuizTopics,
          reviewPlaybackItems: buildReviewItems(state.topics, reviewQuizTopics),
          currentIndex: 0,
          finished: false,
          isPlaying: false,
          };
        });
      },

      exitReviewMode: () => {
        set({ reviewMode: false, currentIndex: 0, finished: false, isPlaying: false });
      },

      setAiAvailable: (available) => set({ aiAvailable: available }),
      setAiConsent: (consent) => set({ aiConsent: consent, aiConsentLoaded: true }),
      clearAiConsent: () => set({ aiConsent: null, aiConsentLoaded: false }),
      grantSessionAiConsent: () => {
        try {
          window.sessionStorage.setItem(SESSION_AI_CONSENT_KEY, 'accepted');
        } catch {
          // storage blocked — the choice still holds until this page is reloaded
        }
        set({ sessionAiConsent: true });
      },
      // Switching between simplified and original changes which packing is played
      // (they can have different card counts), so the list is rebuilt and the
      // learner stays on the same logical card.
      setSimplifiedMode: (value) => set((state) => withSimplifiedMode(state, value)),
      toggleSimplifiedMode: () => set((state) => withSimplifiedMode(state, !state.simplifiedMode)),
      setEnhancementStatus: (status) => set({ enhancementStatus: status }),

      // Merges freshly-polled topics (with any newly-arrived AI enhancement) into
      // the live session without disturbing where the student currently is. The
      // student's own marks are kept from local state: the poll may have been
      // answered before their latest Got it / Confused reached the server. Newly
      // arrived quick-check items shift later indices, so the current item is
      // re-found by identity instead of keeping a now-wrong index.
      mergeEnhancedTopics: (incoming) => {
        set((state) => {
          const topics = overlayProgress(incoming, localProgressByGroup(state.topics));
          const playbackItems = buildPlaybackItems(topics);
          const currentIndex = state.reviewMode
            ? state.currentIndex
            : resolvePositionIndex(playbackItems, positionAnchor(state.playbackItems[state.currentIndex]), state.currentIndex);
          return {
            topics,
            playbackItems,
            currentIndex,
            reviewPlaybackItems: state.reviewMode ? buildReviewItems(topics, state.reviewQuizTopics) : state.reviewPlaybackItems,
          };
        });
      },

      submitQuizAnswer: async (topicId, questionIndex, selectedIndex, context) => {
        // Quick checks only exist on saved documents (they come from AI enhancement).
        const { documentId } = get();
        const token = useAuthStore.getState().token;
        if (!documentId || !token) return null;
        try {
          const response = await fetch(`${API_URL}/api/documents/${documentId}/quiz-answers`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
            body: JSON.stringify({ topic_id: topicId, question_index: questionIndex, selected_index: selectedIndex, context }),
          });
          if (!response.ok) return null;
          const result: QuizResult = await response.json();
          if (get().documentId !== documentId) return result; // learner switched documents meanwhile
          set((state) => ({
            quizResults: {
              ...state.quizResults,
              [topicId]: { ...(state.quizResults[topicId] || {}), [String(questionIndex)]: result },
            },
          }));
          return result;
        } catch {
          return null;
        }
      },

      reportQuizQuestion: async (topicId, questionIndex, reason) => {
        const { documentId } = get();
        const token = useAuthStore.getState().token;
        if (!documentId || !token) return false;
        try {
          const response = await fetch(`${API_URL}/api/documents/${documentId}/quick-checks/flag`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
            body: JSON.stringify({ topic_id: topicId, question_index: questionIndex, reason }),
          });
          if (!response.ok) return false;
        } catch {
          return false;
        }
        if (get().documentId !== documentId) return true;
        // Remove it locally, keeping the learner on the screen they're on. (If it was
        // the topic's last question, that quick-check screen goes away entirely.)
        set((state) => {
          const topics = state.topics.map((topic) =>
            topic.id === topicId
              ? { ...topic, quick_check: (topic.quick_check || []).filter((q) => q.index !== questionIndex) }
              : topic
          );
          const topicResults = { ...(state.quizResults[topicId] || {}) };
          delete topicResults[String(questionIndex)];
          const playbackItems = buildPlaybackItems(topics);
          const currentIndex = state.reviewMode
            ? state.currentIndex
            : resolvePositionIndex(playbackItems, positionAnchor(state.playbackItems[state.currentIndex]), state.currentIndex);
          return {
            topics,
            playbackItems,
            currentIndex,
            quizResults: { ...state.quizResults, [topicId]: topicResults },
          };
        });
        return true;
      },

      jumpToCardByGroupId: (groupId) => {
        const { playbackItems } = get();
        const index = playbackItems.findIndex((item) => item.kind === 'card' && cardGroupIds(item.card).includes(groupId));
        if (index >= 0) {
          set({ currentIndex: index, reviewMode: false, finished: false });
        }
      },

      openExplainSheet: (targets) => {
        set({ explainSheet: { ...CLOSED_EXPLAIN_SHEET, open: true, targets, loading: true } });
      },
      closeExplainSheet: () => set({ explainSheet: CLOSED_EXPLAIN_SHEET }),
      setExplainSheetLoading: (loading) => set((state) => ({ explainSheet: { ...state.explainSheet, loading } })),
      setExplainSheetError: (error) => set((state) => ({ explainSheet: { ...state.explainSheet, error, loading: false } })),
      addExplainLevel: (level) =>
        set((state) => ({
          explainSheet: { ...state.explainSheet, levels: [...state.explainSheet.levels, level], error: null },
        })),
      setExplainConsentPrompt: (prompt) =>
        set((state) => ({ explainSheet: { ...state.explainSheet, consentPrompt: prompt, loading: false, error: null, notNow: false } })),
      setExplainNotNow: () =>
        set((state) => ({ explainSheet: { ...state.explainSheet, consentPrompt: null, loading: false, error: null, notNow: true } })),
    }),
    {
      name: 'ahaia-reel-prefs',
      storage: createJSONStorage(() => safeStorage),
      // Only persist preferences, never the live session (topics/cards reload each visit)
      partialize: (state) => ({
        autoscroll: state.autoscroll,
        hasSeenNavHint: state.hasSeenNavHint,
      }),
    },
  ),
);

export function countUnderstood(topics: Topic[]): number {
  return countLogicalCards(topics, (card) => card.status === 'got_it');
}

export function countConfused(topics: Topic[]): number {
  return countLogicalCards(topics, (card) => card.status === 'confused');
}

export function countSaved(topics: Topic[]): number {
  return countLogicalCards(topics, (card) => card.saved);
}

export function countQuizStats(topics: Topic[], quizResults: QuizResults) {
  let correct = 0;
  let answered = 0;
  topics.forEach((topic) => {
    (topic.quick_check || []).forEach((question) => {
      const result = quizResults[topic.id]?.[String(question.index)];
      if (!result) return;
      answered += 1;
      if (result.correct) correct += 1;
    });
  });
  return { correct, answered };
}
