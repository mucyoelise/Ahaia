/** Same limit as backend/profiles.py. */
export const MAX_NAME_LENGTH = 50;

/** The name shown across the app: the user's first name, or a guess from their email. */
export function displayName(user: { email: string; first_name?: string | null } | null | undefined): string {
  return user?.first_name || firstNameFromEmail(user?.email);
}

/**
 * Derive a friendly first name from a user's email address.
 *
 * Accounts made before sign-up asked for a name only have an email, so its
 * local part is the only source of one. Local parts like "john.doe", "john_doe", "john-doe",
 * "john+tag" or "john2024" are split on separators/digits and only the
 * first word is kept, capitalized: "John".
 */
export function firstNameFromEmail(email: string | null | undefined, fallback = 'Learner'): string {
  if (!email) return fallback;
  const local = email.split('@')[0] ?? '';
  const first = local.split(/[^a-zA-ZÀ-ɏ]+/).find((part) => part.length > 0);
  if (!first) return fallback;
  return first.charAt(0).toUpperCase() + first.slice(1).toLowerCase();
}
