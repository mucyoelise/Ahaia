"use client";

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  FiArrowRight,
  FiBookOpen,
  FiCalendar,
  FiCheck,
  FiChevronDown,
  FiChevronUp,
  FiFileText,
  FiMoreVertical,
  FiPause,
  FiPlay,
  FiPlus,
  FiSettings,
  FiTarget,
  FiTrash2,
  FiX,
} from 'react-icons/fi';
import { BsPinAngleFill, BsPinAngle } from 'react-icons/bs';
import ManageTopicsDrawer from './ManageTopicsDrawer';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

type TopicState = 'active' | 'paused' | 'completed';

export interface PursuedTopic {
  topic_id: number;
  name: string;
  state: TopicState;
  pinned: boolean;
  position: number;
  goal_mastery: number | null;
  target_date: string | null;
  document_count: number;
  mastery: number | null;
  status: 'not_started' | 'learning' | 'improving' | 'mastered';
  attempt_count: number;
  quiz_attempt_count: number;
  quick_check_count: number;
  correct_count: number;
  last_attempt_at: string | null;
}

interface PursuingTopicsProps {
  token: string | null;
  /** Bump to make the section re-fetch (e.g. after an upload is filed under a topic). */
  refreshKey?: number;
  /** Optional control of the "Manage your topics" panel, so other parts of the page can open it. */
  manageOpen?: boolean;
  onManageOpenChange?: (open: boolean) => void;
}

const TABS: { key: TopicState; label: string }[] = [
  { key: 'active', label: 'Active' },
  { key: 'paused', label: 'Paused' },
  { key: 'completed', label: 'Completed' },
];

const GOAL_OPTIONS = [50, 60, 70, 80, 90, 100];

const statusClasses = (status: PursuedTopic['status']) =>
  status === 'mastered'
    ? 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
    : status === 'improving'
      ? 'text-amber-400 bg-amber-500/10 border-amber-500/30'
      : status === 'learning'
        ? 'text-sky-400 bg-sky-500/10 border-sky-500/30'
        : 'text-slate-400 bg-slate-800 border-slate-700';

function formatDue(targetDate: string) {
  const due = new Date(`${targetDate}T23:59:59`);
  const days = Math.ceil((due.getTime() - Date.now()) / 86_400_000);
  const label = due.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  if (days < 0) return { text: `Overdue · ${label}`, tone: 'text-red-400 bg-red-500/10 border-red-500/30' };
  if (days <= 7) return { text: `Due ${label}`, tone: 'text-amber-400 bg-amber-500/10 border-amber-500/30' };
  return { text: `Due ${label}`, tone: 'text-slate-400 bg-slate-800 border-slate-700' };
}

export default function PursuingTopics({
  token,
  refreshKey = 0,
  manageOpen: manageOpenProp,
  onManageOpenChange,
}: PursuingTopicsProps) {
  const [topics, setTopics] = useState<PursuedTopic[]>([]);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<TopicState>('active');
  const [menuFor, setMenuFor] = useState<number | null>(null);
  const [goalFor, setGoalFor] = useState<PursuedTopic | null>(null);
  const [removeFor, setRemoveFor] = useState<PursuedTopic | null>(null);
  const [manageOpenLocal, setManageOpenLocal] = useState(false);
  const manageOpen = manageOpenProp ?? manageOpenLocal;
  const setManageOpen = (open: boolean) => {
    setManageOpenLocal(open);
    onManageOpenChange?.(open);
  };
  const [error, setError] = useState<string | null>(null);

  const authHeaders = useMemo(
    () => ({ 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }),
    [token]
  );

  const load = useCallback(async () => {
    if (!token) {
      setLoading(false);
      return;
    }
    try {
      const response = await fetch(`${API_URL}/me/topics`, { headers: authHeaders });
      if (response.ok) setTopics((await response.json()).topics);
    } catch {
      // keep whatever we had; the section simply doesn't update
    } finally {
      setLoading(false);
    }
  }, [token, authHeaders]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  // Close the card menu on outside click / Escape.
  useEffect(() => {
    if (menuFor === null) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent && e.key !== 'Escape') return;
      if (e instanceof PointerEvent && (e.target as HTMLElement).closest('[data-topic-menu]')) return;
      setMenuFor(null);
    };
    document.addEventListener('pointerdown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('pointerdown', close);
      document.removeEventListener('keydown', close);
    };
  }, [menuFor]);

  const counts = useMemo(() => {
    const c: Record<TopicState, number> = { active: 0, paused: 0, completed: 0 };
    topics.forEach((t) => (c[t.state] += 1));
    return c;
  }, [topics]);

  const shown = useMemo(() => topics.filter((t) => t.state === tab), [topics, tab]);

  // Optimistic update, then re-sync from the server either way.
  const patchTopic = async (topicId: number, changes: Partial<PursuedTopic>) => {
    setError(null);
    setTopics((prev) => prev.map((t) => (t.topic_id === topicId ? { ...t, ...changes } : t)));
    try {
      const response = await fetch(`${API_URL}/me/topics/${topicId}`, {
        method: 'PATCH',
        headers: authHeaders,
        body: JSON.stringify(changes),
      });
      if (!response.ok) setError('That change could not be saved. Please try again.');
    } catch {
      setError('Could not reach the server. Please try again.');
    }
    load();
  };

  const removeTopic = async (topicId: number) => {
    setError(null);
    setTopics((prev) => prev.filter((t) => t.topic_id !== topicId));
    try {
      await fetch(`${API_URL}/me/topics/${topicId}`, { method: 'DELETE', headers: authHeaders });
    } catch {
      setError('Could not reach the server. Please try again.');
    }
    load();
  };

  const moveTopic = async (index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= shown.length) return;
    const reordered = [...shown];
    [reordered[index], reordered[target]] = [reordered[target], reordered[index]];
    const shownIds = new Set(reordered.map((t) => t.topic_id));
    const fullOrder = [
      ...reordered.map((t) => t.topic_id),
      ...[...topics].sort((a, b) => a.position - b.position).filter((t) => !shownIds.has(t.topic_id)).map((t) => t.topic_id),
    ];
    setTopics((prev) => {
      const pos = new Map(fullOrder.map((id, i) => [id, i]));
      return prev
        .map((t) => ({ ...t, position: pos.get(t.topic_id) ?? t.position }))
        .sort((a, b) => Number(b.pinned) - Number(a.pinned) || a.position - b.position);
    });
    try {
      await fetch(`${API_URL}/me/topics/order`, {
        method: 'PUT',
        headers: authHeaders,
        body: JSON.stringify({ topic_ids: fullOrder }),
      });
    } catch {
      setError('Could not save the new order.');
    }
    load();
  };

  return (
    <section className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-xl sm:text-2xl font-bold text-white tracking-tight flex items-center gap-2">
            <FiBookOpen className="text-sky-400" />
            <span>Courses &amp; Topics Currently Pursuing</span>
          </h2>
          <p className="text-slate-400 text-xs sm:text-sm">
            The topics you&apos;ve chosen to focus on. Pin, pause, set goals, or add new ones any time.
          </p>
        </div>

        <div className="flex items-center gap-4 self-start sm:self-auto">
          {token && (
            <button
              type="button"
              onClick={() => setManageOpen(true)}
              className="text-xs font-semibold flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/5 border border-slate-700 text-slate-200 hover:border-slate-500 transition-colors"
            >
              <FiSettings className="w-3.5 h-3.5" />
              <span>Manage topics</span>
            </button>
          )}
          <Link
            href="/quizzes"
            className="text-xs text-sky-400 hover:text-sky-300 font-semibold flex items-center gap-1.5"
          >
            <span>Explore All Quizzes</span>
            <FiArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      </div>

      {!token ? (
        <div className="rounded-2xl bg-panel/90 border border-slate-800 p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <p className="text-sm text-slate-300">Sign in to choose the courses and topics you&apos;re pursuing and track your progress in each.</p>
          <Link
            href="/login"
            className="shrink-0 inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-grape hover:brightness-110 text-on-accent text-xs font-semibold"
          >
            Log in <FiArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      ) : (
        <>
          <div role="tablist" aria-label="Filter topics" className="flex items-center gap-1.5">
            {TABS.map(({ key, label }) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                onClick={() => setTab(key)}
                className={`px-3 py-1 rounded-full text-xs font-semibold transition-colors ${
                  tab === key ? 'bg-blue-600 text-on-accent' : 'text-slate-400 hover:text-white bg-white/5'
                }`}
              >
                {label} <span className="opacity-70">({counts[key]})</span>
              </button>
            ))}
          </div>

          {error && <p className="text-xs text-red-400">{error}</p>}

          {loading ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="h-44 rounded-2xl bg-panel/60 border border-slate-800 animate-pulse" />
              ))}
            </div>
          ) : shown.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-700 p-8 text-center space-y-3">
              <p className="text-sm text-slate-300">
                {tab === 'active'
                  ? "You're not pursuing any topics yet."
                  : tab === 'paused'
                    ? 'No paused topics.'
                    : 'No completed topics yet. Keep going!'}
              </p>
              {tab === 'active' && (
                <button
                  type="button"
                  onClick={() => setManageOpen(true)}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-grape hover:brightness-110 text-on-accent text-xs font-semibold"
                >
                  <FiPlus className="w-3.5 h-3.5" /> Choose topics
                </button>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              {shown.map((topic, index) => {
                const masteryPercent = topic.mastery !== null ? Math.round(topic.mastery * 100) : 0;
                const goalPercent = topic.goal_mastery !== null ? Math.round(topic.goal_mastery * 100) : null;
                const goalReached = goalPercent !== null && topic.mastery !== null && masteryPercent >= goalPercent;
                const due = topic.target_date ? formatDue(topic.target_date) : null;
                const prev = shown[index - 1];
                const next = shown[index + 1];

                return (
                  <div
                    key={topic.topic_id}
                    className={`rounded-2xl bg-panel/90 border p-5 flex flex-col justify-between hover:border-slate-700 transition-all hover:shadow-xl group relative ${
                      topic.pinned ? 'border-sky-500/40' : 'border-slate-800'
                    } ${topic.state === 'paused' ? 'opacity-75' : ''} ${menuFor === topic.topic_id ? 'z-20' : ''}`}
                  >
                    {/* The whole card opens this topic's materials. A stretched link (rather than
                        wrapping the card in <a>) keeps the menu, Practice link and goal button as
                        separate controls, which sit above it with `relative z-10`. */}
                    <Link
                      href={`/library?topic=${topic.topic_id}`}
                      aria-label={`Materials for ${topic.name}`}
                      className="absolute inset-0 z-[1] rounded-2xl focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                    />
                    <div className="space-y-3">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className={`text-[10px] font-semibold uppercase tracking-wider px-2.5 py-0.5 rounded-full border ${statusClasses(topic.status)}`}>
                            {topic.status.replace('_', ' ')}
                          </span>
                          {due && topic.state === 'active' && (
                            <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border flex items-center gap-1 ${due.tone}`}>
                              <FiCalendar className="w-3 h-3" /> {due.text}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-0.5 shrink-0" data-topic-menu>
                          {topic.pinned && <BsPinAngleFill className="w-3.5 h-3.5 text-sky-400" aria-label="Pinned" />}
                          <button
                            type="button"
                            aria-label={`Options for ${topic.name}`}
                            aria-haspopup="menu"
                            aria-expanded={menuFor === topic.topic_id}
                            onClick={() => setMenuFor(menuFor === topic.topic_id ? null : topic.topic_id)}
                            className="relative z-10 w-8 h-8 flex items-center justify-center rounded-full text-slate-400 hover:text-white hover:bg-white/10"
                          >
                            <FiMoreVertical className="w-4 h-4" />
                          </button>

                          {menuFor === topic.topic_id && (
                            <div
                              role="menu"
                              className="absolute right-3 top-12 z-30 w-52 rounded-xl bg-panel border border-slate-700 shadow-2xl py-1 text-sm"
                            >
                              <MenuItem
                                icon={topic.pinned ? <BsPinAngle /> : <BsPinAngleFill />}
                                label={topic.pinned ? 'Unpin' : 'Pin to top'}
                                onClick={() => { setMenuFor(null); patchTopic(topic.topic_id, { pinned: !topic.pinned }); }}
                              />
                              <MenuItem
                                icon={<FiChevronUp />}
                                label="Move earlier"
                                disabled={!prev || prev.pinned !== topic.pinned}
                                onClick={() => { setMenuFor(null); moveTopic(index, -1); }}
                              />
                              <MenuItem
                                icon={<FiChevronDown />}
                                label="Move later"
                                disabled={!next || next.pinned !== topic.pinned}
                                onClick={() => { setMenuFor(null); moveTopic(index, 1); }}
                              />
                              <MenuItem
                                icon={<FiTarget />}
                                label="Set goal & deadline"
                                onClick={() => { setMenuFor(null); setGoalFor(topic); }}
                              />
                              <div className="my-1 border-t border-slate-800" />
                              {topic.state !== 'active' && (
                                <MenuItem
                                  icon={<FiPlay />}
                                  label={topic.state === 'paused' ? 'Resume' : 'Move back to active'}
                                  onClick={() => { setMenuFor(null); patchTopic(topic.topic_id, { state: 'active' }); }}
                                />
                              )}
                              {topic.state === 'active' && (
                                <MenuItem
                                  icon={<FiPause />}
                                  label="Pause"
                                  onClick={() => { setMenuFor(null); patchTopic(topic.topic_id, { state: 'paused' }); }}
                                />
                              )}
                              {topic.state !== 'completed' && (
                                <MenuItem
                                  icon={<FiCheck />}
                                  label="Mark completed"
                                  onClick={() => { setMenuFor(null); patchTopic(topic.topic_id, { state: 'completed' }); }}
                                />
                              )}
                              <MenuItem
                                icon={<FiTrash2 />}
                                label="Remove from my list"
                                danger
                                onClick={() => { setMenuFor(null); setRemoveFor(topic); }}
                              />
                            </div>
                          )}
                        </div>
                      </div>

                      <h3 className="font-bold text-slate-100 text-sm leading-snug line-clamp-2">{topic.name}</h3>
                    </div>

                    <div className="pt-4 space-y-3">
                      <div>
                        <div className="flex justify-between text-xs mb-1 font-mono">
                          <span className="text-slate-400">Understanding</span>
                          <span className="font-bold text-white">
                            {masteryPercent}%
                            {goalPercent !== null && <span className="text-slate-500 font-normal"> / {goalPercent}%</span>}
                          </span>
                        </div>
                        <div className="relative w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full transition-all duration-500 ${goalReached ? 'bg-emerald-500' : 'bg-blue-500'}`}
                            style={{ width: `${masteryPercent}%` }}
                          />
                          {goalPercent !== null && goalPercent < 100 && (
                            <div
                              className="absolute top-0 h-full w-0.5 bg-white/70"
                              style={{ left: `${goalPercent}%` }}
                              title={`Goal: ${goalPercent}%`}
                            />
                          )}
                        </div>
                        {goalReached && topic.state === 'active' && (
                          <button
                            type="button"
                            onClick={() => patchTopic(topic.topic_id, { state: 'completed' })}
                            className="relative z-10 mt-2 text-[11px] text-emerald-400 hover:text-emerald-300 font-semibold flex items-center gap-1"
                          >
                            <FiCheck className="w-3 h-3" /> Goal reached. Mark completed?
                          </button>
                        )}
                      </div>

                      <div className="flex items-center justify-between pt-1 text-[11px] text-slate-500 gap-2">
                        <span className="flex items-center gap-2 min-w-0">
                          <span
                            className="relative z-10"
                            title={`${topic.quiz_attempt_count} quiz answers · ${topic.quick_check_count} quick-check answers from your materials`}
                          >
                            {topic.attempt_count} attempts
                          </span>
                          {topic.document_count > 0 && (
                            <span className="flex items-center gap-1" title="Materials filed under this topic">
                              <FiFileText className="w-3 h-3" />
                              {topic.document_count}
                            </span>
                          )}
                        </span>
                        <Link
                          href={`/quizzes?topic=${topic.topic_id}`}
                          className="relative z-10 text-sky-400 hover:text-sky-300 hover:underline font-semibold flex items-center gap-1 shrink-0"
                        >
                          Practice <FiArrowRight className="w-3 h-3" />
                        </Link>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      {goalFor && (
        <GoalDialog
          topic={goalFor}
          onClose={() => setGoalFor(null)}
          onSave={(changes) => {
            setGoalFor(null);
            patchTopic(goalFor.topic_id, changes);
          }}
        />
      )}

      {removeFor && (
        <Dialog title="Remove from your list?" onClose={() => setRemoveFor(null)}>
          <p className="text-sm text-slate-300 leading-relaxed">
            <span className="font-semibold text-white">{removeFor.name}</span> will no longer appear here. Your quiz history and
            uploaded materials are kept, and you can add it back any time.
          </p>
          <div className="flex justify-end gap-2 mt-5">
            <button
              type="button"
              autoFocus
              onClick={() => setRemoveFor(null)}
              className="h-10 px-4 rounded-full bg-white/10 hover:bg-white/15 text-white text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => {
                const id = removeFor.topic_id;
                setRemoveFor(null);
                removeTopic(id);
              }}
              className="h-10 px-4 rounded-full bg-red-600 hover:bg-red-500 text-on-accent text-xs font-semibold"
            >
              Remove
            </button>
          </div>
        </Dialog>
      )}

      {manageOpen && token && (
        <ManageTopicsDrawer token={token} onClose={() => setManageOpen(false)} onChanged={load} />
      )}
    </section>
  );
}

function MenuItem({
  icon,
  label,
  onClick,
  disabled,
  danger,
}: {
  icon: React.ReactNode;
  label: string;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      onClick={onClick}
      className={`w-full flex items-center gap-2.5 px-3 py-2 text-left transition-colors disabled:opacity-35 disabled:cursor-not-allowed ${
        danger ? 'text-red-400 hover:bg-red-500/10' : 'text-slate-200 hover:bg-white/5'
      }`}
    >
      <span className="w-4 h-4 flex items-center justify-center shrink-0">{icon}</span>
      {label}
    </button>
  );
}

function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/70 px-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="w-full max-w-sm rounded-2xl bg-panel border border-slate-800 p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="text-base font-semibold text-white mb-3">{title}</h2>
        {children}
      </div>
    </div>
  );
}

function GoalDialog({
  topic,
  onClose,
  onSave,
}: {
  topic: PursuedTopic;
  onClose: () => void;
  onSave: (changes: { goal_mastery: number | null; target_date: string | null }) => void;
}) {
  const [goal, setGoal] = useState<number | null>(topic.goal_mastery !== null ? Math.round(topic.goal_mastery * 100) : null);
  const [date, setDate] = useState(topic.target_date ?? '');

  return (
    <Dialog title={`Goal for ${topic.name}`} onClose={onClose}>
      <div className="space-y-4">
        <div>
          <p className="text-xs text-slate-400 mb-2">Target understanding</p>
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => setGoal(null)}
              className={`px-3 py-1 rounded-full text-xs font-semibold border ${
                goal === null ? 'bg-blue-600 border-blue-600 text-on-accent' : 'border-slate-700 text-slate-300'
              }`}
            >
              None
            </button>
            {GOAL_OPTIONS.map((g) => (
              <button
                key={g}
                type="button"
                onClick={() => setGoal(g)}
                className={`px-3 py-1 rounded-full text-xs font-semibold border ${
                  goal === g ? 'bg-blue-600 border-blue-600 text-on-accent' : 'border-slate-700 text-slate-300'
                }`}
              >
                {g}%
              </button>
            ))}
          </div>
        </div>

        <div>
          <label htmlFor="topic-target-date" className="text-xs text-slate-400 mb-2 block">
            Deadline (optional), e.g. your exam date
          </label>
          <div className="flex items-center gap-2">
            <input
              id="topic-target-date"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="flex-1 bg-surface border border-slate-700/80 rounded-lg px-3 py-1.5 text-sm text-slate-100 outline-none focus:border-blue-500"
            />
            {date && (
              <button type="button" onClick={() => setDate('')} aria-label="Clear deadline" className="text-slate-400 hover:text-white p-1">
                <FiX className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="flex justify-end gap-2 mt-5">
        <button type="button" onClick={onClose} className="h-10 px-4 rounded-full bg-white/10 hover:bg-white/15 text-white text-xs font-semibold">
          Cancel
        </button>
        <button
          type="button"
          onClick={() => onSave({ goal_mastery: goal === null ? null : goal / 100, target_date: date || null })}
          className="h-10 px-4 rounded-full bg-grape hover:brightness-110 text-on-accent text-xs font-semibold"
        >
          Save
        </button>
      </div>
    </Dialog>
  );
}
