"""Shared data types."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class User:
    """Basic information about a user."""

    # Nick is expected to match the phabricator name.
    nick: str

    bmo_id: int | None = field(default=None, compare=False, hash=False)

    github_name: str | None = field(default=None, compare=False, hash=False)
    github_id: int | None = field(default=None, compare=False, hash=False)
