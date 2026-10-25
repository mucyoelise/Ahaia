import React, { useEffect, useRef, useState } from 'react';
import { motion, AnimatePresence, useReducedMotion } from 'framer-motion';
import { FaRegStickyNote, FaCheckCircle, FaQuestionCircle, FaBookmark, FaRobot } from 'react-icons/fa';
import {
  FiBookOpen,
  FiTarget,
  FiZap,
  FiStar,
  FiInfo,
  FiList,
  FiThumbsUp,
  FiThumbsDown,
  FiArrowRight,
  FiArrowDown,
  FiCheck,
  FiHelpCircle,
  FiBookmark,
} from 'react-icons/fi';
import {
  useReelStore,
  PlaybackItem,
  CardContentBlock,
  TOPIC_INTRO_SECONDS,
  topicColor,
  HEADER_ZONE_HEIGHT,
  BOTTOM_ACTIONS_HEIGHT,
  BOTTOM_ZONE_HEIGHT,
} from '@/app/store/useReelStore';
import { useAuthStore } from '@/app/store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

interface ReelProps {
  item: PlaybackItem;
  isActive: boolean;
  isLast: boolean;
}

// Common template labels get a small matching icon — purely decorative, falls back
// to a plain accent dot for anything not in this list.
const LABEL_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  definition: FiBookOpen,
  goal: FiTarget,
  example: FiZap,
  'key idea': FiStar,
  note: FiInfo,
  summary: FiList,
  advantages: FiThumbsUp,
  disadvantages: FiThumbsDown,
};

function labelIcon(text: string) {
  const key = text.replace(/:\s*$/, '').trim().toLowerCase();
  return LABEL_ICONS[key];
}

const CONTENT_TOP = HEADER_ZONE_HEIGHT;
const CONTENT_BOTTOM = BOTTOM_ACTIONS_HEIGHT + BOTTOM_ZONE_HEIGHT;

const Reel: React.FC<ReelProps> = ({ item, isActive, isLast }) => {
  const [progress, setProgress] = useState(0);
  const [confusedMessageVisible, setConfusedMessageVisible] = useState(false);
  const [overflowState, setOverflowState] = useState<'fits' | 'shrunk' | 'scroll'>('fits');
  const [activeTermIndex, setActiveTermIndex] = useState<number | null>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const {
    isPlaying,
    autoscroll,
    nextItem,
    finish,
    openNotesSheet,
    openExplainSheet,
    setCardStatus,
    toggleCardSaved,
    simplifiedMode,
    toggleSimplifiedMode,
    quizAnswers,
    answerQuizQuestion,
    jumpToCardByGroupId,
    documentId,
  } = useReelStore();
  const token = useAuthStore((state) => state.token);
  const shouldReduceMotion = useReducedMotion();

  // Quick-check answers are saved immediately on each tap — unlike card status,
  // which only syncs locally today — so "Quick checks: X of Y correct" survives
  // a reload. Silently skipped when there's no saved document to attach to yet
  // (an unsaved/anonymous session); the local answer still shows right away.
  const handleAnswerQuiz = (topicId: string, questionIndex: number, selectedIndex: number) => {
    answerQuizQuestion(topicId, questionIndex, selectedIndex);
    if (!documentId || !token) return;
    fetch(`${API_URL}/api/documents/${documentId}/quiz-answers`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ topic_id: topicId, question_index: questionIndex, selected_index: selectedIndex }),
    }).catch(() => {
      // Saving the quiz answer failing silently is fine — the student still sees
      // their answer this session; it just won't survive a reload this once.
    });
  };

  const card = item.kind === 'card' ? item.card : null;
  const enhanced = card?.enhanced || null;
  const showSimplified = simplifiedMode && !!enhanced;
  const displayTitle = showSimplified && enhanced ? enhanced.title : card?.title;
  const displayContent: CardContentBlock[] = showSimplified && enhanced ? enhanced.content : card?.content || [];
  const durationSeconds = card ? card.estimated_read_seconds : TOPIC_INTRO_SECONDS;
  const color = topicColor(item.topicIndex);
  const isContinuation = !!card && card.part_number > 1;
  const continuesNext = !!card && card.part_number < card.total_parts;
  const groupId = card?.group_id || null;
  const status = card?.status || null;
  const isSaved = card?.saved || false;
  const hasNotes = !!card?.content.some((b) => b.type === 'notes');

  // "Got it" marks the card understood, gives a quick checkmark, then moves on — but
  // tapping an already-understood card (e.g. after navigating back to it) just undoes
  // it in place, since forcing another advance while reviewing would be unexpected.
  const applyGotIt = () => {
    if (!groupId) return;
    if (status === 'got_it') {
      setCardStatus(groupId, null);
      return;
    }
    setCardStatus(groupId, 'got_it');
    setConfusedMessageVisible(false);
    setTimeout(() => nextItem(), 550);
  };

  const applyConfused = () => {
    if (!groupId) return;
    if (status === 'confused') {
      setCardStatus(groupId, null);
      setConfusedMessageVisible(false);
      return;
    }
    setCardStatus(groupId, 'confused');
    setConfusedMessageVisible(true);
  };

  const applySave = () => {
    if (!groupId) return;
    toggleCardSaved(groupId);
  };

  useEffect(() => {
    setConfusedMessageVisible(false);
    setActiveTermIndex(null);
  }, [item.id]);

  useEffect(() => {
    if (!confusedMessageVisible) return;
    const timer = setTimeout(() => setConfusedMessageVisible(false), 8000);
    return () => clearTimeout(timer);
  }, [confusedMessageVisible]);

  // Keyboard shortcuts for the active card only: G = Got it, C = Confused, S = Save.
  useEffect(() => {
    if (!isActive || item.kind !== 'card') return;
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target;
      if (target instanceof HTMLElement) {
        const tag = target.tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) return;
      }
      if (e.key === 'g' || e.key === 'G') {
        e.preventDefault();
        applyGotIt();
      } else if (e.key === 'c' || e.key === 'C') {
        e.preventDefault();
        applyConfused();
      } else if (e.key === 's' || e.key === 'S') {
        e.preventDefault();
        applySave();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive, item.kind, groupId, status, isSaved]);

  // Reset progress whenever this item becomes active again — not just on mount —
  // so revisiting an item doesn't keep stale state from last time.
  useEffect(() => {
    if (isActive) setProgress(0);
  }, [isActive, item.id]);

  // Cards should never need to scroll — pagination already targets a size that fits
  // the screen. This is only a last-resort safety net for an unusually tall render
  // (e.g. a huge table cell, or a very narrow/short viewport): first try a smaller
  // font, and only if that still doesn't fit, allow scrolling with a visible hint.
  useEffect(() => {
    if (!isActive) return;
    setOverflowState('fits');
    const el = contentRef.current;
    if (!el) return;
    const raf = requestAnimationFrame(() => {
      if (el.scrollHeight > el.clientHeight + 2) setOverflowState('shrunk');
    });
    return () => cancelAnimationFrame(raf);
  }, [isActive, item.id, showSimplified]);

  useEffect(() => {
    if (overflowState !== 'shrunk') return;
    const el = contentRef.current;
    if (!el) return;
    const raf = requestAnimationFrame(() => {
      if (el.scrollHeight > el.clientHeight + 2) setOverflowState('scroll');
    });
    return () => cancelAnimationFrame(raf);
  }, [overflowState]);

  // Autoscroll's read time always matches the text actually on screen right now —
  // the simplified version is usually shorter, so it should get less time, not
  // whatever the original lecturer's-text estimate was.
  const wordsShown = displayContent.reduce((sum, block) => {
    if (block.type === 'table') return sum + (block.rows || []).flat().join(' ').split(/\s+/).filter(Boolean).length;
    if (block.type === 'notes') return sum;
    return sum + (block.text || '').split(/\s+/).filter(Boolean).length;
  }, 0);
  const effectiveDurationSeconds = card ? Math.min(60, Math.max(5, Math.round((wordsShown / 200) * 60))) : durationSeconds;

  useEffect(() => {
    if (!isActive || !isPlaying || !autoscroll) return;

    const interval = 100;
    const totalSteps = effectiveDurationSeconds * 10;
    const increment = 100 / totalSteps;

    const timer = setInterval(() => {
      setProgress((prev) => {
        const next = prev + increment;
        if (next >= 100) {
          clearInterval(timer);
          setTimeout(() => (isLast ? finish() : nextItem()), 300);
          return 100;
        }
        return next;
      });
    }, interval);

    return () => clearInterval(timer);
  }, [isActive, isPlaying, autoscroll, effectiveDurationSeconds, item.id, isLast, nextItem, finish]);

  const textVariants = {
    hidden: { opacity: 0, y: shouldReduceMotion ? 0 : 16 },
    visible: { opacity: 1, y: 0, transition: { duration: shouldReduceMotion ? 0 : 0.4, ease: 'easeOut' } },
    exit: { opacity: 0, y: shouldReduceMotion ? 0 : -16, transition: { duration: shouldReduceMotion ? 0 : 0.25, ease: 'easeIn' } },
  };

  if (!isActive) return null;

  const shrink = overflowState !== 'fits';

  return (
    <div className="relative h-full w-full overflow-hidden">
      {autoscroll && item.kind !== 'quiz_check' && (
        <div className="absolute top-2 left-2 right-2 h-1 bg-gray-800 rounded-full overflow-hidden z-10">
          <motion.div className="h-full bg-white" style={{ width: `${progress}%` }} transition={{ ease: 'linear' }} />
        </div>
      )}

      <AnimatePresence mode="wait">
        {item.kind === 'topic_intro' ? (
          <motion.div
            key={item.id}
            className="absolute inset-x-0 flex flex-col items-center justify-center text-center px-8"
            style={{ top: CONTENT_TOP, bottom: CONTENT_BOTTOM }}
            variants={textVariants}
            initial="hidden"
            animate="visible"
            exit="exit"
          >
            <p className={`text-xs font-bold uppercase tracking-widest mb-3 ${color.text}`}>
              Topic {item.topicIndex + 1} of {item.totalTopics}
            </p>
            <h2 className="text-2xl sm:text-3xl font-bold text-white leading-snug [overflow-wrap:anywhere]">
              {item.topic.title}
            </h2>
            <p className="text-sm text-white/60 mt-3">
              {item.topic.cards.length} card{item.topic.cards.length === 1 ? '' : 's'}
            </p>
          </motion.div>
        ) : item.kind === 'quiz_check' ? (
          <QuizCheckCard
            key={item.id}
            topic={item.topic}
            color={color}
            answers={quizAnswers[item.topic.id] || []}
            onAnswer={(questionIndex, selectedIndex) => handleAnswerQuiz(item.topic.id, questionIndex, selectedIndex)}
            onReviewCard={(gid) => jumpToCardByGroupId(gid)}
            onMarkConfused={(gid) => setCardStatus(gid, 'confused')}
            contentTop={CONTENT_TOP}
            contentBottom={CONTENT_BOTTOM}
          />
        ) : (
          <motion.div
            key={item.id}
            ref={contentRef}
            className={`absolute inset-x-0 px-14 ${overflowState === 'scroll' ? 'overflow-y-auto' : 'overflow-hidden'}`}
            style={{ top: CONTENT_TOP, bottom: CONTENT_BOTTOM }}
            variants={textVariants}
            initial="hidden"
            animate="visible"
            exit="exit"
          >
            <div className="max-w-full">
              <div className="flex items-center gap-1.5 mb-2.5 max-w-full flex-wrap">
                <div
                  className={`inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded-full border min-w-0 ${color.text} ${color.bg} ${color.border}`}
                >
                  <span className="truncate" title={item.topic.title}>
                    {item.topic.title}
                  </span>
                </div>

                {status === 'got_it' && (
                  <span className="flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 shrink-0">
                    <FaCheckCircle className="w-3 h-3" />
                    Got it
                  </span>
                )}
                {status === 'confused' && (
                  <span className="flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 shrink-0">
                    <FaQuestionCircle className="w-3 h-3" />
                    Confused
                  </span>
                )}
                {isSaved && (
                  <span className="flex items-center justify-center w-6 h-6 rounded-full bg-sky-500/15 text-sky-300 border border-sky-500/30 shrink-0">
                    <FaBookmark className="w-3 h-3" />
                  </span>
                )}

                {enhanced && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      toggleSimplifiedMode();
                    }}
                    className="ml-auto flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1 rounded-full border border-white/15 bg-white/5 hover:bg-white/10 text-white/80 shrink-0 transition-colors"
                  >
                    {showSimplified ? 'Simplified' : "Lecturer's original"}
                  </button>
                )}
              </div>

              {showSimplified && (
                <p className="flex items-center gap-1.5 text-[10px] text-white/40 mb-2">
                  <FaRobot className="w-3 h-3 shrink-0" />
                  Simplified by AI · may contain mistakes, check the original if unsure
                </p>
              )}

              {isContinuation && (
                <p className="text-[11px] text-white/40 italic mb-1">Continued from previous card</p>
              )}

              <h2
                className={`font-semibold text-white leading-snug mb-1 [overflow-wrap:anywhere] ${
                  shrink ? 'text-lg sm:text-xl' : 'text-xl sm:text-2xl'
                }`}
              >
                {displayTitle}
              </h2>

              {card && card.total_parts > 1 && (
                <p className="text-[11px] text-white/50 font-medium mb-3">
                  Part {card.part_number} of {card.total_parts}
                </p>
              )}

              <div className="space-y-2.5 text-left">
                {displayContent.map((block, idx) => {
                  if (block.type === 'notes') {
                    return (
                      <button
                        key={idx}
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          openNotesSheet();
                        }}
                        className={`flex items-center gap-2 rounded-xl border border-white/10 bg-white/5 hover:bg-white/10 transition-colors px-3.5 py-2.5 text-white/70 hover:text-white/90 ${
                          shrink ? 'text-xs' : 'text-sm'
                        }`}
                      >
                        <FaRegStickyNote className="w-3.5 h-3.5 shrink-0" />
                        <span className="font-semibold">Lecturer&apos;s notes</span>
                      </button>
                    );
                  }

                  if (block.type === 'table' && block.rows) {
                    return (
                      <div key={idx} className="overflow-x-auto rounded-lg border border-white/10">
                        <table className={`w-full text-white/85 ${shrink ? 'text-xs' : 'text-sm'}`}>
                          <tbody>
                            {block.rows.map((row, rowIdx) => (
                              <tr key={rowIdx} className={rowIdx === 0 ? 'bg-white/10 font-semibold' : 'odd:bg-white/[0.03]'}>
                                {row.map((cell, cellIdx) => (
                                  <td key={cellIdx} className="px-3 py-2 border-b border-white/5 [overflow-wrap:anywhere]">
                                    {cell}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    );
                  }

                  if (block.type === 'subheading') {
                    const Icon = labelIcon(block.text || '');
                    return (
                      <p
                        key={idx}
                        className={`flex items-center gap-1.5 font-bold uppercase tracking-wide text-sky-300 pt-1 ${
                          shrink ? 'text-[10px]' : 'text-xs'
                        }`}
                      >
                        {Icon ? <Icon className="w-3.5 h-3.5 shrink-0" /> : <span className="w-1.5 h-1.5 rounded-full bg-sky-400 shrink-0" />}
                        <span className="[overflow-wrap:anywhere]">{block.text}</span>
                      </p>
                    );
                  }

                  if (block.type === 'list_item') {
                    return (
                      <p
                        key={idx}
                        style={{ marginLeft: `${(block.level || 0) * 1.1}rem` }}
                        className={`text-white/90 leading-relaxed [overflow-wrap:anywhere] flex gap-2 ${
                          shrink ? 'text-sm' : 'text-base'
                        }`}
                      >
                        <span className="text-white/40 shrink-0">•</span>
                        <span>{block.text}</span>
                      </p>
                    );
                  }

                  return (
                    <p key={idx} className={`text-white/90 leading-relaxed [overflow-wrap:anywhere] ${shrink ? 'text-sm' : 'text-base'}`}>
                      {block.text}
                    </p>
                  );
                })}
              </div>

              {showSimplified && enhanced && enhanced.key_terms.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-3">
                  {enhanced.key_terms.map((term, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setActiveTermIndex(activeTermIndex === idx ? null : idx);
                      }}
                      className="text-xs font-medium px-2.5 py-1 rounded-full bg-violet-500/15 border border-violet-500/30 text-violet-200 hover:bg-violet-500/25 transition-colors"
                    >
                      {term.term}
                    </button>
                  ))}
                </div>
              )}
              {showSimplified && enhanced && activeTermIndex !== null && enhanced.key_terms[activeTermIndex] && (
                <p className="mt-2 text-xs text-violet-200/90 bg-violet-500/10 border border-violet-500/20 rounded-lg px-3 py-2 [overflow-wrap:anywhere]">
                  <strong>{enhanced.key_terms[activeTermIndex].term}:</strong> {enhanced.key_terms[activeTermIndex].definition}
                </p>
              )}

              {showSimplified && enhanced && enhanced.example && (
                <div className="mt-3 rounded-xl border border-emerald-500/20 bg-emerald-500/10 px-3.5 py-2.5">
                  <p className="text-[10px] font-bold uppercase tracking-wide text-emerald-300 mb-1">Example</p>
                  <p className="text-sm text-emerald-100/90 [overflow-wrap:anywhere]">{enhanced.example}</p>
                </div>
              )}

              {overflowState === 'scroll' && (
                <p className="flex items-center justify-center gap-1.5 text-[11px] text-white/50 mt-3 pb-2">
                  <FiArrowDown className="w-3 h-3" />
                  <span>Scroll for more</span>
                </p>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Confused feedback — transient, floats just above the action row */}
      <AnimatePresence>
        {item.kind === 'card' && confusedMessageVisible && (
          <motion.div
            initial={{ opacity: 0, y: shouldReduceMotion ? 0 : 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: shouldReduceMotion ? 0 : 0.2 }}
            className="absolute inset-x-4 z-20 rounded-xl border border-amber-500/30 bg-[#1a1408]/95 px-4 py-3 text-center shadow-lg"
            style={{ bottom: BOTTOM_ACTIONS_HEIGHT + BOTTOM_ZONE_HEIGHT + 8 }}
          >
            <p className="text-sm text-amber-200 font-medium">No problem, we&apos;ll bring this back in your review.</p>
            <div className="flex items-center justify-center gap-4 mt-2">
              {groupId && card && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    setConfusedMessageVisible(false);
                    openExplainSheet(groupId, card.title);
                  }}
                  className="text-xs font-semibold text-amber-300 hover:text-amber-200 underline underline-offset-2"
                >
                  Explain it simpler
                </button>
              )}
              {hasNotes && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    setConfusedMessageVisible(false);
                    openNotesSheet();
                  }}
                  className="text-xs font-semibold text-amber-300 hover:text-amber-200 underline underline-offset-2"
                >
                  See lecturer&apos;s notes
                </button>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {item.kind === 'card' && (
        <div
          className="absolute inset-x-0 flex items-center justify-center gap-2 px-3 z-10"
          style={{ bottom: BOTTOM_ZONE_HEIGHT, height: BOTTOM_ACTIONS_HEIGHT }}
        >
          <button
            onClick={(e) => {
              e.stopPropagation();
              applyGotIt();
            }}
            aria-pressed={status === 'got_it'}
            aria-label="Got it — mark this card understood"
            className={`flex-1 max-w-[120px] h-11 flex items-center justify-center gap-1.5 rounded-full text-xs font-semibold border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
              status === 'got_it'
                ? 'bg-emerald-600 border-emerald-500 text-white'
                : 'bg-gray-800/60 border-white/10 text-white/80 hover:bg-gray-700/70'
            }`}
          >
            <FiCheck className="w-4 h-4 shrink-0" />
            <span>Got it</span>
          </button>

          <button
            onClick={(e) => {
              e.stopPropagation();
              applyConfused();
            }}
            aria-pressed={status === 'confused'}
            aria-label="Confused — mark this card for review"
            className={`flex-1 max-w-[120px] h-11 flex items-center justify-center gap-1.5 rounded-full text-xs font-semibold border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
              status === 'confused'
                ? 'bg-amber-600 border-amber-500 text-white'
                : 'bg-gray-800/60 border-white/10 text-white/80 hover:bg-gray-700/70'
            }`}
          >
            <FiHelpCircle className="w-4 h-4 shrink-0" />
            <span>Confused</span>
          </button>

          <button
            onClick={(e) => {
              e.stopPropagation();
              applySave();
            }}
            aria-pressed={isSaved}
            aria-label="Save this card for revision"
            className={`flex-1 max-w-[120px] h-11 flex items-center justify-center gap-1.5 rounded-full text-xs font-semibold border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
              isSaved
                ? 'bg-sky-600 border-sky-500 text-white'
                : 'bg-gray-800/60 border-white/10 text-white/80 hover:bg-gray-700/70'
            }`}
          >
            <FiBookmark className="w-4 h-4 shrink-0" />
            <span>Save</span>
          </button>
        </div>
      )}

      {/* Bottom zone: Finish button (ReelPlayer, last item only) or the
          continuation hint — never both, and always the same reserved height so
          nothing shifts when a card happens to be the last one. */}
      {item.kind === 'card' && continuesNext && !isLast && (
        <div
          className="absolute inset-x-0 flex items-center justify-center px-6 z-10"
          style={{ bottom: 0, height: BOTTOM_ZONE_HEIGHT }}
        >
          <p className="flex items-center gap-1.5 text-xs text-white/50">
            <span>Continues on next card</span>
            <FiArrowRight className="w-3.5 h-3.5" />
          </p>
        </div>
      )}
    </div>
  );
};

interface QuizCheckCardProps {
  topic: { id: string; title: string; quick_check?: { question: string; options: string[]; correct_index: number; explanation: string; group_id: string | null }[] | null };
  color: { text: string; bg: string; border: string };
  answers: (number | null)[];
  onAnswer: (questionIndex: number, selectedIndex: number) => void;
  onReviewCard: (groupId: string) => void;
  onMarkConfused: (groupId: string) => void;
  contentTop: number;
  contentBottom: number;
}

const QuizCheckCard: React.FC<QuizCheckCardProps> = ({
  topic,
  color,
  answers,
  onAnswer,
  onReviewCard,
  onMarkConfused,
  contentTop,
  contentBottom,
}) => {
  const questions = topic.quick_check || [];

  return (
    <motion.div
      className="absolute inset-x-0 px-6 overflow-y-auto"
      style={{ top: contentTop, bottom: contentBottom }}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
    >
      <div
        className={`inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded-full border mb-3 ${color.text} ${color.bg} ${color.border}`}
      >
        Quick check
      </div>
      <h2 className="text-xl font-bold text-white mb-1">{topic.title}</h2>
      <p className="text-xs text-white/50 mb-4">Answer from memory — you can skip any question.</p>

      <div className="space-y-5 pb-6">
        {questions.map((question, qIndex) => {
          const selected = answers[qIndex];
          const isAnswered = selected !== null && selected !== undefined;
          const isCorrect = isAnswered && selected === question.correct_index;

          return (
            <div key={qIndex} className="rounded-xl border border-white/10 bg-white/5 p-3.5">
              <p className="text-sm font-semibold text-white mb-2.5 [overflow-wrap:anywhere]">
                {qIndex + 1}. {question.question}
              </p>
              <div className="space-y-1.5">
                {question.options.map((option, oIndex) => {
                  const isSelected = selected === oIndex;
                  const isRightAnswer = oIndex === question.correct_index;
                  let classes = 'border-white/10 bg-white/5 text-white/80 hover:bg-white/10';
                  if (isAnswered && isRightAnswer) classes = 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200';
                  else if (isAnswered && isSelected) classes = 'border-red-500/50 bg-red-500/15 text-red-200';

                  return (
                    <button
                      key={oIndex}
                      type="button"
                      disabled={isAnswered}
                      onClick={(e) => {
                        e.stopPropagation();
                        onAnswer(qIndex, oIndex);
                        if (oIndex !== question.correct_index && question.group_id) {
                          onMarkConfused(question.group_id);
                        }
                      }}
                      className={`w-full text-left text-xs px-3 py-2.5 rounded-lg border transition-colors min-h-[44px] ${classes}`}
                    >
                      {option}
                    </button>
                  );
                })}
              </div>

              {isAnswered && (
                <div className="mt-2.5 pt-2.5 border-t border-white/10">
                  <p className={`text-xs font-semibold mb-1 ${isCorrect ? 'text-emerald-300' : 'text-amber-300'}`}>
                    {isCorrect ? 'Correct! Nice work.' : 'Not quite.'}
                  </p>
                  <p className="text-xs text-white/60 [overflow-wrap:anywhere]">{question.explanation}</p>
                  {!isCorrect && question.group_id && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onReviewCard(question.group_id as string);
                      }}
                      className="mt-2 text-xs font-semibold text-sky-400 hover:text-sky-300 underline underline-offset-2"
                    >
                      Review this card
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </motion.div>
  );
};

export default Reel;
