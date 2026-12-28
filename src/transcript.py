"""Plain-text transcript of a session: each original with its translation."""

from datetime import datetime


def format_transcript(pairs):
    """Text of (original, translation) pairs, separated by blank lines.

    A pair without a translation is written as the original alone."""
    return "\n\n".join("\n".join(part for part in pair if part) for pair in pairs) + "\n"


def default_filename(now=None):
    return (now or datetime.now()).strftime("Transcript %Y-%m-%d %H.%M.txt")
