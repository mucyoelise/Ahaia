import Link from 'next/link';
import { displayName } from '../../lib/displayName';
import type { User } from '../../store/useAuthStore';
import UserAvatar from './UserAvatar';

/** Photo and first name in the top bar; opens the profile page. */
export default function ProfileLink({ user }: { user: User }) {
  return (
    <Link
      href="/profile"
      title="Edit your profile"
      className="flex items-center gap-2 text-sm text-slate-300 hover:text-white transition-colors"
    >
      <UserAvatar user={user} />
      <span className="max-w-[120px] truncate">{displayName(user)}</span>
    </Link>
  );
}
