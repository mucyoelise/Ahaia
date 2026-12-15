"use client";

import { ChangeEvent, FormEvent, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { FiCamera, FiCheck, FiTrash2 } from 'react-icons/fi';
import Header from '../components/ui/Header';
import Navigation from '../components/ui/Navigation';
import UserAvatar from '../components/ui/UserAvatar';
import { MAX_NAME_LENGTH } from '../lib/displayName';
import { useAuthStore, type User } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';
const MAX_PHOTO_BYTES = 5 * 1024 * 1024; // same limit as backend/profiles.py

const INPUT_CLASS =
  'w-full bg-surface border border-slate-700/80 focus:border-blue-500 focus:ring-1 focus:ring-blue-500/50 rounded-xl px-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition-colors';

type Busy = 'name' | 'photo' | null;

export default function ProfilePage() {
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const user = useAuthStore((state) => state.user);
  const hydrated = useAuthStore((state) => state.hydrated);
  const updateUser = useAuthStore((state) => state.updateUser);
  const logout = useAuthStore((state) => state.logout);

  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // The saved login may predate names and photos, or a change made on another device,
  // so the form is filled from the server.
  useEffect(() => {
    if (!hydrated) return;
    if (!token) {
      router.replace('/login');
      return;
    }
    let cancelled = false;
    fetch(`${API_URL}/auth/me`, { headers: { Authorization: `Bearer ${token}` } })
      .then(async (response) => {
        if (cancelled) return;
        if (response.status === 401) {
          logout();
          return;
        }
        if (!response.ok) throw new Error();
        const fresh: User = await response.json();
        if (cancelled) return;
        updateUser(fresh);
        setFirstName(fresh.first_name ?? '');
        setLastName(fresh.last_name ?? '');
        setLoaded(true);
      })
      .catch(() => {
        if (!cancelled) setLoadFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [hydrated, token, router, updateUser, logout]);

  const save = async (kind: Busy, path: string, init: RequestInit, message: string) => {
    setBusy(kind);
    setError('');
    setSuccess('');
    try {
      const response = await fetch(`${API_URL}${path}`, {
        ...init,
        headers: { ...init.headers, Authorization: `Bearer ${token}` },
      });
      if (response.status === 401) {
        logout();
        return;
      }
      const data = await response.json().catch(() => null);
      if (!response.ok || !data) {
        setError(typeof data?.error === 'string' ? data.error : 'Could not save your changes. Please try again.');
        return;
      }
      updateUser(data);
      setSuccess(message);
    } catch {
      setError('Could not reach the server. Please try again.');
    } finally {
      setBusy(null);
    }
  };

  const handleNameSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!firstName.trim()) {
      setSuccess('');
      setError('First name is required.');
      return;
    }
    save(
      'name',
      '/auth/me',
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ first_name: firstName, last_name: lastName }),
      },
      'Your name was saved.',
    );
  };

  const handlePhotoChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = ''; // so choosing the same file again still fires a change
    if (!file) return;
    if (file.size > MAX_PHOTO_BYTES) {
      setSuccess('');
      setError('That photo is larger than 5 MB. Please choose a smaller one.');
      return;
    }
    const body = new FormData();
    body.append('photo', file);
    save('photo', '/auth/me/photo', { method: 'PUT', body }, 'Your photo was updated.');
  };

  return (
    <div className="flex flex-col min-h-screen bg-canvas pb-16">
      <Header />
      <main className="flex-1 p-4 sm:p-8">
        <div className="w-full max-w-xl mx-auto">
          <h1 className="text-3xl sm:text-4xl font-bold mb-2 text-white">Your Profile</h1>
          <p className="text-slate-400 mb-6">Your first name is the one shown across Ahaia.</p>

          {loadFailed ? (
            <p role="alert" className="text-sm text-red-300">
              Could not load your profile. Please check your connection and reload the page.
            </p>
          ) : !loaded || !user ? (
            <p className="text-sm text-slate-400">Loading your profile...</p>
          ) : (
            <div className="rounded-2xl bg-panel border border-slate-800 p-6 sm:p-8">
              <div aria-live="polite">
                {error && (
                  <p className="mb-6 p-3 rounded-xl bg-red-950/40 border border-red-500/30 text-red-300 text-sm">{error}</p>
                )}
                {success && (
                  <p className="mb-6 p-3 rounded-xl bg-emerald-950/40 border border-emerald-500/30 text-emerald-300 text-sm flex items-center gap-2">
                    <FiCheck className="w-4 h-4 shrink-0" />
                    {success}
                  </p>
                )}
              </div>

              <div className="flex items-center gap-5 mb-6">
                <UserAvatar user={user} size={88} />
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      disabled={busy !== null}
                      className="px-4 py-2 rounded-xl text-sm font-semibold bg-white/5 hover:bg-white/10 border border-white/15 text-white flex items-center gap-2 transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
                    >
                      <FiCamera className="w-4 h-4" />
                      {busy === 'photo' ? 'Saving...' : user.photo ? 'Change photo' : 'Upload photo'}
                    </button>
                    {user.photo && (
                      <button
                        type="button"
                        onClick={() => save('photo', '/auth/me/photo', { method: 'DELETE' }, 'Your photo was removed.')}
                        disabled={busy !== null}
                        className="px-4 py-2 rounded-xl text-sm text-slate-400 hover:text-red-400 flex items-center gap-2 transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
                      >
                        <FiTrash2 className="w-4 h-4" />
                        Remove
                      </button>
                    )}
                  </div>
                  <p className="text-xs text-slate-400">JPG, PNG or WebP, up to 5 MB.</p>
                </div>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={handlePhotoChange}
                  aria-label="Profile photo"
                  className="hidden"
                />
              </div>

              <form onSubmit={handleNameSubmit} className="space-y-4">
                <div className="grid sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="first-name" className="block text-xs font-medium text-slate-300 mb-1.5">
                      First Name
                    </label>
                    <input
                      id="first-name"
                      value={firstName}
                      onChange={(e) => setFirstName(e.target.value)}
                      required
                      maxLength={MAX_NAME_LENGTH}
                      autoComplete="given-name"
                      className={INPUT_CLASS}
                    />
                  </div>
                  <div>
                    <label htmlFor="last-name" className="block text-xs font-medium text-slate-300 mb-1.5">
                      Last Name <span className="text-slate-400">(optional)</span>
                    </label>
                    <input
                      id="last-name"
                      value={lastName}
                      onChange={(e) => setLastName(e.target.value)}
                      maxLength={MAX_NAME_LENGTH}
                      autoComplete="family-name"
                      className={INPUT_CLASS}
                    />
                  </div>
                </div>
                <div>
                  <p className="text-xs font-medium text-slate-300 mb-1.5">Email Address</p>
                  <p className="text-sm text-slate-400 break-all">{user.email}</p>
                </div>
                <button
                  type="submit"
                  disabled={busy !== null}
                  className="px-6 py-2.5 rounded-xl font-semibold text-sm text-on-accent bg-grape hover:brightness-110 transition-all disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  {busy === 'name' ? 'Saving...' : 'Save name'}
                </button>
              </form>
            </div>
          )}
        </div>
      </main>
      <Navigation />
    </div>
  );
}
