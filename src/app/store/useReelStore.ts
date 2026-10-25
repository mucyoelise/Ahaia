import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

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

export interface ExplainLevel {
  level: 1 | 2;
  simple_explanation: string;
  analogy: string | null;
  main_idea: string;
}

export interface ExplainSheetState {
  open: boolean;
  groupId: string | null;
  cardTitle: string | null;
  loading: boolean;
  error: string | null;
  levels: ExplainLevel[];
}

const CLOSED_EXPLAIN_SHEET: ExplainSheetState = {
  open: false,
  groupId: null,
  cardTitle: null,
  loading: false,
  error: null,
  levels: [],
};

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
}

export interface QuickCheckQuestion {
  question: string;
  options: string[];
  correct_index: number;
  explanation: string;
  group_id: string | null;
}

export interface Topic {
  id: string;
  title: string;
  order: number;
  cards: StudyCard[];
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
  topics: Topic[];
  warnings: DocumentWarning[];
  last_card_index: number;
  quiz_answers: Record<string, (number | null)[]>;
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
  | { kind: 'quiz_check'; id: string; topic: Topic; topicIndex: number; totalTopics: number };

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

function buildPlaybackItems(topics: Topic[]): PlaybackItem[] {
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
      items.push({ kind: 'quiz_check', id: `quiz-${topic.id}`, topic, topicIndex, totalTopics: topics.length });
    }
  });
  return items;
}

// Review mode is a flat list of cards only (no topic intros) — every part of
// every logical card (group_id) that is marked Confused or Saved, in document order.
function buildReviewItems(topics: Topic[]): PlaybackItem[] {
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
  });
  return items;
}

function withEmptyProgress(topics: Topic[]): Topic[] {
  return topics.map((topic) => ({
    ...topic,
    cards: topic.cards.map((card) => ({
      ...card,
      status: card.status ?? null,
      saved: card.saved ?? false,
    })),
  }));
}

function countLogicalCards(topics: Topic[], predicate: (card: StudyCard) => boolean): number {
  const seen = new Set<string>();
  topics.forEach((topic) =>
    topic.cards.forEach((card) => {
      if (predicate(card)) seen.add(card.group_id);
    })
  );
  return seen.size;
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
  simplifiedMode: boolean;
  enhancementStatus: { status: string; total_topics: number; completed_topics: number };
  quizAnswers: Record<string, (number | null)[]>;
  explainSheet: ExplainSheetState;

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
  setCardStatus: (groupId: string, status: CardStatus) => void;
  toggleCardSaved: (groupId: string) => void;
  enterReviewMode: () => void;
  exitReviewMode: () => void;
  activeItems: () => PlaybackItem[];

  setAiAvailable: (available: boolean) => void;
  setAiConsent: (consent: 'accepted' | 'declined' | null) => void;
  setSimplifiedMode: (value: boolean) => void;
  toggleSimplifiedMode: () => void;
  setEnhancementStatus: (status: { status: string; total_topics: number; completed_topics: number }) => void;
  mergeEnhancedTopics: (topics: Topic[]) => void;
  answerQuizQuestion: (topicId: string, questionIndex: number, selectedIndex: number) => void;
  jumpToCardByGroupId: (groupId: string) => void;

  openExplainSheet: (groupId: string, cardTitle: string) => void;
  closeExplainSheet: () => void;
  setExplainSheetLoading: (loading: boolean) => void;
  setExplainSheetError: (error: string | null) => void;
  addExplainLevel: (level: ExplainLevel) => void;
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
      simplifiedMode: true, // "By default, show the simplified version" once it exists
      enhancementStatus: { status: 'not_started', total_topics: 0, completed_topics: 0 },
      quizAnswers: {},
      explainSheet: CLOSED_EXPLAIN_SHEET,

      setInputContent: (content) => set({ inputContent: content }),

      loadFreshChunk: (response) => {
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
          quizAnswers: {},
        });
      },

      attachSavedDocumentId: (id) => set({ documentId: id }),

      loadSavedDocument: (detail, startIndex) => {
        const topics = withEmptyProgress(detail.topics);
        const playbackItems = buildPlaybackItems(topics);
        const resumeIndex = Math.min(
          Math.max(0, startIndex ?? detail.last_card_index ?? 0),
          Math.max(0, playbackItems.length - 1)
        );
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
          quizAnswers: detail.quiz_answers || {},
        });
      },

      dismissWelcomeBack: () => set({ welcomeBackMessage: null }),

      clearChunkedDocument: () => {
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
          quizAnswers: {},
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

      closePlayer: () => set({ isPlayerOpen: false, isPlaying: false, notesSheetOpen: false, reviewMode: false, explainSheet: CLOSED_EXPLAIN_SHEET }),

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
      setCardStatus: (groupId, status) => {
        set((state) => {
          const topics = state.topics.map((topic) => ({
            ...topic,
            cards: topic.cards.map((card) => (card.group_id === groupId ? { ...card, status } : card)),
          }));
          return {
            topics,
            playbackItems: buildPlaybackItems(topics),
            reviewPlaybackItems: state.reviewMode ? buildReviewItems(topics) : state.reviewPlaybackItems,
          };
        });
      },

      toggleCardSaved: (groupId) => {
        set((state) => {
          const topics = state.topics.map((topic) => ({
            ...topic,
            cards: topic.cards.map((card) => (card.group_id === groupId ? { ...card, saved: !card.saved } : card)),
          }));
          return {
            topics,
            playbackItems: buildPlaybackItems(topics),
            reviewPlaybackItems: state.reviewMode ? buildReviewItems(topics) : state.reviewPlaybackItems,
          };
        });
      },

      enterReviewMode: () => {
        set((state) => ({
          reviewMode: true,
          reviewPlaybackItems: buildReviewItems(state.topics),
          currentIndex: 0,
          finished: false,
          isPlaying: false,
        }));
      },

      exitReviewMode: () => {
        set({ reviewMode: false, currentIndex: 0, finished: false, isPlaying: false });
      },

      setAiAvailable: (available) => set({ aiAvailable: available }),
      setAiConsent: (consent) => set({ aiConsent: consent }),
      setSimplifiedMode: (value) => set({ simplifiedMode: value }),
      toggleSimplifiedMode: () => set((state) => ({ simplifiedMode: !state.simplifiedMode })),
      setEnhancementStatus: (status) => set({ enhancementStatus: status }),

      // Merges freshly-polled topics (with any newly-arrived AI enhancement) into
      // the live session without disturbing where the student currently is.
      mergeEnhancedTopics: (topics) => {
        set((state) => ({
          topics,
          playbackItems: buildPlaybackItems(topics),
          reviewPlaybackItems: state.reviewMode ? buildReviewItems(topics) : state.reviewPlaybackItems,
        }));
      },

      answerQuizQuestion: (topicId, questionIndex, selectedIndex) => {
        set((state) => {
          const topic = state.topics.find((t) => t.id === topicId);
          const questionCount = topic?.quick_check?.length || 0;
          const existing = state.quizAnswers[topicId] || new Array(questionCount).fill(null);
          const next = [...existing];
          next[questionIndex] = selectedIndex;
          return { quizAnswers: { ...state.quizAnswers, [topicId]: next } };
        });
      },

      jumpToCardByGroupId: (groupId) => {
        const { playbackItems } = get();
        const index = playbackItems.findIndex((item) => item.kind === 'card' && item.card.group_id === groupId);
        if (index >= 0) {
          set({ currentIndex: index, reviewMode: false, finished: false });
        }
      },

      openExplainSheet: (groupId, cardTitle) => {
        set({ explainSheet: { open: true, groupId, cardTitle, loading: true, error: null, levels: [] } });
      },
      closeExplainSheet: () => set({ explainSheet: CLOSED_EXPLAIN_SHEET }),
      setExplainSheetLoading: (loading) => set((state) => ({ explainSheet: { ...state.explainSheet, loading } })),
      setExplainSheetError: (error) => set((state) => ({ explainSheet: { ...state.explainSheet, error, loading: false } })),
      addExplainLevel: (level) =>
        set((state) => ({
          explainSheet: { ...state.explainSheet, levels: [...state.explainSheet.levels, level], loading: false, error: null },
        })),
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

export function countQuizStats(topics: Topic[], quizAnswers: Record<string, (number | null)[]>) {
  let correct = 0;
  let answered = 0;
  topics.forEach((topic) => {
    const questions = topic.quick_check || [];
    const answers = quizAnswers[topic.id] || [];
    questions.forEach((question, index) => {
      const selected = answers[index];
      if (selected === null || selected === undefined) return;
      answered += 1;
      if (selected === question.correct_index) correct += 1;
    });
  });
  return { correct, answered };
}
