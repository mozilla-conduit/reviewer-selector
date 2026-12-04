import json
import logging
from abc import ABCMeta, abstractmethod
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sized
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Self, override

import regex

from reviewer_selector.patch import Patch
from reviewer_selector.review import GroupReviewer, Reviewer, UserReviewer
from reviewer_selector.types import User

HeraldRulesData = Mapping[str, Any]
Rule = Mapping[str, Any]
RulesErrors = Mapping[str, list[str]]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RuleReviewGroup:
    id: str
    members: set[str] = field(default_factory=set, compare=False, hash=False)

    display_name: str | None = field(default=None, compare=False, hash=False)


class Rules(metaclass=ABCMeta):
    class GroupNotFound(Exception):
        pass

    errors: RulesErrors

    def __init__(self):
        self.errors = defaultdict(list)

    @abstractmethod
    def __len__(self) -> int:
        """Return the number of rules.

        This allows an empty Rule-set to be falsey."""
    @abstractmethod
    def collect_reviewers(self, patch: Patch, repos: Iterable[str]) -> set[Reviewer]:
        """Return set of Reviewers from matching rules."""

    def populate_groups(self, reviewers: Iterable[Reviewer]) -> set[Reviewer]:
        """Populate members attribute of GroupReviewers based on the Rule-set."""
        # We need a dict so we can access and update existing entries.
        rdict = {r: r for r in reviewers}

        updated_reviewers = {}
        for group in rdict:
            if not isinstance(group, GroupReviewer):
                continue

            try:
                group_members = self.group_members(group.name)
            except Rules.GroupNotFound:
                logger.warning(f"Cannot resolve members of {group.name}")
                continue

            if not group_members:
                logger.warning(f"Empty or missing members for {group.name}")
                continue

            updated_reviewers[group] = group.mutate(
                members=group.members | group_members
            )

        rdict.update(updated_reviewers)

        return set(rdict.values())

    @abstractmethod
    def group_members(self, group_name: str) -> set[str]:
        """Get the name of members of a given group."""

    @property
    @abstractmethod
    def groups(self) -> dict[str, RuleReviewGroup]:
        """Return a list of known groups."""

    @property
    @abstractmethod
    def users(self) -> dict[str, User]:
        """Return a list of known users."""


class HeraldRules(Rules, Sized):
    """Representation of Phabricator Herald Rules."""

    _rules: HeraldRulesData

    def __init__(self, rules: HeraldRulesData):
        super().__init__()
        self._rules = rules

    def __len__(self) -> int:
        """Forward length queries to the underlying data."""

        return len(self._rules)

    @classmethod
    def from_file(cls, rules_file: str) -> Self:
        with open(rules_file) as f:
            return cls(json.load(f))

    @classmethod
    def from_json(cls, json_data: str) -> Self:
        return cls(json.loads(json_data))

    def get_rules(self) -> HeraldRulesData:
        return self._rules

    @override
    def collect_reviewers(self, patch: Patch, repos: Iterable[str]) -> set[Reviewer]:
        """Return set of Reviewers from matching rules."""

        changed_files = list(patch.get_changed_files())
        reviewers: dict[Reviewer, Reviewer] = {}

        repos = set(repos)
        if not repos:
            logger.info("No repositories specified, ignoring repository filters.")

        for rule in self._rules.get("rules", []):
            if repos and not self.rule_matches_repos(rule, repos):
                logger.debug(
                    f"Rule {rule['id']} ({rule['name']}) doesn't match repositories"
                )
                continue
            if self.rule_matches_files(rule, changed_files):
                logger.info(f"Rule {rule['id']} ({rule['name']}) matches files")
                rule_reviewers = self.get_rule_reviewers(rule)
                added_reviewers = {r: r for r in rule_reviewers if r not in reviewers}
                updated_reviewers = [r for r in rule_reviewers if r in reviewers]
                for r in updated_reviewers:
                    reviewers[r] = reviewers[r].merge(r)
                reviewers.update(added_reviewers)
        return set(reviewers.values())

    @override
    def group_members(self, group_name: str) -> set[str]:
        """Get the name of members of a given group."""
        rules_groups = self.get_rules().get("groups", {})
        if not rules_groups.get(group_name):
            raise Rules.GroupNotFound(group_name)

        rule = rules_groups.get(group_name, {})
        group_members = rule.get("members")

        return set(group_members)

    @override
    @cached_property
    def groups(self) -> dict[str, RuleReviewGroup]:
        """Return a list of known groups.1G"""
        groups = {}

        for name, data in self.get_rules().get("groups", {}).items():
            if "id" not in data:
                data["id"] = name
            if "display_name" not in data:
                data["display_name"] = data["id"]
            groups[name] = RuleReviewGroup(**data)

        return groups

    @override
    @cached_property
    def users(self) -> dict[str, User]:
        """Return a list of known users.

        XXX: This only returns users for which a GitHub mapping is known.
        """
        users = {}

        for name, data in self.get_rules().get("github_users", {}).items():
            users[name] = User(
                nick=name,
                github_name=data.get("username"),
                github_id=data.get("user_id"),
            )

        return users

    def rule_matches_repos(self, rule: Rule, repos: Iterable[str]) -> bool:
        """Check if rule passes repository filter."""
        repos_set = list(repos)
        if not repos_set:
            return True
        for cond in rule.get("conditions", []):
            if cond.get("type") == "repository":
                rule_repos = cond.get("value", [])
                return any(r in rule_repos for r in repos_set)
        return True

    def rule_matches_files(self, rule: Rule, changed_files: Iterable[str]) -> bool:
        """Check if any changed file matches rule's regex."""
        changed_files = list(changed_files)
        for cond in rule.get("conditions", []):
            if cond.get("type") == "differential-affected-files":
                pattern = cond.get("value", "")
                try:
                    comp_re = regex.compile(pattern)
                except regex.error:
                    rule_id = rule.get("id", "rule without id")
                    self.errors[rule_id].append(
                        f"Problematic pattern: {self._safe_pattern(pattern)}"
                    )
                    logger.exception(
                        f"Problematic pattern in {rule_id}: {self._safe_pattern(pattern)}"
                    )
                    continue
                try:
                    return any(comp_re.search(f, timeout=5) for f in changed_files)
                except TimeoutError:
                    logger.exception(
                        f"Problematic pattern in {rule.get('id')} caused a timeout: {self._safe_pattern(pattern)}"
                    )
                    continue
        return False

    @classmethod
    def _safe_pattern(cls, pattern: str) -> str:
        """Prepare a RegExp pattern for safe rendering in Markdown."""
        escaped_backticks = pattern.replace("`", "\\`")
        return f"`@{escaped_backticks}@`"

    def get_rule_reviewers(self, rule: Rule) -> Iterable[Reviewer]:
        """Extract reviewers from rule's add-reviewers action.

        Each entry is unique."""
        result: set[Reviewer] = set()
        for action in rule.get("actions", []):
            if action.get("type") == "add-reviewers":
                action_reviewers_set: set[str] = set()
                for reviewer in action.get("reviewers", []):
                    is_group = reviewer.get("is_group", False)
                    reviewer_class = GroupReviewer if is_group else UserReviewer
                    result.add(
                        reviewer_class(
                            name=reviewer["target"],
                            blocking=reviewer.get("blocking", False),
                        )
                    )
                    action_reviewers_set.add(reviewer["target"])
                logger.info(
                    f"Adding reviewers from rule {rule['id']}: "
                    + (", ".join(action_reviewers_set))
                )
        return result
