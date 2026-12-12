"use client";

import { useState } from 'react';
import { motion } from 'framer-motion';
import { FiCheck, FiFlag, FiX } from 'react-icons/fi';
import {
  FINAL_CHECK_MAX_QUESTIONS,
  QuickCheckQuestion,
  QuizContext,
  QuizResult,
  QuizResults,
  Topic,
  topicColor,
} from '../../store/useReelStore';

interface QuickCheckRoundProps {
  mode: QuizContext;
  /** The topic this screen belongs to (for 'final', the last topic; only used for colour). */
  topic: Topic;
  topicIndex: number;
  /** All topics in the material, for the Final check. */
  topics: Topic[];
  quizResults: QuizResults;
  contentTop: number;
  contentBottom: number;
  isLast: boolean;
  onSubmit: (topicId: string, questionIndex: number, selectedIndex: number, context: QuizContext) => Promise<QuizResult | null>;
  onReport: (topicId: string, questionIndex: number, reason: string | null) => Promise<boolean>;
  onReviewCard: (groupId: string) => void;
  onMarkConfused: (groupId: string) => void;
  /** Leave this screen (next item, or finish if it's the last one). */
  onContinue: () => void;
}

interface Entry {
  key: string;
  topicId: string;
  topicTitle: string;
  topicIndex: number;
  question: QuickCheckQuestion;
}

interface QuestionState {
  selected: number | null;
  result: QuizResult | null;
  checking: boolean;
  /** Answers given on this screen. One retry is allowed before the answer is shown. */
  tries: number;
  revealed: boolean;
  /** Options already tried and wrong, disabled on the retry. */
  ruledOut: number[];
  error: string | null;
}

const EMPTY: QuestionState = { selected: null, result: null, checking: false, tries: 0, revealed: false, ruledOut: [], error: null };

const REPORT_REASONS = [
  'More than one answer looks right',
  'The marked answer is wrong',
  "It's not about my material",
  'The question is confusing',
];

// Deterministic per-question option order. AI-written questions tend to put the
// right answer first; shuffling (stably, so it doesn't jump around on re-render or
// reload) stops "always pick A" from working.
function shuffledOrder(seedText: string, count: number): number[] {
  let seed = 0;
  for (let i = 0; i < seedText.length; i++) seed = (Math.imul(31, seed) + seedText.charCodeAt(i)) | 0;
  const random = () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const order = Array.from({ length: count }, (_, i) => i);
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [order[i], order[j]] = [order[j], order[i]];
  }
  return order;
}

function buildEntries(mode: QuizContext, topic: Topic, topicIndex: number, topics: Topic[], results: QuizResults): Entry[] {
  const entriesFor = (t: Topic, index: number) =>
    (t.quick_check || []).map((question) => ({
      key: `${t.id}:${question.index}`,
      topicId: t.id,
      topicTitle: t.title,
      topicIndex: index,
      question,
    }));
  const latest = (e: Entry) => results[e.topicId]?.[String(e.question.index)];

  if (mode === 'topic') return entriesFor(topic, topicIndex);
  if (mode === 'review') return entriesFor(topic, topicIndex).filter((e) => latest(e)?.correct === false);

  // Final check: missed first, then never answered, then the ones they got right.
  const all = topics.flatMap((t, i) => entriesFor(t, i));
  const missed = all.filter((e) => latest(e)?.correct === false);
  const unanswered = all.filter((e) => !latest(e));
  const right = all.filter((e) => latest(e)?.correct === true);
  return [...missed, ...unanswered, ...right].slice(0, FINAL_CHECK_MAX_QUESTIONS);
}

export default function QuickCheckRound({
  mode,
  topic,
  topicIndex,
  topics,
  quizResults,
  contentTop,
  contentBottom,
  isLast,
  onSubmit,
  onReport,
  onReviewCard,
  onMarkConfused,
  onContinue,
}: QuickCheckRoundProps) {
  // Fixed when the screen opens, so questions don't reorder while being answered.
  const [entries] = useState(() => buildEntries(mode, topic, topicIndex, topics, quizResults));
  // The topic's own quick check shows earlier answers as they were; Review and the
  // Final check always start fresh, since asking again is the point.
  const [states, setStates] = useState<Record<string, QuestionState>>(() => {
    if (mode !== 'topic') return {};
    const initial: Record<string, QuestionState> = {};
    entries.forEach((e) => {
      const r = quizResults[e.topicId]?.[String(e.question.index)];
      if (r) initial[e.key] = { ...EMPTY, selected: r.selected_index, result: r, tries: 1, revealed: true };
    });
    return initial;
  });
  const [reported, setReported] = useState<Record<string, 'open' | 'sending' | 'done' | 'failed'>>({});

  const update = (key: string, patch: Partial<QuestionState>) =>
    setStates((prev) => ({ ...prev, [key]: { ...(prev[key] || EMPTY), ...patch } }));

  const visible = entries.filter((e) => reported[e.key] !== 'done');
  const finishedCount = visible.filter((e) => {
    const st = states[e.key];
    return st?.result && (st.result.correct || st.revealed || st.tries >= 2);
  }).length;
  const correctCount = visible.filter((e) => states[e.key]?.result?.correct).length;
  const allDone = visible.length > 0 && finishedCount === visible.length;

  const answer = async (entry: Entry, optionIndex: number) => {
    const current = states[entry.key] || EMPTY;
    if (current.checking) return;
    update(entry.key, { selected: optionIndex, checking: true, error: null });
    const result = await onSubmit(entry.topicId, entry.question.index, optionIndex, mode);
    if (!result) {
      update(entry.key, { selected: null, checking: false, error: "Couldn't check your answer. Check your connection and try again." });
      return;
    }
    const tries = current.tries + 1;
    update(entry.key, { result, checking: false, tries });
    // First miss on this screen: bring the card it tests back in Review. Not during
    // Review itself: adding a card there would shift the screen the learner is on.
    if (!result.correct && tries === 1 && mode !== 'review' && entry.question.group_id) {
      onMarkConfused(entry.question.group_id);
    }
  };

  const tryAgain = (entry: Entry) => {
    const current = states[entry.key] || EMPTY;
    update(entry.key, {
      selected: null,
      result: null,
      ruledOut: current.selected !== null ? [...current.ruledOut, current.selected] : current.ruledOut,
    });
  };

  const report = async (entry: Entry, reason: string) => {
    setReported((prev) => ({ ...prev, [entry.key]: 'sending' }));
    const ok = await onReport(entry.topicId, entry.question.index, reason);
    setReported((prev) => ({ ...prev, [entry.key]: ok ? 'done' : 'failed' }));
  };

  const heading = mode === 'final' ? 'Final check' : mode === 'review' ? 'Review · Quick check' : 'Quick check';
  const color = topicColor(topicIndex);
  const subtitle =
    mode === 'final'
      ? 'Questions from the whole material, starting with the ones you missed. Answer from memory.'
      : mode === 'review'
        ? 'The questions you missed last time. Have another go.'
        : 'Answer from memory. You can skip any question.';

  return (
    <motion.div
      className="absolute inset-x-0 px-6 md:px-24 overflow-y-auto"
      style={{ top: contentTop, bottom: contentBottom }}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      onClick={(e) => e.stopPropagation()}
    >
      <div className={`inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded-full border mb-3 ${color.text} ${color.bg} ${color.border}`}>
        {heading}
      </div>
      <h2 className="text-xl font-bold text-white mb-1">{mode === 'final' ? 'How much do you remember?' : topic.title}</h2>
      <p className="text-xs text-white/50 mb-2">{subtitle}</p>
      {visible.length > 0 && (
        <p className="text-xs text-white/60 mb-4" aria-live="polite">
          {finishedCount} of {visible.length} answered
          {finishedCount > 0 && ` · ${correctCount} right`}
        </p>
      )}

      <div className="space-y-5 pb-6">
        {entries.map((entry, position) => {
          const reportState = reported[entry.key];
          if (reportState === 'done') {
            return (
              <div key={entry.key} className="rounded-xl border border-white/10 bg-white/5 p-3.5 text-xs text-white/60">
                Thanks for reporting it. This question has been removed and won&apos;t count toward your score.
              </div>
            );
          }

          const st = states[entry.key] || EMPTY;
          const { question } = entry;
          const order = shuffledOrder(`${entry.topicId}:${question.index}:${question.question}`, question.options.length);
          const result = st.result;
          const wrongWithRetry = result && !result.correct && st.tries === 1 && !st.revealed;
          const showAnswer = result && (result.correct || st.revealed || st.tries >= 2);
          const locked = st.checking || !!result;

          return (
            <div key={entry.key} className="rounded-xl border border-white/10 bg-white/5 p-3.5">
              <div className="flex items-start justify-between gap-2 mb-2.5">
                <div className="min-w-0">
                  <p className="text-[11px] text-white/45 mb-1">
                    Question {position + 1} of {entries.length}
                    {mode === 'final' && <span> · {entry.topicTitle}</span>}
                  </p>
                  <p className="text-sm font-semibold text-white [overflow-wrap:anywhere]">{question.question}</p>
                </div>
                <button
                  type="button"
                  aria-label="Report a problem with this question"
                  title="Report a problem with this question"
                  disabled={reportState === 'sending'}
                  onClick={() =>
                    setReported((prev) => {
                      const next = { ...prev };
                      if (next[entry.key] === 'open') delete next[entry.key];
                      else next[entry.key] = 'open';
                      return next;
                    })
                  }
                  className="shrink-0 p-1.5 rounded-full text-white/35 hover:text-amber-300 hover:bg-white/10"
                >
                  <FiFlag className="w-3.5 h-3.5" />
                </button>
              </div>

              {(reportState === 'open' || reportState === 'sending' || reportState === 'failed') && (
                <div className="mb-3 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 space-y-1.5">
                  <p className="text-xs text-amber-200 font-semibold">What&apos;s wrong with this question?</p>
                  <div className="flex flex-wrap gap-1.5">
                    {REPORT_REASONS.map((reason) => (
                      <button
                        key={reason}
                        type="button"
                        disabled={reportState === 'sending'}
                        onClick={() => report(entry, reason)}
                        className="text-[11px] px-2.5 py-1 rounded-full border border-white/15 text-white/80 hover:bg-white/10 disabled:opacity-50"
                      >
                        {reason}
                      </button>
                    ))}
                  </div>
                  {reportState === 'failed' && <p className="text-[11px] text-red-300">Couldn&apos;t send that. Please try again.</p>}
                </div>
              )}

              <div className="space-y-1.5">
                {order.map((oIndex) => {
                  const isSelected = st.selected === oIndex;
                  const isRuledOut = st.ruledOut.includes(oIndex);
                  const isRightAnswer = showAnswer && result?.correct_index === oIndex;
                  let classes = 'border-white/10 bg-white/5 text-white/80 hover:bg-white/10';
                  if (isRightAnswer) classes = 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200';
                  else if (result && isSelected) classes = 'border-red-500/50 bg-red-500/15 text-red-200';
                  else if (st.checking && isSelected) classes = 'border-sky-500/50 bg-sky-500/10 text-sky-200';
                  else if (isRuledOut) classes = 'border-white/5 bg-transparent text-white/30 line-through';

                  return (
                    <button
                      key={oIndex}
                      type="button"
                      disabled={locked || isRuledOut}
                      onClick={() => answer(entry, oIndex)}
                      className={`w-full flex items-center justify-between gap-2 text-left text-xs px-3 py-2.5 rounded-lg border transition-colors min-h-[44px] disabled:cursor-default ${classes}`}
                    >
                      <span>{question.options[oIndex]}</span>
                      {isRightAnswer && <FiCheck className="w-4 h-4 shrink-0" />}
                      {result && isSelected && !result.correct && <FiX className="w-4 h-4 shrink-0" />}
                    </button>
                  );
                })}
              </div>

              {st.checking && <p className="mt-2 text-xs text-white/50">Checking…</p>}
              {st.error && <p className="mt-2 text-xs text-red-300">{st.error}</p>}

              {wrongWithRetry && (
                <div className="mt-2.5 pt-2.5 border-t border-white/10 space-y-2">
                  <p className="text-xs font-semibold text-amber-300">Not quite. Have another go?</p>
                  <div className="flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      onClick={() => tryAgain(entry)}
                      className="text-xs font-semibold px-3 py-1.5 rounded-full bg-white/10 hover:bg-white/15 text-white"
                    >
                      Try again
                    </button>
                    <button
                      type="button"
                      onClick={() => update(entry.key, { revealed: true })}
                      className="text-xs font-semibold text-white/60 hover:text-white underline underline-offset-2"
                    >
                      Show answer
                    </button>
                    {question.group_id && (
                      <button
                        type="button"
                        onClick={() => onReviewCard(question.group_id as string)}
                        className="text-xs font-semibold text-sky-400 hover:text-sky-300 underline underline-offset-2"
                      >
                        Review this card
                      </button>
                    )}
                  </div>
                </div>
              )}

              {showAnswer && result && (
                <div className="mt-2.5 pt-2.5 border-t border-white/10">
                  <p className={`text-xs font-semibold mb-1 ${result.correct ? 'text-emerald-300' : 'text-amber-300'}`}>
                    {result.correct ? (st.tries > 1 ? 'Got it on the second try!' : 'Correct! Nice work.') : 'Here’s the answer.'}
                  </p>
                  <p className="text-xs text-white/60 [overflow-wrap:anywhere]">{result.explanation}</p>
                  {!result.correct && question.group_id && (
                    <button
                      type="button"
                      onClick={() => onReviewCard(question.group_id as string)}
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

        {visible.length === 0 && (
          <p className="text-sm text-white/60">No questions left here.</p>
        )}

        <div className="flex flex-col items-center gap-2 pt-1">
          {allDone && mode === 'final' && (
            <p className="text-sm text-white/80 font-semibold">
              You got {correctCount} of {visible.length} right.
            </p>
          )}
          <button
            type="button"
            onClick={onContinue}
            className={`h-10 px-5 rounded-full text-xs font-semibold transition-colors ${
              allDone || visible.length === 0
                ? 'bg-grape hover:brightness-110 text-on-accent'
                : 'bg-white/10 hover:bg-white/15 text-white'
            }`}
          >
            {allDone || visible.length === 0
              ? isLast
                ? 'Finish'
                : 'Continue'
              : mode === 'final'
                ? 'Skip final check'
                : 'Skip quick check'}
          </button>
        </div>
      </div>
    </motion.div>
  );
}
