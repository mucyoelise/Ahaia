"use client";

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { FiDownload } from 'react-icons/fi';
import Header from '../components/ui/Header';
import Navigation from '../components/ui/Navigation';
import { useAuthStore } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

interface LearnerTopic {
  topic_id: number | null;
  name: string;
  state: 'active' | 'paused' | 'completed' | null;
  started_at: string | null;
  target_date: string | null;
  mastery: number | null;
  status: string;
  answers: number;
  correct_answers: number;
}

interface Material {
  title: string;
  type: string;
  topic: string | null;
  cards: number;
  understood: number;
  confused: number;
  added_at: string;
  last_studied_at: string | null;
}

interface Learner {
  id: number;
  name: string;
  email: string;
  is_admin: boolean;
  joined_at: string;
  last_active_at: string | null;
  answers: number;
  correct_answers: number;
  topics: LearnerTopic[];
  materials: Material[];
}

interface Report {
  generated_at: string;
  period: {
    active_users: number;
    new_accounts: number;
    sign_ins: number;
    materials_added: number;
    answers: number;
    correct_answers: number;
  };
  topics: {
    topic_id: number | null;
    name: string;
    learners: number;
    materials: number;
    answers: number;
    correct_answers: number;
    average_mastery: number | null;
  }[];
  learners: Learner[];
  activity: { at: string; user: string; action: string; detail: string }[];
  activity_total: number;
}

const percent = (part: number, whole: number) => (whole ? `${Math.round((100 * part) / whole)}%` : '-');
const mastery = (value: number | null) => (value === null ? '-' : `${Math.round(value * 100)}%`);
const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1).replace('_', ' ');

const DATE_INPUT = 'bg-surface border border-slate-700/80 focus:border-blue-500 rounded-xl px-3 py-2 text-sm text-white outline-none';

function Table({ headers, rows, empty }: { headers: string[]; rows: (string | number | null)[][]; empty: string }) {
  if (rows.length === 0) return <p className="text-sm text-slate-400 py-2">{empty}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm text-left">
        <thead>
          <tr className="text-xs text-slate-400 border-b border-slate-700">
            {headers.map((header) => (
              <th key={header} scope="col" className="py-2 pr-4 font-semibold whitespace-nowrap">{header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-b border-slate-800 align-top text-slate-300">
              {row.map((cell, column) => (
                <td key={column} className="py-2 pr-4 break-words">{cell === null || cell === '' ? '-' : cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Section({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <section className="bg-panel border border-slate-800 rounded-2xl p-5">
      <h2 className="text-lg font-semibold text-white">{title}</h2>
      <p className="text-xs text-slate-400 mb-3">{note}</p>
      {children}
    </section>
  );
}

export default function AdminPage() {
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const hydrated = useAuthStore((state) => state.hydrated);
  const logout = useAuthStore((state) => state.logout);

  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const [downloading, setDownloading] = useState(false);

  // Throws an Error whose message can be shown, or returns null after a sign-out.
  const request = useCallback(
    async (path: string) => {
      // The report's days and times follow the clock of whoever is reading it.
      const query = new URLSearchParams({ offset: String(-new Date().getTimezoneOffset()) });
      if (from) query.set('from', from);
      if (to) query.set('to', to);
      let response: Response;
      try {
        response = await fetch(`${API_URL}${path}?${query}`, { headers: { Authorization: `Bearer ${token}` } });
      } catch {
        throw new Error('Could not reach the server. Please try again.');
      }
      if (response.status === 401) {
        logout();
        return null;
      }
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.error === 'string' ? body.error : 'Could not load the report. Please try again.');
      }
      return response;
    },
    [from, to, token, logout],
  );

  useEffect(() => {
    if (!hydrated) return;
    if (!token) {
      router.replace('/login');
      return;
    }
    let cancelled = false;
    request('/admin/report')
      .then(async (response) => {
        const data: Report | null = response && (await response.json());
        if (cancelled || !data) return;
        setReport(data);
        setError('');
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setReport(null); // never leave another period's numbers under the new dates
        setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [hydrated, token, request, router]);

  const download = async () => {
    setDownloading(true);
    setError('');
    try {
      const response = await request('/admin/report.pdf');
      if (!response) return;
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `ahaia-report-${(report?.generated_at ?? '').slice(0, 10)}.pdf`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not download the report.');
    } finally {
      setDownloading(false);
    }
  };

  const period = report?.period;

  return (
    <div className="flex flex-col min-h-screen bg-canvas pb-20">
      <Header />
      <main className="flex-1 p-4 sm:p-8">
        <div className="w-full max-w-5xl mx-auto space-y-5">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h1 className="text-3xl font-bold text-white">Admin report</h1>
              <p className="text-sm text-slate-400">
                {report ? `Generated ${report.generated_at}` : 'What every learner is studying, and how it is going.'}
              </p>
            </div>
            <div className="flex flex-wrap items-end gap-3">
              <label className="text-xs text-slate-400">
                <span className="block mb-1">Activity from</span>
                <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} className={DATE_INPUT} />
              </label>
              <label className="text-xs text-slate-400">
                <span className="block mb-1">to</span>
                <input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} className={DATE_INPUT} />
              </label>
              <button
                type="button"
                onClick={download}
                disabled={!report || downloading}
                className="flex items-center gap-2 px-4 py-2 rounded-xl bg-grape text-on-accent text-sm font-semibold hover:brightness-110 disabled:opacity-50"
              >
                <FiDownload />
                {downloading ? 'Preparing...' : 'Download PDF'}
              </button>
            </div>
          </div>

          {error && (
            <p role="alert" className="text-sm text-red-400 bg-red-500/10 border border-red-500/30 rounded-xl px-4 py-3">{error}</p>
          )}
          {!report && !error && <p className="text-center text-slate-400 py-12">Loading the report...</p>}

          {report && period && (
            <>
              <Section title="Summary" note={from || to ? 'For the chosen dates.' : 'All time. Choose dates above to narrow it.'}>
                <dl className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
                  {[
                    ['Active users', period.active_users],
                    ['New accounts', period.new_accounts],
                    ['Sign-ins', period.sign_ins],
                    ['Materials added', period.materials_added],
                    ['Questions answered', period.answers],
                    ['Answered correctly', percent(period.correct_answers, period.answers)],
                  ].map(([label, value]) => (
                    <div key={label}>
                      <dt className="text-xs text-slate-400">{label}</dt>
                      <dd className="text-2xl font-bold text-white">{value}</dd>
                    </div>
                  ))}
                </dl>
              </Section>

              <Section title="Topics being learned" note="As of now, across all learners.">
                <Table
                  headers={['Topic', 'Learners', 'Materials', 'Answers', 'Correct', 'Average mastery']}
                  rows={report.topics.map((t) => [
                    t.name, t.learners, t.materials, t.answers, percent(t.correct_answers, t.answers), mastery(t.average_mastery),
                  ])}
                  empty="Nobody has started a topic yet."
                />
              </Section>

              <Section title={`Learners (${report.learners.length})`} note="As of now. Open a learner to see their topics and materials.">
                <div className="divide-y divide-slate-800">
                  {report.learners.map((learner) => (
                    <details key={learner.id} className="py-3">
                      <summary className="cursor-pointer text-sm">
                        <span className="font-semibold text-white">{learner.name}</span>
                        {learner.is_admin && <span className="ml-2 text-xs text-sky-300">Admin</span>}
                        <span className="block sm:inline sm:ml-3 text-xs text-slate-400">
                          {learner.topics.length} topics · {learner.materials.length} materials · {learner.answers} answers
                          {' '}({percent(learner.correct_answers, learner.answers)} correct) · last active {learner.last_active_at ?? '-'}
                        </span>
                      </summary>
                      <div className="pt-3 space-y-4">
                        <p className="text-xs text-slate-400">{learner.email} · joined {learner.joined_at}</p>
                        <Table
                          headers={['Topic', 'State', 'Level', 'Mastery', 'Correct', 'Started', 'Target date']}
                          rows={learner.topics.map((t) => [
                            t.name, capitalize(t.state ?? 'not added'), capitalize(t.status), mastery(t.mastery),
                            `${t.correct_answers} of ${t.answers}`, t.started_at, t.target_date,
                          ])}
                          empty="No topics yet."
                        />
                        <Table
                          headers={['Material', 'Type', 'Topic', 'Understood', 'Confused', 'Added', 'Last studied']}
                          rows={learner.materials.map((m) => [
                            m.title, m.type.toUpperCase(), m.topic, `${m.understood} of ${m.cards}`, m.confused, m.added_at, m.last_studied_at,
                          ])}
                          empty="No materials yet."
                        />
                      </div>
                    </details>
                  ))}
                </div>
              </Section>

              <Section
                title="Activity log"
                note={
                  report.activity.length < report.activity_total
                    ? `Newest ${report.activity.length} of ${report.activity_total} entries. The PDF includes up to 2,000.`
                    : `Entries: ${report.activity_total}, newest first.`
                }
              >
                <Table
                  headers={['Date and time', 'User', 'Action', 'Detail']}
                  rows={report.activity.map((a) => [a.at, a.user, a.action, a.detail])}
                  empty="No activity in this period."
                />
              </Section>
            </>
          )}
        </div>
      </main>
      <Navigation />
    </div>
  );
}
