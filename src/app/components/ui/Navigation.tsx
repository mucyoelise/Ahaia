import React from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { FaHome, FaQuestionCircle, FaChartBar } from 'react-icons/fa';
import { useAuthStore } from '../../store/useAuthStore';

const Navigation: React.FC = () => {
  const pathname = usePathname();
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const user = useAuthStore((state) => state.user);
  const hydrated = useAuthStore((state) => state.hydrated);
  const logout = useAuthStore((state) => state.logout);
  const isLoggedIn = hydrated && !!token && !!user;

  const isActive = (href: string) => pathname === href;
  const linkClass = (href: string) => `flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors focus:outline-none focus:ring-2 focus:ring-[#ff3040] ${
    isActive(href) ? 'bg-[#ff3040] text-white' : 'bg-gray-800 text-gray-300 hover:bg-gray-700 hover:text-white'
  }`;

  const handleLogout = () => {
    logout();
    router.replace('/login');
  };
  
  return (
    <div className="fixed bottom-0 left-0 right-0 bg-gray-900/80 backdrop-blur-md border-t border-gray-800 z-30">
      <div className="max-w-3xl mx-auto p-3 space-y-3">
        <div className="flex items-center justify-between gap-3 min-w-0">
          {isLoggedIn ? (
            <div className="flex items-center gap-2 min-w-0">
              <span className="flex items-center justify-center h-8 w-8 shrink-0 rounded-full bg-[#ff3040] text-white font-semibold">
                {user.email.charAt(0).toUpperCase()}
              </span>
              <span className="truncate text-sm text-gray-300" title={user.email}>{user.email}</span>
              <button
                type="button"
                onClick={handleLogout}
                className="shrink-0 px-3 py-2 rounded-lg bg-gray-800 text-sm text-gray-300 hover:bg-gray-700 hover:text-white focus:outline-none focus:ring-2 focus:ring-[#ff3040]"
              >
                Logout
              </button>
            </div>
          ) : hydrated ? (
            <div className="ml-auto flex gap-2">
              <Link href="/login" className="px-3 py-2 rounded-lg bg-gray-800 text-sm text-gray-300 hover:bg-gray-700 hover:text-white focus:outline-none focus:ring-2 focus:ring-[#ff3040]">Login</Link>
              <Link href="/register" className="px-3 py-2 rounded-lg bg-[#ff3040] text-sm text-white hover:bg-[#e02030] focus:outline-none focus:ring-2 focus:ring-[#ff3040]">Register</Link>
            </div>
          ) : <span />}
        </div>

        <nav aria-label="Main navigation" className="flex flex-wrap justify-center gap-2">
          <Link href="/" className={linkClass('/')} aria-current={isActive('/') ? 'page' : undefined}>
            <FaHome />
            Home
          </Link>
          {isLoggedIn && (
            <>
              <Link href="/quizzes" className={linkClass('/quizzes')} aria-current={isActive('/quizzes') ? 'page' : undefined}>
                <FaQuestionCircle />
                Quizzes
              </Link>
              <Link href="/progress" className={linkClass('/progress')} aria-current={isActive('/progress') ? 'page' : undefined}>
                <FaChartBar />
                Progress
              </Link>
              <Link href="/quizzes/create" className={linkClass('/quizzes/create')} aria-current={isActive('/quizzes/create') ? 'page' : undefined}>
                Create
              </Link>
            </>
          )}
        </nav>
      </div>
    </div>
  );
};

export default Navigation;
