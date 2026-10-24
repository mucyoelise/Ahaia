import React, { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { motion, AnimatePresence, useReducedMotion } from 'framer-motion';
import { FaTimes, FaCheck } from 'react-icons/fa';
import { FiChevronLeft, FiChevronRight } from 'react-icons/fi';
import {
  useReelStore,
  countUnderstood,
  countConfused,
  countSaved,
  HEADER_ZONE_HEIGHT,
  BOTTOM_ZONE_HEIGHT,
} from '@/app/store/useReelStore';
import { useAuthStore } from '@/app/store/useAuthStore';
import Reel from './Reel';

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
    documentId,
    currentIndex,
    finished,
    autoscroll,
    hasSeenNavHint,
    notesSheetOpen,
    welcomeBackMessage,
    nextItem,
    prevItem,
    togglePlayback,
    closePlayer,
    restart,
    finish,
    toggleAutoscroll,
    markNavHintSeen,
    closeNotesSheet,
    dismissWelcomeBack,
    enterReviewMode,
    exitReviewMode,
  } = useReelStore();
  const shouldReduceMotion = useReducedMotion();

  const [showHint, setShowHint] = useState(false);
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);
  const didSwipeRef = useRef(false);

  const items = reviewMode ? reviewPlaybackItems : playbackItems;
  const isFirst = currentIndex === 0;
  const isLast = currentIndex === items.length - 1;
  const currentItem = items[currentIndex];
  const currentNotes =
    currentItem?.kind === 'card' ? currentItem.card.content.find((b) => b.type === 'notes') : undefined;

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
  useEffect(() => {
    if (reviewMode || !documentId || !token || finished) return;
    const timer = setTimeout(() => {
      fetch(`${API_URL}/api/documents/${documentId}/position`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ last_card_index: currentIndex }),
      }).catch(() => {
        // Position sync failing silently is fine — it's just a convenience resume point.
      });
    }, POSITION_SAVE_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [currentIndex, documentId, token, reviewMode, finished]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (isTypingTarget(e.target)) return;

      if (e.key === 'Escape') {
        e.preventDefault();
        // The notes sheet is "on top" of the player — close it first, same card,
        // before Escape closes the whole player.
        if (notesSheetOpen) {
          closeNotesSheet();
        } else {
          closePlayer();
        }
        return;
      }

      if (finished || notesSheetOpen) return;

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
  }, [finished, notesSheetOpen, nextItem, prevItem, togglePlayback, closePlayer, closeNotesSheet]);

  if (items.length === 0 || !currentItem) {
    return null;
  }

  const handleInteraction = (e: React.MouseEvent<HTMLDivElement>) => {
    if (didSwipeRef.current) {
      didSwipeRef.current = false;
      return;
    }
    if (finished || notesSheetOpen) return;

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
    if (!start || finished || notesSheetOpen) return;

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
    ? `Review mode · Card ${currentIndex + 1} of ${items.length}`
    : currentItem.kind === 'card'
      ? `Topic ${topicNumber} of ${totalTopics} · Card ${currentItem.cardIndexInTopic + 1} of ${currentItem.totalCardsInTopic}`
      : `Topic ${topicNumber} of ${totalTopics}`;

  const useSegmentedBar = items.length <= SEGMENTED_BAR_MAX_ITEMS;

  const understoodCount = countUnderstood(topics);
  const confusedCount = countConfused(topics);
  const savedCount = countSaved(topics);
  const remainingToReview = topics.reduce((total, topic) => {
    const groupIds = new Set<string>();
    topic.cards.forEach((card) => {
      if (card.status === 'confused' || card.saved) groupIds.add(card.group_id);
    });
    return total + groupIds.size;
  }, 0);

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
      className="fixed inset-0 bg-black flex flex-col items-center justify-center z-50"
    >
      {/* Reel Container with click/touch interaction */}
      <div
        className="relative w-full h-full max-w-md mx-auto bg-gradient-to-b from-gray-900 to-black overflow-hidden"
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
              </div>
            )}

            <div className="flex items-center gap-3 flex-wrap justify-center">
              {!reviewMode && (confusedCount > 0 || savedCount > 0) && (
                <button
                  type="button"
                  onClick={handleReviewConfusing}
                  className="h-11 px-5 rounded-full bg-amber-600 hover:bg-amber-500 text-white text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                >
                  Review confusing cards
                </button>
              )}
              {reviewMode && remainingToReview > 0 && (
                <button
                  type="button"
                  onClick={handleReviewConfusing}
                  className="h-11 px-5 rounded-full bg-amber-600 hover:bg-amber-500 text-white text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                >
                  Review remaining
                </button>
              )}
              <button
                type="button"
                onClick={reviewMode ? exitReviewMode : restart}
                className="h-11 px-5 rounded-full bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                {reviewMode ? 'Back to document' : 'Start over'}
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
              <div className="w-1/3 h-full bg-gradient-to-r from-white to-transparent" />
              <div className="w-1/3 h-full flex items-center justify-center">
                <div className="w-16 h-16 rounded-full border-2 border-white opacity-50" />
              </div>
              <div className="w-1/3 h-full bg-gradient-to-l from-white to-transparent" />
            </div>

            {/* Fixed header zone: row 1 progress, row 2 position label + controls.
                Nothing else is ever positioned inside this zone, and card content
                (Reel.tsx) starts exactly below it (HEADER_ZONE_HEIGHT). */}
            <div
              className="absolute top-0 inset-x-0 z-20 flex flex-col justify-center gap-2 px-4 bg-gradient-to-b from-black/85 via-black/55 to-transparent"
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
                        <span className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${autoscroll ? 'translate-x-5' : 'translate-x-1'}`} />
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
                className="absolute left-1/2 -translate-x-1/2 z-10 px-3 py-1.5 rounded-full bg-black/70 border border-white/15 text-[11px] text-white/80 whitespace-nowrap cursor-pointer max-w-[90%] truncate"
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
                className="absolute left-1/2 -translate-x-1/2 z-10 px-3 py-1.5 rounded-full bg-black/70 border border-white/15 text-[11px] text-white/80 whitespace-nowrap"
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
              className="absolute left-2 top-1/2 -translate-y-1/2 z-10 flex items-center justify-center w-11 h-11 rounded-full bg-black/40 hover:bg-black/60 text-white transition-colors disabled:opacity-30 disabled:cursor-not-allowed disabled:hover:bg-black/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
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
              className="absolute right-2 top-1/2 -translate-y-1/2 z-10 flex items-center justify-center w-11 h-11 rounded-full bg-black/40 hover:bg-black/60 text-white transition-colors disabled:opacity-30 disabled:cursor-not-allowed disabled:hover:bg-black/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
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
                  className="flex items-center gap-2 h-11 px-5 rounded-full bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-semibold shadow-lg transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 self-center"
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
          {notesSheetOpen && currentNotes && (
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
                className="absolute inset-x-0 bottom-0 z-30 max-h-[70%] rounded-t-2xl bg-[#111726] border-t border-white/10 shadow-2xl flex flex-col"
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
                <div className="px-5 py-4 overflow-y-auto text-sm text-white/80 leading-relaxed [overflow-wrap:anywhere] whitespace-pre-line">
                  {currentNotes.text}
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
