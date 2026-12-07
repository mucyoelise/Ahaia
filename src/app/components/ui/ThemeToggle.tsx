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
      // Inverted on purpose: `white` is the theme's strongest text colour and `canvas` its
      // page background, so the button is light in dark mode and dark in light mode.
      className="w-10 h-10 shrink-0 rounded-full flex items-center justify-center bg-white text-canvas shadow-md hover:bg-white/85 hover:scale-105 active:scale-95 transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas focus-visible:ring-sky-400"
    >
      {theme === 'dark' ? <HiOutlineSun className="w-5 h-5" /> : <HiOutlineMoon className="w-5 h-5" />}
    </button>
  );
};

export default ThemeToggle;
