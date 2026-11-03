"use client";

import { useEffect, useRef, useState, useCallback } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { FiBookOpen, FiTrash2, FiEdit2, FiPlay, FiRotateCcw, FiEye, FiCpu } from 'react-icons/fi';
import Header from '../components/ui/Header';
import Navigation from '../components/ui/Navigation';
import { useAuthStore } from '../store/useAuthStore';
import { useReelStore, SavedDocumentDetail, flushPendingSync, discardPendingSync } from '../store/useReelStore';
import ProgressSyncNotice from '../components/ui/ProgressSyncNotice';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

interface DocumentSummary {
  id: number;
  title: string;
  source_type: string;
  layout: string;
  created_at: string;
  last_studied_at: string | null;
  card_count: number;
  understood_count: number;
  confused_count: number;
  saved_count: number;
  quiz_answered_count: number;
  quiz_correct_count: number;
}

export default function LibraryPage() {
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const hydrated = useAuthStore((state) => state.hydrated);
  const { loadSavedDocument, enterReviewMode, startPlayer, setAiConsent: setStoreAiConsent } = useReelStore();

  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [renamingId, setRenamingId] = useState<number | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [aiAvailable, setAiAvailable] = useState(false);
  const [aiConsent, setAiConsent] = useState<'accepted' | 'declined' | null>(null);
  const [resetTarget, setResetTarget] = useState<DocumentSummary | null>(null);
  const resetCancelRef = useRef<HTMLButtonElement>(null);

  const fetchDocuments = useCallback(async () => {
    if (!token) return;
    // Counts come from the server, so let any just-made Got it / Confused land first.
    await flushPendingSync();
    const response = await fetch(`${API_URL}/api/documents`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (response.ok) {
      setDocuments(await response.json());
    }
    setIsLoading(false);
  }, [token]);

  useEffect(() => {
    fetch(`${API_URL}/api/ai/status`)
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => body && setAiAvailable(body.available))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!token) return;
    fetch(`${API_URL}/api/me/settings`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => body && setAiConsent(body.ai_consent))
      .catch(() => {});
  }, [token]);

  const updateAiConsent = async (value: 'accepted' | 'declined') => {
    if (!token) return;
    setAiConsent(value);
    const response = await fetch(`${API_URL}/api/me/settings`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ ai_consent: value }),
    }).catch(() => null);
    // Keep the player's copy in step, but only with a value the server actually saved.
    if (response?.ok) setStoreAiConsent(value);
  };

  useEffect(() => {
    if (!hydrated) return;
    if (!token) {
      router.replace('/login');
      return;
    }
    fetchDocuments().catch(() => setIsLoading(false));
  }, [hydrated, token, router, fetchDocuments]);

  const fetchDetail = async (id: number): Promise<SavedDocumentDetail | null> => {
    await flushPendingSync();
    const response = await fetch(`${API_URL}/api/documents/${id}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) return null;
    return response.json();
  };

  const handleContinue = async (id: number) => {
    setBusyId(id);
    const detail = await fetchDetail(id);
    if (detail) {
      loadSavedDocument(detail);
      // loadSavedDocument resolved the saved position by card identity (not just the
      // raw index, which quick-check items can shift), so start from what it picked.
      startPlayer(useReelStore.getState().currentIndex);
      router.push('/');
    }
    setBusyId(null);
  };

  // Escape closes the reset confirmation; Cancel gets focus first, so a stray
  // Enter keypress can never wipe progress.
  useEffect(() => {
    if (!resetTarget) return;
    resetCancelRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setResetTarget(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [resetTarget]);

  const handleResetProgress = async (id: number) => {
    setResetTarget(null);
    setBusyId(id);
    await discardPendingSync(id);
    await fetch(`${API_URL}/api/documents/${id}/reset`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    });
    const detail = await fetchDetail(id);
    if (detail) {
      loadSavedDocument(detail);
      startPlayer(0);
      router.push('/');
    }
    setBusyId(null);
  };

  const handleReview = async (id: number) => {
    setBusyId(id);
    const detail = await fetchDetail(id);
    if (detail) {
      loadSavedDocument(detail);
      enterReviewMode();
      startPlayer(0);
      router.push('/');
    }
    setBusyId(null);
  };

  const startRename = (doc: DocumentSummary) => {
    setRenamingId(doc.id);
    setRenameValue(doc.title);
  };

  const submitRename = async (id: number) => {
    const title = renameValue.trim();
    if (!title) {
      setRenamingId(null);
      return;
    }
    await fetch(`${API_URL}/api/documents/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ title }),
    });
    setRenamingId(null);
    fetchDocuments();
  };

  const handleDelete = async (id: number, title: string) => {
    if (!window.confirm(`Delete "${title}"? This also removes all its progress. This can't be undone.`)) {
      return;
    }
    setBusyId(id);
    await fetch(`${API_URL}/api/documents/${id}`, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${token}` },
    });
    setBusyId(null);
    fetchDocuments();
  };

  return (
    <div className="flex flex-col min-h-screen bg-[#070b14] pb-24">
      <Header />
      <main className="flex-1 px-4 sm:px-8 py-8">
        <div className="w-full max-w-3xl mx-auto space-y-6">
          <div>
            <h1 className="text-3xl sm:text-4xl font-bold mb-2 text-white tracking-tight">My Materials</h1>
            <p className="text-slate-400 text-sm sm:text-base">
              Everything you&apos;ve uploaded or pasted, with your progress saved.
            </p>
          </div>

          {aiAvailable && (
            <div className="flex items-center justify-between gap-3 rounded-xl bg-[#0b101f] border border-slate-800 px-4 py-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <FiCpu className="w-4 h-4 text-sky-400 shrink-0" />
                <div className="min-w-0">
                  <p className="text-sm text-white font-medium">AI simplification</p>
                  <p className="text-xs text-slate-500">
                    {aiConsent === 'accepted' ? 'On — your notes may be sent to an AI service to simplify them.' : 'Off — only your original text is used.'}
                  </p>
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={aiConsent === 'accepted'}
                onClick={() => updateAiConsent(aiConsent === 'accepted' ? 'declined' : 'accepted')}
                className={`relative inline-flex h-7 w-12 items-center rounded-full transition-colors shrink-0 ${
                  aiConsent === 'accepted' ? 'bg-blue-600' : 'bg-slate-700'
                }`}
              >
                <span
                  className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
                    aiConsent === 'accepted' ? 'translate-x-6' : 'translate-x-1'
                  }`}
                />
              </button>
            </div>
          )}

          {isLoading ? (
            <div className="text-center text-slate-400 py-16 text-sm">Loading your materials...</div>
          ) : documents.length === 0 ? (
            <div className="rounded-2xl bg-[#0b101f] border border-slate-800 p-10 text-center space-y-4">
              <FiBookOpen className="w-10 h-10 text-slate-600 mx-auto" />
              <p className="text-slate-300">Upload your lecture slides or notes to start studying.</p>
              <Link
                href="/#chunker-studio"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold transition-colors"
              >
                Go to Document Studio
              </Link>
            </div>
          ) : (
            <div className="space-y-4">
              {documents.map((doc) => {
                const percent = doc.card_count > 0 ? Math.round((doc.understood_count / doc.card_count) * 100) : 0;
                const hasReviewItems = doc.confused_count > 0 || doc.saved_count > 0;
                return (
                  <div key={doc.id} className="rounded-2xl bg-[#0b101f] border border-slate-800 p-5 space-y-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        {renamingId === doc.id ? (
                          <div className="flex items-center gap-2">
                            <input
                              autoFocus
                              value={renameValue}
                              onChange={(e) => setRenameValue(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') submitRename(doc.id);
                                if (e.key === 'Escape') setRenamingId(null);
                              }}
                              className="w-full bg-[#111726] border border-slate-700 rounded-lg px-3 py-1.5 text-sm text-white outline-none focus:border-blue-500"
                            />
                            <button
                              type="button"
                              onClick={() => submitRename(doc.id)}
                              className="text-xs font-semibold text-sky-400 hover:text-sky-300 shrink-0"
                            >
                              Save
                            </button>
                          </div>
                        ) : (
                          <h2 className="font-bold text-white text-lg truncate">{doc.title}</h2>
                        )}
                        <p className="text-xs text-slate-500 mt-1">
                          Added {new Date(doc.created_at).toLocaleDateString()}
                          {doc.last_studied_at && ` · Last studied ${new Date(doc.last_studied_at).toLocaleDateString()}`}
                        </p>
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => startRename(doc)}
                          aria-label="Rename"
                          className="w-10 h-10 flex items-center justify-center rounded-full hover:bg-white/10 text-slate-400 hover:text-white transition-colors"
                        >
                          <FiEdit2 className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(doc.id, doc.title)}
                          aria-label="Delete"
                          className="w-10 h-10 flex items-center justify-center rounded-full hover:bg-red-500/10 text-slate-400 hover:text-red-400 transition-colors"
                        >
                          <FiTrash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>

                    <div>
                      <div className="flex justify-between text-xs text-slate-400 mb-1.5">
                        <span>
                          {doc.understood_count} of {doc.card_count} cards understood
                        </span>
                        <span>{percent}%</span>
                      </div>
                      <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                        <div className="h-full bg-emerald-500 rounded-full transition-all" style={{ width: `${percent}%` }} />
                      </div>
                      <div className="flex gap-4 text-[11px] text-slate-500 mt-1.5">
                        <span>{doc.confused_count} confused</span>
                        <span>{doc.saved_count} saved</span>
                        {doc.quiz_answered_count > 0 && (
                          <span>
                            Quick checks: {doc.quiz_correct_count} of {doc.quiz_answered_count} correct
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap pt-1">
                      <button
                        type="button"
                        disabled={busyId === doc.id}
                        onClick={() => handleContinue(doc.id)}
                        className="flex items-center gap-1.5 h-10 px-4 rounded-full bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition-colors disabled:opacity-50"
                      >
                        <FiPlay className="w-3.5 h-3.5" />
                        Continue
                      </button>
                      <button
                        type="button"
                        disabled={busyId === doc.id}
                        onClick={() => setResetTarget(doc)}
                        className="flex items-center gap-1.5 h-10 px-4 rounded-full bg-white/10 hover:bg-white/15 text-white text-xs font-semibold transition-colors disabled:opacity-50"
                      >
                        <FiRotateCcw className="w-3.5 h-3.5" />
                        Reset my progress
                      </button>
                      {hasReviewItems && (
                        <button
                          type="button"
                          disabled={busyId === doc.id}
                          onClick={() => handleReview(doc.id)}
                          className="flex items-center gap-1.5 h-10 px-4 rounded-full bg-amber-600/90 hover:bg-amber-500 text-white text-xs font-semibold transition-colors disabled:opacity-50"
                        >
                          <FiEye className="w-3.5 h-3.5" />
                          Review
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </main>
      <Navigation />
      <ProgressSyncNotice />

      {resetTarget && (
        <div
          className="fixed inset-0 z-[70] flex items-center justify-center bg-black/70 px-4"
          onClick={() => setResetTarget(null)}
        >
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="reset-progress-title"
            aria-describedby="reset-progress-description"
            className="w-full max-w-sm rounded-2xl bg-[#0b101f] border border-slate-800 p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2.5 mb-2">
              <div className="w-9 h-9 rounded-full bg-amber-500/15 border border-amber-500/30 flex items-center justify-center shrink-0">
                <FiRotateCcw className="w-4 h-4 text-amber-300" />
              </div>
              <h2 id="reset-progress-title" className="text-base font-semibold text-white">
                Reset my progress?
              </h2>
            </div>
            <p className="text-xs text-slate-500 mb-3 truncate" title={resetTarget.title}>
              {resetTarget.title}
            </p>
            <p id="reset-progress-description" className="text-sm text-slate-300 leading-relaxed">
              This clears your Got it, Confused and Saved marks for this material. This can&apos;t be undone.
            </p>
            <div className="flex justify-end gap-2 mt-5">
              <button
                ref={resetCancelRef}
                type="button"
                onClick={() => setResetTarget(null)}
                className="h-10 px-4 rounded-full bg-white/10 hover:bg-white/15 text-white text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => handleResetProgress(resetTarget.id)}
                className="h-10 px-4 rounded-full bg-amber-600 hover:bg-amber-500 text-white text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                Reset my progress
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
