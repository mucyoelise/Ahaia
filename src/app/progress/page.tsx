"use client";

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import Header from '../components/ui/Header';
import Navigation from '../components/ui/Navigation';
import { useAuthStore } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

interface TopicMastery {
  topic_id: number | null;
  name: string;
  mastery: number | null;
  status: 'not_started' | 'learning' | 'improving' | 'mastered';
  attempt_count: number;
  correct_count: number;
  last_attempt_at: string | null;
}

const statusStyles = {
  learning: 'text-red-400 bg-red-500/10',
  improving: 'text-amber-400 bg-amber-500/10',
  mastered: 'text-green-400 bg-green-500/10',
  not_started: 'text-gray-400 bg-gray-800',
};

export default function ProgressPage() {
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const hydrated = useAuthStore((state) => state.hydrated);
  const logout = useAuthStore((state) => state.logout);
  const [topics, setTopics] = useState<TopicMastery[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    if (!hydrated) return;
    if (!token) {
      router.replace('/login');
      return;
    }

    const loadProgress = async () => {
      const authResponse = await fetch(`${API_URL}/auth/me`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (authResponse.status === 401) {
        logout();
        router.replace('/login');
        return;
      }

      const response = await fetch(`${API_URL}/knowledge-map`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (response.ok) {
        const data = await response.json();
        setTopics(data.topics);
      }
      setIsLoading(false);
    };

    loadProgress().catch(() => setIsLoading(false));
  }, [hydrated, token, logout, router]);

  const hasAttempts = topics.some((topic) => topic.attempt_count > 0);

  return (
    <div className="flex flex-col min-h-screen bg-black pb-16">
      <Header />
      <main className="flex-1 p-4 sm:p-8">
        <div className="w-full max-w-3xl mx-auto">
          <h1 className="text-3xl sm:text-4xl font-bold mb-2 bg-gradient-to-r from-[#ff3040] via-[#fcaf45] to-[#833ab4] text-transparent bg-clip-text">
            Your Progress
          </h1>
          <p className="text-gray-400 mb-8">See what you know and what to practice next.</p>

          {isLoading ? (
            <div className="text-center text-gray-400 py-12">Loading your progress...</div>
          ) : !hasAttempts ? (
            <div className="bg-gray-900 rounded-xl border border-gray-800 p-8 text-center">
              <p className="text-gray-300 mb-5">You have not attempted any questions yet.</p>
              <Link href="/quizzes" className="inline-block px-5 py-3 bg-[#ff3040] text-white rounded-lg hover:bg-[#e02030]">
                Start a quiz
              </Link>
            </div>
          ) : (
            <div className="space-y-4">
              {topics.map((topic) => {
                const percent = topic.mastery === null ? 0 : Math.round(topic.mastery * 100);
                return (
                  <div key={topic.topic_id ?? 'uncategorized'} className="bg-gray-900 rounded-xl border border-gray-800 p-5">
                    <div className="flex items-center justify-between gap-4 mb-3">
                      <h2 className="text-lg font-semibold">{topic.name}</h2>
                      <span className={`px-3 py-1 rounded-full text-xs capitalize ${statusStyles[topic.status]}`}>
                        {topic.status.replace('_', ' ')}
                      </span>
                    </div>
                    <div className="h-3 bg-gray-800 rounded-full overflow-hidden mb-2">
                      <div className={`h-full ${topic.status === 'learning' ? 'bg-red-500' : topic.status === 'improving' ? 'bg-amber-400' : topic.status === 'mastered' ? 'bg-green-500' : 'bg-gray-500'}`} style={{ width: `${percent}%` }} />
                    </div>
                    <div className="flex justify-between text-sm text-gray-400">
                      <span>{topic.correct_count} of {topic.attempt_count} correct</span>
                      <span>{topic.mastery === null ? 'Not started' : `${percent}% mastery`}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </main>
      <Navigation />
    </div>
  );
}
