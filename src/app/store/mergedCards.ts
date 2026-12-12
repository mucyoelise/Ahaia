// Shows small neighbouring cards of a topic as one card with a section each. The
// server decides which (backend/chunking/merging.py) and sends lists of group ids;
// the cards themselves stay separate in the store, so marks, AI text and the reading
// position always belong to a section's own stable id.
//
// No runtime imports, so it can be unit-tested with plain Node (see
// mergedCards.test.mjs).

import type { CardContentBlock, CardStatus, EnhancedCard, StudyCard, Topic } from './useReelStore';

export interface CardSection {
  group_id: string;
  title: string;
  source: StudyCard['source'];
  // What the section shows: the simplified text, or the original.
  content: CardContentBlock[];
  // Always the original text, plus any speaker notes — for the Lecturer's notes sheet.
  original: CardContentBlock[];
  enhanced: EnhancedCard | null;
}

// Every logical card shown on this card: its sections, or just itself.
export function cardGroupIds(card: StudyCard): string[] {
  return card.sections ? card.sections.map((section) => section.group_id) : [card.group_id];
}

// Marks are set on all sections at once, but can differ when cards marked separately
// are merged later. Unclear anywhere = Confused; Got it only when all of it is.
function mergedStatus(cards: StudyCard[]): CardStatus {
  if (cards.some((card) => card.status === 'confused')) return 'confused';
  return cards.every((card) => card.status === 'got_it') ? 'got_it' : null;
}

function mergeCards(cards: StudyCard[], originals: StudyCard[]): StudyCard {
  const sections = cards.map((card): CardSection => ({
    group_id: card.group_id,
    title: card.enhanced?.title ?? card.title,
    source: card.source,
    content: (card.enhanced?.content ?? card.content).filter((block) => block.type !== 'notes'),
    original: originals.filter((original) => original.group_id === card.group_id).flatMap((original) => original.content),
    enhanced: card.enhanced ?? null,
  }));
  const wordCount = cards.reduce((sum, card) => sum + card.word_count, 0);
  return {
    ...cards[0],
    title: sections.map((section) => section.title).join(' · '),
    content: sections.flatMap((section) => [{ type: 'subheading' as const, text: section.title }, ...section.content]),
    word_count: wordCount,
    estimated_read_seconds: Math.min(60, Math.max(5, Math.round((wordCount / 200) * 60))),
    status: mergedStatus(cards),
    saved: cards.some((card) => card.saved),
    enhanced: null,
    sections,
  };
}

function applyPlan(cards: StudyCard[], originals: StudyCard[], plan: string[][] | undefined): StudyCard[] {
  const runs = new Map((plan ?? []).map((run) => [run[0], run]));
  const result: StudyCard[] = [];
  for (let i = 0; i < cards.length; ) {
    const run = runs.get(cards[i].group_id);
    const members = cards.slice(i, i + (run?.length ?? 1));
    if (run && run.every((groupId, n) => members[n]?.group_id === groupId)) {
      result.push(mergeCards(members, originals));
      i += run.length;
    } else {
      result.push(cards[i]);
      i += 1;
    }
  }
  return result;
}

// Each topic with `cards` set to the cards that are actually displayed.
export function displayTopics(topics: Topic[], simplified: boolean): Topic[] {
  return topics.map((topic) => {
    const useSimplified = simplified && !!topic.simplified_cards && topic.simplified_cards.length > 0;
    const cards = useSimplified ? topic.simplified_cards! : topic.cards;
    const plan = useSimplified ? topic.card_merges?.simplified_cards : topic.card_merges?.cards;
    return { ...topic, cards: applyPlan(cards, topic.cards, plan) };
  });
}
