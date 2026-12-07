"use client";

import { useEffect, useMemo, useRef, useState } from 'react';
import { FiCheck, FiChevronDown, FiPlus, FiX } from 'react-icons/fi';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

export interface TopicRef {
  id: number;
  name: string;
}

interface MyTopic {
  topic_id: number;
  name: string;
  state: 'active' | 'paused' | 'completed';
}

interface TopicPickerProps {
  token: string;
  value: TopicRef | null;
  onChange: (topic: TopicRef | null) => void;
  /** Opens "Manage your topics", the only place new topics are added. */
  onAddNew: () => void;
  /** Bump to re-fetch the learner's topics (e.g. after the manage drawer changed them). */
  refreshKey?: number;
  placeholder?: string;
  disabled?: boolean;
  /** Accessible label for the trigger button. */
  label?: string;
}

/**
 * Pick one of the learner's own topics (the ones on their "Currently Pursuing"
 * list). Topics they haven't added never appear here; new ones are added
 * through "Manage your topics" via `onAddNew`.
 */
export default function TopicPicker({
  token,
  value,
  onChange,
  onAddNew,
  refreshKey = 0,
  placeholder = 'Choose a topic',
  disabled,
  label,
}: TopicPickerProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [myTopics, setMyTopics] = useState<MyTopic[]>([]);
  const [loaded, setLoaded] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    fetch(`${API_URL}/me/topics`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : { topics: [] }))
      .then((body) => setMyTopics(body.topics))
      .catch(() => {})
      .finally(() => setLoaded(true));
  }, [token, refreshKey, open]);

  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus();
    const onPointerDown = (e: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const q = query.trim().toLowerCase();
  const matches = useMemo(
    () => (q ? myTopics.filter((t) => t.name.toLowerCase().includes(q)) : myTopics),
    [myTopics, q]
  );

  const choose = (topic: TopicRef | null) => {
    onChange(topic);
    setQuery('');
    setOpen(false);
  };

  const addNew = () => {
    setOpen(false);
    setQuery('');
    onAddNew();
  };

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={label}
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between gap-2 bg-surface border border-slate-700/80 rounded-xl px-3 py-2 text-sm text-left transition-colors hover:border-slate-600 focus:outline-none focus-visible:border-blue-500 disabled:opacity-50"
      >
        <span className={`truncate ${value ? 'text-slate-100' : 'text-slate-500'}`}>{value?.name ?? placeholder}</span>
        <span className="flex items-center gap-1 shrink-0 text-slate-500">
          {value && !disabled && (
            <span
              role="button"
              tabIndex={0}
              aria-label="Clear topic"
              onClick={(e) => {
                e.stopPropagation();
                choose(null);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  e.stopPropagation();
                  choose(null);
                }
              }}
              className="p-0.5 rounded hover:text-white"
            >
              <FiX className="w-3.5 h-3.5" />
            </span>
          )}
          <FiChevronDown className="w-4 h-4" />
        </span>
      </button>

      {open && (
        <div className="absolute z-40 mt-1.5 w-full min-w-[16rem] rounded-xl bg-panel border border-slate-700 shadow-2xl overflow-hidden">
          {myTopics.length > 5 && (
            <div className="p-2 border-b border-slate-800">
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && matches.length === 1) {
                    e.preventDefault();
                    choose({ id: matches[0].topic_id, name: matches[0].name });
                  }
                }}
                placeholder="Search your topics…"
                className="w-full bg-surface border border-slate-700/80 rounded-lg px-2.5 py-1.5 text-sm text-slate-100 placeholder-slate-500 outline-none focus:border-blue-500"
              />
            </div>
          )}

          <ul role="listbox" className="max-h-56 overflow-y-auto py-1">
            {matches.map((topic) => (
              <li key={topic.topic_id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={value?.id === topic.topic_id}
                  onClick={() => choose({ id: topic.topic_id, name: topic.name })}
                  className="w-full flex items-center justify-between gap-2 px-3 py-2 text-sm text-slate-200 hover:bg-white/5 text-left"
                >
                  <span className="truncate">
                    {topic.name}
                    {topic.state !== 'active' && <span className="ml-1.5 text-[11px] text-slate-500 capitalize">· {topic.state}</span>}
                  </span>
                  {value?.id === topic.topic_id && <FiCheck className="w-4 h-4 text-sky-400 shrink-0" />}
                </button>
              </li>
            ))}
            {loaded && myTopics.length === 0 && (
              <li className="px-3 py-3 text-xs text-slate-500">You haven&apos;t added any topics yet.</li>
            )}
            {myTopics.length > 0 && matches.length === 0 && (
              <li className="px-3 py-3 text-xs text-slate-500">No topic on your list matches “{query.trim()}”.</li>
            )}
          </ul>

          <button
            type="button"
            onClick={addNew}
            className="w-full flex items-center gap-2 px-3 py-2.5 border-t border-slate-800 text-sm font-semibold text-sky-400 hover:bg-sky-500/10 text-left"
          >
            <FiPlus className="w-4 h-4 shrink-0" />
            Add a new topic
          </button>
        </div>
      )}
    </div>
  );
}
