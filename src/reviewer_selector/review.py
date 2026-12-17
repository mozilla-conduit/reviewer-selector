import itertools
import logging
import sys
from abc import ABCMeta, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any, Self, override

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Reviewer:
    name: str
    blocking: bool = field(default=False, hash=False, compare=False)
    is_group: bool = field(default=False, kw_only=True)

    # Metadata is a free-form dict for implementation to store additional information as
    # needed. It is not used for comparison operations.
    # It is recommended to always use `get` over indexing to handle missing cases.
    metadata: dict[str, Any] = field(
        default_factory=dict, hash=False, compare=False, kw_only=True
    )

    def __init__(self, *args, **kwargs):
        raise TypeError("Use a subclass of this metaclass")

    def __post_init__(self):
        # Normalise reviewer names to lower case.
        object.__setattr__(self, "name", self.name.lower())

    def __str__(self) -> str:
        s = ""
        if self.is_group:
            s += "#"

        s += self.name

        if self.blocking:
            s += "!"

        return s

    @staticmethod
    def flatten(*reviewers: Iterable[Reviewer]) -> set[Reviewer]:
        """Flatten a set of reviewers by merging properties of duplicates.

        * blocking reviewers are preferred
        * member sets are unioned
        * as_groups sets are unioned
        * the metadata dict is updated, preferring the other's values
        """
        reviewers_dict = {}
        for r in itertools.chain(*reviewers):
            if r not in reviewers_dict:
                reviewers_dict[r] = r
                continue

            current = reviewers_dict[r]
            reviewers_dict[r] = current.merge(r)

        return set(reviewers_dict.values())

    def merge(self, other: Reviewer) -> Reviewer:
        """Merge two reviewers together."""
        if other.name != self.name:
            raise ValueError(
                f"Name mismatch when merging reviewers {self.name}, {other.name}"
            )
        if other.is_group != self.is_group:
            raise ValueError(f"Group status mismatch for reviewer {other.name}")

        update_dict = {
            "blocking": self.blocking or other.blocking,
            "metadata": self._merge_metadata(other),
        }
        update_dict.update(self._merge_properties(other))

        return self.mutate(**update_dict)

    def _merge_metadata(self, other: Reviewer) -> dict[str, Any]:
        """Merge metadata, favouring the other's, except if None."""
        metadata = self.metadata.copy()

        metadata.update({k: v for k, v in other.metadata.items() if v is not None})

        return metadata

    def _merge_properties(self, other: Reviewer) -> dict[str, Any]:
        """Build a dict of properties to update when merging reviewers.

        It is a noop here, but should be overridden in subclasses.
        """
        return {}

    def mutate(self, **kwargs) -> Self:
        """Return a mutated Reviewer based on the current instance."""

        return replace(self, **kwargs)


@dataclass(frozen=True)
class UserReviewer(Reviewer):
    is_group: bool = field(default=False)

    as_groups: set[str] = field(
        default_factory=set, hash=False, compare=False, kw_only=True
    )

    @override
    def _merge_properties(self, other: UserReviewer) -> dict[str, Any]:
        return {"as_groups": self.as_groups | other.as_groups}


@dataclass(frozen=True)
class GroupReviewer(Reviewer):
    is_group: bool = field(default=True)

    members: set[str] = field(
        default_factory=set, hash=False, compare=False, kw_only=True
    )

    @override
    def _merge_properties(self, other: GroupReviewer) -> dict[str, Any]:
        return {"members": self.members | other.members}


@dataclass(frozen=True)
class AddReviewersStatus:
    new_reviewers_added: int
    all_new_reviewer_added: bool


class Reviewable(metaclass=ABCMeta):
    """An interface for something able to receive a list of reviewers."""

    class PermissionError(PermissionError):
        pass

    @property
    @abstractmethod
    def reviewers(self) -> Iterable[Reviewer]:
        """Get all reviewers assigned to this Reviewable."""

    def add_new_reviewers(self, reviewers: Iterable[Reviewer]) -> AddReviewersStatus:
        """Add reviewers from the list, who are not already requested."""
        current_reviewers = {r: r for r in self.reviewers}
        new_reviewers = [
            r
            for r in reviewers
            if r not in current_reviewers
            or (not current_reviewers[r].blocking and r.blocking)
        ]

        if not new_reviewers:
            logger.info("No new reviewers to add")
            return AddReviewersStatus(0, True)

        logger.info(f"Adding new reviewers: {new_reviewers} ...")
        added = self.add_reviewers(new_reviewers)

        return AddReviewersStatus(added, added == len(new_reviewers))

    @abstractmethod
    def add_reviewers(self, reviewers: Iterable[Reviewer]) -> int:
        """Set reviewers on the target.

        Returns: int

            The number of reviewers successfully added (<= len(reviewers)),
            regardless of previous status.
        """

    def ready_for_review(self) -> bool:
        """Allows to skip reviewer selection based on Reviewable-specific criteria."""
        return True

    def report_error(self, message: str, **kwargs):
        """Report errors."""
        logger.debug(f"Reporting error to Reviewable: {message}")

    def report_info(self, message: str, **kwargs):
        """Report info."""
        logger.debug(f"Reporting info to Reviewable: {message}")

    def report_success(self, message: str, **kwargs):
        """Report success."""
        logger.debug(f"Reporting success to Reviewable: {message}")

    def report_warning(self, message: str, **kwargs):
        """Report warnings."""
        logger.debug(f"Reporting warning to Reviewable: {message}")


class InMemoryReviewable(Reviewable):
    """A `Reviewable` implementation storing state in memory."""

    _reviewers: set[Reviewer] | None = None

    @property
    @override
    def reviewers(self) -> Iterable[Reviewer]:
        """Get all reviewers assigned to this Reviewable."""
        return self._reviewers or set()

    @override
    def add_reviewers(self, reviewers: Iterable[Reviewer]) -> int:
        """Set reviewers on the target."""
        reviewers = set(reviewers)
        self._reviewers = set(self.reviewers) | reviewers

        return len(reviewers)


class StdoutReviewable(InMemoryReviewable):
    """A Reviewable implementation outputting reviewers to STDOUT."""

    reviewer_separator: str
    blocking_suffix: str

    def __init__(self, reviewer_separator: str = ",", blocking_suffix: str = "!"):
        self.reviewer_separator = reviewer_separator
        self.blocking_suffix = blocking_suffix

    @override
    def add_reviewers(self, reviewers: Iterable[Reviewer]) -> int:
        """Set reviewers on the target."""
        reviewers = list(reviewers)
        print(
            self.reviewer_separator.join(
                sorted(
                    r.name + (self.blocking_suffix if r.blocking else "")
                    for r in reviewers
                )
            ),
            file=sys.stdout,
        )
        return super().add_reviewers(reviewers)


class UserResolver(metaclass=ABCMeta):
    """An interface for a transformer to apply to user names."""

    @abstractmethod
    def resolve_reviewers(self, reviewers: Iterable[Reviewer]) -> Iterable[Reviewer]:
        """Update the content of the reviewers based on arbitrary criteria."""

    def invert_reviewers(self, reviewers: Iterable[Reviewer]) -> set[Reviewer]:
        """Invert the mapping on a series of reviewer"""
        return {self.invert_one(r) for r in reviewers}

    def invert_one(self, reviewer: Reviewer) -> Reviewer:
        """Invert the mapping on a given reviewer"""
        name = self.invert_name(reviewer.name)

        return reviewer.mutate(name=name)

    @abstractmethod
    def invert_name(self, reviewer_name: str) -> str:
        """Invert the mapping on a given reviewer name."""


UserMap = Mapping[str, Mapping[str, str]]


class MappingUserResolver(UserResolver):
    """A UserResolver implementation doing group-prefixing and user-mapping.

    All usernames are normalised to lowercase.
    """

    _user_map: UserMap
    _group_prefix: str

    def __init__(
        self,
        group_prefix: str = "#",
        user_map: UserMap | None = None,
    ):
        """Initialise a MappingUserResolver.

        Parameters:

        group_prefix: str

            string to prepend to group names, defaults to

        user_map: UserMap

            mapping to rewrite username, if present

        """
        self._group_prefix = group_prefix
        self._user_map = (
            {}
            if not user_map
            else {
                k.lower(): {
                    kk: (vv.lower() if kk == "username" else vv) for kk, vv in v.items()
                }
                for k, v in user_map.items()
            }
        )

    @override
    def resolve_reviewers(self, reviewers: Iterable[Reviewer]) -> Iterable[Reviewer]:
        """Prefix groups, and convert usernames if a map was provided.

        Each entry is unique."""
        result: set[Reviewer] = set()
        for r in reviewers:
            mapped_reviewer = r
            if r.is_group:
                mapped = f"{self._group_prefix}{r.name}"
                mapped_reviewer = r.mutate(name=mapped)
                logger.debug(f"Rewrote {r.name} group to {mapped}")
            elif r.name in self._user_map:
                mapped = self._user_map[r.name]["username"]
                mapped_reviewer = r.mutate(name=mapped)
                logger.debug(f"Resolved {r.name} to {mapped}")

            result.add(mapped_reviewer)
        return result

    @override
    def invert_name(self, name: str) -> str:
        """Invert the mapping, and remove group prefix."""
        # While Reviewer names are normalised
        name = name.lower().removeprefix(self._group_prefix.lower())

        if name in self._inverted_user_map:
            return self._inverted_user_map[name]

        return name

    @cached_property
    def _inverted_user_map(self) -> dict[str, str]:
        """Invert the user map."""
        return {
            mapped["username"]: original for original, mapped in self._user_map.items()
        }
