/**
 * Derive a friendly first name from a user's email address.
 *
 * Users only provide an email at sign-up, so the local part is the only
 * source of a name. Local parts like "john.doe", "john_doe", "john-doe",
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
