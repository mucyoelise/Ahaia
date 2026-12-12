import React, { useState } from 'react';
import { FaRegStickyNote } from 'react-icons/fa';
import { FiBookOpen, FiInfo, FiList, FiStar, FiTarget, FiThumbsDown, FiThumbsUp, FiZap } from 'react-icons/fi';
import type { CardContentBlock, EnhancedCard } from '@/app/store/useReelStore';

// Common template labels get a small matching icon — purely decorative, falls back
// to a plain accent dot for anything not in this list.
const LABEL_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  definition: FiBookOpen,
  goal: FiTarget,
  example: FiZap,
  'key idea': FiStar,
  note: FiInfo,
  summary: FiList,
  advantages: FiThumbsUp,
  disadvantages: FiThumbsDown,
};

function labelIcon(text: string) {
  const key = text.replace(/:\s*$/, '').trim().toLowerCase();
  return LABEL_ICONS[key];
}

export function NotesButton({ shrink, onOpen }: { shrink: boolean; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onOpen();
      }}
      className={`flex items-center gap-2 rounded-xl border border-white/10 bg-white/5 hover:bg-white/10 transition-colors px-3.5 py-2.5 text-white/70 hover:text-white/90 ${
        shrink ? 'text-xs' : 'text-sm'
      }`}
    >
      <FaRegStickyNote className="w-3.5 h-3.5 shrink-0" />
      <span className="font-semibold">Lecturer&apos;s notes</span>
    </button>
  );
}

// 'sm' is the card after it had to shrink to fit; 'sheet' is the bottom sheet.
const TEXT_SIZE = { md: 'text-base md:text-xl', sm: 'text-sm md:text-lg', sheet: 'text-sm' };

interface CardBlocksProps {
  blocks: CardContentBlock[];
  size: keyof typeof TEXT_SIZE;
  onOpenNotes: () => void;
}

// A card's content blocks: paragraphs, bullets, labels, tables and the notes button.
export function CardBlocks({ blocks, size, onOpenNotes }: CardBlocksProps) {
  const small = size !== 'md';
  return (
    <div className="space-y-2.5 text-left">
      {blocks.map((block, idx) => {
        if (block.type === 'notes') return <NotesButton key={idx} shrink={small} onOpen={onOpenNotes} />;

        if (block.type === 'table' && block.rows) {
          return (
            <div key={idx} className="overflow-x-auto rounded-lg border border-white/10">
              <table className={`w-full text-white/85 ${small ? 'text-xs' : 'text-sm'}`}>
                <tbody>
                  {block.rows.map((row, rowIdx) => (
                    <tr key={rowIdx} className={rowIdx === 0 ? 'bg-white/10 font-semibold' : 'odd:bg-white/[0.03]'}>
                      {row.map((cell, cellIdx) => (
                        <td key={cellIdx} className="px-3 py-2 border-b border-white/5 [overflow-wrap:anywhere]">
                          {cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }

        if (block.type === 'subheading') {
          const Icon = labelIcon(block.text || '');
          return (
            <p
              key={idx}
              className={`flex items-center gap-1.5 font-bold uppercase tracking-wide text-sky-300 pt-1 ${
                small ? 'text-[10px]' : 'text-xs'
              }`}
            >
              {Icon ? <Icon className="w-3.5 h-3.5 shrink-0" /> : <span className="w-1.5 h-1.5 rounded-full bg-sky-400 shrink-0" />}
              <span className="[overflow-wrap:anywhere]">{block.text}</span>
            </p>
          );
        }

        if (block.type === 'list_item') {
          return (
            <p
              key={idx}
              style={{ marginLeft: `${(block.level || 0) * 1.1}rem` }}
              className={`text-white/90 leading-relaxed [overflow-wrap:anywhere] flex gap-2 ${TEXT_SIZE[size]}`}
            >
              <span className="text-white/40 shrink-0">•</span>
              <span>{block.text}</span>
            </p>
          );
        }

        return (
          <p key={idx} className={`text-white/90 leading-relaxed [overflow-wrap:anywhere] ${TEXT_SIZE[size]}`}>
            {block.text}
          </p>
        );
      })}
    </div>
  );
}

// Key terms (tap for the definition) and the example under a simplified text.
export function SimplifiedExtras({ enhanced }: { enhanced: EnhancedCard }) {
  const [activeTermIndex, setActiveTermIndex] = useState<number | null>(null);
  const activeTerm = activeTermIndex === null ? undefined : enhanced.key_terms[activeTermIndex];
  return (
    <>
      {enhanced.key_terms.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mt-3">
          {enhanced.key_terms.map((term, idx) => (
            <button
              key={idx}
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setActiveTermIndex(activeTermIndex === idx ? null : idx);
              }}
              className="text-xs font-medium px-2.5 py-1 rounded-full bg-violet-500/15 border border-violet-500/30 text-violet-200 hover:bg-violet-500/25 transition-colors"
            >
              {term.term}
            </button>
          ))}
        </div>
      )}
      {activeTerm && (
        <p className="mt-2 text-xs text-violet-200/90 bg-violet-500/10 border border-violet-500/20 rounded-lg px-3 py-2 [overflow-wrap:anywhere]">
          <strong>{activeTerm.term}:</strong> {activeTerm.definition}
        </p>
      )}
      {enhanced.example && (
        <div className="mt-3 rounded-xl border border-emerald-500/20 bg-emerald-500/10 px-3.5 py-2.5">
          <p className="text-[10px] font-bold uppercase tracking-wide text-emerald-300 mb-1">Example</p>
          <p className="text-sm text-emerald-100/90 [overflow-wrap:anywhere]">{enhanced.example}</p>
        </div>
      )}
    </>
  );
}
