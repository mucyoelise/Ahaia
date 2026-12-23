"use client";

import React from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { HiSparkles, HiFire } from 'react-icons/hi2';
import { useAuthStore } from '../../store/useAuthStore';
import { firstNameFromEmail } from '../../lib/displayName';
import ThemeToggle from './ThemeToggle';

const Header: React.FC = () => {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuthStore();

  const handleLogout = () => {
    logout();
    router.push('/login');
  };

  const navLinks = [
    { label: 'Overview', href: '/' },
    { label: 'Quizzes', href: '/quizzes' },
    { label: 'Knowledge Map', href: '/progress' },
    { label: 'My Report', href: '/report' },
    { label: 'My Materials', href: '/library' },
    ...(user?.role === 'admin' ? [{ label: 'Admin', href: '/admin' }] : []),
  ];

  return (
    <header className="sticky top-0 z-40 w-full backdrop-blur-xl bg-canvas/85 border-b border-slate-800/80">
      <div className="max-w-7xl mx-auto px-6 h-20 flex items-center justify-between">
        {/* Brand */}
        <Link href="/" className="flex items-center gap-3 group">
          <div className="w-11 h-11 rounded-2xl bg-blue-600/20 border border-blue-500/30 flex items-center justify-center text-sky-400 shadow-inner group-hover:border-blue-400/50 transition-colors">
            <HiSparkles className="w-6 h-6 text-sky-400" />
          </div>
          <span className="text-2xl sm:text-3xl font-extrabold tracking-tight text-white">Ahaia</span>
          <span className="text-xs font-semibold tracking-wider text-sky-300 bg-sky-950/60 border border-sky-500/30 px-3 py-1 rounded-full uppercase">
            AI STEM
          </span>
        </Link>

        {/* Nav Links */}
        <nav className="hidden md:flex items-center gap-1 bg-panel/80 border border-slate-800 px-2 py-1.5 rounded-full text-sm font-medium">
          {navLinks.map((link) => {
            const isActive = pathname === link.href;
            return (
              <Link
                key={link.href}
                href={link.href}
                className={`px-4 py-2 rounded-full transition-colors ${
                  isActive
                    ? 'bg-blue-600 text-on-accent font-semibold shadow-sm'
                    : 'text-slate-300 hover:text-white hover:bg-slate-800/60'
                }`}
              >
                {link.label}
              </Link>
            );
          })}
        </nav>

        {/* Auth / Profile */}
        <div className="flex items-center gap-3">
          <ThemeToggle />
          {user ? (
            <div className="flex items-center gap-3">
              <div className="hidden sm:flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-sm font-semibold">
                <HiFire className="w-4 h-4 text-emerald-400" />
                <span>Day 4</span>
              </div>

              <div className="flex items-center gap-2 bg-surface border border-slate-700/80 rounded-full pl-1.5 pr-4 py-1.5">
                <span className="w-8 h-8 rounded-full bg-blue-600 flex items-center justify-center text-sm font-bold text-on-accent">
                  {user.email.charAt(0).toUpperCase()}
                </span>
                <span className="text-sm text-slate-300 max-w-[110px] truncate" title={user.email}>
                  {firstNameFromEmail(user.email)}
                </span>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="ml-1 text-xs text-slate-400 hover:text-red-400 transition-colors"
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
  );
};

export default Header;
