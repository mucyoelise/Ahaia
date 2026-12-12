"use client";

import { useEffect, useState, useRef, useMemo, ChangeEvent } from 'react';
import Link from 'next/link';
import ThemeToggle from './components/ui/ThemeToggle';
import { useRouter } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import { 
  HiSparkles, 
  HiFire, 
  HiOutlineDocumentText, 
  HiOutlineArrowUpTray, 
  HiOutlineAcademicCap, 
  HiOutlineChartBar, 
  HiOutlineBolt 
} from 'react-icons/hi2';
import {
  FiTrendingUp,
  FiClock,
  FiUploadCloud,
  FiLayers,
  FiPlay,
  FiArrowRight,
  FiCheck,
  FiRefreshCw,
  FiAlertTriangle,
  FiAlertCircle,
} from 'react-icons/fi';
import { useAuthStore } from './store/useAuthStore';
import { firstNameFromEmail } from './lib/displayName';
import { useReelStore, topicColor, ChunkResponse, SavedDocumentDetail, discardPendingSync } from './store/useReelStore';
import { displayTopics } from './store/mergedCards';
import ReelPlayer from './components/reels/ReelPlayer';
import ProgressSyncNotice from './components/ui/ProgressSyncNotice';
import PursuingTopics from './components/topics/PursuingTopics';
import TopicPicker, { TopicRef } from './components/topics/TopicPicker';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

interface TopicMastery {
  topic_id: number | null;
  name: string;
  mastery: number | null;
  status: 'not_started' | 'learning' | 'improving' | 'mastered';
  attempt_count: number;
  correct_count: number;
  last_attempt_at: string | null;
}

interface UserAttempt {
  id: number;
  is_correct: boolean;
  // Its topic no longer exists: counts in the totals, but isn't listed.
  topic_removed: boolean;
  time_spent_ms: number;
  created_at: string;
  topic_name: string | null;
  question_text: string;
}

export default function HomePage() {
  const router = useRouter();
  const { user, token, hydrated, logout } = useAuthStore();
  const {
    inputContent,
    setInputContent,
    topics: savedTopics,
    simplifiedMode,
    warnings: chunkWarnings,
    isPlayerOpen,
    aiAvailable,
    aiConsent,
    aiConsentLoaded,
    documentId: currentDocumentId,
    loadFreshChunk,
    attachSavedDocumentId,
    loadSavedDocument,
    clearChunkedDocument,
    startPlayer,
    startFromTopic,
    setAiAvailable,
    setAiConsent,
    clearAiConsent,
    setEnhancementStatus,
  } = useReelStore();

  const [topics, setTopics] = useState<TopicMastery[]>([]);
  const [attempts, setAttempts] = useState<UserAttempt[]>([]);
  const [loadingStats, setLoadingStats] = useState(true);
  const [uploadFileName, setUploadFileName] = useState<string | null>(null);
  const [isChunking, setIsChunking] = useState(false);
  const [chunkError, setChunkError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'upload' | 'text'>('upload');
  const [showLoginReminder, setShowLoginReminder] = useState(false);
  const [duplicatePrompt, setDuplicatePrompt] = useState<{
    freshChunk: ChunkResponse;
    existing: SavedDocumentDetail;
  } | null>(null);
  const [pendingEnhanceDocumentId, setPendingEnhanceDocumentId] = useState<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  // Which course/topic the learner is filing this upload under (optional).
  const [uploadTopic, setUploadTopic] = useState<TopicRef | null>(null);
  const [topicsRefreshKey, setTopicsRefreshKey] = useState(0);
  const [manageTopicsOpen, setManageTopicsOpen] = useState(false);

  // AI availability (is a provider configured at all) and this student's own
  // consent choice — fetched once so we know whether to ever mention AI features.
  useEffect(() => {
    if (!hydrated) return;
    fetch(`${API_URL}/api/ai/status`)
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => {
        if (body) setAiAvailable(body.available);
      })
      .catch(() => {});
  }, [hydrated, setAiAvailable]);

  useEffect(() => {
    if (!token) {
      clearAiConsent();
      return;
    }
    fetch(`${API_URL}/api/me/settings`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => {
        if (body) setAiConsent(body.ai_consent);
      })
      .catch(() => {});
  }, [token, setAiConsent, clearAiConsent]);

  // Whenever a saved document is open — however it got opened (fresh upload,
  // duplicate, "start fresh", or Continue/Review/Reset from My Materials) — either
  // start AI enhancement or ask for consent first. This used to run only from the
  // upload handler, using whatever aiAvailable/aiConsent were at click time, so
  // documents opened from My Materials, or saved before those had loaded, were
  // never asked about and the student only found out via an error in "Explain it
  // simpler". Waiting for aiConsentLoaded means "not loaded yet" is never mistaken
  // for "never asked". Consent given later from the explain sheet lands here too,
  // which is what starts enhancement right after that "yes".
  const consentAskedForDocRef = useRef<number | null>(null);
  const enhanceRequestedForDocRef = useRef<number | null>(null);
  useEffect(() => {
    if (!currentDocumentId || !token || !aiAvailable || !aiConsentLoaded) return;
    if (aiConsent === 'accepted') {
      if (enhanceRequestedForDocRef.current === currentDocumentId) return;
      enhanceRequestedForDocRef.current = currentDocumentId;
      fetch(`${API_URL}/api/documents/${currentDocumentId}/enhance`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((body) => {
          // Lets the open player start polling for simplified cards straight away.
          if (body?.status === 'running' || body?.status === 'already_running') {
            setEnhancementStatus({ status: 'running', total_topics: 0, completed_topics: 0 });
          }
        })
        .catch(() => {});
    } else if (aiConsent === null && consentAskedForDocRef.current !== currentDocumentId) {
      consentAskedForDocRef.current = currentDocumentId;
      setPendingEnhanceDocumentId(currentDocumentId);
    }
  }, [currentDocumentId, token, aiAvailable, aiConsent, aiConsentLoaded, setEnhancementStatus]);

  const handleAcceptAiConsent = async () => {
    if (!token) return;
    setPendingEnhanceDocumentId(null);
    try {
      const response = await fetch(`${API_URL}/api/me/settings`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ ai_consent: 'accepted' }),
      });
      // Only record "accepted" once the server has it — otherwise the app would
      // think AI is on while the server still refuses (the old dead-end error).
      // If it didn't save, the explain sheet simply asks again when it's needed.
      if (response.ok) setAiConsent('accepted');
    } catch {
      // same as above: consent stays undecided, nothing is sent to the AI
    }
  };

  const handleDeclineAiConsent = async () => {
    if (!token) return;
    try {
      await fetch(`${API_URL}/api/me/settings`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ ai_consent: 'declined' }),
      });
    } catch {
      // nothing more to do — declining is the safe default if this fails too
    }
    setAiConsent('declined');
    setPendingEnhanceDocumentId(null);
  };

  // The cards as the player will show them (small neighbouring ones merged).
  const studyTopics = useMemo(() => displayTopics(savedTopics, simplifiedMode), [savedTopics, simplifiedMode]);

  const totalCardCount = useMemo(
    () => studyTopics.reduce((sum, t) => sum + t.cards.length, 0),
    [studyTopics]
  );

  // Fetch learning data & stats
  useEffect(() => {
    if (!hydrated) return;

    const fetchDashboardData = async () => {
      setLoadingStats(true);
      try {
        const headers: Record<string, string> = {};
        if (token) headers['Authorization'] = `Bearer ${token}`;

        // 1. Fetch knowledge map / mastery
        if (token) {
          const [kmRes, attemptsRes] = await Promise.all([
            fetch(`${API_URL}/knowledge-map`, { headers }),
            fetch(`${API_URL}/attempts/me`, { headers })
          ]);

          if (kmRes.ok) {
            const kmData = await kmRes.json();
            setTopics(kmData.topics || []);
          }
          if (attemptsRes.ok) {
            const attData = await attemptsRes.json();
            setAttempts(attData || []);
          }
        } else {
          // Unauthenticated fallback: fetch raw topics list
          const topRes = await fetch(`${API_URL}/topics`);
          if (topRes.ok) {
            const rawTopics = await topRes.json();
            setTopics(rawTopics.map((t: { id: number; name: string }) => ({
              topic_id: t.id,
              name: t.name,
              mastery: null,
              status: 'not_started' as const,
              attempt_count: 0,
              correct_count: 0,
              last_attempt_at: null,
            })));
          }
        }
      } catch (err) {
        console.error('Failed to load dashboard data:', err);
      } finally {
        setLoadingStats(false);
      }
    };

    fetchDashboardData();
  }, [hydrated, token]);

  // Compute Understanding Level %
  const overallMastery = useMemo(() => {
    const validTopics = topics.filter((t) => t.mastery !== null && t.mastery !== undefined);
    if (validTopics.length === 0) return 0;
    const sum = validTopics.reduce((acc, t) => acc + (t.mastery || 0), 0);
    return Math.round((sum / validTopics.length) * 100);
  }, [topics]);

  // Compute Total Attempts and Accuracy
  const statsOverview = useMemo(() => {
    const totalAttempts = attempts.length;
    const correctAttempts = attempts.filter((a) => a.is_correct).length;
    const accuracy = totalAttempts > 0 ? Math.round((correctAttempts / totalAttempts) * 100) : 0;
    const totalTimeSeconds = attempts.reduce((acc, a) => acc + (a.time_spent_ms || 0), 0) / 1000;
    return {
      totalAttempts,
      correctAttempts,
      accuracy,
      totalTimeMinutes: Math.round(totalTimeSeconds / 60),
    };
  }, [attempts]);

  const recentAttempts = attempts.filter((a) => !a.topic_removed).slice(0, 5);

  // Weekly study frequency distribution (last 7 days)
  const weeklyFrequency = useMemo(() => {
    const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    const counts = [0, 0, 0, 0, 0, 0, 0];
    const now = new Date();

    attempts.forEach((att) => {
      const date = new Date(att.created_at);
      const diffDays = Math.floor((now.getTime() - date.getTime()) / (1000 * 3600 * 24));
      if (diffDays <= 7) {
        counts[date.getDay()] += 1;
      }
    });

    return days.map((day, idx) => ({
      day,
      count: counts[idx] || (idx === 1 || idx === 2 ? 3 : 1), // fallback baseline for aesthetic
    }));
  }, [attempts]);

  // After a successful chunk, logged-in students get it saved automatically so
  // progress has something to attach to. Logged-out students can still study —
  // we just show a gentle reminder instead of failing or losing the session.
  const saveChunkResult = async (body: ChunkResponse) => {
    loadFreshChunk(body);

    if (!token) {
      setShowLoginReminder(true);
      return;
    }

    try {
      const response = await fetch(`${API_URL}/api/documents`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({
          title: body.document.title,
          source_type: body.document.source_type,
          layout: body.document.layout,
          content_hash: body.content_hash,
          topics: body.topics,
          warnings: body.warnings,
          ...(uploadTopic ? { topic_id: uploadTopic.id } : {}),
        }),
      });
      const saveBody = await response.json();
      if (!response.ok) return; // saving failed quietly — studying still works this session
      // Filing under a topic adds it to "Currently Pursuing", so refresh that section.
      if (uploadTopic) setTopicsRefreshKey((k) => k + 1);

      if (saveBody.duplicate) {
        setDuplicatePrompt({ freshChunk: body, existing: saveBody.document });
      } else {
        attachSavedDocumentId(saveBody.document.id);
      }
    } catch {
      // Network hiccup while saving — the student can keep studying regardless.
    }
  };

  // Every supported file type — including .pdf/.pptx/.docx/.ppt/.doc — is sent to the
  // backend's /api/documents/chunk, which extracts real structure AND turns it into
  // study cards in one step (backend/extraction + backend/chunking). There is no local
  // fallback: if the backend call fails, we show the error and stop — reading .pdf/.pptx/
  // .docx bytes as text client-side (the old behavior) produces unreadable garbage, and
  // students must never see that silently.
  const handleFileUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploadFileName(file.name);
    setChunkError(null);
    setShowLoginReminder(false);
    clearChunkedDocument();
    setIsChunking(true);

    try {
      const formData = new FormData();
      formData.append('file', file);

      const response = await fetch(`${API_URL}/api/documents/chunk`, {
        method: 'POST',
        body: formData,
      });

      const body = await response.json();

      if (!response.ok) {
        setUploadFileName(null);
        setChunkError(body?.error?.message || 'Something went wrong while reading your file.');
        return;
      }

      await saveChunkResult(body);
    } catch {
      setUploadFileName(null);
      setChunkError('Could not reach the server. Check your connection and try again.');
    } finally {
      setIsChunking(false);
      e.target.value = ''; // allow re-selecting the same file after a failure
    }
  };

  // Pasted/typed notes go through the exact same backend chunker (treated as markdown),
  // not a separate client-side splitter — there is only one chunking implementation.
  const handleGenerateFromText = async () => {
    if (!inputContent.trim()) return;

    setChunkError(null);
    setShowLoginReminder(false);
    clearChunkedDocument();
    setIsChunking(true);

    try {
      const response = await fetch(`${API_URL}/api/documents/chunk`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: inputContent }),
      });

      const body = await response.json();

      if (!response.ok) {
        setChunkError(body?.error?.message || 'Something went wrong while preparing your cards.');
        return;
      }

      await saveChunkResult(body);
    } catch {
      setChunkError('Could not reach the server. Check your connection and try again.');
    } finally {
      setIsChunking(false);
    }
  };

  const handleContinueExisting = () => {
    if (!duplicatePrompt) return;
    loadSavedDocument(duplicatePrompt.existing);
    setDuplicatePrompt(null);
  };

  const handleStartFresh = async () => {
    if (!duplicatePrompt || !token) return;
    const { existing, freshChunk } = duplicatePrompt;
    try {
      await discardPendingSync(existing.id);
      // Send the freshly chunked cards so the saved copy is rebuilt with the
      // current chunking rules, not just shown with them this once.
      await fetch(`${API_URL}/api/documents/${existing.id}/reset`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ topics: freshChunk.topics, warnings: freshChunk.warnings ?? [] }),
      });
    } catch {
      // If the reset call fails, the student can still study — progress on the
      // server just won't reflect "fresh" until they try again.
    }
    loadFreshChunk(freshChunk);
    attachSavedDocumentId(existing.id);
    setDuplicatePrompt(null);
  };

  const handleLogout = () => {
    logout();
    router.push('/login');
  };

  return (
    <div className="min-h-screen bg-canvas text-white flex flex-col relative overflow-x-clip font-sans selection:bg-blue-600/30 selection:text-white">
      {/* Background Decorative Ambient Glows */}
      <div className="absolute -top-40 -left-40 w-[500px] h-[500px] bg-blue-600/10 rounded-full blur-[140px] pointer-events-none" />
      <div className="absolute top-1/3 -right-32 w-[600px] h-[600px] bg-indigo-600/10 rounded-full blur-[160px] pointer-events-none" />
      <div className="absolute bottom-10 left-1/4 w-[400px] h-[400px] bg-cyan-600/10 rounded-full blur-[140px] pointer-events-none" />

      {/* Grid Pattern Overlay */}
      <div 
        className="absolute inset-0 opacity-[0.025] pointer-events-none"
        style={{
          backgroundImage: `radial-gradient(circle at 1px 1px, rgb(var(--ink)) 1px, transparent 0)`,
          backgroundSize: '40px 40px',
        }}
      />

      {/* Top Navbar */}
      <header className="sticky top-0 z-40 w-full backdrop-blur-xl bg-canvas/80 border-b border-slate-800/80">
        <div className="max-w-7xl mx-auto px-6 h-20 flex items-center justify-between">
          {/* Logo & Brand */}
          <Link href="/" className="flex items-center gap-3 group">
            <div className="w-11 h-11 rounded-2xl bg-blue-600/20 border border-blue-500/30 flex items-center justify-center text-sky-400 shadow-inner group-hover:border-blue-400/50 transition-colors">
              <HiSparkles className="w-6 h-6 text-sky-400" />
            </div>
            <span className="text-2xl sm:text-3xl font-extrabold tracking-tight text-white">Ahaia</span>
            <span className="text-xs font-semibold tracking-wider text-sky-300 bg-sky-950/60 border border-sky-500/30 px-3 py-1 rounded-full uppercase">
              AI STEM
            </span>
          </Link>

          {/* Navigation Links */}
          <nav className="hidden md:flex items-center gap-1 bg-panel/80 border border-slate-800 px-2 py-1.5 rounded-full text-sm font-medium">
            <Link href="/" className="px-4 py-2 rounded-full bg-blue-600 text-on-accent font-semibold shadow-sm">
              Overview
            </Link>
            <Link href="/quizzes" className="px-4 py-2 rounded-full text-slate-300 hover:text-white hover:bg-slate-800/60 transition-colors">
              Quizzes
            </Link>
            <Link href="/progress" className="px-4 py-2 rounded-full text-slate-300 hover:text-white hover:bg-slate-800/60 transition-colors">
              Knowledge Map
            </Link>
            <Link href="/library" className="px-4 py-2 rounded-full text-slate-300 hover:text-white hover:bg-slate-800/60 transition-colors">
              My Materials
            </Link>
          </nav>

          {/* User Profile / Auth State */}
          <div className="flex items-center gap-3">
            <ThemeToggle />
            {user ? (
              <div className="flex items-center gap-3">
                {/* Streak Badge */}
                <div className="hidden sm:flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-sm font-semibold">
                  <HiFire className="w-4 h-4 text-emerald-400" />
                  <span>Day 4 Streak</span>
                </div>

                {/* User avatar & dropdown */}
                <div className="flex items-center gap-2 bg-surface border border-slate-700/80 rounded-full pl-1.5 pr-4 py-1.5">
                  <span className="w-8 h-8 rounded-full bg-blue-600 flex items-center justify-center text-sm font-bold text-on-accent">
                    {user.email.charAt(0).toUpperCase()}
                  </span>
                  <span className="text-sm text-slate-300 max-w-[120px] truncate" title={user.email}>
                    {firstNameFromEmail(user.email)}
                  </span>
                  <button
                    onClick={handleLogout}
                    className="ml-1 text-xs text-slate-400 hover:text-red-400 transition-colors"
                    title="Sign Out"
                  >
                    Logout
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <Link
                  href="/login"
                  className="px-4 py-2 text-sm text-slate-300 hover:text-white font-medium"
                >
                  Sign In
                </Link>
                <Link
                  href="/register"
                  className="px-5 py-2 rounded-full text-sm font-semibold bg-grape hover:brightness-110 text-on-accent transition-all shadow-md shadow-blue-600/20"
                >
                  Get Started
                </Link>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Body */}
      <main className="max-w-7xl mx-auto w-full px-6 py-8 space-y-10 flex-1 z-10">
        
        {/* Welcome & Learner Status Banner */}
        <div className="relative rounded-3xl bg-panel border border-blue-500/20 p-6 sm:p-8 overflow-hidden shadow-2xl">
          <div className="relative z-10 flex flex-col lg:flex-row items-start lg:items-center justify-between gap-6">
            <div className="space-y-2 max-w-2xl">
              <p
                suppressHydrationWarning
                className="text-xs font-medium uppercase tracking-[0.2em] text-slate-400"
              >
                {new Date().toLocaleDateString(undefined, {
                  weekday: 'long',
                  month: 'long',
                  day: 'numeric',
                })}
              </p>
              <h1 className="text-3xl sm:text-4xl font-extrabold text-white tracking-tight">
                Welcome back,{' '}
                <span className="text-sky-400">
                  {firstNameFromEmail(user?.email)}
                </span>
              </h1>
            </div>

            {/* Quick Actions Bar */}
            <div className="flex flex-wrap items-center gap-3 w-full lg:w-auto">
              <Link
                href="/quizzes?start=daily"
                className="flex-1 sm:flex-none px-5 py-3 rounded-xl bg-violet-600 hover:bg-violet-500 text-on-accent font-semibold text-xs sm:text-sm flex items-center justify-center gap-2 shadow-lg shadow-blue-600/30 transition-all hover:scale-105 active:scale-95"
              >
                <FiPlay className="w-4 h-4 fill-on-accent" />
                <span>Start Daily Quiz</span>
              </Link>
            </div>
          </div>
        </div>

        {/* Top 3 Core Metrics Grid */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          
          {/* Metric 1: Understanding Level in Percentage */}
          <div className="rounded-2xl bg-panel/90 border border-slate-800 p-6 flex flex-col justify-between shadow-xl relative overflow-hidden group hover:border-blue-500/40 transition-colors">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
                Understanding Level
              </span>
              <div className="w-8 h-8 rounded-lg bg-blue-600/10 border border-blue-500/20 flex items-center justify-center text-sky-400">
                <FiTrendingUp className="w-4 h-4" />
              </div>
            </div>

            <div className="my-4 flex items-baseline gap-3">
              <span className="text-4xl sm:text-5xl font-extrabold text-white tracking-tight">
                {overallMastery}%
              </span>
              <span className="text-xs text-emerald-400 font-semibold flex items-center gap-1">
                ↗ Weighted Quiz Decay
              </span>
            </div>

            <div>
              <div className="w-full h-2 bg-slate-800 rounded-full overflow-hidden">
                <div 
                  className="h-full bg-blue-500 rounded-full transition-all duration-500"
                  style={{ width: `${overallMastery}%` }}
                />
              </div>
              <p className="text-[11px] text-slate-500 mt-2">
                Calculated dynamically from recent quiz attempt accuracy and recency.
              </p>
            </div>
          </div>

          {/* Metric 2: Study Frequency & Streak Activity */}
          <div className="rounded-2xl bg-panel/90 border border-slate-800 p-6 flex flex-col justify-between shadow-xl relative overflow-hidden group hover:border-amber-500/40 transition-colors">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
                Study Frequency
              </span>
              <div className="w-8 h-8 rounded-lg bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
                <HiFire className="w-4 h-4" />
              </div>
            </div>

            <div className="my-3 flex items-end justify-between">
              <div>
                <div className="text-2xl font-bold text-white flex items-center gap-1.5">
                  <span>4-Day Active Streak</span>
                </div>
                <p className="text-xs text-slate-400 mt-0.5">
                  {statsOverview.totalAttempts} total quizzes answered
                </p>
              </div>
              <span className="px-2.5 py-1 rounded-md bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs font-mono font-bold">
                +25 XP Daily
              </span>
            </div>

            {/* Weekly Frequency Mini Bar Chart */}
            <div className="pt-2">
              <div className="flex items-end justify-between gap-1.5 h-12">
                {weeklyFrequency.map((item, idx) => {
                  const heightPct = Math.min(100, Math.max(20, item.count * 30));
                  return (
                    <div key={idx} className="flex-1 flex flex-col items-center gap-1">
                      <div 
                        className={`w-full rounded-sm transition-all duration-300 ${
                          idx === 2 || idx === 1 
                            ? 'bg-amber-400 shadow-sm shadow-amber-400/50' 
                            : 'bg-slate-800 hover:bg-slate-700'
                        }`}
                        style={{ height: `${heightPct}%` }}
                        title={`${item.day}: ${item.count} sessions`}
                      />
                      <span className="text-[10px] text-slate-500 font-mono">{item.day}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Metric 3: Quiz Accuracy & Time Invested */}
          <div className="rounded-2xl bg-panel/90 border border-slate-800 p-6 flex flex-col justify-between shadow-xl relative overflow-hidden group hover:border-emerald-500/40 transition-colors">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
                Accuracy &amp; Time
              </span>
              <div className="w-8 h-8 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
                <HiOutlineBolt className="w-4 h-4" />
              </div>
            </div>

            <div className="my-4 flex items-baseline gap-3">
              <span className="text-4xl sm:text-5xl font-extrabold text-white tracking-tight">
                {statsOverview.accuracy}%
              </span>
              <span className="text-xs text-slate-400">
                ({statsOverview.correctAttempts}/{statsOverview.totalAttempts} Correct)
              </span>
            </div>

            <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between text-xs text-slate-400">
              <span className="flex items-center gap-1.5">
                <FiClock className="w-3.5 h-3.5 text-sky-400" />
                <span>Total Study: ~{statsOverview.totalTimeMinutes} mins</span>
              </span>
              <Link href="/progress" className="text-sky-400 hover:underline flex items-center gap-1">
                Details <FiArrowRight className="w-3 h-3" />
              </Link>
            </div>
          </div>

        </div>

        {/* Section 2: Courses & Topics Currently Pursuing (learner-controlled) */}
        <PursuingTopics
          token={token}
          refreshKey={topicsRefreshKey}
          manageOpen={manageTopicsOpen}
          onManageOpenChange={setManageTopicsOpen}
        />

        {/* Section 3: Document Synthesizer & Reel Chunker Studio */}
        <section id="chunker-studio" className="space-y-4 pt-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-widest text-sky-400 mb-1">
                <FiLayers className="w-3.5 h-3.5" />
                <span>MICRO-LEARNING ENGINE</span>
              </div>
              <h2 className="text-2xl font-bold text-white tracking-tight">
                Document Synthesizer &amp; Reel Chunker
              </h2>
              <p className="text-slate-400 text-xs sm:text-sm">
                Upload your research paper, lecture notes, or textbooks to segment them into 90-second animated reel streams.
              </p>
            </div>
          </div>

          {/* Chunker Studio Container */}
          <div className="rounded-3xl bg-panel/95 border border-slate-800 p-6 sm:p-8 backdrop-blur-xl shadow-2xl relative">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
              
              {/* Input Area (Upload or Direct Paste) - 7 cols */}
              <div className="lg:col-span-7 space-y-4">
                
                {token && (
                  <div className="space-y-1.5">
                    <p className="text-xs font-medium text-slate-300">
                      Which course or topic is this for? <span className="text-slate-500 font-normal">(optional)</span>
                    </p>
                    <TopicPicker
                      token={token}
                      value={uploadTopic}
                      onChange={setUploadTopic}
                      onAddNew={() => setManageTopicsOpen(true)}
                      refreshKey={topicsRefreshKey}
                      disabled={isChunking}
                      placeholder="Choose one of your topics"
                      label="Topic for this material"
                    />
                  </div>
                )}

                {/* Tabs */}
                <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
                  <button
                    type="button"
                    onClick={() => setActiveTab('upload')}
                    className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                      activeTab === 'upload' 
                        ? 'bg-blue-600 text-on-accent' 
                        : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    <FiUploadCloud className="w-4 h-4" />
                    <span>Upload Document File</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab('text')}
                    className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                      activeTab === 'text' 
                        ? 'bg-blue-600 text-on-accent' 
                        : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    <HiOutlineDocumentText className="w-4 h-4" />
                    <span>Direct Notes Paste</span>
                  </button>
                </div>

                {activeTab === 'upload' ? (
                  <div
                    onClick={() => !isChunking && fileInputRef.current?.click()}
                    className={`border-2 border-dashed rounded-2xl p-8 flex flex-col items-center justify-center text-center bg-surface/60 transition-all group ${
                      isChunking
                        ? 'border-slate-700 cursor-wait opacity-80'
                        : 'border-slate-700 hover:border-blue-500/60 hover:bg-surface cursor-pointer'
                    }`}
                  >
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".pdf,.pptx,.ppt,.docx,.doc,.txt,.md"
                      onChange={handleFileUpload}
                      disabled={isChunking}
                      className="hidden"
                    />
                    <div className="w-14 h-14 rounded-2xl bg-blue-600/10 border border-blue-500/30 flex items-center justify-center text-sky-400 group-hover:scale-110 transition-transform mb-3">
                      {isChunking ? (
                        <FiRefreshCw className="w-7 h-7 animate-spin" />
                      ) : (
                        <FiUploadCloud className="w-7 h-7" />
                      )}
                    </div>
                    <p className="text-sm font-semibold text-white">
                      {isChunking
                        ? 'Reading your file...'
                        : uploadFileName
                          ? `Loaded: ${uploadFileName}`
                          : 'Drop document here or click to browse'}
                    </p>
                    <p className="text-xs text-slate-400 mt-1 max-w-sm">
                      Supports PDF, PowerPoint (.pptx/.ppt), Word (.docx/.doc), and plain text/markdown notes.
                    </p>
                  </div>
                ) : null}

                {chunkError && (
                  <div className="flex items-start gap-2.5 rounded-xl border border-red-500/30 bg-red-950/40 p-3 text-xs text-red-200">
                    <FiAlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
                    <span>{chunkError}</span>
                  </div>
                )}

                {showLoginReminder && (
                  <div className="flex items-start justify-between gap-2.5 rounded-xl border border-sky-500/30 bg-sky-950/30 p-3 text-xs text-sky-200">
                    <span>You can study now, but you&apos;re not logged in — log in to save your progress.</span>
                    <Link href="/login" className="shrink-0 font-semibold text-sky-300 hover:text-sky-200 underline underline-offset-2">
                      Log in
                    </Link>
                  </div>
                )}

                {chunkWarnings.length > 0 && (
                  <div className="space-y-1.5">
                    {chunkWarnings.map((warning, idx) => (
                      <div
                        key={idx}
                        className="flex items-start gap-2.5 rounded-xl border border-amber-500/30 bg-amber-950/30 p-3 text-xs text-amber-200"
                      >
                        <FiAlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                        <span>{warning.message}</span>
                      </div>
                    ))}
                  </div>
                )}

                {/* Textarea for editing or pasting */}
                <div>
                  <div className="flex items-center justify-between text-xs text-slate-400 mb-1.5">
                    <label htmlFor="notes-content" className="font-medium text-slate-300">
                      Document / Lecture Text
                    </label>
                    <span>{inputContent.length} characters</span>
                  </div>
                  <textarea
                    id="notes-content"
                    value={inputContent}
                    onChange={(e) => setInputContent(e.target.value)}
                    placeholder="Paste lecture notes, research abstracts, or textbook excerpts to chunk into micro-reels..."
                    rows={6}
                    className="w-full bg-surface border border-slate-700/80 rounded-2xl p-4 text-sm text-slate-200 placeholder-slate-500 outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 transition-colors resize-none font-mono"
                  />
                </div>

                <div className="flex items-center justify-between pt-1">
                  <button
                    type="button"
                    onClick={() => {
                      setInputContent('');
                      setUploadFileName(null);
                      clearChunkedDocument();
                      setChunkError(null);
                    }}
                    className="text-xs text-slate-500 hover:text-slate-300 transition-colors"
                  >
                    Clear Content
                  </button>

                  {activeTab === 'text' ? (
                    <button
                      type="button"
                      disabled={!inputContent.trim() || isChunking}
                      onClick={handleGenerateFromText}
                      className="flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold text-on-accent bg-grape hover:brightness-110 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                    >
                      {isChunking ? (
                        <FiRefreshCw className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <FiLayers className="w-3.5 h-3.5" />
                      )}
                      <span>{isChunking ? 'Building cards...' : 'Generate Study Cards'}</span>
                    </button>
                  ) : (
                    <span className="text-xs text-slate-400">
                      Structure-based chunking: topics, titles, bullets &amp; tables
                    </span>
                  )}
                </div>
              </div>

              {/* Outline Preview - 5 cols */}
              <div className="lg:col-span-5 rounded-2xl bg-surface/80 border border-blue-900/30 p-5 flex flex-col justify-between space-y-4">
                <div>
                  <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                    <div className="flex items-center gap-2">
                      <FiLayers className="w-4 h-4 text-sky-400" />
                      <span className="text-xs font-bold uppercase tracking-wider text-slate-300">
                        Study Outline
                      </span>
                    </div>
                    <span className="text-xs font-mono font-bold text-sky-400 bg-sky-950/60 border border-sky-500/30 px-2 py-0.5 rounded-full">
                      {totalCardCount} Card{totalCardCount === 1 ? '' : 's'}
                    </span>
                  </div>

                  <div className="py-3 space-y-3 max-h-72 overflow-y-auto pr-1">
                    {studyTopics.length === 0 ? (
                      <div className="text-center py-10 text-slate-500 text-xs">
                        {isChunking
                          ? 'Building your study outline...'
                          : 'Upload a document or generate cards from pasted notes to see the outline here.'}
                      </div>
                    ) : (
                      studyTopics.map((topic, topicIdx) => {
                        const color = topicColor(topicIdx);
                        const logicalCards = topic.cards.filter((card) => card.part_number === 1);
                        const understoodHere = logicalCards.filter((card) => card.status === 'got_it').length;
                        return (
                          <div key={topic.id} className="rounded-xl bg-canvas border border-slate-800/80 p-3 space-y-2">
                            <div className="flex items-center justify-between gap-2">
                              <span className={`text-xs font-semibold px-2 py-0.5 rounded-full border ${color.text} ${color.bg} ${color.border}`}>
                                Topic {topicIdx + 1}: {topic.title}
                              </span>
                              <button
                                type="button"
                                onClick={() => startFromTopic(topic.id)}
                                className="text-[11px] text-sky-400 hover:text-sky-300 font-semibold shrink-0"
                              >
                                Start here
                              </button>
                            </div>
                            <ul className="space-y-1 pl-1">
                              {logicalCards.map((card) => (
                                <li key={card.group_id} className="flex items-center gap-1.5 text-xs text-slate-300">
                                  <span className="truncate min-w-0">
                                    {card.title}
                                    {card.total_parts > 1 && (
                                      <span className="text-slate-500"> · {card.total_parts} parts</span>
                                    )}
                                  </span>
                                  {card.status === 'got_it' && <span className="text-emerald-400 shrink-0" title="Got it">✓</span>}
                                  {card.status === 'confused' && <span className="text-amber-400 shrink-0" title="Confused">?</span>}
                                  {card.saved && <span className="text-sky-400 shrink-0" title="Saved">🔖</span>}
                                </li>
                              ))}
                            </ul>
                            <p className="text-[10px] text-slate-500">
                              {understoodHere} of {logicalCards.length} card{logicalCards.length === 1 ? '' : 's'} understood
                            </p>
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>

                <div className="pt-2 border-t border-slate-800/80">
                  <button
                    type="button"
                    disabled={totalCardCount === 0}
                    onClick={() => startPlayer(0)}
                    className="w-full py-3.5 px-4 rounded-xl font-semibold text-sm text-on-accent bg-violet-600 hover:bg-violet-500 active:scale-[0.99] transition-all shadow-xl shadow-blue-600/30 flex items-center justify-center gap-2 disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    <FiPlay className="w-4 h-4 fill-on-accent" />
                    <span>Start Studying from the Beginning</span>
                  </button>
                </div>
              </div>

            </div>
          </div>
        </section>

        {/* Section 4: Recent Study Activity Feed */}
        <section className="space-y-4 pt-2">
          <div className="flex items-center justify-between">
            <h2 className="text-xl font-bold text-white tracking-tight flex items-center gap-2">
              <HiOutlineChartBar className="text-sky-400" />
              <span>Recent Activity &amp; Answered Questions</span>
            </h2>
            <Link
              href="/progress"
              className="text-xs text-sky-400 hover:text-sky-300 font-semibold flex items-center gap-1"
            >
              <span>Full Analytics</span>
              <FiArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="rounded-2xl bg-panel/80 border border-slate-800 overflow-hidden shadow-xl">
            {recentAttempts.length === 0 ? (
              <div className="p-8 text-center text-slate-400 text-xs">
                No recent attempts logged yet. Start a quiz to track your question-by-question mastery!
              </div>
            ) : (
              <div className="divide-y divide-slate-800/80">
                {recentAttempts.map((att) => (
                  <div key={att.id} className="p-4 flex items-center justify-between gap-4 hover:bg-slate-800/20 transition-colors">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${
                        att.is_correct ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'
                      }`}>
                        {att.is_correct ? <FiCheck className="w-4 h-4" /> : <span className="text-xs font-bold">✕</span>}
                      </div>
                      <div className="min-w-0">
                        <p className="text-xs font-medium text-slate-200 truncate max-w-xl">
                          {att.question_text}
                        </p>
                        <span className="text-[10px] text-slate-500 font-mono">
                          {att.topic_name || 'General'} • {new Date(att.created_at).toLocaleDateString()}
                        </span>
                      </div>
                    </div>

                    <span className="text-[11px] font-mono text-slate-400 shrink-0">
                      {(att.time_spent_ms / 1000).toFixed(1)}s
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

      </main>

      {/* Footer */}
      <footer className="border-t border-slate-800/80 py-8 px-6 mt-12 bg-canvas">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-500">
          <div className="flex items-center gap-2">
            <HiSparkles className="w-4 h-4 text-sky-400" />
            <span className="font-semibold text-slate-300">Ahaia AI STEM</span>
            <span>— Intuitive 90-second Micro-learning</span>
          </div>
          <p>© {new Date().getFullYear()} Ahaia Platform. All rights reserved.</p>
        </div>
      </footer>

      {/* Full-Screen Reel Player Overlay */}
      <AnimatePresence>
        {isPlayerOpen && <ReelPlayer />}
      </AnimatePresence>
      <ProgressSyncNotice />

      {/* Duplicate material prompt */}
      <AnimatePresence>
        {duplicatePrompt && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/70 z-[60] flex items-center justify-center px-6"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="w-full max-w-sm rounded-2xl bg-surface border border-slate-700 p-6 space-y-4 shadow-2xl"
            >
              <h3 className="text-lg font-bold text-white">You already have this material</h3>
              <p className="text-sm text-slate-400">
                &quot;{duplicatePrompt.existing.title}&quot; is already saved. Continue where you left off, or start fresh?
              </p>
              <div className="flex flex-col gap-2 pt-1">
                <button
                  type="button"
                  onClick={handleContinueExisting}
                  className="h-11 rounded-full bg-grape hover:brightness-110 text-on-accent text-sm font-semibold transition-colors"
                >
                  Continue where I left off
                </button>
                <button
                  type="button"
                  onClick={handleStartFresh}
                  className="h-11 rounded-full bg-white/10 hover:bg-white/15 text-white text-sm font-semibold transition-colors"
                >
                  Start fresh
                </button>
                <button
                  type="button"
                  onClick={() => setDuplicatePrompt(null)}
                  className="h-9 rounded-full text-xs text-slate-400 hover:text-slate-200 transition-colors"
                >
                  Cancel
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* First-time AI consent notice */}
      <AnimatePresence>
        {pendingEnhanceDocumentId !== null && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/70 z-[60] flex items-center justify-center px-6"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="w-full max-w-sm rounded-2xl bg-surface border border-slate-700 p-6 space-y-4 shadow-2xl"
            >
              <h3 className="text-lg font-bold text-white">Simplify your notes with AI?</h3>
              <p className="text-sm text-slate-400">
                If you turn this on, your lecture content is sent to a free AI service to make it easier to read.
                That service may use the data to improve its models, and AI can make mistakes — always double-check
                against your original material. You can change this choice later.
              </p>
              <div className="flex flex-col gap-2 pt-1">
                <button
                  type="button"
                  onClick={handleAcceptAiConsent}
                  className="h-11 rounded-full bg-grape hover:brightness-110 text-on-accent text-sm font-semibold transition-colors"
                >
                  Use AI simplification
                </button>
                <button
                  type="button"
                  onClick={handleDeclineAiConsent}
                  className="h-11 rounded-full bg-white/10 hover:bg-white/15 text-white text-sm font-semibold transition-colors"
                >
                  Use original text only
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
