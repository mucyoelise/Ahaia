"use client";

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { HiArrowTrendingUp, HiArrowTrendingDown, HiMinus, HiCheckCircle, HiArrowDownTray } from 'react-icons/hi2';
import Header from '../components/ui/Header';
import Navigation from '../components/ui/Navigation';
import { useAuthStore } from '../store/useAuthStore';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000';

type MasteryStatus = 'not_started' | 'learning' | 'improving' | 'mastered';

interface DayActivity {
  date: string;
  active: boolean;
  quiz_answers: number;
  quick_check_answers: number;
  cards_marked: number;
  materials_opened: number;
}

interface Score {
  answered: number;
  correct: number;
}

interface WeekAccuracy {
  quiz: Score;
  quick_checks: Score & { by_context: Record<'topic' | 'review' | 'final', Score> };
}

interface ReportTopic {
  topic_id: number;
  name: string;
  state: 'active' | 'paused' | 'completed';
  mastery: number | null;
  status: MasteryStatus;
  mastery_week_ago: number | null;
  status_week_ago: MasteryStatus;
  answers_this_week: number;
  goal_mastery: number | null;
  goal_reached: boolean;
  target_date: string | null;
}

interface ReviewCard {
  document_id: number;
  document_title: string;
  group_id: string;
  title: string;
  topic_title: string | null;
}

interface RepeatedMiss {
  source: 'quiz' | 'quick_check';
  question: string;
  topic_name: string | null;
  misses: number;
  last_answered_at: string;
}

interface Material {
  document_id: number;
  title: string;
  topic_name: string | null;
  card_count: number;
  understood_count: number;
  confused_count: number;
  saved_count: number;
  last_studied_at: string | null;
  studied_this_week: boolean;
}

interface WeeklyReport {
  period: { start_date: string; end_date: string; days: number; generated_at: string };
  activity: { days: DayActivity[]; active_days: number; current_streak: number; longest_streak: number };
  accuracy: { this_week: WeekAccuracy; previous_week: WeekAccuracy };
  topics: ReportTopic[];
  review: {
    confused_cards: ReviewCard[];
    confused_total: number;
    saved_cards: ReviewCard[];
    saved_total: number;
    repeated_misses: RepeatedMiss[];
  };
  materials: Material[];
}

const statusStyles: Record<MasteryStatus, string> = {
  learning: 'text-red-400 bg-red-500/10',
  improving: 'text-amber-400 bg-amber-500/10',
  mastered: 'text-green-400 bg-green-500/10',
  not_started: 'text-gray-400 bg-gray-800',
};

const statusLabels: Record<MasteryStatus, string> = {
  learning: 'Learning',
  improving: 'Improving',
  mastered: 'Mastered',
  not_started: 'Not started',
};

// Dates from the report are plain "YYYY-MM-DD" days in the learner's own calendar.
function parseDay(day: string) {
  const [year, month, date] = day.split('-').map(Number);
  return new Date(year, month - 1, date);
}

function formatDay(day: string, options: Intl.DateTimeFormatOptions) {
  return parseDay(day).toLocaleDateString(undefined, options);
}

function percent(score: Score) {
  return score.answered ? Math.round((score.correct / score.answered) * 100) : null;
}

function dayTotal(day: DayActivity) {
  return day.quiz_answers + day.quick_check_answers + day.cards_marked;
}

function Section({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <section className="bg-gray-900 rounded-xl border border-gray-800 p-5 sm:p-6">
      <h2 className="text-lg font-semibold text-white">{title}</h2>
      {subtitle && <p className="text-sm text-gray-400 mt-1">{subtitle}</p>}
      <div className="mt-5">{children}</div>
    </section>
  );
}

function StatTile({ label, value, detail }: { label: string; value: string; detail: React.ReactNode }) {
  return (
    <div className="bg-gray-900 rounded-xl border border-gray-800 p-4">
      <p className="text-xs uppercase tracking-wide text-gray-400">{label}</p>
      <p className="text-3xl font-bold text-white mt-1 tabular-nums">{value}</p>
      <div className="text-sm text-gray-400 mt-1">{detail}</div>
    </div>
  );
}

function Change({ now, before, unit = '%' }: { now: number | null; before: number | null; unit?: string }) {
  if (now === null || before === null) return <span>No answers last week to compare</span>;
  const diff = now - before;
  if (diff === 0) {
    return (
      <span className="inline-flex items-center gap-1">
        <HiMinus aria-hidden="true" /> Same as last week
      </span>
    );
  }
  const Icon = diff > 0 ? HiArrowTrendingUp : HiArrowTrendingDown;
  return (
    <span className={`inline-flex items-center gap-1 ${diff > 0 ? 'text-green-400' : 'text-red-400'}`}>
      <Icon aria-hidden="true" />
      {diff > 0 ? '+' : '−'}
      {Math.abs(diff)}
      {unit} vs last week
    </span>
  );
}

function ActivityChart({ days }: { days: DayActivity[] }) {
  const [hovered, setHovered] = useState<number | null>(null);
  const max = Math.max(1, ...days.map(dayTotal));
  const describe = (day: DayActivity) =>
    `${formatDay(day.date, { weekday: 'long', month: 'short', day: 'numeric' })}: ` +
    (day.active
      ? `${day.quiz_answers} quiz answers, ${day.quick_check_answers} quick checks, ${day.cards_marked} cards marked`
      : 'no activity');

  return (
    <div>
      <div className="relative h-36 flex items-end gap-[2px] border-b border-gray-800" role="img"
        aria-label="Daily activity for the last 7 days. The table below lists the same numbers.">
        {days.map((day, index) => {
          const total = dayTotal(day);
          // An active day with only "opened a material" still gets a visible stub.
          const height = total ? Math.max(6, (total / max) * 100) : day.active ? 6 : 0;
          return (
            <div
              key={day.date}
              className="relative flex-1 h-full flex items-end justify-center cursor-default"
              onMouseEnter={() => setHovered(index)}
              onMouseLeave={() => setHovered(null)}
              onFocus={() => setHovered(index)}
              onBlur={() => setHovered(null)}
              tabIndex={0}
              aria-label={describe(day)}
            >
              <div
                className={`w-full max-w-[44px] rounded-t transition-opacity ${
                  hovered !== null && hovered !== index ? 'opacity-50' : ''
                } bg-blue-500`}
                style={{ height: `${height}%` }}
              />
              {hovered === index && (
                <div className="absolute bottom-full mb-2 z-10 w-48 rounded-lg bg-surface border border-slate-700 p-3 text-xs text-slate-300 shadow-lg pointer-events-none">
                  <p className="font-semibold text-white mb-1">
                    {formatDay(day.date, { weekday: 'long', month: 'short', day: 'numeric' })}
                  </p>
                  {day.active ? (
                    <ul className="space-y-0.5 tabular-nums">
                      <li>{day.quiz_answers} quiz answers</li>
                      <li>{day.quick_check_answers} quick checks</li>
                      <li>{day.cards_marked} cards marked</li>
                      {day.materials_opened > 0 && <li>Opened a material</li>}
                    </ul>
                  ) : (
                    <p>No activity</p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div className="flex gap-[2px] mt-2">
        {days.map((day) => (
          <span key={day.date} className="flex-1 text-center text-xs text-gray-400">
            {formatDay(day.date, { weekday: 'short' })}
          </span>
        ))}
      </div>
      <details className="mt-4 text-sm">
        <summary className="cursor-pointer text-gray-400 hover:text-white">Show as a table</summary>
        <table className="w-full mt-3 text-left tabular-nums">
          <thead className="text-gray-400">
            <tr>
              <th className="py-1 font-medium">Day</th>
              <th className="py-1 font-medium text-right">Quiz</th>
              <th className="py-1 font-medium text-right">Quick checks</th>
              <th className="py-1 font-medium text-right">Cards marked</th>
            </tr>
          </thead>
          <tbody className="text-slate-300">
            {days.map((day) => (
              <tr key={day.date} className="border-t border-gray-800">
                <td className="py-1">{formatDay(day.date, { weekday: 'short', month: 'short', day: 'numeric' })}</td>
                <td className="py-1 text-right">{day.quiz_answers}</td>
                <td className="py-1 text-right">{day.quick_check_answers}</td>
                <td className="py-1 text-right">{day.cards_marked}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

function TopicRow({ topic }: { topic: ReportTopic }) {
  const now = topic.mastery === null ? null : Math.round(topic.mastery * 100);
  const before = topic.mastery_week_ago === null ? null : Math.round(topic.mastery_week_ago * 100);
  const goal = topic.goal_mastery === null ? null : Math.round(topic.goal_mastery * 100);
  return (
    <li className="py-4 border-t border-gray-800 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="font-semibold text-white">{topic.name}</h3>
          {topic.state !== 'active' && (
            <span className="text-xs text-gray-400 capitalize">({topic.state})</span>
          )}
        </div>
        <span className={`px-3 py-1 rounded-full text-xs ${statusStyles[topic.status]}`}>
          {statusLabels[topic.status]}
        </span>
      </div>
      <div className="relative h-3 bg-gray-800 rounded-full overflow-hidden mt-3">
        <div
          className={`h-full rounded-full ${
            topic.status === 'learning' ? 'bg-red-500' : topic.status === 'improving' ? 'bg-amber-400' : topic.status === 'mastered' ? 'bg-green-500' : 'bg-gray-500'
          }`}
          style={{ width: `${now ?? 0}%` }}
        />
        {goal !== null && (
          <div className="absolute top-0 bottom-0 w-0.5 bg-white" style={{ left: `${goal}%` }} title={`Goal: ${goal}%`} />
        )}
      </div>
      <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 text-sm text-gray-400 mt-2">
        <span className="tabular-nums">
          {now === null ? 'No answers yet' : `${now}% mastery`} · {topic.answers_this_week} answers this week
        </span>
        <span>
          {now !== null && before !== null ? (
            <Change now={now} before={before} unit=" pts" />
          ) : now !== null ? (
            'New this week'
          ) : null}
        </span>
      </div>
      {goal !== null && (
        <p className="text-sm mt-1 text-gray-400">
          {topic.goal_reached ? (
            <span className="inline-flex items-center gap-1 text-green-400">
              <HiCheckCircle aria-hidden="true" /> Goal of {goal}% reached
            </span>
          ) : (
            <>Goal: {goal}%{topic.target_date ? ` by ${formatDay(topic.target_date.slice(0, 10), { month: 'short', day: 'numeric' })}` : ''}</>
          )}
        </p>
      )}
    </li>
  );
}

function CardList({ cards, total, empty }: { cards: ReviewCard[]; total: number; empty: string }) {
  if (!cards.length) return <p className="text-sm text-gray-400">{empty}</p>;
  return (
    <>
      <ul className="space-y-2">
        {cards.map((card) => (
          <li key={`${card.document_id}-${card.group_id}`} className="text-sm">
            <span className="text-white">{card.title}</span>
            <span className="text-gray-400"> · {card.document_title}</span>
          </li>
        ))}
      </ul>
      {total > cards.length && <p className="text-xs text-gray-400 mt-2">and {total - cards.length} more</p>}
    </>
  );
}

export default function ReportPage() {
  const router = useRouter();
  const token = useAuthStore((state) => state.token);
  const hydrated = useAuthStore((state) => state.hydrated);
  const logout = useAuthStore((state) => state.logout);
  const [report, setReport] = useState<WeeklyReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!hydrated) return;
    if (!token) {
      router.replace('/login');
      return;
    }
    const tzOffset = new Date().getTimezoneOffset();
    fetch(`${API_URL}/me/report?tz_offset=${tzOffset}`, { headers: { Authorization: `Bearer ${token}` } })
      .then(async (response) => {
        if (response.status === 401) {
          logout();
          router.replace('/login');
          return;
        }
        if (!response.ok) throw new Error();
        setReport(await response.json());
      })
      .catch(() => setError("We couldn't load your report. Check that the backend is running, then refresh."));
  }, [hydrated, token, logout, router]);

  const thisWeek = report?.accuracy.this_week;
  const lastWeek = report?.accuracy.previous_week;
  const quizNow = thisWeek ? percent(thisWeek.quiz) : null;
  const checksNow = thisWeek ? percent(thisWeek.quick_checks) : null;
  const nothingYet =
    report &&
    report.activity.active_days === 0 &&
    report.activity.longest_streak === 0 &&
    report.materials.length === 0 &&
    report.topics.length === 0;
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  // The API needs the token in a header, so a plain <a href> can't fetch the file:
  // fetch it here, then hand the browser the bytes as a download.
  const downloadPdf = async () => {
    if (!token || !report) return;
    setDownloading(true);
    setDownloadError(null);
    try {
      const tzOffset = new Date().getTimezoneOffset();
      const response = await fetch(`${API_URL}/me/report.pdf?tz_offset=${tzOffset}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error();
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `ahaia-weekly-report-${report.period.end_date}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch {
      setDownloadError("The download didn't work. Please try again.");
    } finally {
      setDownloading(false);
    }
  };

  const nextTopic = report?.topics.find((topic) => topic.state === 'active' && topic.status !== 'mastered');

  return (
    <div className="flex flex-col min-h-screen bg-canvas pb-16">
      <Header />
      <main className="flex-1 p-4 sm:p-8">
        <div className="w-full max-w-3xl mx-auto">
          <div className="flex flex-wrap items-start justify-between gap-4 mb-2">
            <h1 className="text-3xl sm:text-4xl font-bold text-white">Weekly Learning Report</h1>
            {report && (
              <button
                type="button"
                onClick={downloadPdf}
                disabled={downloading}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-grape text-on-accent text-sm font-semibold hover:brightness-110 disabled:opacity-60 disabled:cursor-wait"
              >
                <HiArrowDownTray className="w-4 h-4" aria-hidden="true" />
                {downloading ? 'Preparing PDF...' : 'Download PDF'}
              </button>
            )}
          </div>
          {downloadError && (
            <p role="alert" className="text-sm text-red-400 mb-2">{downloadError}</p>
          )}
          <p className="text-gray-400 mb-8">
            {report
              ? `${formatDay(report.period.start_date, { month: 'long', day: 'numeric' })} – ${formatDay(report.period.end_date, { month: 'long', day: 'numeric', year: 'numeric' })}`
              : 'What you did this week, and what to study next.'}
          </p>

          {error ? (
            <div className="bg-gray-900 rounded-xl border border-gray-800 p-8 text-center text-gray-300">{error}</div>
          ) : !report ? (
            <div className="text-center text-gray-400 py-12">Loading your report...</div>
          ) : nothingYet ? (
            <div className="bg-gray-900 rounded-xl border border-gray-800 p-8 text-center">
              <p className="text-gray-300 mb-5">
                Your report fills in as you study. Upload some notes or answer a quiz to get started.
              </p>
              <div className="flex justify-center gap-3">
                <Link href="/" className="px-5 py-3 bg-grape text-on-accent rounded-lg hover:brightness-110">
                  Upload material
                </Link>
                <Link href="/quizzes" className="px-5 py-3 bg-gray-800 text-white rounded-lg hover:bg-gray-700">
                  Take a quiz
                </Link>
              </div>
            </div>
          ) : (
            <div className="space-y-6">
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <StatTile
                  label="Active days"
                  value={`${report.activity.active_days}/${report.period.days}`}
                  detail="days you studied"
                />
                <StatTile
                  label="Current streak"
                  value={`${report.activity.current_streak}`}
                  detail={`${report.activity.current_streak === 1 ? 'day' : 'days'} · best ${report.activity.longest_streak}`}
                />
                <StatTile
                  label="Quiz accuracy"
                  value={quizNow === null ? '—' : `${quizNow}%`}
                  detail={
                    quizNow === null ? 'No quiz answers this week' : (
                      <>
                        <span className="tabular-nums">{thisWeek!.quiz.correct} of {thisWeek!.quiz.answered} correct</span>
                        <br />
                        <Change now={quizNow} before={lastWeek ? percent(lastWeek.quiz) : null} />
                      </>
                    )
                  }
                />
                <StatTile
                  label="Quick checks"
                  value={checksNow === null ? '—' : `${checksNow}%`}
                  detail={
                    checksNow === null ? 'No quick checks this week' : (
                      <>
                        <span className="tabular-nums">
                          {thisWeek!.quick_checks.correct} of {thisWeek!.quick_checks.answered} correct
                        </span>
                        <br />
                        <Change now={checksNow} before={lastWeek ? percent(lastWeek.quick_checks) : null} />
                      </>
                    )
                  }
                />
              </div>

              {nextTopic && (
                <div className="rounded-xl border border-blue-500/30 bg-blue-600/10 p-4 text-sm text-slate-300">
                  <span className="font-semibold text-white">Suggested next: </span>
                  practise <span className="text-white">{nextTopic.name}</span>
                  {nextTopic.mastery === null
                    ? ", which you haven't started yet."
                    : `, your weakest active topic at ${Math.round(nextTopic.mastery * 100)}%.`}{' '}
                  <Link href="/quizzes" className="text-sky-400 hover:underline">Take a quiz</Link>
                </div>
              )}

              <Section title="Activity" subtitle="Answers and cards you marked each day. Hover or focus a bar for details.">
                <ActivityChart days={report.activity.days} />
              </Section>

              <Section title="Your topics" subtitle="Mastery now, and how it moved since last week. The white line is your goal.">
                {report.topics.length ? (
                  <ul>
                    {report.topics.map((topic) => <TopicRow key={topic.topic_id} topic={topic} />)}
                  </ul>
                ) : (
                  <p className="text-sm text-gray-400">
                    You aren&apos;t pursuing any topics yet. Add one on the{' '}
                    <Link href="/" className="text-sky-400 hover:underline">Overview</Link> page.
                  </p>
                )}
              </Section>

              <Section title="What to review" subtitle="Cards you marked and questions you keep missing.">
                <div className="grid sm:grid-cols-2 gap-6">
                  <div>
                    <h3 className="text-sm font-semibold text-white mb-2">
                      Confused cards <span className="text-gray-400 font-normal">({report.review.confused_total})</span>
                    </h3>
                    <CardList cards={report.review.confused_cards} total={report.review.confused_total}
                      empty="No cards marked Confused." />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-white mb-2">
                      Saved for revision <span className="text-gray-400 font-normal">({report.review.saved_total})</span>
                    </h3>
                    <CardList cards={report.review.saved_cards} total={report.review.saved_total}
                      empty="No cards saved for revision." />
                  </div>
                </div>
                <div className="mt-6">
                  <h3 className="text-sm font-semibold text-white mb-2">Questions you keep missing</h3>
                  {report.review.repeated_misses.length ? (
                    <ul className="space-y-2">
                      {report.review.repeated_misses.map((miss, index) => (
                        <li key={index} className="text-sm flex justify-between gap-4">
                          <span>
                            <span className="text-white">{miss.question}</span>
                            {miss.topic_name && <span className="text-gray-400"> · {miss.topic_name}</span>}
                          </span>
                          <span className="text-red-400 whitespace-nowrap tabular-nums">missed {miss.misses}×</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-sm text-gray-400">None right now. Questions you miss twice and still get wrong show up here.</p>
                  )}
                </div>
                <Link href="/library" className="inline-block mt-5 text-sm text-sky-400 hover:underline">
                  Open My Materials to review →
                </Link>
              </Section>

              <Section title="Your materials" subtitle="How far you've got through each upload.">
                {report.materials.length ? (
                  <ul className="space-y-4">
                    {report.materials.map((material) => {
                      const done = material.card_count
                        ? Math.round((material.understood_count / material.card_count) * 100)
                        : 0;
                      return (
                        <li key={material.document_id}>
                          <div className="flex flex-wrap justify-between gap-2 text-sm">
                            <span className="text-white font-medium">
                              {material.title}
                              {material.topic_name && <span className="text-gray-400 font-normal"> · {material.topic_name}</span>}
                            </span>
                            <span className="text-gray-400">
                              {material.studied_this_week ? 'Studied this week' : 'Not studied this week'}
                            </span>
                          </div>
                          <div className="h-2 bg-gray-800 rounded-full overflow-hidden mt-2">
                            <div className="h-full bg-blue-500 rounded-full" style={{ width: `${done}%` }} />
                          </div>
                          <p className="text-xs text-gray-400 mt-1 tabular-nums">
                            {material.understood_count} of {material.card_count} cards understood
                            {material.confused_count > 0 && ` · ${material.confused_count} confused`}
                            {material.saved_count > 0 && ` · ${material.saved_count} saved`}
                          </p>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className="text-sm text-gray-400">No materials uploaded yet.</p>
                )}
              </Section>

              <p className="text-xs text-gray-500">
                This report counts what you did (answers and cards you marked), not minutes, because reading time
                isn&apos;t recorded. A card you re-mark counts on the day of its latest mark.
              </p>
            </div>
          )}
        </div>
      </main>
      <Navigation />
    </div>
  );
}
