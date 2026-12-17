import email
import logging
import re
import sys
from abc import ABCMeta, abstractmethod
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from functools import cached_property
from typing import override

import rs_parsepatch

from reviewer_selector.review import GroupReviewer, Reviewer, UserReviewer

logger = logging.getLogger(__name__)

# Allow Phabricator usernames.
# In addition, allow `:` to allow GitHub ent:-prefix enterprise teams.
USERNAME = r"[a-zA-Z0-9\-\_.]*[a-zA-Z0-9\-\_:]+"
GROUP_MARKER = r"#"
BLOCKING_MARKER = r"!"
REVIEWER = GROUP_MARKER + r"?" + USERNAME + BLOCKING_MARKER + r"?"
SEPARATOR = r"[;,\/\\]\s*"
REVIEWERS_TAG = r"\Wr[=?](?P<reviewers>((" + SEPARATOR + ")?" + REVIEWER + ")+)"


@dataclass
class Patch:
    """Wrapper around patch or diff data, with optional patch metadata header."""

    patch: str
    subject: str = field(default="")
    # authors: list[str] =

    @cached_property
    def parsed_diffs(self):
        return rs_parsepatch.get_diffs(self.patch)

    def get_changed_files(self) -> Iterable[str]:
        """Get the list of modified file patchs.

        All filenames will get a leading '/' prepended, to mark the root of the tree.
        """
        filenames = ["/" + d["filename"] for d in self.parsed_diffs]

        logger.info(f"Considering filenames: {', '.join(filenames)} ...")

        return filenames

    def get_subject_reviewers(self) -> Iterable[Reviewer]:
        """Parse the patch subject, looking for r[?=] patterns."""
        subject_reviewers = self.parse_subject_reviewers(self.subject)

        reviewers = set()
        for r in subject_reviewers:
            is_blocking = BLOCKING_MARKER in r
            name = r.removeprefix(GROUP_MARKER).removesuffix(BLOCKING_MARKER)
            if GROUP_MARKER in r:
                reviewers.add(GroupReviewer(name=name, blocking=is_blocking))
            else:
                reviewers.add(UserReviewer(name=name, blocking=is_blocking))

        if not subject_reviewers:
            logger.debug("No reviewers requested in commit message")
            return reviewers

        logger.info(f"Reviewers from commit message: {', '.join(subject_reviewers)}")

        return reviewers

    @staticmethod
    def parse_subject_reviewers(subject: str) -> Iterable[str]:
        matches = re.search(REVIEWERS_TAG, subject)
        if not matches:
            return []
        return re.split(SEPARATOR, matches.group("reviewers"))


class PatchSource(metaclass=ABCMeta):
    """An interface for something able to produce Patch data."""

    @property
    @abstractmethod
    def patch(self) -> str:
        """Return a patch from this source."""

    @property
    @abstractmethod
    def authors(self) -> Collection[str]:
        """Return author(s) of this patch."""

    @property
    @abstractmethod
    def subject(self) -> str:
        """Return a subject line for this patch."""


class StdinPatchSource(PatchSource):
    """A PatchSource implementation reading a diff or patch from STDIN.

    The patch is only read once, on the first request to the object's methods.
    """

    @cached_property
    @override
    def patch(self) -> str:
        return sys.stdin.read()

    @cached_property
    @override
    def authors(self) -> str:
        """Return the author from the first `From` line from a patch.

        Try to extract a username from the email address,
        otherwise return the full string.
        """
        email_re = re.compile(r"(?P<user>[^<@>]+)@.*")
        frm = self._patch_email["from"]
        if m := email_re.search(frm):
            return [m["user"]]

        if frm:
            return [frm]

        return ["unknown author"]

    @cached_property
    @override
    def subject(self) -> str:
        """Return the first `Subject` line from a patch."""
        if s := self._patch_email["subject"]:
            return s

        return ""

    @cached_property
    def _patch_email(self) -> email.message.Message:
        patch_email = email.message_from_string(self.patch, policy=email.policy.default)
        return patch_email
