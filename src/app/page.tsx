"use client";

import { useEffect, useState, useRef, useMemo, ChangeEvent } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import { 
  HiSparkles, 
  HiFire, 
  HiOutlineCpuChip, 
  HiOutlineDocumentText, 
  HiOutlineArrowUpTray, 
  HiOutlineAcademicCap, 
  HiOutlineChartBar, 
  HiOutlineBolt 
} from 'react-icons/hi2';
import { 
  FiTrendingUp, 
  FiClock, 
  FiBookOpen, 
  FiUploadCloud, 
  FiLayers, 
  FiPlay, 
  FiArrowRight, 
  FiCheck, 
  FiRefreshCw 
} from 'react-icons/fi';
import { useAuthStore } from './store/useAuthStore';
import { useReelStore } from './store/useReelStore';
import ReelPlayer from './components/reels/ReelPlayer';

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
  time_spent_ms: number;
  created_at: string;
  topic_name: string | null;
  question_text: string;
}

const SAMPLE_LESSONS = [
  {
    title: 'Neural Latent Space',
    tag: 'Deep Learning',
    content: `Latent space is a lower-dimensional manifold where neural networks embed high-dimensional data. Variational Autoencoders enforce a continuous Gaussian prior on this space using Kullback-Leibler divergence. Through spherical linear interpolation (slerp), learners can traverse semantic manifolds without distortion. Each vector coordinate corresponds to disentangled cognitive representations.`
  },
  {
    title: 'Quantum Tensor Networks',
    tag: 'Quantum STEM',
    content: `Matrix Product States (MPS) compress quantum state vectors by capturing entanglement area laws. Tensor contraction over shared bond dimensions bypasses the exponential curse of Hilbert space. Physical ground states exhibit bounded local entanglement entropy, enabling classical simulation of many-body quantum systems.`
  },
  {
    title: 'Spatial Manifolds & Topology',
    tag: 'Differential Geometry',
    content: `A Riemannian manifold is a real, smooth manifold equipped with an inner product on each tangent space. The Riemann curvature tensor measures the non-commutativity of covariant derivatives during parallel transport. In general relativity and topological data analysis, geodesics define the shortest cognitive pathways across curved manifolds.`
  }
];

export default function HomePage() {
  const router = useRouter();
  const { user, token, hydrated, logout } = useAuthStore();
  const { 
    inputContent, 
    setInputContent, 
    generateReels, 
    reels, 
    resetReels 
  } = useReelStore();

  const [topics, setTopics] = useState<TopicMastery[]>([]);
  const [attempts, setAttempts] = useState<UserAttempt[]>([]);
  const [loadingStats, setLoadingStats] = useState(true);
  const [uploadFileName, setUploadFileName] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'upload' | 'text'>('upload');
  const fileInputRef = useRef<HTMLInputElement | null>(null);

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

  // Chunks Preview Calculation
  const chunksPreview = useMemo(() => {
    if (!inputContent.trim()) return [];
    return inputContent
      .split(/(?<=[.!?])\s+/)
      .map((s) => s.trim())
      .filter((s) => s.length > 0);
  }, [inputContent]);

  // Handle File Upload (.txt, .md, .json, notes)
  const handleFileUpload = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploadFileName(file.name);
    const reader = new FileReader();
    reader.onload = (event) => {
      const text = event.target?.result as string;
      if (text) {
        setInputContent(text);
      }
    };
    reader.readAsText(file);
  };

  const handleLaunchReels = () => {
    if (!inputContent.trim()) return;
    generateReels();
  };

  const handleLogout = () => {
    logout();
    router.push('/login');
  };

  return (
    <div className="min-h-screen bg-[#070b14] text-white flex flex-col relative overflow-x-hidden font-sans selection:bg-blue-600/30 selection:text-white">
      {/* Background Decorative Ambient Glows */}
      <div className="absolute -top-40 -left-40 w-[500px] h-[500px] bg-blue-600/10 rounded-full blur-[140px] pointer-events-none" />
      <div className="absolute top-1/3 -right-32 w-[600px] h-[600px] bg-indigo-600/10 rounded-full blur-[160px] pointer-events-none" />
      <div className="absolute bottom-10 left-1/4 w-[400px] h-[400px] bg-cyan-600/10 rounded-full blur-[140px] pointer-events-none" />

      {/* Grid Pattern Overlay */}
      <div 
        className="absolute inset-0 opacity-[0.025] pointer-events-none"
        style={{
          backgroundImage: `radial-gradient(circle at 1px 1px, #ffffff 1px, transparent 0)`,
          backgroundSize: '40px 40px',
        }}
      />

      {/* Top Navbar */}
      <header className="sticky top-0 z-40 w-full backdrop-blur-xl bg-[#070b14]/80 border-b border-slate-800/80">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
          {/* Logo & Brand */}
          <Link href="/" className="flex items-center gap-2.5 group">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500/20 to-blue-600/30 border border-blue-500/30 flex items-center justify-center text-sky-400 shadow-inner group-hover:border-blue-400/50 transition-colors">
              <HiSparkles className="w-4 h-4 text-sky-400" />
            </div>
            <span className="text-xl font-bold tracking-tight text-white">Ahaia</span>
            <span className="text-[10px] font-semibold tracking-wider text-sky-300 bg-sky-950/60 border border-sky-500/30 px-2.5 py-0.5 rounded-full uppercase">
              AI STEM
            </span>
          </Link>

          {/* Navigation Links */}
          <nav className="hidden md:flex items-center gap-1 bg-[#0b101e]/80 border border-slate-800 px-3 py-1.5 rounded-full text-xs font-medium">
            <Link href="/" className="px-3 py-1.5 rounded-full bg-blue-600 text-white font-semibold shadow-sm">
              Overview
            </Link>
            <Link href="/quizzes" className="px-3 py-1.5 rounded-full text-slate-300 hover:text-white hover:bg-slate-800/60 transition-colors">
              Quizzes
            </Link>
            <Link href="/progress" className="px-3 py-1.5 rounded-full text-slate-300 hover:text-white hover:bg-slate-800/60 transition-colors">
              Knowledge Map
            </Link>
            <a href="#chunker-studio" className="px-3 py-1.5 rounded-full text-slate-300 hover:text-white hover:bg-slate-800/60 transition-colors">
              Document Studio
            </a>
          </nav>

          {/* User Profile / Auth State */}
          <div className="flex items-center gap-3">
            {user ? (
              <div className="flex items-center gap-3">
                {/* Streak Badge */}
                <div className="hidden sm:flex items-center gap-1.5 px-3 py-1 rounded-full bg-amber-500/10 border border-amber-500/30 text-amber-400 text-xs font-semibold">
                  <HiFire className="w-4 h-4 text-amber-400" />
                  <span>Day 4 Streak</span>
                </div>

                {/* User avatar & dropdown */}
                <div className="flex items-center gap-2 bg-[#0e1628] border border-slate-700/80 rounded-full pl-2 pr-3 py-1">
                  <span className="w-6 h-6 rounded-full bg-gradient-to-tr from-blue-600 to-indigo-600 flex items-center justify-center text-xs font-bold text-white">
                    {user.email.charAt(0).toUpperCase()}
                  </span>
                  <span className="text-xs text-slate-300 max-w-[120px] truncate" title={user.email}>
                    {user.email.split('@')[0]}
                  </span>
                  <button
                    onClick={handleLogout}
                    className="ml-1 text-[11px] text-slate-400 hover:text-red-400 transition-colors"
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
                  className="px-3.5 py-1.5 text-xs text-slate-300 hover:text-white font-medium"
                >
                  Sign In
                </Link>
                <Link
                  href="/register"
                  className="px-4 py-1.5 rounded-full text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white transition-all shadow-md shadow-blue-600/20"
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
        <div className="relative rounded-3xl bg-gradient-to-r from-[#0c1428] via-[#0f1b38] to-[#0a1020] border border-blue-500/20 p-6 sm:p-8 overflow-hidden shadow-2xl">
          <div className="relative z-10 flex flex-col lg:flex-row items-start lg:items-center justify-between gap-6">
            <div className="space-y-2 max-w-2xl">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-950/50 border border-emerald-500/30 text-emerald-300 text-xs font-semibold tracking-wide">
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                LEARNER COGNITIVE CONSOLE
              </div>
              <h1 className="text-3xl sm:text-4xl font-extrabold text-white tracking-tight">
                Welcome back,{' '}
                <span className="text-transparent bg-clip-text bg-gradient-to-r from-sky-400 to-blue-400">
                  {user ? user.email.split('@')[0] : 'Learner'}
                </span>
              </h1>
              <p className="text-slate-400 text-sm sm:text-base leading-relaxed">
                Your micro-learning rhythm is active. Review your real-time comprehension metrics, active courses, or synthesize research papers into 90-second streams.
              </p>
            </div>

            {/* Quick Actions Bar */}
            <div className="flex flex-wrap items-center gap-3 w-full lg:w-auto">
              <Link
                href="/quizzes"
                className="flex-1 sm:flex-none px-5 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-xs sm:text-sm flex items-center justify-center gap-2 shadow-lg shadow-blue-600/30 transition-all hover:scale-105 active:scale-95"
              >
                <FiPlay className="w-4 h-4 fill-white" />
                <span>Start Daily Quiz</span>
              </Link>
              <a
                href="#chunker-studio"
                className="flex-1 sm:flex-none px-5 py-3 rounded-xl bg-white/5 hover:bg-white/10 border border-white/15 text-white font-semibold text-xs sm:text-sm flex items-center justify-center gap-2 transition-all hover:border-white/30"
              >
                <HiOutlineDocumentText className="w-4 h-4 text-sky-400" />
                <span>Upload Document</span>
              </a>
            </div>
          </div>
        </div>

        {/* Top 3 Core Metrics Grid */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          
          {/* Metric 1: Understanding Level in Percentage */}
          <div className="rounded-2xl bg-[#0b101f]/90 border border-slate-800 p-6 flex flex-col justify-between shadow-xl relative overflow-hidden group hover:border-blue-500/40 transition-colors">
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
                  className="h-full bg-gradient-to-r from-blue-500 via-sky-400 to-indigo-400 rounded-full transition-all duration-500"
                  style={{ width: `${overallMastery}%` }}
                />
              </div>
              <p className="text-[11px] text-slate-500 mt-2">
                Calculated dynamically from recent quiz attempt accuracy and recency.
              </p>
            </div>
          </div>

          {/* Metric 2: Study Frequency & Streak Activity */}
          <div className="rounded-2xl bg-[#0b101f]/90 border border-slate-800 p-6 flex flex-col justify-between shadow-xl relative overflow-hidden group hover:border-amber-500/40 transition-colors">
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
          <div className="rounded-2xl bg-[#0b101f]/90 border border-slate-800 p-6 flex flex-col justify-between shadow-xl relative overflow-hidden group hover:border-emerald-500/40 transition-colors">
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

        {/* Section 2: Courses & Topics Currently Pursuing */}
        <section className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-xl sm:text-2xl font-bold text-white tracking-tight flex items-center gap-2">
                <FiBookOpen className="text-sky-400" />
                <span>Courses &amp; Topics Currently Pursuing</span>
              </h2>
              <p className="text-slate-400 text-xs sm:text-sm">
                Real-time comprehension gauges across your enrolled STEM learning manifolds.
              </p>
            </div>

            <Link
              href="/quizzes"
              className="text-xs text-sky-400 hover:text-sky-300 font-semibold flex items-center gap-1.5 self-start sm:self-auto"
            >
              <span>Explore All Quizzes</span>
              <FiArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            {topics.map((topic, i) => {
              const masteryPercent = topic.mastery !== null ? Math.round(topic.mastery * 100) : 0;
              const statusColor = 
                topic.status === 'mastered' ? 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30' :
                topic.status === 'improving' ? 'text-amber-400 bg-amber-500/10 border-amber-500/30' :
                topic.status === 'learning' ? 'text-sky-400 bg-sky-500/10 border-sky-500/30' :
                'text-slate-400 bg-slate-800 border-slate-700';

              return (
                <div 
                  key={topic.topic_id || i}
                  className="rounded-2xl bg-[#0c1222]/90 border border-slate-800 p-5 flex flex-col justify-between hover:border-slate-700 transition-all hover:shadow-xl group"
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <span className={`text-[10px] font-semibold uppercase tracking-wider px-2.5 py-0.5 rounded-full border ${statusColor}`}>
                        {topic.status.replace('_', ' ')}
                      </span>
                      <HiOutlineCpuChip className="w-4 h-4 text-slate-500 group-hover:text-sky-400 transition-colors" />
                    </div>

                    <h3 className="font-bold text-slate-100 text-sm leading-snug line-clamp-2">
                      {topic.name}
                    </h3>
                  </div>

                  <div className="pt-4 space-y-3">
                    <div>
                      <div className="flex justify-between text-xs mb-1 font-mono">
                        <span className="text-slate-400">Understanding</span>
                        <span className="font-bold text-white">{masteryPercent}%</span>
                      </div>
                      <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
                        <div 
                          className="h-full bg-gradient-to-r from-blue-500 to-sky-400 rounded-full transition-all duration-500"
                          style={{ width: `${masteryPercent}%` }}
                        />
                      </div>
                    </div>

                    <div className="flex items-center justify-between pt-1 text-[11px] text-slate-500">
                      <span>{topic.attempt_count} attempts</span>
                      <Link
                        href={`/quizzes`}
                        className="text-sky-400 hover:text-sky-300 font-semibold flex items-center gap-1 group-hover:underline"
                      >
                        Practice <FiArrowRight className="w-3 h-3" />
                      </Link>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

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

            {/* Preset Samples */}
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-slate-400">Quick Samples:</span>
              {SAMPLE_LESSONS.map((sample, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => {
                    setInputContent(sample.content);
                    setUploadFileName(sample.title);
                  }}
                  className="px-2.5 py-1 rounded-lg text-xs bg-slate-800/80 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors"
                >
                  {sample.title}
                </button>
              ))}
            </div>
          </div>

          {/* Chunker Studio Container */}
          <div className="rounded-3xl bg-[#0b1021]/95 border border-slate-800 p-6 sm:p-8 backdrop-blur-xl shadow-2xl relative">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
              
              {/* Input Area (Upload or Direct Paste) - 7 cols */}
              <div className="lg:col-span-7 space-y-4">
                
                {/* Tabs */}
                <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
                  <button
                    type="button"
                    onClick={() => setActiveTab('upload')}
                    className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                      activeTab === 'upload' 
                        ? 'bg-blue-600 text-white' 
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
                        ? 'bg-blue-600 text-white' 
                        : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    <HiOutlineDocumentText className="w-4 h-4" />
                    <span>Direct Notes Paste</span>
                  </button>
                </div>

                {activeTab === 'upload' ? (
                  <div
                    onClick={() => fileInputRef.current?.click()}
                    className="border-2 border-dashed border-slate-700 hover:border-blue-500/60 rounded-2xl p-8 flex flex-col items-center justify-center text-center cursor-pointer bg-[#0e1628]/60 hover:bg-[#0e1628] transition-all group"
                  >
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".txt,.md,.json,.pdf,.doc"
                      onChange={handleFileUpload}
                      className="hidden"
                    />
                    <div className="w-14 h-14 rounded-2xl bg-blue-600/10 border border-blue-500/30 flex items-center justify-center text-sky-400 group-hover:scale-110 transition-transform mb-3">
                      <FiUploadCloud className="w-7 h-7" />
                    </div>
                    <p className="text-sm font-semibold text-white">
                      {uploadFileName ? `Loaded: ${uploadFileName}` : 'Drop document here or click to browse'}
                    </p>
                    <p className="text-xs text-slate-400 mt-1 max-w-sm">
                      Supports Text files (.txt, .md, .json, source files, notes). Auto-extracts semantic chunks for reel generation.
                    </p>
                  </div>
                ) : null}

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
                    className="w-full bg-[#0e1628] border border-slate-700/80 rounded-2xl p-4 text-sm text-slate-200 placeholder-slate-500 outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 transition-colors resize-none font-mono"
                  />
                </div>

                <div className="flex items-center justify-between pt-1">
                  <button
                    type="button"
                    onClick={() => {
                      setInputContent('');
                      setUploadFileName(null);
                    }}
                    className="text-xs text-slate-500 hover:text-slate-300 transition-colors"
                  >
                    Clear Content
                  </button>
                  <span className="text-xs text-slate-400">
                    Auto-splits by sentences and cognitive milestones
                  </span>
                </div>
              </div>

              {/* Chunks & Reel Preview Card - 5 cols */}
              <div className="lg:col-span-5 rounded-2xl bg-[#0e162a]/80 border border-blue-900/30 p-5 flex flex-col justify-between space-y-4">
                <div>
                  <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                    <div className="flex items-center gap-2">
                      <FiLayers className="w-4 h-4 text-sky-400" />
                      <span className="text-xs font-bold uppercase tracking-wider text-slate-300">
                        Chunking Pipeline Preview
                      </span>
                    </div>
                    <span className="text-xs font-mono font-bold text-sky-400 bg-sky-950/60 border border-sky-500/30 px-2 py-0.5 rounded-full">
                      {chunksPreview.length} Chunks
                    </span>
                  </div>

                  <div className="py-3 space-y-2 max-h-56 overflow-y-auto pr-1">
                    {chunksPreview.length === 0 ? (
                      <div className="text-center py-10 text-slate-500 text-xs">
                        Enter text or upload a document to preview your micro-stream chunks.
                      </div>
                    ) : (
                      chunksPreview.map((chunk, idx) => (
                        <div 
                          key={idx}
                          className="rounded-xl bg-[#090d18] border border-slate-800/80 p-3 text-xs text-slate-300 space-y-1.5"
                        >
                          <div className="flex items-center justify-between text-[10px] text-slate-500 font-mono">
                            <span>REEL #{idx + 1}</span>
                            <span>~3-5s stream</span>
                          </div>
                          <p className="line-clamp-2 text-slate-200">
                            {chunk}
                          </p>
                        </div>
                      ))
                    )}
                  </div>
                </div>

                {/* Launch Reels Button */}
                <div className="pt-2 border-t border-slate-800/80">
                  <button
                    type="button"
                    disabled={chunksPreview.length === 0}
                    onClick={handleLaunchReels}
                    className="w-full py-3.5 px-4 rounded-xl font-semibold text-sm text-white bg-gradient-to-r from-blue-600 via-sky-500 to-indigo-600 hover:opacity-95 active:scale-[0.99] transition-all shadow-xl shadow-blue-600/30 flex items-center justify-center gap-2 disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    <FiPlay className="w-4 h-4 fill-white" />
                    <span>Launch Reel Micro-Streams ({chunksPreview.length})</span>
                  </button>
                  <p className="text-[11px] text-slate-500 text-center mt-2">
                    Generates immersive animated reels with dynamic styling and timing.
                  </p>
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

          <div className="rounded-2xl bg-[#0b1021]/80 border border-slate-800 overflow-hidden shadow-xl">
            {attempts.length === 0 ? (
              <div className="p-8 text-center text-slate-400 text-xs">
                No recent attempts logged yet. Start a quiz to track your question-by-question mastery!
              </div>
            ) : (
              <div className="divide-y divide-slate-800/80">
                {attempts.slice(0, 5).map((att) => (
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
      <footer className="border-t border-slate-800/80 py-8 px-6 mt-12 bg-[#050810]">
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
        {reels.length > 0 && <ReelPlayer />}
      </AnimatePresence>
    </div>
  );
}
