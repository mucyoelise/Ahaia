import Image from 'next/image';
import { displayName } from '../../lib/displayName';
import type { User } from '../../store/useAuthStore';

/** The user's photo, or their initial while they have none. `size` is in pixels. */
export default function UserAvatar({ user, size = 32 }: { user: User; size?: number }) {
  const style = { width: size, height: size, fontSize: size * 0.44 };

  if (user.photo) {
    return (
      <Image
        src={user.photo}
        alt=""
        width={size}
        height={size}
        unoptimized
        style={style}
        className="rounded-full object-cover shrink-0"
      />
    );
  }
  return (
    <span
      aria-hidden="true"
      style={style}
      className="rounded-full bg-blue-600 flex items-center justify-center font-bold text-on-accent shrink-0"
    >
      {displayName(user).charAt(0).toUpperCase()}
    </span>
  );
}
