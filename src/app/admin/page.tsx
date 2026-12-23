"use client";

import { useEffect, useMemo, useState, ReactNode } from 'react';
import { useRouter } from 'next/navigation';
import { HiArrowDownTray } from 'react-icons/hi2';
import Header from '../components/ui/Header';
import Navigation from '../components/ui/Navigation';
import { useAuthStore } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

type Status = 'not_started' | 'learning' | 'improving' | 'mastered';
type Period = 'all' | '7' | '30' | 'custom';

interface AdminReport {
  title: string;
  applied_filters: { label: string; value: string }[];
  summary: {
    students: number;
    active_students: number;
    answered: number;
    correct: number;
    accuracy: number | null;
    average_mastery: number | null;
  };
  courses: {
    topic_id: number;
    name: string;
    students: number;
    answered: number;
    accuracy: number | null;
    average_mastery: number | null;
    mastered: number;
  }[];
  students: {
    user_id: number;
    email: string;
    courses: string[];
    answered: number;
    accuracy: number | null;
    cards_marked: number;
    materials: number;
    mastery: number | null;
    status: Status | null;
    last_active_at: string | null;
  }[];
}

const STATUS_LABELS: Record<Status, string> = {
  not_started: 'Not started',
  learning: 'Learning',
  improving: 'Improving',
  mastered: 'Mastered',
};

const NO_FILTERS = {
  topicId: '',
  onlyCourse: false,
  status: '',
  activity: 'all',
  period: 'all' as Period,
  start: '',
  end: '',
  search: '',
};

const percent = (value: number | null) => (value === null ? '—' : `${value}%`);
const mastery = (value: number | null) => (value === null ? '—' : `${Math.round(value * 100)}%`);

const isoDay = (day: Date) =>
  `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;

// The backend stores "YYYY-MM-DD HH:MM:SS" in UTC.
const formatDay = (utc: string | null) =>
  utc
    ? new Date(`${utc.replace(' ', 'T')}Z`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
    : '—';

function toQuery(filters: typeof NO_FILTERS): string {
  const query = new URLSearchParams({ tz_offset: String(new Date().getTimezoneOffset()) });
  if (filters.topicId) {
    query.set('topic_id', filters.topicId);
    if (filters.onlyCourse) query.set('only_course', '1');
    if (filters.status) query.set('status', filters.status);
  }
  if (filters.activity !== 'all') query.set('activity', filters.activity);
  if (filters.search.trim()) query.set('search', filters.search.trim());
  if (filters.period === 'custom') {
    if (filters.start) query.set('start', filters.start);
    if (filters.end) query.set('end', filters.end);
  } else if (filters.period !== 'all') {
    const first = new Date();
    first.setDate(first.getDate() - (Number(filters.period) - 1));
    query.set('start', isoDay(first));
    query.set('end', isoDay(new Date()));
  }
  return query.toString();
}

const controlClass =
  'w-full px-3 py-2 rounded-lg bg-gray-800 border border-gray-700 text-sm text-white disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400';

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="block text-xs font-medium text-gray-400 mb-1">{label}</span>
      {children}
    </label>
  );
}

function StatTile({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <div className="bg-gray-900 rounded-xl border border-gray-800 p-4">
      <p className="text-xs font-medium text-gray-400">{label}</p>
      <p className="text-2xl font-bold text-white tabular-nums mt-1">{value}</p>
      <p className="text-xs text-gray-400 mt-1">{detail}</p>
    </div>
  );
}

function Table({ title, headings, children }: { title: string; headings: [string, 'left' | 'right'][]; children: ReactNode }) {
  return (
    <section className="bg-gray-900 rounded-xl border border-gray-800 p-5">
      <h2 className="text-lg font-semibold text-white mb-3">{title}</h2>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-xs text-gray-400 border-b border-gray-800">
              {headings.map(([heading, align]) => (
                <th key={heading} scope="col" className={`py-2 pr-4 font-medium whitespace-nowrap ${align === 'right' ? 'text-right' : 'text-left'}`}>
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-800 text-gray-300">{children}</tbody>
        </table>
      </div>
    </section>
  );
}

const numberCell = 'py-2.5 pr-4 text-right tabular-nums whitespace-nowrap';

export default function AdminPage() {
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const hydrated = useAuthStore((state) => state.hydrated);
  const logout = useAuthStore((state) => state.logout);

  const [filters, setFilters] = useState(NO_FILTERS);
  const [courses, setCourses] = useState<{ id: number; name: string }[]>([]);
  // The query a report was built from is kept with it, so the page can tell when the
  // numbers on screen are for older filters than the ones selected.
  const [loaded, setLoaded] = useState<{ query: string; report: AdminReport } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [downloading, setDownloading] = useState<'pdf' | 'csv' | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const query = useMemo(() => toQuery(filters), [filters]);
  const change = (changes: Partial<typeof NO_FILTERS>) => setFilters((current) => ({ ...current, ...changes }));

  useEffect(() => {
    if (hydrated && !token) router.replace('/login');
  }, [hydrated, token, router]);

  useEffect(() => {
    fetch(`${API_URL}/topics`)
      .then((response) => (response.ok ? response.json() : Promise.reject()))
      .then((topics: { id: number; name: string }[]) => setCourses(topics.sort((a, b) => a.name.localeCompare(b.name))))
      .catch(() => setError("We couldn't load the course list. Check that the backend is running, then refresh."));
  }, []);

  useEffect(() => {
    if (!hydrated || !token) return;
    const controller = new AbortController();
    // Waits for a pause in typing before asking for a new report.
    const timer = setTimeout(async () => {
      try {
        const response = await fetch(`${API_URL}/admin/report?${query}`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        });
        if (response.status === 401) {
          logout();
          return;
        }
        if (response.status === 403) {
          setForbidden(true);
          return;
        }
        const body = await response.json();
        if (controller.signal.aborted) return;
        if (!response.ok) {
          setError(body.error || "We couldn't build this report.");
          return;
        }
        setError(null);
        setLoaded({ query, report: body });
      } catch {
        if (!controller.signal.aborted) {
          setError("We couldn't load the report. Check that the backend is running, then refresh.");
        }
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [hydrated, token, query, logout]);

  // The API needs the token in a header, so a plain <a href> can't fetch the file.
  const download = async (format: 'pdf' | 'csv') => {
    setDownloading(format);
    setDownloadError(null);
    try {
      const response = await fetch(`${API_URL}/admin/report.${format}?${query}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error();
      const course = courses.find((c) => String(c.id) === filters.topicId);
      const slug = course?.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || (course ? `course-${course.id}` : 'all-courses');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `ahaia-admin-report-${slug}-${isoDay(new Date())}.${format}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch {
      setDownloadError("The download didn't work. Please try again.");
    } finally {
      setDownloading(null);
    }
  };

  const report = loaded?.report;
  const current = !!loaded && loaded.query === query && !error;
  const filtered = JSON.stringify(filters) !== JSON.stringify(NO_FILTERS);

  return (
    <div className="flex flex-col min-h-screen bg-canvas pb-16">
      <Header />
      <main className="flex-1 p-4 sm:p-8">
        <div className="w-full max-w-6xl mx-auto">
          {forbidden ? (
            <div className="bg-gray-900 rounded-xl border border-gray-800 p-8 text-center text-gray-300">
              This page is for admins. Log in with an admin account to see it.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-4 mb-6">
                <div>
                  <h1 className="text-3xl sm:text-4xl font-bold text-white">Admin Portal</h1>
                  <p className="text-gray-400 mt-2">Choose who and when to report on, then download exactly what you see.</p>
                </div>
                <div className="flex gap-2">
                  {(['pdf', 'csv'] as const).map((format) => (
                    <button
                      key={format}
                      type="button"
                      onClick={() => download(format)}
                      disabled={!current || downloading !== null}
                      className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-grape text-on-accent text-sm font-semibold hover:brightness-110 disabled:opacity-60"
                    >
                      <HiArrowDownTray className="w-4 h-4" aria-hidden="true" />
                      {downloading === format ? 'Preparing...' : `Download ${format.toUpperCase()}`}
                    </button>
                  ))}
                </div>
              </div>
              {downloadError && <p role="alert" className="text-sm text-red-400 mb-4">{downloadError}</p>}

              <section aria-label="Report filters" className="bg-gray-900 rounded-xl border border-gray-800 p-5 mb-6">
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
                  <Field label="Course">
                    <select
                      className={controlClass}
                      value={filters.topicId}
                      onChange={(e) =>
                        change(e.target.value ? { topicId: e.target.value } : { topicId: '', onlyCourse: false, status: '' })
                      }
                    >
                      <option value="">All courses</option>
                      {courses.map((course) => (
                        <option key={course.id} value={course.id}>{course.name}</option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Status in course">
                    <select
                      className={controlClass}
                      value={filters.status}
                      disabled={!filters.topicId}
                      onChange={(e) => change({ status: e.target.value })}
                    >
                      <option value="">{filters.topicId ? 'Any status' : 'Choose a course first'}</option>
                      {Object.entries(STATUS_LABELS).map(([value, label]) => (
                        <option key={value} value={value}>{label}</option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Period">
                    <select className={controlClass} value={filters.period} onChange={(e) => change({ period: e.target.value as Period })}>
                      <option value="all">All time</option>
                      <option value="7">Last 7 days</option>
                      <option value="30">Last 30 days</option>
                      <option value="custom">Custom dates</option>
                    </select>
                  </Field>
                  <Field label="Activity in period">
                    <select className={controlClass} value={filters.activity} onChange={(e) => change({ activity: e.target.value })}>
                      <option value="all">Active or not</option>
                      <option value="active">Active only</option>
                      <option value="inactive">Inactive only</option>
                    </select>
                  </Field>
                  <Field label="Student email">
                    <input
                      type="search"
                      className={controlClass}
                      value={filters.search}
                      placeholder="Contains..."
                      onChange={(e) => change({ search: e.target.value })}
                    />
                  </Field>
                  {filters.period === 'custom' && (
                    <>
                      <Field label="From">
                        <input type="date" className={controlClass} value={filters.start} onChange={(e) => change({ start: e.target.value })} />
                      </Field>
                      <Field label="To">
                        <input type="date" className={controlClass} value={filters.end} onChange={(e) => change({ end: e.target.value })} />
                      </Field>
                    </>
                  )}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3 mt-4 min-h-6">
                  <label className={`flex items-center gap-2 text-sm text-gray-300 ${filters.topicId ? '' : 'opacity-50'}`}>
                    <input
                      type="checkbox"
                      checked={filters.onlyCourse}
                      disabled={!filters.topicId}
                      onChange={(e) => change({ onlyCourse: e.target.checked })}
                    />
                    Only students taking no other course
                  </label>
                  {filtered && (
                    <button type="button" onClick={() => setFilters(NO_FILTERS)} className="text-sm text-sky-400 hover:underline">
                      Clear filters
                    </button>
                  )}
                </div>
              </section>

              {error ? (
                <div role="alert" className="bg-gray-900 rounded-xl border border-gray-800 p-8 text-center text-gray-300">{error}</div>
              ) : !report ? (
                <div className="text-center text-gray-400 py-12">Loading the report...</div>
              ) : (
                <div className={`space-y-6 transition-opacity ${current ? '' : 'opacity-50'}`} aria-busy={!current}>
                  <div>
                    <h2 className="text-xl font-semibold text-white break-words">{report.title}</h2>
                    <dl className="flex flex-wrap gap-x-5 gap-y-1 mt-2 text-sm">
                      {report.applied_filters.map(({ label, value }) => (
                        <div key={label} className="flex gap-1.5">
                          <dt className="text-gray-400">{label}:</dt>
                          <dd className="text-gray-300 break-all">{value}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                  <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                    <StatTile label="Students" value={String(report.summary.students)} detail={`${report.summary.active_students} active in this period`} />
                    <StatTile label="Questions answered" value={String(report.summary.answered)} detail={`${report.summary.correct} correct`} />
                    <StatTile label="Accuracy" value={percent(report.summary.accuracy)} detail="of all answers" />
                    <StatTile label="Average mastery" value={mastery(report.summary.average_mastery)} detail="students with answers" />
                  </div>

                  {report.courses.length > 0 && (
                    <Table
                      title="Courses"
                      headings={[['Course', 'left'], ['Students', 'right'], ['Answers', 'right'], ['Accuracy', 'right'], ['Average mastery', 'right'], ['Mastered', 'right']]}
                    >
                      {report.courses.map((course) => (
                        <tr key={course.topic_id}>
                          <td className="py-2.5 pr-4 text-white">{course.name}</td>
                          <td className={numberCell}>{course.students}</td>
                          <td className={numberCell}>{course.answered}</td>
                          <td className={numberCell}>{percent(course.accuracy)}</td>
                          <td className={numberCell}>{mastery(course.average_mastery)}</td>
                          <td className={numberCell}>{course.mastered}</td>
                        </tr>
                      ))}
                    </Table>
                  )}

                  {report.students.length === 0 ? (
                    <div className="bg-gray-900 rounded-xl border border-gray-800 p-8 text-center text-gray-300">
                      No students match these filters.
                    </div>
                  ) : (
                    <Table
                      title={`Student records (${report.summary.students})`}
                      headings={[['Student', 'left'], ['Courses', 'left'], ['Status', 'left'], ['Answers', 'right'], ['Accuracy', 'right'], ['Mastery', 'right'], ['Cards marked', 'right'], ['Materials', 'right'], ['Last active', 'right']]}
                    >
                      {report.students.map((student) => (
                        <tr key={student.user_id}>
                          <td className="py-2.5 pr-4 text-white">{student.email}</td>
                          <td className="py-2.5 pr-4 min-w-48">{student.courses.join(', ') || '—'}</td>
                          <td className="py-2.5 pr-4 whitespace-nowrap">{student.status ? STATUS_LABELS[student.status] : '—'}</td>
                          <td className={numberCell}>{student.answered}</td>
                          <td className={numberCell}>{percent(student.accuracy)}</td>
                          <td className={numberCell}>{mastery(student.mastery)}</td>
                          <td className={numberCell}>{student.cards_marked}</td>
                          <td className={numberCell}>{student.materials}</td>
                          <td className={numberCell}>{formatDay(student.last_active_at)}</td>
                        </tr>
                      ))}
                    </Table>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </main>
      <Navigation />
    </div>
  );
}
