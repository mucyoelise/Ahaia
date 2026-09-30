"use client";

import { FormEvent, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import Header from '../components/ui/Header';
import { useAuthStore } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

export default function RegisterPage() {
  const router = useRouter();
  const register = useAuthStore((state) => state.register);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError('');
    const response = await fetch(`${API_URL}/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });
    const data = await response.json();
    if (!response.ok) {
      setError(data.error || 'Registration failed');
      return;
    }
    register(data.token, data.user);
    router.push('/quizzes');
  };

  return <div className="min-h-screen bg-black text-white"><Header /><main className="max-w-md mx-auto p-6">
    <form onSubmit={submit} className="bg-gray-900 p-6 rounded-xl space-y-4">
      <h1 className="text-2xl font-bold">Create account</h1>
      {error && <p className="text-red-400">{error}</p>}
      <input className="w-full p-3 bg-gray-800 rounded" type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required />
      <input className="w-full p-3 bg-gray-800 rounded" type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required />
      <button className="w-full py-3 bg-[#ff3040] rounded font-medium" type="submit">Register</button>
      <p className="text-gray-400 text-sm">Already registered? <Link href="/login" className="text-[#ff3040]">Log in</Link></p>
    </form>
  </main></div>;
}
