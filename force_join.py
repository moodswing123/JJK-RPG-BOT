"""Pure helpers for the Telegram force-join feature.

This module intentionally has no Telegram or database dependency so its
validation rules can be tested without a live bot or PostgreSQL connection.
"""

from urllib.parse import urlparse

FORCE_JOIN_SLOT_COUNT = 4
FORCE_JOIN_CACHE_TTL_SECONDS = 30


def parse_force_join_input(value: str) -> dict:
    """Parse ``chat | invite URL | display name`` administrator input.

    ``chat`` is a Telegram @username or a numeric chat ID. The URL and label
    are optional for public chats; a private chat must supply an invite URL
    after Telegram resolves its numeric ID.
    """
    parts = [part.strip() for part in str(value or "").split("|", 2)]
    chat_ref = parts[0] if parts else ""
    invite_url = parts[1] if len(parts) > 1 else ""
    display_name = parts[2] if len(parts) > 2 else ""

    if chat_ref.startswith("@"):
        username = chat_ref[1:]
        if not username or len(username) > 32 or not username.replace("_", "a").isalnum():
            raise ValueError("Enter a valid Telegram @username or numeric chat ID.")
    else:
        numeric_chat_id = chat_ref[1:] if chat_ref.startswith("-") else chat_ref
        if not numeric_chat_id.isdigit() or not 1 <= len(numeric_chat_id) <= 20:
            raise ValueError("Enter a Telegram @username or numeric chat ID first.")

    if invite_url:
        parsed = urlparse(invite_url)
        if parsed.scheme != "https" or parsed.hostname not in {"t.me", "www.t.me", "telegram.me", "www.telegram.me"}:
            raise ValueError("Invite links must be HTTPS links from t.me or telegram.me.")
        if not parsed.path or parsed.path == "/":
            raise ValueError("That invite link does not include a channel or invite code.")

    return {
        "chat_ref": chat_ref,
        "invite_url": invite_url,
        "display_name": " ".join(display_name.split())[:80],
    }


def public_join_url(username: str | None) -> str:
    """Build a join URL for a public channel/group username, if available."""
    clean = str(username or "").strip().lstrip("@")
    return f"https://t.me/{clean}" if clean else ""


def is_chat_member(status: str | None, is_member: bool = False) -> bool:
    """Return whether a Telegram ChatMember record represents joined access."""
    normalized = str(status or "").lower()
    return normalized in {"creator", "administrator", "member"} or (
        normalized == "restricted" and bool(is_member)
    )


def validate_slot_number(slot: int) -> int:
    """Validate and return one of the exactly four supported slot numbers."""
    value = int(slot)
    if not 1 <= value <= FORCE_JOIN_SLOT_COUNT:
        raise ValueError("Force-join slot must be between 1 and 4.")
    return value
