import React from 'react';
import { FiCloudOff } from 'react-icons/fi';
import { useReelStore, BOTTOM_ACTIONS_HEIGHT, BOTTOM_ZONE_HEIGHT } from '@/app/store/useReelStore';

// Small, non-blocking: it never covers the Got it / Confused / Save buttons and
// can't be clicked, so the student keeps studying while the store retries in the
// background. It disappears by itself once a retry succeeds.
const ProgressSyncNotice: React.FC = () => {
  const failing = useReelStore((state) => state.progressSyncFailing);
  if (!failing) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed inset-x-0 z-[60] flex justify-center px-4 pointer-events-none"
      style={{ bottom: BOTTOM_ACTIONS_HEIGHT + BOTTOM_ZONE_HEIGHT + 8 }}
    >
      <div className="flex items-center gap-2 rounded-full bg-gray-900/95 border border-amber-500/40 px-3.5 py-1.5 text-xs text-amber-200 shadow-lg">
        <FiCloudOff className="w-3.5 h-3.5 shrink-0" />
        Couldn&apos;t save, we&apos;ll try again
      </div>
    </div>
  );
};

export default ProgressSyncNotice;
