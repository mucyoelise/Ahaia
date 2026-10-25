// Run with: npm test   (node --experimental-strip-types --test ...)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createProgressSyncQueue } from './progressSync.ts';

const card = (groupId, status, saved = false) => ({ kind: 'card', groupId, status, saved });
const quiz = (topicId, questionIndex, selectedIndex) => ({ kind: 'quiz', topicId, questionIndex, selectedIndex });

// Manual timers so retry behavior is deterministic and instant.
function fakeTimers() {
  const pending = [];
  return {
    setTimer: (fn, ms) => {
      const handle = { fn, ms };
      pending.push(handle);
      return handle;
    },
    clearTimer: (handle) => {
      const index = pending.indexOf(handle);
      if (index >= 0) pending.splice(index, 1);
    },
    pending,
    async fireNext() {
      const handle = pending.shift();
      assert.ok(handle, 'expected a scheduled retry');
      handle.fn();
      await new Promise((resolve) => setImmediate(resolve));
    },
  };
}

function setup(results) {
  const timers = fakeTimers();
  const sent = [];
  const failingChanges = [];
  const queue = createProgressSyncQueue({
    send: async (documentId, payload) => {
      sent.push({ documentId, ...payload });
      const next = results.shift() ?? 'ok';
      if (next === 'throw') throw new Error('network down');
      return next;
    },
    onFailingChange: (value) => failingChanges.push(value),
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
  });
  return { queue, timers, sent, failingChanges };
}

test('a status change is sent once and leaves nothing pending', async () => {
  const { queue, sent, failingChanges } = setup([]);
  queue.enqueue(7, card('g1', 'got_it'));
  await queue.flush();
  assert.deepEqual(sent, [{ documentId: 7, kind: 'card', groupId: 'g1', status: 'got_it', saved: false }]);
  assert.equal(queue.pendingCount(), 0);
  assert.deepEqual(failingChanges, []);
});

test('first failure retries quietly; the warning only shows when the retry also fails', async () => {
  const { queue, timers, failingChanges } = setup(['throw', 'retry', 'ok']);
  queue.enqueue(7, card('g1', 'confused'));
  await queue.flush();
  assert.deepEqual(failingChanges, [], 'no warning after a single failure');
  assert.equal(timers.pending.length, 1);

  await timers.fireNext();
  assert.deepEqual(failingChanges, [true], 'warning after the quiet retry also failed');

  await timers.fireNext();
  assert.deepEqual(failingChanges, [true, false], 'warning clears once it finally saves');
  assert.equal(queue.pendingCount(), 0);
});

test('changes made while waiting to retry coalesce into the latest value', async () => {
  const { queue, timers, sent } = setup(['retry', 'ok']);
  queue.enqueue(7, card('g1', 'got_it'));
  await queue.flush();
  queue.enqueue(7, card('g1', null));
  queue.enqueue(7, card('g1', 'confused', true));
  await timers.fireNext();
  assert.equal(sent.length, 2);
  assert.deepEqual(sent[1], { documentId: 7, kind: 'card', groupId: 'g1', status: 'confused', saved: true });
});

test('a change made while its request is in flight is sent again afterwards', async () => {
  let release;
  const sent = [];
  const queue = createProgressSyncQueue({
    send: async (_doc, payload) => {
      sent.push(payload.saved);
      if (sent.length === 1) await new Promise((resolve) => (release = resolve));
      return 'ok';
    },
    onFailingChange: () => {},
  });
  queue.enqueue(1, card('g1', 'got_it', false));
  queue.enqueue(1, card('g1', 'got_it', true));
  release();
  await queue.flush();
  assert.deepEqual(sent, [false, true]);
  assert.equal(queue.pendingCount(), 0);
});

test('permanent errors (e.g. document deleted) are dropped, not retried forever', async () => {
  const { queue, timers, failingChanges } = setup(['drop']);
  queue.enqueue(7, card('g1', 'got_it'));
  await queue.flush();
  assert.equal(queue.pendingCount(), 0);
  assert.equal(timers.pending.length, 0);
  assert.deepEqual(failingChanges, []);
});

test('pendingFor exposes unsent values so a reload can overlay them', async () => {
  const { queue } = setup(['retry']);
  queue.enqueue(7, card('g1', 'confused'));
  queue.enqueue(8, card('g9', 'got_it'));
  await queue.flush();
  assert.deepEqual(queue.pendingFor(7), [card('g1', 'confused')]);
});

test("discard drops a document's unsent changes (before Reset my progress)", async () => {
  const { queue, timers, failingChanges } = setup(['retry', 'retry']);
  queue.enqueue(7, card('g1', 'got_it'));
  queue.enqueue(7, quiz('topic-1', 0, 2));
  await queue.flush();
  await timers.fireNext();
  assert.deepEqual(failingChanges, [true]);
  queue.discard(7);
  assert.equal(queue.pendingCount(), 0);
  assert.equal(timers.pending.length, 0);
  assert.deepEqual(failingChanges, [true, false]);
});

test('quiz answers share the queue: same question coalesces, different questions and cards stay separate', async () => {
  const { queue, timers, sent } = setup(['retry']);
  queue.enqueue(7, quiz('topic-1', 0, 1));
  await queue.flush(); // fails -> waiting to retry
  queue.enqueue(7, quiz('topic-1', 0, 3)); // student changed their answer
  queue.enqueue(7, quiz('topic-1', 1, 0));
  queue.enqueue(7, card('g1', 'confused')); // the Confused mark a wrong answer adds
  assert.equal(queue.pendingCount(), 3);

  await timers.fireNext();
  assert.deepEqual(sent.slice(1), [
    { documentId: 7, ...quiz('topic-1', 0, 3) },
    { documentId: 7, ...quiz('topic-1', 1, 0) },
    { documentId: 7, ...card('g1', 'confused') },
  ]);
  assert.equal(queue.pendingCount(), 0);
});
