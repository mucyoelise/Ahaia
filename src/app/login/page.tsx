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
  HiFire
} from 'react-icons/hi2';
import { FcGoogle } from 'react-icons/fc';
import { FaGithub, FaApple } from 'react-icons/fa6';
import { 
  FiEye, 
  FiEyeOff, 
  FiArrowRight, 
  FiShield, 
  FiKey, 
  FiCheck,
  FiExternalLink
} from 'react-icons/fi';
import { useAuthStore } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

export default function LoginPage() {
  const router = useRouter();
  const login = useAuthStore((state) => state.login);
  const hydrated = useAuthStore((state) => state.hydrated);
  const existingToken = useAuthStore((state) => state.token);
  const landingPage = useAuthStore((state) => (state.user?.role === 'admin' ? '/admin' : '/'));

  // Form states
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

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
      // Already authenticated: admins go to their portal, learners to home
      router.replace(landingPage);
    }
  }, [hydrated, existingToken, landingPage, router]);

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
        router.push(data.user.role === 'admin' ? '/admin' : '/');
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
        <Link href="/" className="flex items-center gap-3 group">
          <div className="w-12 h-12 rounded-2xl bg-violet-500/20 border border-blue-500/30 flex items-center justify-center text-sky-400 shadow-inner group-hover:border-blue-400/50 transition-colors">
            <HiSparkles className="w-7 h-7 text-sky-400" />
          </div>
          <span className="text-3xl sm:text-4xl font-extrabold tracking-tight text-white">Ahaia</span>
          <span className="text-xs font-semibold tracking-wider text-sky-300 bg-sky-950/60 border border-sky-500/30 px-3 py-1 rounded-full uppercase">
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
          {/* Tagline Badge */}
          <div>
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-950/40 border border-emerald-500/30 text-emerald-300 text-xs font-semibold tracking-wide">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              STUDY CARDS FROM YOUR OWN LECTURES
            </div>
          </div>

          {/* Hero Headline */}
          <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight text-white leading-[1.15]">
            Learn intuitively in{' '}
            <span className="text-pink-400">
              90-second streams.
            </span>
          </h1>

          {/* Subtitle */}
          <p className="text-slate-400 text-base sm:text-lg leading-relaxed max-w-xl">
            Synthesize deep tech, cognitive systems, and multidimensional mathematics through dynamic visual simulations.
          </p>

          {/* Platform Walkthrough Video */}
          <div className="rounded-2xl bg-panel/90 border border-blue-900/40 p-3 sm:p-4 shadow-2xl relative overflow-hidden backdrop-blur-md">
            <div className="relative w-full aspect-video rounded-xl overflow-hidden bg-surface border border-blue-500/10">
              <video
                src="/Ahaia.mp4"
                title="How Ahaia works"
                className="absolute inset-0 w-full h-full object-contain bg-black"
                controls
                playsInline
                preload="metadata"
              >
                Your browser can&apos;t play this video.
              </video>
            </div>

            <div className="mt-3 flex items-center justify-between text-xs text-slate-400 px-1">
              <div className="flex items-center gap-2 text-slate-200 font-medium">
                <HiSparkles className="w-4 h-4 text-sky-400" />
                <span>See how Ahaia works</span>
              </div>
              <a
                href="https://app.trupeer.ai/embed/EF5gtuoBE/doc?app=69f9261c487f9d6e7dbfc075"
                target="_blank"
                rel="noopener noreferrer"
                title="Opens the written step-by-step guide in a new tab"
                className="flex items-center gap-1 text-[11px] font-semibold text-sky-400 hover:text-sky-300 hover:underline underline-offset-2 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded"
              >
                <span>Read the step-by-step guide</span>
                <FiExternalLink className="w-3 h-3" aria-hidden="true" />
                <span className="sr-only">(opens in a new tab)</span>
              </a>
            </div>
          </div>

          {/* Streak & XP Gamification Card */}
          <div className="rounded-xl bg-surface/90 border border-amber-500/20 p-3.5 flex items-center justify-between shadow-lg">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-md bg-amber-500/10 border border-amber-500/30 flex items-center justify-center text-amber-400 shrink-0">
                <HiFire className="w-5 h-5" />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-100">
                  Keep your 4-day streak alive
                </p>
                
              </div>
            </div>
            <span className="border border-amber-500/30 bg-amber-500/10 text-amber-400 text-xs font-bold px-3 py-1.5 rounded-sm shrink-0">
              Day 4
            </span>
          </div>

          {/* Social Proof */}
          <div className="flex items-center gap-3 pt-1">
            <div className="flex -space-x-2">
              <div className="w-7 h-7 rounded-full bg-violet-600 border-2 border-canvas flex items-center justify-center text-[10px] font-bold text-on-accent">
                A
              </div>
              <div className="w-7 h-7 rounded-full bg-pink-600 border-2 border-canvas flex items-center justify-center text-[10px] font-bold text-on-accent">
                M
              </div>
              <div className="w-7 h-7 rounded-full bg-lime-500 border-2 border-canvas flex items-center justify-center text-[9px] font-bold text-on-lime">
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
                className="w-full py-3 px-4 rounded-xl font-semibold text-sm text-on-accent bg-violet-600 hover:bg-violet-700 active:scale-[0.99] transition-all shadow-lg shadow-blue-600/30 flex items-center justify-center gap-2 disabled:opacity-60 disabled:cursor-not-allowed mt-2"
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
                      className="px-4 py-1.5 text-xs font-semibold bg-violet-600 hover:bg-violet-700 text-on-accent rounded-lg shadow-sm"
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
