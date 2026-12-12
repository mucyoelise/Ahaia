import React, { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { motion, AnimatePresence, useReducedMotion } from 'framer-motion';
import { FaTimes, FaCheck } from 'react-icons/fa';
import { FiChevronLeft, FiChevronRight } from 'react-icons/fi';
import { FaRobot } from 'react-icons/fa';
import {
  useReelStore,
  countUnderstood,
  countConfused,
  countSaved,
  countLogicalCards,
  countQuizStats,
  saveReadingPosition,
  ExplainTarget,
  HEADER_ZONE_HEIGHT,
  BOTTOM_ZONE_HEIGHT,
} from '@/app/store/useReelStore';
import { useAuthStore } from '@/app/store/useAuthStore';
import { displayTopics } from '@/app/store/mergedCards';
import Reel from './Reel';
import { CardBlocks } from './CardBlocks';

const SEGMENTED_BAR_MAX_ITEMS = 20;
const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';
const POSITION_SAVE_DEBOUNCE_MS = 1500;

const isTypingTarget = (target: EventTarget | null) => {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable;
};

const ReelPlayer: React.FC = () => {
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const {
    playbackItems,
    reviewMode,
    reviewPlaybackItems,
    topics,
    simplifiedMode,
    documentId,
    currentIndex,
    finished,
    autoscroll,
    hasSeenNavHint,
    notesSheetOpen,
    welcomeBackMessage,
    quizResults,
    explainSheet,
    enhancementStatus,
    nextItem,
    prevItem,
    togglePlayback,
    closePlayer,
    restart,
    finish,
    toggleAutoscroll,
    markNavHintSeen,
    closeNotesSheet,
    openNotesSheet,
    dismissWelcomeBack,
    enterReviewMode,
    exitReviewMode,
    closeExplainSheet,
    setExplainSheetLoading,
    setExplainSheetError,
    addExplainLevel,
    setExplainConsentPrompt,
    setExplainNotNow,
    setEnhancementStatus,
    mergeEnhancedTopics,
    aiConsent,
    aiConsentLoaded,
    sessionAiConsent,
    setAiConsent,
    grantSessionAiConsent,
  } = useReelStore();
  const shouldReduceMotion = useReducedMotion();

  const [showHint, setShowHint] = useState(false);
  const [turningOnAi, setTurningOnAi] = useState(false);
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);
  const didSwipeRef = useRef(false);

  const items = reviewMode ? reviewPlaybackItems : playbackItems;
  const isFirst = currentIndex === 0;
  const isLast = currentIndex === items.length - 1;
  const currentItem = items[currentIndex];
  const currentCard = currentItem?.kind === 'card' ? currentItem.card : undefined;
  // What the Lecturer's notes sheet shows: the speaker notes of a single card, or the
  // original text of every section of a merged one.
  const currentNotes = currentCard?.content.find((b) => b.type === 'notes');
  const currentSections = currentCard?.sections;
  const hasNotes = !!currentNotes || !!currentSections;

  useEffect(() => {
    if (hasSeenNavHint) return;
    setShowHint(true);
    markNavHintSeen();
    const timer = setTimeout(() => setShowHint(false), 4500);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Welcome-back banner dismisses itself after a few seconds.
  useEffect(() => {
    if (!welcomeBackMessage) return;
    const timer = setTimeout(() => dismissWelcomeBack(), 5000);
    return () => clearTimeout(timer);
  }, [welcomeBackMessage, dismissWelcomeBack]);

  // Debounced position save — only for a real (non-review) session on a saved,
  // logged-in document. Not on every millisecond: waits for navigation to settle.
  // (Closing the player saves immediately — see closePlayer in the store.)
  useEffect(() => {
    if (reviewMode || !documentId || !token || finished) return;
    const timer = setTimeout(() => saveReadingPosition(), POSITION_SAVE_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [currentIndex, documentId, token, reviewMode, finished]);

  // Leaving without closing the player — switching tabs/apps, locking the phone,
  // closing the tab — would otherwise lose up to the last 1.5s of navigation.
  // keepalive lets the request finish while the page goes away.
  useEffect(() => {
    const saveNow = () => saveReadingPosition({ keepalive: true });
    const onVisibilityChange = () => {
      if (document.visibilityState === 'hidden') saveNow();
    };
    window.addEventListener('pagehide', saveNow);
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      window.removeEventListener('pagehide', saveNow);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, []);

  // When the sheet opens: explain right away if this student already said yes to
  // AI, otherwise ask first — calmly, inside the sheet, never as an error.
  // (Logged in but settings not loaded yet: just try; the server has the real
  // answer and a 403 turns into the same friendly prompt.)
  useEffect(() => {
    if (!explainSheet.open || explainSheet.levels.length > 0 || explainSheet.error) return;
    if (token ? aiConsent === 'accepted' || !aiConsentLoaded : sessionAiConsent) {
      fetchExplainLevel(1);
    } else {
      setExplainConsentPrompt(token ? (aiConsent === 'declined' ? 'declined' : 'never_asked') : 'logged_out');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [explainSheet.open]);

  // One explanation per logical card: on a merged card each section is explained (and
  // cached on the server) on its own, one after the other, and shown under its title.
  async function fetchExplainLevel(level: 1 | 2, options: { sessionConsent?: boolean } = {}) {
    const { targets, levels } = useReelStore.getState().explainSheet;
    // Closed, or reopened on another card, while waiting for an answer.
    const isStale = () => useReelStore.getState().explainSheet.targets !== targets;
    setExplainSheetLoading(true);
    for (const target of targets) {
      // Already there when one section failed and the learner tries again.
      if (levels.some((l) => l.groupId === target.groupId && l.level === level)) continue;
      const explained = await fetchExplanation(target, level, isStale, options);
      if (!explained) return;
    }
    if (!isStale()) setExplainSheetLoading(false);
  }

  async function fetchExplanation(
    { groupId, title }: ExplainTarget,
    level: 1 | 2,
    isStale: () => boolean,
    options: { sessionConsent?: boolean }
  ): Promise<boolean> {
    const authHeaders: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
    try {
      // A saved document uses the per-card route (results are cached server-side).
      // Otherwise — logged out, or the save failed — the card's text is sent along.
      const response =
        documentId && token
          ? await fetch(`${API_URL}/api/documents/${documentId}/cards/${groupId}/explain-simpler`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json', ...authHeaders },
              body: JSON.stringify({ level }),
            })
          : await fetch(`${API_URL}/api/ai/explain-simpler`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json', ...authHeaders },
              body: JSON.stringify({
                level,
                title,
                text: cardTextForGroup(groupId),
                previous_explanation:
                  level === 2
                    ? explainSheet.levels.find((l) => l.groupId === groupId && l.level === 1)?.simple_explanation
                    : undefined,
                session_consent: options.sessionConsent || sessionAiConsent ? 'accepted' : undefined,
              }),
            });
      const body = await response.json();
      if (isStale()) return false;
      if (response.status === 403 && body?.error?.code === 'ai_consent_required') {
        // Remember a server-side "declined" (e.g. switched off on another device). A
        // null isn't stored: that would also wake the page's first-time notice and
        // ask the same question twice at once — this sheet is already asking.
        if (token && body.ai_consent === 'declined') setAiConsent('declined');
        setExplainConsentPrompt(token ? (body.ai_consent === 'declined' ? 'declined' : 'never_asked') : 'logged_out');
        return false;
      }
      if (!response.ok) {
        setExplainSheetError(body?.error?.message || "Couldn't get a simpler explanation right now.");
        return false;
      }
      addExplainLevel({ level, groupId, ...body });
      return true;
    } catch {
      if (!isStale()) setExplainSheetError('Could not reach the server. Please try again.');
      return false;
    }
  }

  // Same flattening as the backend's build_card_text: every part of the logical
  // card, lecturer's notes excluded (they're asides, not the content to explain).
  function cardTextForGroup(groupId: string) {
    const lines: string[] = [];
    topics.forEach((topic) =>
      topic.cards
        .filter((card) => card.group_id === groupId)
        .forEach((card) =>
          card.content.forEach((block) => {
            if (block.type === 'notes') return;
            if (block.type === 'table') (block.rows || []).forEach((row) => lines.push(row.join(' | ')));
            else if (block.type === 'list_item') lines.push(`- ${block.text || ''}`);
            else if (block.text) lines.push(block.text);
          })
        )
    );
    return lines.join('\n');
  }

  // "Turn on AI and explain". Logged in: save the choice to the account (enhancement
  // of the whole document then starts from the page's consent effect). Logged out:
  // remember it for this browser session only.
  async function handleTurnOnAi() {
    if (!token) {
      grantSessionAiConsent();
      setExplainConsentPrompt(null);
      fetchExplainLevel(1, { sessionConsent: true });
      return;
    }
    setTurningOnAi(true);
    try {
      const response = await fetch(`${API_URL}/api/me/settings`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ ai_consent: 'accepted' }),
      });
      if (!response.ok) throw new Error('settings not saved');
      setAiConsent('accepted');
      setExplainConsentPrompt(null);
      fetchExplainLevel(1);
    } catch {
      // The consent prompt stays up, so "Turn on AI and explain" can simply be tapped again.
      setExplainSheetError("Couldn't turn on AI just now. Please check your connection and try again.");
    } finally {
      setTurningOnAi(false);
    }
  }

  // "Not now": the lecturer's own notes are the next-best help if this card has
  // them; otherwise a gentle pointer to the lecturer — never a dead end.
  function handleNotNow() {
    if (hasNotes) {
      closeExplainSheet();
      openNotesSheet();
    } else {
      setExplainNotNow();
    }
  }

  // One-time check on opening a saved document: is enhancement already running
  // (e.g. started right after upload, before the player was opened)?
  useEffect(() => {
    if (!documentId || !token) return;
    fetch(`${API_URL}/api/documents/${documentId}/enhancement-status`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => {
        if (body) setEnhancementStatus(body);
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [documentId, token]);

  // While enhancement is running, poll for progress and pull in newly-enhanced
  // topics so cards update live, topic by topic.
  useEffect(() => {
    if (!documentId || !token) return;
    if (enhancementStatus.status !== 'running' && enhancementStatus.status !== 'rate_limited') return;
    let cancelled = false;

    const poll = async () => {
      try {
        const statusRes = await fetch(`${API_URL}/api/documents/${documentId}/enhancement-status`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!statusRes.ok || cancelled) return;
        setEnhancementStatus(await statusRes.json());

        const docRes = await fetch(`${API_URL}/api/documents/${documentId}`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (docRes.ok && !cancelled) {
          mergeEnhancedTopics((await docRes.json()).topics);
        }
      } catch {
        // transient network hiccup — the next tick just tries again
      }
    };

    const interval = setInterval(poll, 3000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [documentId, token, enhancementStatus.status, setEnhancementStatus, mergeEnhancedTopics]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (isTypingTarget(e.target)) return;

      if (e.key === 'Escape') {
        e.preventDefault();
        // Innermost overlay closes first: explain sheet, then notes sheet, then
        // the whole player.
        if (explainSheet.open) {
          closeExplainSheet();
        } else if (notesSheetOpen) {
          closeNotesSheet();
        } else {
          closePlayer();
        }
        return;
      }

      if (finished || notesSheetOpen || explainSheet.open) return;

      switch (e.key) {
        case 'ArrowRight':
          e.preventDefault();
          nextItem();
          break;
        case 'ArrowLeft':
          e.preventDefault();
          prevItem();
          break;
        case ' ':
        case 'Spacebar':
          e.preventDefault();
          togglePlayback();
          break;
        default:
          break;
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [finished, notesSheetOpen, explainSheet.open, nextItem, prevItem, togglePlayback, closePlayer, closeNotesSheet, closeExplainSheet]);

  if (items.length === 0 || !currentItem) {
    return null;
  }

  const handleInteraction = (e: React.MouseEvent<HTMLDivElement>) => {
    if (didSwipeRef.current) {
      didSwipeRef.current = false;
      return;
    }
    if (finished || notesSheetOpen || explainSheet.open) return;

    const { clientX, currentTarget } = e;
    const { left, width } = currentTarget.getBoundingClientRect();
    const position = (clientX - left) / width;

    if (position < 0.3) {
      prevItem();
    } else if (position > 0.7) {
      nextItem();
    } else {
      togglePlayback();
    }
  };

  const handleTouchStart = (e: React.TouchEvent<HTMLDivElement>) => {
    const touch = e.touches[0];
    touchStartRef.current = { x: touch.clientX, y: touch.clientY };
  };

  const handleTouchEnd = (e: React.TouchEvent<HTMLDivElement>) => {
    const start = touchStartRef.current;
    touchStartRef.current = null;
    if (!start || finished || notesSheetOpen || explainSheet.open) return;

    const touch = e.changedTouches[0];
    const deltaX = touch.clientX - start.x;
    const deltaY = touch.clientY - start.y;
    const SWIPE_THRESHOLD = 50;

    if (Math.abs(deltaX) > SWIPE_THRESHOLD && Math.abs(deltaX) > Math.abs(deltaY)) {
      didSwipeRef.current = true;
      if (deltaX < 0) {
        nextItem();
      } else {
        prevItem();
      }
    }
  };

  const topicNumber = currentItem.topicIndex + 1;
  const totalTopics = currentItem.totalTopics;
  const positionLabel = reviewMode
    ? `Review mode · ${currentIndex + 1} of ${items.length}`
    : currentItem.kind === 'quiz_check' && currentItem.mode === 'final'
      ? 'Final check'
      : currentItem.kind === 'card'
      ? `Topic ${topicNumber} of ${totalTopics} · Card ${currentItem.cardIndexInTopic + 1} of ${currentItem.totalCardsInTopic}`
      : `Topic ${topicNumber} of ${totalTopics}`;

  const useSegmentedBar = items.length <= SEGMENTED_BAR_MAX_ITEMS;

  // Counted as the learner sees them: a merged card is one card.
  const shownTopics = displayTopics(topics, simplifiedMode);
  const understoodCount = countUnderstood(shownTopics);
  const confusedCount = countConfused(shownTopics);
  const savedCount = countSaved(shownTopics);
  const quizStats = countQuizStats(topics, quizResults);
  const remainingToReview = countLogicalCards(shownTopics, (card) => card.status === 'confused' || card.saved);

  // Every section of the card has been explained at this level.
  const explainedAt = (level: 1 | 2) =>
    explainSheet.levels.filter((l) => l.level === level).length === explainSheet.targets.length;

  const handleReviewConfusing = () => {
    enterReviewMode();
  };

  const handleBackToMaterials = () => {
    closePlayer();
    router.push('/library');
  };

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: shouldReduceMotion ? 0 : 0.2 }}
      className="fixed inset-0 bg-canvas flex flex-col items-center justify-center z-50"
    >
      {/* Reel Container with click/touch interaction */}
      <div
        className="relative w-full h-full max-w-lg md:max-w-[53rem] mx-auto bg-canvas overflow-hidden"
        onClick={handleInteraction}
        onTouchStart={handleTouchStart}
        onTouchEnd={handleTouchEnd}
      >
        {finished ? (
          <div className="flex flex-col items-center justify-center h-full text-center px-8 gap-6">
            <div className="w-16 h-16 rounded-full bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center">
              <FaCheck className="w-6 h-6 text-emerald-400" />
            </div>

            {reviewMode ? (
              <div className="space-y-2">
                <h2 className="text-xl sm:text-2xl font-bold text-white">Review session complete</h2>
                <p className="text-sm text-white/60">
                  {remainingToReview === 0
                    ? "Nothing left to review right now — nice work!"
                    : `${remainingToReview} card${remainingToReview === 1 ? '' : 's'} still need${remainingToReview === 1 ? 's' : ''} review.`}
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                <h2 className="text-xl sm:text-2xl font-bold text-white">
                  You understood {understoodCount} card{understoodCount === 1 ? '' : 's'}
                </h2>
                <p className="text-sm text-white/60">
                  {confusedCount} confused you · {savedCount} saved
                </p>
                {quizStats.answered > 0 && (
                  <p className="text-sm text-white/60">
                    Quick checks: {quizStats.correct} of {quizStats.answered} correct
                  </p>
                )}
              </div>
            )}

            <div className="flex items-center gap-3 flex-wrap justify-center">
              {!reviewMode && (confusedCount > 0 || savedCount > 0) && (
                <button
                  type="button"
                  onClick={handleReviewConfusing}
                  className="h-11 px-5 rounded-full bg-amber-600 hover:bg-amber-500 text-on-accent text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                >
                  Review confusing cards
                </button>
              )}
              {reviewMode && remainingToReview > 0 && (
                <button
                  type="button"
                  onClick={handleReviewConfusing}
                  className="h-11 px-5 rounded-full bg-amber-600 hover:bg-amber-500 text-on-accent text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                >
                  Review remaining
                </button>
              )}
              <button
                type="button"
                onClick={reviewMode ? exitReviewMode : restart}
                className="h-11 px-5 rounded-full bg-grape hover:brightness-110 text-on-accent text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                {/* Only rewinds — marks are kept. Wiping progress is "Reset my progress" in My Materials. */}
                {reviewMode ? 'Back to document' : 'Restart from card 1'}
              </button>
              <button
                type="button"
                onClick={handleBackToMaterials}
                className="h-11 px-5 rounded-full bg-white/10 hover:bg-white/15 text-white text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                Back to my materials
              </button>
            </div>
          </div>
        ) : (
          <>
            {items.map((item, index) => (
              <Reel key={item.id} item={item} isActive={index === currentIndex} isLast={index === items.length - 1} />
            ))}

            <div className="absolute inset-0 opacity-0 hover:opacity-10 transition-opacity duration-300 pointer-events-none flex">
              <div className="w-1/3 h-full bg-white/50" />
              <div className="w-1/3 h-full flex items-center justify-center">
                <div className="w-16 h-16 rounded-full border-2 border-white opacity-50" />
              </div>
              <div className="w-1/3 h-full bg-white/50" />
            </div>

            {/* Fixed header zone: row 1 progress, row 2 position label + controls.
                Nothing else is ever positioned inside this zone, and card content
                (Reel.tsx) starts exactly below it (HEADER_ZONE_HEIGHT). */}
            <div
              className="absolute top-0 inset-x-0 z-20 flex flex-col justify-center gap-2 px-4 md:px-16 bg-canvas/90 backdrop-blur-sm"
              style={{ height: HEADER_ZONE_HEIGHT }}
            >
              {useSegmentedBar ? (
                <div className="flex gap-1">
                  {items.map((item, index) => (
                    <div
                      key={item.id}
                      className={`h-1 rounded-full flex-1 max-w-8 ${
                        index === currentIndex ? 'bg-white' : index < currentIndex ? 'bg-gray-400' : 'bg-gray-700'
                      }`}
                    />
                  ))}
                </div>
              ) : (
                <div className="h-1 w-full rounded-full bg-gray-700 overflow-hidden">
                  <div
                    className="h-full bg-white rounded-full transition-all duration-300"
                    style={{ width: `${((currentIndex + 1) / items.length) * 100}%` }}
                  />
                </div>
              )}

              {enhancementStatus.status === 'running' && (
                <span className="flex items-center gap-1 text-[10px] text-sky-300/80 truncate">
                  <FaRobot className="w-3 h-3 animate-pulse shrink-0" />
                  Making your cards easier to read… {enhancementStatus.completed_topics} of {enhancementStatus.total_topics} topics
                </span>
              )}

              {enhancementStatus.status === 'rate_limited' && (
                <span className="flex items-center gap-1 text-[10px] text-amber-300/80 truncate">
                  <FaRobot className="w-3 h-3 animate-pulse shrink-0" />
                  AI is busy right now — your cards will update in a moment, no need to do anything
                </span>
              )}

              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] text-white/70 font-medium truncate min-w-0">
                  {positionLabel}
                  {autoscroll && <span className="text-white/45"> · Auto-advancing</span>}
                </span>

                <div className="flex items-center gap-1 shrink-0">
                  {reviewMode ? (
                    <button
                      type="button"
                      onClick={exitReviewMode}
                      className="h-11 px-3 rounded-full text-xs font-semibold text-amber-300 hover:bg-white/10 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                    >
                      Exit review
                    </button>
                  ) : (
                    <button
                      type="button"
                      role="switch"
                      aria-checked={autoscroll}
                      aria-label={`Autoscroll ${autoscroll ? 'on' : 'off'}`}
                      onClick={toggleAutoscroll}
                      className="flex items-center gap-2 h-11 px-2.5 rounded-full hover:bg-white/10 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                    >
                      <span className="text-xs font-medium text-white/90 select-none hidden sm:inline">Autoscroll</span>
                      <span className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${autoscroll ? 'bg-blue-600' : 'bg-gray-600'}`}>
                        <span className={`inline-block h-5 w-5 transform rounded-full bg-on-accent shadow transition-transform ${autoscroll ? 'translate-x-5' : 'translate-x-1'}`} />
                      </span>
                    </button>
                  )}

                  <button
                    onClick={closePlayer}
                    aria-label="Close player"
                    className="w-11 h-11 flex items-center justify-center rounded-full bg-gray-800 hover:bg-gray-700 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                  >
                    <FaTimes className="text-white" />
                  </button>
                </div>
              </div>
            </div>

            {welcomeBackMessage && (
              <motion.div
                initial={{ opacity: 0, y: shouldReduceMotion ? 0 : -6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: shouldReduceMotion ? 0 : 0.3 }}
                onClick={(e) => {
                  e.stopPropagation();
                  dismissWelcomeBack();
                }}
                className="absolute left-1/2 -translate-x-1/2 z-10 px-3 py-1.5 rounded-full bg-canvas/70 border border-white/15 text-[11px] text-white/80 whitespace-nowrap cursor-pointer max-w-[90%] truncate"
                style={{ top: HEADER_ZONE_HEIGHT + 8 }}
                title={welcomeBackMessage}
              >
                {welcomeBackMessage}
              </motion.div>
            )}

            {!welcomeBackMessage && showHint && (
              <motion.div
                initial={{ opacity: 0, y: shouldReduceMotion ? 0 : -6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: shouldReduceMotion ? 0 : 0.3 }}
                className="absolute left-1/2 -translate-x-1/2 z-10 px-3 py-1.5 rounded-full bg-canvas/70 border border-white/15 text-[11px] text-white/80 whitespace-nowrap"
                style={{ top: HEADER_ZONE_HEIGHT + 8 }}
              >
                Use ← → or arrows to move · G Got it · C Confused · S Save
              </motion.div>
            )}

            <button
              type="button"
              aria-label="Previous"
              disabled={isFirst}
              onClick={(e) => {
                e.stopPropagation();
                prevItem();
              }}
              className="absolute left-2 top-1/2 -translate-y-1/2 z-10 flex items-center justify-center w-11 h-11 rounded-full bg-canvas/40 hover:bg-canvas/60 text-white transition-colors disabled:opacity-30 disabled:cursor-not-allowed disabled:hover:bg-black/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              <FiChevronLeft className="w-6 h-6" />
            </button>

            <button
              type="button"
              aria-label="Next"
              disabled={isLast}
              onClick={(e) => {
                e.stopPropagation();
                nextItem();
              }}
              className="absolute right-2 top-1/2 -translate-y-1/2 z-10 flex items-center justify-center w-11 h-11 rounded-full bg-canvas/40 hover:bg-canvas/60 text-white transition-colors disabled:opacity-30 disabled:cursor-not-allowed disabled:hover:bg-black/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              <FiChevronRight className="w-6 h-6" />
            </button>

            {/* Fixed bottom zone — Finish button on the very last item only. On
                every other card this space is either empty or holds the
                "Continues on next card" hint (rendered by Reel.tsx itself). */}
            {isLast && (
              <div
                className="absolute inset-x-0 flex justify-center z-10 px-6"
                style={{ bottom: 0, height: BOTTOM_ZONE_HEIGHT }}
              >
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    finish();
                  }}
                  className="flex items-center gap-2 h-11 px-5 rounded-full bg-emerald-600 hover:bg-emerald-500 text-on-lime text-sm font-semibold shadow-lg transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 self-center"
                >
                  <FaCheck className="w-3.5 h-3.5" />
                  <span>Finish</span>
                </button>
              </div>
            )}
          </>
        )}

        {/* Lecturer's notes bottom sheet */}
        <AnimatePresence>
          {notesSheetOpen && hasNotes && (
            <>
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: shouldReduceMotion ? 0 : 0.2 }}
                className="absolute inset-0 bg-black/60 z-30"
                onClick={(e) => {
                  e.stopPropagation();
                  closeNotesSheet();
                }}
              />
              <motion.div
                initial={{ y: shouldReduceMotion ? 0 : '100%' }}
                animate={{ y: 0 }}
                exit={{ y: shouldReduceMotion ? 0 : '100%' }}
                transition={{ duration: shouldReduceMotion ? 0 : 0.25, ease: 'easeOut' }}
                className="absolute inset-x-0 bottom-0 z-30 max-h-[70%] rounded-t-2xl bg-surface border-t border-white/10 shadow-2xl flex flex-col"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="flex items-center justify-between px-5 pt-4 pb-3 border-b border-white/10 shrink-0">
                  <h3 className="text-sm font-bold text-white">Lecturer&apos;s notes</h3>
                  <button
                    type="button"
                    onClick={closeNotesSheet}
                    aria-label="Close notes"
                    className="w-11 h-11 flex items-center justify-center rounded-full hover:bg-white/10 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                  >
                    <FaTimes className="text-white/70" />
                  </button>
                </div>
                {currentSections ? (
                  <div className="px-5 py-4 overflow-y-auto space-y-6">
                    {currentSections.map((section) => {
                      const notes = section.original.filter((b) => b.type === 'notes');
                      return (
                        <section key={section.group_id} className="space-y-2.5">
                          <h4 className="text-sm font-semibold text-white [overflow-wrap:anywhere]">{section.title}</h4>
                          <CardBlocks
                            blocks={section.original.filter((b) => b.type !== 'notes')}
                            size="sheet"
                            onOpenNotes={openNotesSheet}
                          />
                          {notes.map((note, idx) => (
                            <p
                              key={idx}
                              className="text-sm text-white/70 leading-relaxed [overflow-wrap:anywhere] whitespace-pre-line border-l-2 border-white/15 pl-3"
                            >
                              {note.text}
                            </p>
                          ))}
                        </section>
                      );
                    })}
                  </div>
                ) : (
                  <div className="px-5 py-4 overflow-y-auto text-sm text-white/80 leading-relaxed [overflow-wrap:anywhere] whitespace-pre-line">
                    {currentNotes?.text}
                  </div>
                )}
              </motion.div>
            </>
          )}
        </AnimatePresence>

        {/* "Explain it simpler" bottom sheet */}
        <AnimatePresence>
          {explainSheet.open && (
            <>
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: shouldReduceMotion ? 0 : 0.2 }}
                className="absolute inset-0 bg-black/60 z-30"
                onClick={(e) => {
                  e.stopPropagation();
                  closeExplainSheet();
                }}
              />
              <motion.div
                initial={{ y: shouldReduceMotion ? 0 : '100%' }}
                animate={{ y: 0 }}
                exit={{ y: shouldReduceMotion ? 0 : '100%' }}
                transition={{ duration: shouldReduceMotion ? 0 : 0.25, ease: 'easeOut' }}
                className="absolute inset-x-0 bottom-0 z-30 max-h-[75%] rounded-t-2xl bg-surface border-t border-white/10 shadow-2xl flex flex-col"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="flex items-center justify-between px-5 pt-4 pb-3 border-b border-white/10 shrink-0">
                  <h3 className="text-sm font-bold text-white">Explain it simpler</h3>
                  <button
                    type="button"
                    onClick={closeExplainSheet}
                    aria-label="Close"
                    className="w-11 h-11 flex items-center justify-center rounded-full hover:bg-white/10 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                  >
                    <FaTimes className="text-white/70" />
                  </button>
                </div>

                <div className="px-5 py-4 overflow-y-auto space-y-4">
                  {explainSheet.targets.length > 0 && (
                    <p className="text-xs text-white/50">For: {explainSheet.targets.map((t) => t.title).join(' · ')}</p>
                  )}

                  {explainSheet.loading && (
                    <p className="text-sm text-white/60 flex items-center gap-2">
                      <FaRobot className="w-4 h-4 animate-pulse" />
                      Thinking of a simpler way to explain this…
                    </p>
                  )}

                  {explainSheet.consentPrompt && !explainSheet.loading && (
                    <div className="space-y-3">
                      <div className="flex gap-3 rounded-xl bg-sky-500/10 border border-sky-500/20 px-4 py-3">
                        <FaRobot className="w-4 h-4 text-sky-300 shrink-0 mt-0.5" />
                        <div className="space-y-2 text-sm text-white/85 leading-relaxed">
                          {explainSheet.consentPrompt === 'declined' && (
                            <p>
                              You chose to use your original text only, so nothing from your notes has been sent to an
                              AI.
                            </p>
                          )}
                          <p>
                            To explain this more simply, Ahaia sends this card&apos;s text to an AI service. The free
                            service may use it to improve its models, and AI can make mistakes.
                          </p>
                          {explainSheet.consentPrompt === 'declined' && (
                            <p className="text-white/60">You can turn AI on here, or anytime in My Materials.</p>
                          )}
                          {explainSheet.consentPrompt === 'logged_out' && (
                            <p className="text-white/60">
                              This choice lasts until you close this tab. Log in to remember this choice.
                            </p>
                          )}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={turningOnAi}
                          onClick={handleTurnOnAi}
                          className="h-11 px-5 rounded-full bg-grape hover:brightness-110 text-on-accent text-sm font-semibold transition-colors disabled:opacity-60 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                        >
                          {turningOnAi ? 'Turning on…' : 'Turn on AI and explain'}
                        </button>
                        <button
                          type="button"
                          onClick={handleNotNow}
                          className="h-11 px-5 rounded-full bg-white/10 hover:bg-white/15 text-white text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                        >
                          Not now
                        </button>
                      </div>
                    </div>
                  )}

                  {explainSheet.notNow && (
                    <p className="text-sm text-white/75 leading-relaxed rounded-xl bg-white/5 border border-white/10 px-4 py-3">
                      That&apos;s okay. If this card still feels unclear, it&apos;s a great one to ask your lecturer
                      about. You can also come back and turn on AI explanations anytime.
                    </p>
                  )}

                  {explainSheet.error && !explainSheet.loading && (
                    <div className="text-sm text-red-300 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2.5">
                      {explainSheet.error}
                    </div>
                  )}

                  {explainSheet.levels.map((level) => (
                    <div key={`${level.groupId}:${level.level}`} className="space-y-2">
                      {explainSheet.targets.length > 1 && (
                        <p className="text-xs font-semibold text-sky-300 [overflow-wrap:anywhere]">
                          {explainSheet.targets.find((t) => t.groupId === level.groupId)?.title}
                        </p>
                      )}
                      {level.level === 2 && <p className="text-[11px] font-bold uppercase tracking-wide text-amber-300">Even simpler</p>}
                      <p className="text-sm font-semibold text-white [overflow-wrap:anywhere]">{level.main_idea}</p>
                      <p className="text-sm text-white/80 leading-relaxed [overflow-wrap:anywhere]">{level.simple_explanation}</p>
                      {level.analogy && (
                        <p className="text-sm text-violet-200/90 bg-violet-500/10 border border-violet-500/20 rounded-lg px-3 py-2 [overflow-wrap:anywhere]">
                          Think of it like: {level.analogy}
                        </p>
                      )}
                    </div>
                  ))}

                  {!token && explainSheet.levels.length > 0 && (
                    <p className="text-[11px] text-white/45">
                      AI is on for this browser session only. Log in to remember this choice.
                    </p>
                  )}

                  {!explainSheet.loading && explainedAt(1) && !explainedAt(2) && (
                    <button
                      type="button"
                      onClick={() => fetchExplainLevel(2)}
                      className="text-sm font-semibold text-sky-400 hover:text-sky-300 underline underline-offset-2"
                    >
                      Still confused?
                    </button>
                  )}

                  {!explainSheet.loading && explainedAt(2) && (
                    <p className="text-xs text-white/50 pt-1">
                      Still stuck? It might help to ask your lecturer{hasNotes ? ', or check the ' : '.'}
                      {hasNotes && (
                        <button
                          type="button"
                          onClick={() => {
                            closeExplainSheet();
                            openNotesSheet();
                          }}
                          className="text-sky-400 hover:text-sky-300 underline underline-offset-2"
                        >
                          lecturer&apos;s notes
                        </button>
                      )}
                      {hasNotes && '.'}
                    </p>
                  )}
                </div>
              </motion.div>
            </>
          )}
        </AnimatePresence>
      </div>
    </motion.div>
  );
};

export default ReelPlayer;
