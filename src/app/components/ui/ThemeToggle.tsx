"use client";

import React, { useEffect, useState } from 'react';
import { HiOutlineMoon, HiOutlineSun } from 'react-icons/hi2';

type Theme = 'dark' | 'light';

// layout.tsx reads the same key before first paint, so the page never flashes the wrong theme.
const STORAGE_KEY = 'ahaia-theme';

const ThemeToggle: React.FC = () => {
  const [theme, setTheme] = useState<Theme>('dark');

  useEffect(() => {
    setTheme(document.documentElement.dataset.theme === 'light' ? 'light' : 'dark');
  }, []);

  const toggleTheme = () => {
    const next: Theme = theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    setTheme(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // storage blocked: the choice still applies until this page is reloaded
    }
  };

  const label = theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode';

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={label}
      title={label}
      className="w-9 h-9 shrink-0 rounded-full flex items-center justify-center border border-slate-700/80 bg-surface text-slate-300 hover:text-white hover:border-violet-400/60 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
    >
      {theme === 'dark' ? <HiOutlineSun className="w-4 h-4" /> : <HiOutlineMoon className="w-4 h-4" />}
    </button>
  );
};

export default ThemeToggle;
