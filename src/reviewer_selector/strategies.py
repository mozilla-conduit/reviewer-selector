import logging
from abc import ABCMeta, abstractmethod
from collections.abc import Collection, Iterable
from random import randrange
from typing import override

from reviewer_selector.review import GroupReviewer, Reviewer, UserReviewer

logger = logging.getLogger(__name__)


class Strategy(metaclass=ABCMeta):
    """Base class for strategies transforming lists of reviewers."""

    def applicable_to_group(self, group: Reviewer):
        """Override to apply to a subset of groups."""
        return group.is_group

    @abstractmethod
    def apply(
        self,
        reviewers: Collection[Reviewer],
        existing_reviewers: Collection[Reviewer],
    ) -> set[Reviewer]:
        """Apply the strategy to the supplied reviewers.

        Params:

        reviewers: Collection[Reviewer]

            Group members should have been populated with, e.g., Rules.populate_members.

        existing_reviewers: Iterable[Reviewer]

            Previously assigned reviewers.

        Returns: set[Reviewers]
        """

    @classmethod
    def _split_groups(
        cls, reviewers: Iterable[Reviewer]
    ) -> tuple[list[UserReviewer], list[GroupReviewer]]:
        """Split individual and group reviewers into two lists.

        We use lists over sets for deterministic ordering of the elements."""
        individuals = []
        groups = []

        for rev in reviewers:
            if isinstance(rev, GroupReviewer):
                groups.append(rev)
            elif isinstance(rev, UserReviewer):
                individuals.append(rev)
            else:
                raise TypeError(f"{rev.name} is neither GroupReviewer nor UserReviewer")

        return (individuals, groups)


class RoundRobinStrategy(Strategy):
    """Strategy selecting one of the members of each group with equal probability.

    When a user is selected, the group they are standing in for is removed.

    When group members are missing of fail to resolve, the group is left as-is in the
    list.
    """

    def applicable_to_group(self, group: Reviewer):
        return super().applicable_to_group(group) and group.name.endswith("-rotation")

    @override
    def apply(
        self,
        reviewers: Collection[Reviewer],
        existing_reviewers: Iterable[Reviewer],
    ) -> set[Reviewer]:
        existing_user_reviewers = [
            ur.name for ur in existing_reviewers if not ur.is_group
        ]

        individuals, groups = self._split_groups(reviewers)

        new_reviewers = []

        for grp in groups:
            if not self.applicable_to_group(grp):
                logger.debug(
                    f"{self.__class__.__name__}: Group {grp.name} is not applicable, keeping as is"
                )
                new_reviewers.append(grp)
                continue

            if not grp.members:
                logger.warning(
                    f"{self.__class__.__name__}: Group {grp.name} has no members, leaving as is"
                )
                new_reviewers.append(grp)
                continue

            if already_assigned := [
                rev
                for rev in grp.members
                if rev in existing_user_reviewers or rev in new_reviewers
            ]:
                logger.info(
                    f"{self.__class__.__name__}: member(s) {already_assigned} of group {grp.name} are already assigned, not selecting more ..."
                )
                revs = [
                    UserReviewer(rev, blocking=grp.blocking, as_groups={grp.name})
                    for rev in already_assigned
                ]
                new_reviewers.extend(revs)
                continue

            rnd = randrange(0, len(grp.members))

            rev_name = list(grp.members)[rnd]

            logger.debug(
                f"{self.__class__.__name__}: Selected {rev_name} for group {grp.name}."
            )

            rev = UserReviewer(rev_name, blocking=grp.blocking, as_groups={grp.name})
            new_reviewers.append(rev)

        return Reviewer.flatten(individuals, new_reviewers)
