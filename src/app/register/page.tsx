"use client";

import { FormEvent, useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import ThemeToggle from '../components/ui/ThemeToggle';
import { motion, AnimatePresence } from 'framer-motion';
import { HiSparkles, HiEnvelope, HiLockClosed } from 'react-icons/hi2';
import { FiArrowRight, FiShield, FiKey, FiCheck } from 'react-icons/fi';
import { useAuthStore } from '../store/useAuthStore';
import { MAX_NAME_LENGTH } from '../lib/displayName';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

export default function RegisterPage() {
  const router = useRouter();
  const register = useAuthStore((state) => state.register);
  const hydrated = useAuthStore((state) => state.hydrated);
  const existingToken = useAuthStore((state) => state.token);

  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    if (hydrated && existingToken) {
      router.replace('/');
    }
  }, [hydrated, existingToken, router]);

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (!firstName.trim()) {
      setError('First name is required.');
      return;
    }

    if (!email || !password) {
      setError('Email and password are required.');
      return;
    }

    if (password.length < 6) {
      setError('Password must be at least 6 characters.');
      return;
    }

    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }

    setLoading(true);

    try {
      const response = await fetch(`${API_URL}/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          first_name: firstName,
          last_name: lastName,
          email: email.trim().toLowerCase(),
          password,
        }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || 'Registration failed');
      }

      setSuccess('Account created! Entering Ahaia...');
      register(data.token, data.user);

      setTimeout(() => {
        router.push('/');
      }, 500);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Unable to connect to registration server';
      setError(message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-white flex flex-col relative overflow-hidden font-sans selection:bg-blue-600/30 selection:text-white">
      {/* Background Decorative Ambient Glows */}
      <div className="absolute -top-32 -left-32 w-96 h-96 bg-blue-600/10 rounded-full blur-[120px] pointer-events-none" />
      <div className="absolute top-1/3 -right-24 w-[450px] h-[450px] bg-indigo-600/10 rounded-full blur-[140px] pointer-events-none" />

      {/* Grid Pattern */}
      <div 
        className="absolute inset-0 opacity-[0.03] pointer-events-none"
        style={{
          backgroundImage: `radial-gradient(circle at 1px 1px, rgb(var(--ink)) 1px, transparent 0)`,
          backgroundSize: '36px 36px',
        }}
      />

      {/* Top Header */}
      <header className="w-full max-w-7xl mx-auto px-6 py-6 flex items-center justify-between z-10">
        <Link href="/" className="flex items-center gap-3 group">
          <div className="w-12 h-12 rounded-2xl bg-blue-600/20 border border-blue-500/30 flex items-center justify-center text-sky-400 shadow-inner group-hover:border-blue-400/50 transition-colors">
            <HiSparkles className="w-7 h-7 text-sky-400" />
          </div>
          <span className="text-3xl sm:text-4xl font-extrabold tracking-tight text-white">Ahaia</span>
          <span className="text-xs font-semibold tracking-wider text-sky-300 bg-sky-950/60 border border-sky-500/30 px-3 py-1 rounded-full uppercase">
            AI STEM
          </span>
        </Link>

        <div className="flex items-center gap-3">
          <ThemeToggle />
          <span className="hidden sm:inline text-sm text-slate-400">Already have an account?</span>
          <Link
            href="/login"
            className="px-4 py-2 rounded-full text-xs font-semibold bg-white/5 hover:bg-white/10 border border-white/15 hover:border-white/30 text-white flex items-center gap-1.5 transition-all shadow-sm"
          >
            <span>Sign In</span>
            <FiArrowRight className="w-3.5 h-3.5 text-slate-400" />
          </Link>
        </div>
      </header>

      {/* Main Registration Card */}
      <main className="max-w-md mx-auto w-full px-6 py-8 flex-1 flex flex-col justify-center z-10">
        <div className="rounded-2xl bg-panel/95 border border-slate-800 p-6 sm:p-8 backdrop-blur-xl shadow-2xl shadow-shade/80">
          <div className="flex items-center justify-between pb-1">
            <div className="flex items-center gap-1.5 text-[11px] font-bold tracking-widest text-sky-400 uppercase">
              <FiKey className="w-3.5 h-3.5" />
              <span>LEARNER REGISTRATION</span>
            </div>
            <div className="flex items-center gap-1.5 text-[11px] text-slate-400 font-mono">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
              <span>Free Account</span>
            </div>
          </div>

          <div className="mt-3 mb-6">
            <h2 className="text-2xl sm:text-3xl font-bold text-white tracking-tight">
              Create your account
            </h2>
            <p className="text-sm text-slate-400 mt-1">
              Start mastering deep tech in 90-second streams
            </p>
          </div>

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

          <form onSubmit={handleRegister} className="space-y-4">
            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="reg-first-name" className="block text-xs font-medium text-slate-300 mb-1.5">
                  First Name
                </label>
                <input
                  id="reg-first-name"
                  type="text"
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                  placeholder="Your first name"
                  required
                  maxLength={MAX_NAME_LENGTH}
                  autoComplete="given-name"
                  className="w-full bg-surface border border-slate-700/80 focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 rounded-xl px-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition-colors"
                />
              </div>
              <div>
                <label htmlFor="reg-last-name" className="block text-xs font-medium text-slate-300 mb-1.5">
                  Last Name <span className="text-slate-400">(optional)</span>
                </label>
                <input
                  id="reg-last-name"
                  type="text"
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                  placeholder="Your last name"
                  maxLength={MAX_NAME_LENGTH}
                  autoComplete="family-name"
                  className="w-full bg-surface border border-slate-700/80 focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 rounded-xl px-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition-colors"
                />
              </div>
            </div>

            <div>
              <label htmlFor="reg-email" className="block text-xs font-medium text-slate-300 mb-1.5">
                Email Address
              </label>
              <div className="relative flex items-center">
                <HiEnvelope className="w-4 h-4 text-slate-500 absolute left-3.5 pointer-events-none" />
                <input
                  id="reg-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@example.com"
                  required
                  autoComplete="email"
                  className="w-full bg-surface border border-slate-700/80 focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 rounded-xl pl-10 pr-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition-colors"
                />
              </div>
            </div>

            <div>
              <label htmlFor="reg-password" className="block text-xs font-medium text-slate-300 mb-1.5">
                Password
              </label>
              <div className="relative flex items-center">
                <HiLockClosed className="w-4 h-4 text-slate-500 absolute left-3.5 pointer-events-none" />
                <input
                  id="reg-password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 6 characters"
                  required
                  autoComplete="new-password"
                  className="w-full bg-surface border border-slate-700/80 focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 rounded-xl pl-10 pr-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition-colors"
                />
              </div>
            </div>

            <div>
              <label htmlFor="reg-confirm" className="block text-xs font-medium text-slate-300 mb-1.5">
                Confirm Password
              </label>
              <div className="relative flex items-center">
                <HiLockClosed className="w-4 h-4 text-slate-500 absolute left-3.5 pointer-events-none" />
                <input
                  id="reg-confirm"
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Repeat your password"
                  required
                  autoComplete="new-password"
                  className="w-full bg-surface border border-slate-700/80 focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 rounded-xl pl-10 pr-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition-colors"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-3 px-4 rounded-xl font-semibold text-sm text-on-accent bg-grape hover:brightness-110 active:scale-[0.99] transition-all shadow-lg shadow-blue-600/30 flex items-center justify-center gap-2 disabled:opacity-60 disabled:cursor-not-allowed mt-2"
            >
              {loading ? (
                <>
                  <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  <span>Creating Account...</span>
                </>
              ) : (
                <>
                  <span>Create Account</span>
                  <FiArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-6 text-center text-xs text-slate-400 border-t border-slate-800/80 pt-4">
            <span>Already have an account? </span>
            <Link
              href="/login"
              className="text-sky-400 hover:text-sky-300 font-medium transition-colors hover:underline"
            >
              Log in to your account
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
