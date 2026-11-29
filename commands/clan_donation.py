"""Argument parsing for clan treasury donations."""


def parse_clan_donation_args(args):
    """Return ``(amount, username)`` from `/clan donate amount @member` args.

    Accept both the full command argument list (including ``donate``) and the
    already-stripped two-argument form. Invalid or ambiguous input raises
    ``ValueError`` so callers cannot accidentally pay the wrong member.
    """
    parts = [str(part).strip() for part in (args or []) if str(part).strip()]
    if parts and parts[0].casefold() == "donate":
        parts = parts[1:]
    if len(parts) != 2:
        raise ValueError("Usage: /clan donate <amount> @member")

    numeric = [part for part in parts if part.lstrip("+").isdigit()]
    if len(numeric) != 1:
        raise ValueError("Donation amount must be a positive whole number.")
    amount = int(numeric[0])
    recipient = next(part for part in parts if part != numeric[0]).lstrip("@")
    if amount <= 0 or not recipient:
        raise ValueError("Donation amount must be a positive whole number and recipient is required.")
    return amount, recipient
