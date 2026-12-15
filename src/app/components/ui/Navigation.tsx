"use client";

import React from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { FaHome, FaQuestionCircle, FaChartBar, FaPlus, FaClipboardList, FaUserShield } from 'react-icons/fa';
import { useAuthStore } from '../../store/useAuthStore';
import { displayName } from '../../lib/displayName';

const Navigation: React.FC = () => {
  const pathname = usePathname();
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const user = useAuthStore((state) => state.user);
  const hydrated = useAuthStore((state) => state.hydrated);
  const logout = useAuthStore((state) => state.logout);
  const isLoggedIn = hydrated && !!token && !!user;

  // Don't show bottom navigation bar on home or login/register pages
  if (pathname === '/' || pathname === '/login' || pathname === '/register') {
    return null;
  }

  const isActive = (href: string) => pathname === href;
  const linkClass = (href: string) => `flex items-center gap-2 px-3.5 py-1.5 rounded-xl text-xs font-medium transition-all ${
    isActive(href) 
      ? 'bg-blue-600 text-on-accent shadow-md shadow-blue-600/30' 
      : 'bg-slate-800/80 text-slate-300 hover:bg-slate-700 hover:text-white'
  }`;

  const handleLogout = () => {
    logout();
    router.replace('/login');
  };
  
  return (
    <div className="fixed bottom-0 left-0 right-0 bg-canvas/90 backdrop-blur-md border-t border-slate-800 z-30">
      <div className="max-w-3xl mx-auto px-4 py-2.5 flex items-center justify-between gap-3">
        <nav aria-label="Main navigation" className="flex items-center gap-2">
          <Link href="/" className={linkClass('/')} aria-current={isActive('/') ? 'page' : undefined}>
            <FaHome />
            <span>Home</span>
          </Link>
          {isLoggedIn && (
            <>
              <Link href="/quizzes" className={linkClass('/quizzes')} aria-current={isActive('/quizzes') ? 'page' : undefined}>
                <FaQuestionCircle />
                <span>Quizzes</span>
              </Link>
              <Link href="/progress" className={linkClass('/progress')} aria-current={isActive('/progress') ? 'page' : undefined}>
                <FaChartBar />
                <span>Progress</span>
              </Link>
              <Link href="/report" className={linkClass('/report')} aria-current={isActive('/report') ? 'page' : undefined}>
                <FaClipboardList />
                <span>Report</span>
              </Link>
              <Link href="/quizzes/create" className={linkClass('/quizzes/create')} aria-current={isActive('/quizzes/create') ? 'page' : undefined}>
                <FaPlus />
                <span>Create</span>
              </Link>
              {user.is_admin && (
                <Link href="/admin" className={linkClass('/admin')} aria-current={isActive('/admin') ? 'page' : undefined}>
                  <FaUserShield />
                  <span>Admin</span>
                </Link>
              )}
            </>
          )}
        </nav>

        {isLoggedIn ? (
          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-400 hidden sm:inline max-w-[130px] truncate">
              {displayName(user)}
            </span>
            <button
              type="button"
              onClick={handleLogout}
              className="px-2.5 py-1 rounded-lg bg-slate-800 text-xs text-slate-300 hover:text-red-400 transition-colors"
            >
              Logout
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
};

export default Navigation;
