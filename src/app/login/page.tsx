"use client";

import { FormEvent, ReactNode, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import Header from '../components/ui/Header';
import { useAuthStore } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

interface AuthFormProps {
  title: string;
  submitLabel: string;
  email: string;
  password: string;
  setEmail: (value: string) => void;
  setPassword: (value: string) => void;
  error: string;
  onSubmit: (event: FormEvent) => void;
  footer: ReactNode;
}

export default function LoginPage() {
  const router = useRouter();
  const login = useAuthStore((state) => state.login);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (useAuthStore.getState().token) router.replace('/quizzes');
  }, [router]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError('');
    const response = await fetch(`${API_URL}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });
    const data = await response.json();
    if (!response.ok) {
      setError(data.error || 'Login failed');
      return;
    }
    login(data.token, data.user);
    router.push('/quizzes');
  };

  return <AuthForm title="Log in" submitLabel="Log in" email={email} password={password}
    setEmail={setEmail} setPassword={setPassword} error={error} onSubmit={submit}
    footer={<Link href="/register" className="text-[#ff3040]">Create an account</Link>} />;
}

function AuthForm({ title, submitLabel, email, password, setEmail, setPassword, error, onSubmit, footer }: AuthFormProps) {
  return (
    <div className="min-h-screen bg-black text-white"><Header /><main className="max-w-md mx-auto p-6">
      <form onSubmit={onSubmit} className="bg-gray-900 p-6 rounded-xl space-y-4">
        <h1 className="text-2xl font-bold">{title}</h1>
        {error && <p className="text-red-400">{error}</p>}
        <input className="w-full p-3 bg-gray-800 rounded" type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <input className="w-full p-3 bg-gray-800 rounded" type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        <button className="w-full py-3 bg-[#ff3040] rounded font-medium" type="submit">{submitLabel}</button>
        <p className="text-gray-400 text-sm">{footer}</p>
      </form>
    </main></div>
  );
}
