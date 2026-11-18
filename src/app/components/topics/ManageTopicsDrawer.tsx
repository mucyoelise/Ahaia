"use client";

import { useCallback, useEffect, useRef, useState } from 'react';
import { FiCheck, FiPlus, FiTrash2, FiX } from 'react-icons/fi';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

interface MyTopic {
  topic_id: number;
  name: string;
  state: 'active' | 'paused' | 'completed';
}

interface CatalogueTopic {
  id: number;
  name: string;
}

interface ManageTopicsDrawerProps {
  token: string;
  onClose: () => void;
  /** Called after any add/remove so the caller can refresh what it shows. */
  onChanged?: () => void;
}

const normalize = (name: string) => name.trim().replace(/\s+/g, ' ');

/**
 * The one place a learner adds topics to (or removes them from) their list.
 * Typing a name shows matching topics that already exist, so learners join an
 * existing topic rather than creating "Calculus" twice; otherwise "Add" creates it.
 */
export default function ManageTopicsDrawer({ token, onClose, onChanged }: ManageTopicsDrawerProps) {
  const [myTopics, setMyTopics] = useState<MyTopic[]>([]);
  const [catalogue, setCatalogue] = useState<CatalogueTopic[]>([]);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState<number | 'add' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [justAdded, setJustAdded] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const headers = { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` };

  const loadMine = useCallback(async () => {
    try {
      const response = await fetch(`${API_URL}/me/topics`, { headers: { Authorization: `Bearer ${token}` } });
      if (response.ok) setMyTopics((await response.json()).topics);
    } catch {
      // keep the current list
    }
  }, [token]);

  useEffect(() => {
    loadMine();
    fetch(`${API_URL}/topics`)
      .then((r) => (r.ok ? r.json() : []))
      .then((rows: CatalogueTopic[]) => setCatalogue(rows))
      .catch(() => {});
    inputRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [loadMine, onClose]);

  const trimmed = normalize(name);
  const myIds = new Set(myTopics.map((t) => t.topic_id));
  // Existing topics that match what's being typed and aren't on the list yet.
  const suggestions = trimmed
    ? catalogue
        .filter((t) => !myIds.has(t.id) && t.name.toLowerCase().includes(trimmed.toLowerCase()))
        .slice(0, 5)
    : [];
  const alreadyMine = myTopics.find((t) => t.name.toLowerCase() === trimmed.toLowerCase());

  const add = async (body: { name: string } | { topic_id: number }) => {
    setBusy('add');
    setError(null);
    try {
      const response = await fetch(`${API_URL}/me/topics`, { method: 'POST', headers, body: JSON.stringify(body) });
      const result = await response.json();
      if (!response.ok) {
        setError(result?.error?.message || 'Could not add that topic.');
      } else {
        setName('');
        setJustAdded(result.topic.name);
        if (!catalogue.some((t) => t.id === result.topic.id)) setCatalogue((c) => [...c, result.topic]);
        await loadMine();
        onChanged?.();
      }
    } catch {
      setError('Could not reach the server.');
    }
    setBusy(null);
    inputRef.current?.focus();
  };

  const remove = async (topicId: number) => {
    setBusy(topicId);
    setError(null);
    try {
      const response = await fetch(`${API_URL}/me/topics/${topicId}`, { method: 'DELETE', headers });
      if (!response.ok) setError('Could not remove that topic.');
    } catch {
      setError('Could not reach the server.');
    }
    await loadMine();
    onChanged?.();
    setBusy(null);
  };

  return (
    <div className="fixed inset-0 z-[70] flex justify-end bg-black/60" onClick={onClose}>
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Manage your topics"
        className="w-full max-w-md h-full bg-panel border-l border-slate-800 shadow-2xl flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-800">
          <div>
            <h2 className="text-base font-semibold text-white">Manage your topics</h2>
            <p className="text-xs text-slate-500">{myTopics.length} on your list</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="p-2 rounded-full text-slate-400 hover:text-white hover:bg-white/10">
            <FiX className="w-5 h-5" />
          </button>
        </div>

        {/* Add a new topic */}
        <form
          className="px-5 py-4 border-b border-slate-800 space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (trimmed && !alreadyMine) add({ name: trimmed });
          }}
        >
          <label htmlFor="new-topic-name" className="text-xs font-semibold text-slate-300 block">
            Add a new topic
          </label>
          <div className="flex gap-2">
            <input
              id="new-topic-name"
              ref={inputRef}
              value={name}
              maxLength={80}
              onChange={(e) => {
                setName(e.target.value);
                setJustAdded(null);
              }}
              placeholder="e.g. Calculus I, Organic Chemistry"
              className="flex-1 min-w-0 bg-surface border border-slate-700/80 rounded-xl px-3 py-2 text-sm text-slate-100 placeholder-slate-500 outline-none focus:border-blue-500"
            />
            <button
              type="submit"
              disabled={!trimmed || !!alreadyMine || busy === 'add'}
              className="shrink-0 flex items-center gap-1.5 px-4 rounded-xl bg-grape hover:brightness-110 text-on-accent text-sm font-semibold disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <FiPlus className="w-4 h-4" />
              {busy === 'add' ? 'Adding…' : 'Add'}
            </button>
          </div>

          {alreadyMine && <p className="text-xs text-slate-400">“{alreadyMine.name}” is already on your list.</p>}
          {justAdded && (
            <p className="text-xs text-emerald-400 flex items-center gap-1">
              <FiCheck className="w-3 h-3" /> Added “{justAdded}”
            </p>
          )}
          {error && <p className="text-xs text-red-400">{error}</p>}

          {suggestions.length > 0 && (
            <div className="pt-1">
              <p className="text-[11px] text-slate-500 mb-1">Already exists. Add it instead of creating a new one:</p>
              <div className="flex flex-wrap gap-1.5">
                {suggestions.map((topic) => (
                  <button
                    key={topic.id}
                    type="button"
                    disabled={busy === 'add'}
                    onClick={() => add({ topic_id: topic.id })}
                    className="flex items-center gap-1 px-2.5 py-1 rounded-full border border-slate-700 text-xs text-slate-200 hover:border-sky-500/50 hover:text-sky-400 disabled:opacity-50"
                  >
                    <FiPlus className="w-3 h-3" /> {topic.name}
                  </button>
                ))}
              </div>
            </div>
          )}
        </form>

        {/* Your topics */}
        <div className="px-5 pt-4 pb-1">
          <p className="text-xs font-semibold text-slate-300">Your topics</p>
        </div>
        <ul className="flex-1 overflow-y-auto px-3 pb-4">
          {myTopics.length === 0 && (
            <li className="px-2 py-6 text-center text-xs text-slate-500">No topics yet. Add your first one above.</li>
          )}
          {myTopics.map((topic) => (
            <li key={topic.topic_id} className="flex items-center justify-between gap-3 px-2 py-2 rounded-lg hover:bg-white/5">
              <div className="min-w-0">
                <p className="text-sm text-slate-200 truncate">{topic.name}</p>
                {topic.state !== 'active' && <p className="text-[11px] text-slate-500 capitalize">{topic.state}</p>}
              </div>
              <button
                type="button"
                disabled={busy === topic.topic_id}
                onClick={() => remove(topic.topic_id)}
                aria-label={`Remove ${topic.name} from your list`}
                className="shrink-0 flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold text-slate-400 border border-slate-700 hover:text-red-400 hover:border-red-500/40 hover:bg-red-500/10 disabled:opacity-50"
              >
                <FiTrash2 className="w-3 h-3" /> Remove
              </button>
            </li>
          ))}
        </ul>
      </aside>
    </div>
  );
}
