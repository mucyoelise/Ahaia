"use client";

import { FormEvent, useEffect, useState, useId } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import ThemeToggle from '../components/ui/ThemeToggle';
import { motion, AnimatePresence } from 'framer-motion';
import { 
  HiSparkles, 
  HiEnvelope, 
  HiLockClosed, 
  HiFire, 
  HiOutlineCpuChip 
} from 'react-icons/hi2';
import { FcGoogle } from 'react-icons/fc';
import { FaGithub, FaApple } from 'react-icons/fa6';
import { 
  FiEye, 
  FiEyeOff, 
  FiArrowRight, 
  FiShield, 
  FiKey, 
  FiPlay, 
  FiPause, 
  FiCheck, 
  FiZap 
} from 'react-icons/fi';
import { useAuthStore } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

export default function LoginPage() {
  const router = useRouter();
  const login = useAuthStore((state) => state.login);
  const hydrated = useAuthStore((state) => state.hydrated);
  const existingToken = useAuthStore((state) => state.token);

  // Form states
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  // Interactive reel card states
  const [isPlaying, setIsPlaying] = useState(false);
  const [progress, setProgress] = useState(42);

  // Forgot password modal state
  const [showForgotPassword, setShowForgotPassword] = useState(false);
  const [resetEmail, setResetEmail] = useState('');
  const [resetSent, setResetSent] = useState(false);

  // Load saved remember-me email if present
  useEffect(() => {
    if (typeof window !== 'undefined') {
      const savedEmail = localStorage.getItem('ahaia_remember_email');
      if (savedEmail) {
        setEmail(savedEmail);
      }
    }
  }, []);

  // Handle existing logged-in session
  useEffect(() => {
    if (hydrated && existingToken) {
      // If user is already authenticated, redirect to home
      router.replace('/');
    }
  }, [hydrated, existingToken, router]);

  // Simulate video playback progress in interactive demo
  useEffect(() => {
    let interval: NodeJS.Timeout;
    if (isPlaying) {
      interval = setInterval(() => {
        setProgress((prev) => (prev >= 90 ? 0 : prev + 1));
      }, 1000);
    }
    return () => clearInterval(interval);
  }, [isPlaying]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (!email || !password) {
      setError('Please enter both your email and password.');
      return;
    }

    setLoading(true);

    try {
      const response = await fetch(`${API_URL}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email.trim(), password }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || 'Invalid email or password');
      }

      // Handle remember me storage
      if (typeof window !== 'undefined') {
        if (rememberMe) {
          localStorage.setItem('ahaia_remember_email', email.trim());
        } else {
          localStorage.removeItem('ahaia_remember_email');
        }
      }

      setSuccess('Signed in successfully! Redirecting...');
      login(data.token, data.user);

      // Brief transition before redirect
      setTimeout(() => {
        router.push('/');
      }, 400);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Unable to connect to login server';
      setError(message);
    } finally {
      setLoading(false);
    }
  };

  const fillDemoCredentials = () => {
    setEmail('ada@computing.edu');
    setPassword('password123');
    setError('');
  };

  const handleSocialClick = (provider: string) => {
    setError('');
    // Helpful demo helper for instant testing
    setEmail('ada@computing.edu');
    setPassword('password123');
    setSuccess(`Ready with demo credentials (${provider} OAuth simulated)`);
  };

  const handlePasswordReset = (e: FormEvent) => {
    e.preventDefault();
    if (!resetEmail) return;
    setResetSent(true);
    setTimeout(() => {
      setShowForgotPassword(false);
      setResetSent(false);
      setResetEmail('');
    }, 2500);
  };

  return (
    <div className="min-h-screen bg-canvas text-white flex flex-col relative overflow-hidden font-sans selection:bg-blue-600/30 selection:text-white">
      {/* Background Decorative Ambient Glows */}
      <div className="absolute -top-32 -left-32 w-96 h-96 bg-blue-600/10 rounded-full blur-[120px] pointer-events-none" />
      <div className="absolute top-1/4 -right-24 w-[500px] h-[500px] bg-indigo-600/10 rounded-full blur-[140px] pointer-events-none" />
      <div className="absolute -bottom-24 left-1/3 w-80 h-80 bg-cyan-600/10 rounded-full blur-[120px] pointer-events-none" />

      {/* Subtle Space Grid Background */}
      <div 
        className="absolute inset-0 opacity-[0.03] pointer-events-none"
        style={{
          backgroundImage: `radial-gradient(circle at 1px 1px, rgb(var(--ink)) 1px, transparent 0)`,
          backgroundSize: '36px 36px',
        }}
      />

      {/* Top Navigation Bar */}
      <header className="w-full max-w-7xl mx-auto px-6 py-6 flex items-center justify-between z-10">
        <Link href="/" className="flex items-center gap-2.5 group">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500/20 to-blue-600/30 border border-blue-500/30 flex items-center justify-center text-sky-400 shadow-inner group-hover:border-blue-400/50 transition-colors">
            <HiSparkles className="w-5 h-5 text-sky-400" />
          </div>
          <span className="text-xl font-bold tracking-tight text-white">Ahaia</span>
          <span className="text-[10px] font-semibold tracking-wider text-sky-300 bg-sky-950/60 border border-sky-500/30 px-2.5 py-0.5 rounded-full uppercase">
            AI STEM
          </span>
        </Link>

        <div className="flex items-center gap-4">
          <ThemeToggle />
          <div className="hidden sm:flex items-center text-sm text-slate-400">
            <span>Don&apos;t have an account?</span>
            <Link 
              href="/register" 
              className="text-white hover:text-sky-400 font-semibold ml-1.5 transition-colors"
            >
              Sign Up
            </Link>
          </div>
          <Link
            href="/register"
            className="px-4 py-2 rounded-full text-xs font-semibold bg-white/5 hover:bg-white/10 border border-white/15 hover:border-white/30 text-white flex items-center gap-1.5 transition-all shadow-sm"
          >
            <span>Get Started Free</span>
            <FiArrowRight className="w-3.5 h-3.5 text-slate-400" />
          </Link>
        </div>
      </header>

      {/* Main 2-Column Content */}
      <main className="max-w-7xl mx-auto w-full px-6 py-4 md:py-8 grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-center flex-1 z-10">
        {/* Left Column: Platform Showcase & Micro-Learning Demo */}
        <div className="lg:col-span-7 flex flex-col space-y-6">
          {/* Active Session Badge */}
          <div>
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-950/40 border border-emerald-500/30 text-emerald-300 text-xs font-semibold tracking-wide">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              ACTIVE SESSION: Neural Networks &amp; Latent Space
            </div>
          </div>

          {/* Hero Headline */}
          <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight text-white leading-[1.15]">
            Learn intuitively in{' '}
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-sky-400 to-blue-400">
              90-second streams.
            </span>
          </h1>

          {/* Subtitle */}
          <p className="text-slate-400 text-base sm:text-lg leading-relaxed max-w-xl">
            Synthesize deep tech, cognitive systems, and multidimensional mathematics through dynamic visual simulations.
          </p>

          {/* Interactive Reel Mock Video Card */}
          <div className="rounded-2xl bg-panel/90 border border-blue-900/40 p-4 shadow-2xl relative overflow-hidden backdrop-blur-md">
            {/* Visual simulation screen */}
            <div className="relative h-56 sm:h-64 rounded-xl overflow-hidden bg-gradient-to-br from-panel via-surface to-panel border border-blue-500/10 flex flex-col justify-between p-4 group">
              {/* Top Tags inside visual simulation */}
              <div className="flex items-center justify-between z-10">
                <span className="bg-slate-900/80 backdrop-blur-md border border-slate-700/60 text-slate-300 text-[11px] px-2.5 py-1 rounded-md font-mono">
                  #QuantumTensor
                </span>
                <span className="bg-emerald-950/80 backdrop-blur-md border border-emerald-500/40 text-emerald-300 text-[11px] px-2 py-1 rounded-md font-semibold flex items-center gap-1">
                  <FiArrowRight className="w-3 h-3 rotate-[-45deg]" /> 98% retention
                </span>
              </div>

              {/* Animated Neural Network Simulation Graphics */}
              <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                <svg className="w-full h-full opacity-60" viewBox="0 0 500 240">
                  <defs>
                    <linearGradient id="neuralGlow" x1="0%" y1="0%" x2="100%" y2="100%">
                      <stop offset="0%" stopColor="rgb(var(--pink-400))" stopOpacity="0.8" />
                      <stop offset="100%" stopColor="rgb(var(--grape-400))" stopOpacity="0.2" />
                    </linearGradient>
                    <radialGradient id="centerGlow" cx="50%" cy="50%" r="50%">
                      <stop offset="0%" stopColor="rgb(var(--grape-600))" stopOpacity="0.3" />
                      <stop offset="100%" stopColor="rgb(var(--grape-600))" stopOpacity="0" />
                    </radialGradient>
                  </defs>

                  {/* Radial center glow */}
                  <circle cx="250" cy="120" r="100" fill="url(#centerGlow)" />

                  {/* Connected Synapse Lines */}
                  <g stroke="url(#neuralGlow)" strokeWidth="1" strokeDasharray="3 3">
                    <line x1="120" y1="80" x2="210" y2="120" />
                    <line x1="140" y1="160" x2="210" y2="120" />
                    <line x1="210" y1="120" x2="290" y2="100" />
                    <line x1="210" y1="120" x2="280" y2="160" />
                    <line x1="290" y1="100" x2="380" y2="70" />
                    <line x1="280" y1="160" x2="370" y2="150" />
                    <line x1="290" y1="100" x2="370" y2="150" />
                    <line x1="180" y1="60" x2="290" y2="100" />
                  </g>

                  {/* Node Dots with Glowing Rings */}
                  <circle cx="120" cy="80" r="4" fill="rgb(var(--pink-400))" />
                  <circle cx="140" cy="160" r="5" fill="rgb(var(--grape-400))" />
                  <circle cx="180" cy="60" r="3" fill="rgb(var(--grape-400))" />
                  <circle cx="210" cy="120" r="6" fill="rgb(var(--pink-400))" className="animate-pulse" />
                  <circle cx="290" cy="100" r="5" fill="rgb(var(--grape-400))" />
                  <circle cx="280" cy="160" r="4" fill="rgb(var(--grape-400))" />
                  <circle cx="380" cy="70" r="5" fill="rgb(var(--pink-400))" />
                  <circle cx="370" cy="150" r="4" fill="rgb(var(--grape-400))" />
                </svg>

                {/* Subtle Neural Interface Label */}
                <div className="absolute left-6 top-14 text-left">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-300">
                    <HiSparkles className="w-3.5 h-3.5 text-sky-400" />
                    <span>Ahaia</span>
                  </div>
                  <div className="text-[9px] text-slate-500 font-mono tracking-tight mt-0.5">
                    Ahaia | Neural Interface Access
                  </div>
                </div>
              </div>

              {/* Central Play / Pause Button */}
              <div className="self-center z-10">
                <button
                  type="button"
                  onClick={() => setIsPlaying(!isPlaying)}
                  title={isPlaying ? "Pause stream" : "Play stream"}
                  className="w-12 h-12 rounded-full bg-grape hover:brightness-110 text-on-accent flex items-center justify-center shadow-lg shadow-blue-500/40 transition-all hover:scale-110 active:scale-95 focus:outline-none focus:ring-2 focus:ring-blue-400"
                >
                  {isPlaying ? (
                    <FiPause className="w-5 h-5" />
                  ) : (
                    <FiPlay className="w-5 h-5 ml-0.5" />
                  )}
                </button>
              </div>

              {/* Bottom Video Progress Overlay */}
              <div className="z-10 w-full space-y-1.5">
                <div className="flex items-center justify-between text-[11px] font-mono text-slate-400">
                  <span>0:{progress < 10 ? `0${progress}` : progress} / 1:30</span>
                  <span className="text-amber-400 font-semibold flex items-center gap-1 font-sans">
                    <FiZap className="w-3.5 h-3.5 fill-amber-400" /> +25 XP
                  </span>
                </div>
                {/* Progress bar track */}
                <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
                  <div 
                    className="h-full bg-gradient-to-r from-blue-500 to-sky-400 transition-all duration-300 rounded-full"
                    style={{ width: `${(progress / 90) * 100}%` }}
                  />
                </div>
              </div>
            </div>

            {/* Reel Card Footer */}
            <div className="mt-3 flex items-center justify-between text-xs text-slate-400 px-1">
              <div className="flex items-center gap-2 text-slate-200 font-medium">
                <HiOutlineCpuChip className="w-4 h-4 text-sky-400" />
                <span>Module 4 • Spatial Manifolds</span>
              </div>
              <span className="text-slate-500 font-mono text-[11px]">Lesson 14</span>
            </div>
          </div>

          {/* Streak & XP Gamification Card */}
          <div className="rounded-xl bg-surface/90 border border-amber-500/20 p-3.5 flex items-center justify-between shadow-lg">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-center justify-center text-amber-400 shrink-0">
                <HiFire className="w-5 h-5" />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-100">
                  Keep your 4-day streak alive
                </p>
                <p className="text-xs text-amber-400/80">
                  +25 XP daily bonus waiting upon sign-in
                </p>
              </div>
            </div>
            <span className="border border-amber-500/30 bg-amber-500/10 text-amber-400 text-xs font-bold px-3 py-1.5 rounded-lg shrink-0">
              Day 4
            </span>
          </div>

          {/* Social Proof */}
          <div className="flex items-center gap-3 pt-1">
            <div className="flex -space-x-2">
              <div className="w-7 h-7 rounded-full bg-gradient-to-br from-indigo-500 to-purple-600 border-2 border-canvas flex items-center justify-center text-[10px] font-bold text-on-accent">
                A
              </div>
              <div className="w-7 h-7 rounded-full bg-gradient-to-br from-blue-500 to-cyan-500 border-2 border-canvas flex items-center justify-center text-[10px] font-bold text-on-accent">
                M
              </div>
              <div className="w-7 h-7 rounded-full bg-gradient-to-br from-emerald-500 to-teal-600 border-2 border-canvas flex items-center justify-center text-[9px] font-bold text-on-lime">
                QT
              </div>
            </div>
            <p className="text-xs text-slate-400">
              Over <strong className="text-slate-200">120,000+</strong> engineers &amp; researchers learning in micro-doses
            </p>
          </div>
        </div>

        {/* Right Column: Secure Portal Login Card */}
        <div className="lg:col-span-5 w-full max-w-md mx-auto">
          <div className="rounded-2xl bg-panel/95 border border-slate-800 p-6 sm:p-8 backdrop-blur-xl shadow-2xl shadow-shade/80 relative">
            {/* Card Header Tag */}
            <div className="flex items-center justify-between pb-1">
              <div className="flex items-center gap-1.5 text-[11px] font-bold tracking-widest text-sky-400 uppercase">
                <FiKey className="w-3.5 h-3.5" />
                <span>SECURE PORTAL</span>
              </div>
              <div className="flex items-center gap-1.5 text-[11px] text-slate-400 font-mono">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                <span>256-bit TLS</span>
              </div>
            </div>

            {/* Heading & Subtitle */}
            <div className="mt-3 mb-6">
              <h2 className="text-2xl sm:text-3xl font-bold text-white tracking-tight">
                Welcome back
              </h2>
              <p className="text-sm text-slate-400 mt-1">
                Continue your intuitive micro-learning journey
              </p>
            </div>

            {/* Social Login Options */}
            <div className="grid grid-cols-3 gap-2.5 mb-5">
              <button
                type="button"
                onClick={() => handleSocialClick('Google')}
                className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-surface hover:bg-raised border border-slate-800 hover:border-slate-700 text-xs font-medium text-slate-200 transition-colors"
                title="Sign in with Google"
              >
                <FcGoogle className="w-4 h-4" />
                <span>Google</span>
              </button>

              <button
                type="button"
                onClick={() => handleSocialClick('GitHub')}
                className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-surface hover:bg-raised border border-slate-800 hover:border-slate-700 text-xs font-medium text-slate-200 transition-colors"
                title="Sign in with GitHub"
              >
                <FaGithub className="w-4 h-4" />
                <span>GitHub</span>
              </button>

              <button
                type="button"
                onClick={() => handleSocialClick('Apple')}
                className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-surface hover:bg-raised border border-slate-800 hover:border-slate-700 text-xs font-medium text-slate-200 transition-colors"
                title="Sign in with Apple"
              >
                <FaApple className="w-4 h-4" />
                <span>Apple</span>
              </button>
            </div>

            {/* Divider */}
            <div className="relative flex items-center justify-center my-5">
              <div className="border-t border-slate-800 w-full" />
              <span className="bg-panel px-3 text-[10px] uppercase tracking-widest text-slate-500 font-semibold absolute">
                OR CONTINUE WITH EMAIL
              </span>
            </div>

            {/* Alerts & Messages */}
            <AnimatePresence>
              {error && (
                <motion.div
                  initial={{ opacity: 0, y: -8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  className="mb-4 p-3 rounded-xl bg-red-950/40 border border-red-500/30 text-red-300 text-xs flex items-start gap-2"
                >
                  <span className="text-red-400 font-bold">✕</span>
                  <span>{error}</span>
                </motion.div>
              )}

              {success && (
                <motion.div
                  initial={{ opacity: 0, y: -8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  className="mb-4 p-3 rounded-xl bg-emerald-950/40 border border-emerald-500/30 text-emerald-300 text-xs flex items-center gap-2"
                >
                  <FiCheck className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{success}</span>
                </motion.div>
              )}
            </AnimatePresence>

            {/* Email / Password Form */}
            <form onSubmit={handleLogin} className="space-y-4">
              {/* Email Field */}
              <div>
                <label 
                  htmlFor="login-email" 
                  className="block text-xs font-medium text-slate-300 mb-1.5"
                >
                  Email Address
                </label>
                <div className="relative flex items-center">
                  <HiEnvelope className="w-4 h-4 text-slate-500 absolute left-3.5 pointer-events-none" />
                  <input
                    id="login-email"
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="ada@computing.edu"
                    required
                    autoComplete="email"
                    className="w-full bg-surface border border-slate-700/80 focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 rounded-xl pl-10 pr-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition-colors"
                  />
                </div>
              </div>

              {/* Password Field */}
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label 
                    htmlFor="login-password" 
                    className="text-xs font-medium text-slate-300"
                  >
                    Password
                  </label>
                  <button
                    type="button"
                    onClick={() => setShowForgotPassword(true)}
                    className="text-xs text-sky-400 hover:text-sky-300 transition-colors"
                  >
                    Forgot password?
                  </button>
                </div>
                <div className="relative flex items-center">
                  <HiLockClosed className="w-4 h-4 text-slate-500 absolute left-3.5 pointer-events-none" />
                  <input
                    id="login-password"
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••••••••••"
                    required
                    autoComplete="current-password"
                    className="w-full bg-surface border border-slate-700/80 focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 rounded-xl pl-10 pr-10 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition-colors"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-3.5 text-slate-500 hover:text-slate-300 transition-colors"
                    title={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? (
                      <FiEyeOff className="w-4 h-4" />
                    ) : (
                      <FiEye className="w-4 h-4" />
                    )}
                  </button>
                </div>
              </div>

              {/* Options Row: Remember Me & Security Badge */}
              <div className="flex items-center justify-between text-xs pt-0.5">
                <label className="flex items-center gap-2 cursor-pointer select-none text-slate-300">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="w-4 h-4 rounded bg-surface border-slate-700 text-blue-600 focus:ring-0 focus:ring-offset-0 cursor-pointer accent-blue-600"
                  />
                  <span>Remember this device for 30 days</span>
                </label>
                <div className="hidden sm:flex items-center gap-1 text-[11px] text-slate-400">
                  <FiShield className="w-3.5 h-3.5 text-sky-400" />
                  <span>SOC2 &amp; 256-bit Encrypted</span>
                </div>
              </div>

              {/* Submit Button */}
              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 px-4 rounded-xl font-semibold text-sm text-on-accent bg-grape hover:brightness-110 active:scale-[0.99] transition-all shadow-lg shadow-blue-600/30 flex items-center justify-center gap-2 disabled:opacity-60 disabled:cursor-not-allowed mt-2"
              >
                {loading ? (
                  <>
                    <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                    <span>Signing in...</span>
                  </>
                ) : (
                  <>
                    <span>Sign In to Ahaia</span>
                    <FiArrowRight className="w-4 h-4" />
                  </>
                )}
              </button>

              {/* Helper Demo Account Fill */}
              <div className="text-center pt-1">
                <button
                  type="button"
                  onClick={fillDemoCredentials}
                  className="text-[11px] text-slate-500 hover:text-sky-400 transition-colors underline decoration-dotted"
                >
                  Quick test? Click to auto-fill demo credentials
                </button>
              </div>
            </form>

            {/* Card Footer */}
            <div className="mt-6 text-center text-xs text-slate-400 border-t border-slate-800/80 pt-4">
              <span>New to Ahaia? </span>
              <Link
                href="/register"
                className="text-sky-400 hover:text-sky-300 font-medium transition-colors hover:underline"
              >
                Create your free account
              </Link>
            </div>
          </div>
        </div>
      </main>

      {/* Forgot Password Modal */}
      <AnimatePresence>
        {showForgotPassword && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm">
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="bg-panel border border-slate-800 rounded-2xl p-6 max-w-sm w-full shadow-2xl relative"
            >
              <h3 className="text-lg font-bold text-white mb-1">Reset Password</h3>
              <p className="text-xs text-slate-400 mb-4">
                Enter your registered email address and we will send you password recovery instructions.
              </p>

              {resetSent ? (
                <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-500/30 text-emerald-300 text-xs flex items-center gap-2">
                  <FiCheck className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>Recovery link sent! Check your inbox.</span>
                </div>
              ) : (
                <form onSubmit={handlePasswordReset} className="space-y-3">
                  <input
                    type="email"
                    value={resetEmail}
                    onChange={(e) => setResetEmail(e.target.value)}
                    placeholder="name@example.com"
                    required
                    className="w-full bg-surface border border-slate-700/80 rounded-xl px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none focus:border-blue-500"
                  />
                  <div className="flex gap-2 justify-end pt-2">
                    <button
                      type="button"
                      onClick={() => setShowForgotPassword(false)}
                      className="px-3 py-1.5 text-xs text-slate-400 hover:text-white"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      className="px-4 py-1.5 text-xs font-semibold bg-grape hover:brightness-110 text-on-accent rounded-lg shadow-sm"
                    >
                      Send Link
                    </button>
                  </div>
                </form>
              )}
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  );
}
