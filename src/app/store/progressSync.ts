// Background sync of a student's study actions — card status/saved flags
// (PATCH /api/documents/:id/progress) and quick-check answers (.../quiz-answers).
//
// The UI always updates first (optimistic) — a student tapping "Got it" should
// never wait on the network. This queue then sends the change in the background.
// It holds the latest *absolute* value per (document, key) — one key per card
// group_id or per quiz question — not a list of toggles, so a quick Got it → undo
// → Confused coalesces into one request and resending after a failure is always safe.
//
// Deliberately free of React/zustand imports so it can be unit-tested with plain
// Node (see progressSync.test.ts).

export type SyncedCardStatus = 'got_it' | 'confused' | null;

export type SyncPayload =
  | { kind: 'card'; groupId: string; status: SyncedCardStatus; saved: boolean }
  | { kind: 'quiz'; topicId: string; questionIndex: number; selectedIndex: number };

// 'retry' = transient (network error, 5xx, 429): keep it and try again later.
// 'drop'  = permanent (401/403/404/400 — logged out, document deleted): resending
//           can never succeed, so retrying forever would just keep the warning up.
export type SendResult = 'ok' | 'retry' | 'drop';

export interface ProgressSyncOptions {
  send: (documentId: number, payload: SyncPayload) => Promise<SendResult>;
  onFailingChange: (failing: boolean) => void;
  // First failure retries quietly; only when that retry also fails is the student
  // told (onFailingChange(true)). After that, keep retrying at the last delay.
  retryDelaysMs?: number[];
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
}

interface Entry {
  documentId: number;
  payload: SyncPayload;
  version: number;
}

const DEFAULT_RETRY_DELAYS_MS = [2000, 5000, 15000];

export function createProgressSyncQueue(options: ProgressSyncOptions) {
  const retryDelays = options.retryDelaysMs ?? DEFAULT_RETRY_DELAYS_MS;
  const setTimer = options.setTimer ?? ((fn: () => void, ms: number) => setTimeout(fn, ms));
  const clearTimer = options.clearTimer ?? ((handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>));

  const entries = new Map<string, Entry>();
  let nextVersion = 1;
  let consecutiveFailures = 0;
  let failing = false;
  let retryTimer: unknown = null;
  let running: Promise<void> | null = null;

  const keyOf = (documentId: number, payload: SyncPayload) =>
    payload.kind === 'card'
      ? `${documentId}:card:${payload.groupId}`
      : `${documentId}:quiz:${payload.topicId}:${payload.questionIndex}`;

  const setFailing = (value: boolean) => {
    if (failing === value) return;
    failing = value;
    options.onFailingChange(value);
  };

  const cancelRetry = () => {
    if (retryTimer !== null) {
      clearTimer(retryTimer);
      retryTimer = null;
    }
  };

  const scheduleRetry = () => {
    cancelRetry();
    const delay = retryDelays[Math.min(consecutiveFailures - 1, retryDelays.length - 1)];
    retryTimer = setTimer(() => {
      retryTimer = null;
      void flush();
    }, delay);
  };

  // Sends entries one at a time until the queue is empty or a send fails.
  // Serial on purpose: two in-flight PATCHes for the same card could otherwise
  // land out of order and leave the server with the older value.
  const drain = async () => {
    while (entries.size > 0) {
      const [key, entry] = entries.entries().next().value as [string, Entry];
      const sentVersion = entry.version;
      let result: SendResult;
      try {
        result = await options.send(entry.documentId, entry.payload);
      } catch {
        result = 'retry';
      }

      if (result === 'retry') {
        consecutiveFailures += 1;
        if (consecutiveFailures >= 2) setFailing(true);
        scheduleRetry();
        return;
      }

      // Only forget it if the student didn't change this card again mid-request —
      // otherwise the newer value still needs sending on the next loop.
      const current = entries.get(key);
      if (current && current.version === sentVersion) entries.delete(key);
      consecutiveFailures = 0;
    }
    setFailing(false);
  };

  // Resolves once this pass stops — queue empty, or a send failed and a retry is scheduled.
  const flush = (): Promise<void> => {
    if (running) return running;
    cancelRetry();
    running = drain().finally(() => {
      running = null;
    });
    return running;
  };

  return {
    enqueue(documentId: number, payload: SyncPayload) {
      const key = keyOf(documentId, payload);
      entries.set(key, { documentId, payload: { ...payload }, version: nextVersion++ });
      // While waiting out a retry delay, don't hammer a failing server on every tap —
      // the new value is queued and goes out with the scheduled retry.
      if (retryTimer === null) void flush();
    },

    flush,

    // Unsent changes for one document, so a fresh server load (reload, polling)
    // can overlay them instead of showing stale server values.
    pendingFor(documentId: number): SyncPayload[] {
      const result: SyncPayload[] = [];
      entries.forEach((entry) => {
        if (entry.documentId === documentId) result.push({ ...entry.payload });
      });
      return result;
    },

    // Used before "Reset my progress" — a queued old "Got it" or quiz answer must
    // not arrive after the reset and quietly re-mark the card.
    discard(documentId: number) {
      Array.from(entries.keys()).forEach((key) => {
        if (entries.get(key)!.documentId === documentId) entries.delete(key);
      });
      if (entries.size === 0) {
        cancelRetry();
        consecutiveFailures = 0;
        setFailing(false);
      }
    },

    pendingCount: () => entries.size,
    isFailing: () => failing,
  };
}

export type ProgressSyncQueue = ReturnType<typeof createProgressSyncQueue>;
