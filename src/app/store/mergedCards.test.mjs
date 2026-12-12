import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cardGroupIds, displayTopics } from './mergedCards.ts';

const text = (value) => ({ type: 'paragraph', text: value });
const card = (groupId, extra = {}) => ({
  id: `${groupId}-p1`, group_id: groupId, topic_id: 't', title: groupId.toUpperCase(), order: 1,
  content: [text(`${groupId} original`)], source: { slide: 1 }, word_count: 10, estimated_read_seconds: 5,
  title_source: 'slide_title', part_number: 1, total_parts: 1, status: null, saved: false, enhanced: null, ...extra,
});
const topic = (cards, extra = {}) => ({ id: 't', title: 'T', order: 1, cards, ...extra });
const simplified = (groupId, extra = {}) =>
  card(groupId, {
    content: [text(`${groupId} simple`)],
    enhanced: { title: `${groupId} AI`, content: [text(`${groupId} simple`)], key_terms: [], example: null, part_number: 1, total_parts: 1 },
    ...extra,
  });

test('planned cards become one card with a section each; the rest stay as they are', () => {
  const [shown] = displayTopics([topic(['a', 'b', 'c', 'd'].map((g) => card(g)), { card_merges: { cards: [['a', 'b', 'c']], simplified_cards: [] } })], true);
  assert.equal(shown.cards.length, 2);
  const [merged, alone] = shown.cards;
  assert.deepEqual(merged.sections.map((s) => [s.group_id, s.title, s.content[0].text, s.source]), [
    ['a', 'A', 'a original', { slide: 1 }], ['b', 'B', 'b original', { slide: 1 }], ['c', 'C', 'c original', { slide: 1 }],
  ]);
  assert.deepEqual(cardGroupIds(merged), ['a', 'b', 'c']);
  assert.deepEqual(cardGroupIds(alone), ['d']);
  assert.equal(alone.sections, undefined);
});

test('simplified sections keep their own AI text, with every original (all parts and notes) for the notes sheet', () => {
  const notes = { type: 'notes', text: 'remember this' };
  const originals = [card('a', { total_parts: 2 }), card('a', { id: 'a-p2', part_number: 2, total_parts: 2, content: [text('a more'), notes] }), card('b')];
  const data = topic(originals, {
    simplified_cards: [simplified('a', { content: [text('a simple'), notes] }), simplified('b')],
    card_merges: { cards: [], simplified_cards: [['a', 'b']] },
  });
  const [merged] = displayTopics([data], true)[0].cards;
  assert.deepEqual(merged.sections.map((s) => s.title), ['a AI', 'b AI']);
  assert.deepEqual(merged.sections.map((s) => s.content.map((b) => b.text)), [['a simple'], ['b simple']]);
  assert.deepEqual(merged.sections[0].original.map((b) => b.text), ['a original', 'a more', 'remember this']);
  assert.equal(displayTopics([data], false)[0].cards.length, 3); // the original is not merged
});

test('marks of a merged card follow from its sections', () => {
  const merged = (...marks) =>
    displayTopics([topic(marks.map((m, i) => card(`g${i}`, m)), { card_merges: { cards: [marks.map((_, i) => `g${i}`)], simplified_cards: [] } })], false)[0].cards[0];
  const got = { status: 'got_it' };
  assert.equal(merged(got, got).status, 'got_it');
  assert.equal(merged(got, {}).status, null);
  assert.equal(merged(got, { status: 'confused' }).status, 'confused');
  assert.equal(merged({}, { saved: true }).saved, true);
});

test('a plan that does not fit the cards is ignored', () => {
  const cards = [card('a'), card('b'), card('c')];
  for (const plan of [[['a', 'c']], [['c', 'd']], [['x', 'y']]]) {
    assert.equal(displayTopics([topic(cards, { card_merges: { cards: plan, simplified_cards: [] } })], false)[0].cards.length, 3);
  }
  assert.equal(displayTopics([topic(cards)], false)[0].cards.length, 3);
});
