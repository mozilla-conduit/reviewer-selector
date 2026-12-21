import json
import logging
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, MutableMapping, Sized
from enum import Enum
from functools import cached_property
from typing import Any, ClassVar, Self

import regex
from pydantic import BaseModel, ConfigDict, Field, model_validator

from reviewer_selector.patch import Patch
from reviewer_selector.review import GroupReviewer, Reviewer, UserReviewer
from reviewer_selector.types import UserMap

RulesData = Mapping[str, Any]
RulesErrors = MutableMapping[str, list[str]]

logger = logging.getLogger(__name__)


class RuleContext(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    repos: set[str]
    changed_files: set[str]
    rules: Rules = Field(default_factory=lambda _: Rules({}))
    errors: list[str] = Field(default_factory=list)


class RuleConditionMode(str, Enum):
    ALL = "all"
    ANY = "any"


class Rule(BaseModel):
    id: str
    name: str = Field(default="no name")
    author: str = Field(default="no author")
    status: str = Field(default="no status")
    type: str = Field(default="no type")
    condition_mode: RuleConditionMode = RuleConditionMode.ALL
    conditions: list[RuleCondition] = Field(default_factory=list)
    actions: list[RuleAction] = Field(default_factory=list)

    def conditions_match(
        self,
        context: RuleContext,
    ) -> bool:
        """Test the conditions on the rule.

        If some conditions are unsupported, ignore them. If only unsupported conditions
        are present, consider it a failure.
        """
        op_map = {
            RuleConditionMode.ANY: any,
            RuleConditionMode.ALL: all,
        }

        # Check repos first because it's cheap.
        # Also, this prevents all-invalid-but-repo rules from matching.
        repo_matches = [
            c.matches(context)
            for c in self.conditions
            if c.type == ConditionType.REPOSITORY
        ]
        if repo_matches and not any(repo_matches):
            return False

        matches = [
            c.matches(context)
            for c in self.conditions
            if c.type != ConditionType.REPOSITORY
        ]
        if matches and all(m is None for m in matches):
            context.errors.append("No supported condition")
            return False

        try:
            return op_map[self.condition_mode](m for m in matches if m is not None)
        except KeyError:
            raise ValueError("Unknown condition_mode {condition_mode}")


class ConditionType(str, Enum):
    DIFFERENTIAL_AFFECTED_FILES = "differential-affected-files"
    DIFFERENTIAL_AUTHOR = "differential-author"
    DIFFERENTIAL_AUTHOR_PROJECTS = "differential-author-projects"
    DIFFERENTIAL_FILE_CONTENT = "differential-file-content"
    DIFFERENTIAL_IS_NEW = "differential-is-new"
    DIFFERENTIAL_PROJECT_TAGS = "differential-project-tags"
    DIFFERENTIAL_PROJECT_TAGS_ADDED = "differential-project-tags-added"
    DIFFERENTIAL_REVIEWERS = "differential-reviewers"
    DIFFERENTIAL_REVISION = "differential-revision"
    DIFFERENTIAL_REVISION_STATUS = "differential-revision-status"
    DIFFERENTIAL_TITLE = "differential-title"
    HERALD_RULE = "herald-rule"
    REPOSITORY = "repository"
    REPOSITORY_PROJECTS = "repository-projects"
    UNKNOWN = "unknown"


class ConditionOperator(str, Enum):
    CONTAINS = "contains"
    DOES_NOT_CONTAIN = "does-not-contain"
    DOES_NOT_MATCH_REGEXP = "does-not-match-regexp"
    EXISTS = "exists"
    INCLUDE_ALL_OF = "include-all-of"
    INCLUDE_ANY_OF = "include-any-of"
    INCLUDE_NONE_OF = "include-none-of"
    IS = "is"
    IS_ANY_OF = "is-any-of"
    IS_NOT_ANY_OF = "is-not-any-of"
    MATCHES = "matches"
    MATCHES_REGEXP = "matches-regexp"
    UNKNOWN = "unknown"

    def validate_value(self, to_match: Any):
        """Validate that the `to_match` value is compatible with this operator."""
        if self in self.single_valued_operators():
            if not self.is_single_value(to_match):
                raise ValueError(f"{self} expects single `value`, not {to_match}")
        elif self.is_single_value(to_match):
            raise ValueError(f"{self} expects array-like `value`, not {to_match}")

    @classmethod
    def single_valued_operators(cls) -> set[Self]:
        """Operators which don't accept lists of values."""
        return {
            cls.CONTAINS,
            cls.DOES_NOT_CONTAIN,
            cls.EXISTS,
            cls.IS,
            cls.MATCHES_REGEXP,
            cls.DOES_NOT_MATCH_REGEXP,
            # The herald crawler records a textual description of the unknown rule in
            # the value.
            cls.UNKNOWN,
        }

    def apply(self, values: Any, to_match: Any, context: RuleContext) -> bool | None:
        """Apply the operator as “`to_match` `operator` `values`”."""
        # Unconditionally lift single values into an array for list comprehension-based logic.
        if self.is_single_value(values):
            values = [values]

        if self == self.CONTAINS:
            if self.is_single_value(to_match):
                to_match = [to_match]
            return any(v in tm for v in values for tm in to_match)
        if self == self.DOES_NOT_CONTAIN:
            if self.is_single_value(to_match):
                to_match = [to_match]
            return not any(v in tm for v in values for tm in to_match)

        if self == self.EXISTS:
            return bool(values) == bool(to_match)

        # Because we lift single values to arrays,
        # equality becomes the same as inclusion.
        if self in [self.IS, self.INCLUDE_ALL_OF]:
            return all(v in to_match for v in values)
        if self in [self.IS_ANY_OF, self.INCLUDE_ANY_OF]:
            return any(v in to_match for v in values)
        if self in [self.IS_NOT_ANY_OF, self.INCLUDE_NONE_OF]:
            return not any(v in to_match for v in values)

        if self == self.MATCHES_REGEXP:
            return self.matches_regexp(values, to_match, context)
        if self == self.DOES_NOT_MATCH_REGEXP:
            matches = self.matches_regexp(values, to_match, context)
            if matches is None:
                return None
            return not matches

        logger.warning(f"Operator application not implemented for {self}")

        return None

    @classmethod
    def is_single_value(cls, value: Any):
        return isinstance(value, str) or not isinstance(value, Iterable)

    @classmethod
    def matches_regexp(
        cls, values: str, pattern: str, context: RuleContext
    ) -> bool | None:
        try:
            comp_re = regex.compile(pattern)
        except regex.error:
            error = f"Problematic pattern: {cls._safe_pattern(pattern)}"
            logger.exception(error)
            return None
        try:
            return any(comp_re.search(f, timeout=5) for f in values)
        except TimeoutError:
            logger.exception(
                f"Problematic pattern caused a timeout: {cls._safe_pattern(pattern)}"
            )
            return None

    @classmethod
    def _safe_pattern(cls, pattern: str) -> str:
        """Prepare a RegExp pattern for safe rendering in Markdown."""
        escaped_backticks = pattern.replace("`", "\\`")
        return f"`@{escaped_backticks}@`"


class RuleCondition(BaseModel):
    SUPPORTED_TYPES: ClassVar = (
        ConditionType.DIFFERENTIAL_AFFECTED_FILES,
        # We statically support this in the Reviewable,
        # so we don't want to warn about not supporting it.
        ConditionType.DIFFERENTIAL_REVISION_STATUS,
        ConditionType.REPOSITORY,
    )

    # We shim some yet-unsupported conditions to avoid being too noisy.
    SHIMMED_TYPES_FALSE: ClassVar = (
        ConditionType.DIFFERENTIAL_PROJECT_TAGS_ADDED,
        ConditionType.DIFFERENTIAL_TITLE,
        ConditionType.UNKNOWN,
    )
    SHIMMED_TYPES_TRUE: ClassVar = (
        ConditionType.DIFFERENTIAL_PROJECT_TAGS,
        ConditionType.DIFFERENTIAL_REVISION_STATUS,
    )

    SUPPORTED_OPERATORS: ClassVar = (
        ConditionOperator.CONTAINS,
        ConditionOperator.DOES_NOT_CONTAIN,
        ConditionOperator.EXISTS,
        ConditionOperator.IS_ANY_OF,
        ConditionOperator.IS_NOT_ANY_OF,
        ConditionOperator.MATCHES_REGEXP,
        ConditionOperator.DOES_NOT_MATCH_REGEXP,
        ConditionType.UNKNOWN,
    )

    type: ConditionType
    operator: ConditionOperator
    value: Any

    @model_validator(mode="after")
    def validate_single_valued_operators(self) -> Self:
        self.operator.validate_value(self.value)
        return self

    @model_validator(mode="after")
    def warn_on_unsupported_type(self) -> Self:
        if self.type not in self.SUPPORTED_TYPES:
            logger.debug(f"Unsupported (but known) type {self.type}")
        return self

    @model_validator(mode="after")
    def warn_on_unsupported_operator(self) -> Self:
        if self.operator not in self.SUPPORTED_OPERATORS:
            logger.debug(f"Unsupported (but known) operator {self.operator}")
        return self

    def matches(self, context: RuleContext) -> bool | None:
        if self.type == ConditionType.REPOSITORY:
            # If no repos are present in context, skip this condition.
            return not context.repos or self.operator.apply(
                context.repos, self.value, context
            )

        if self.type == ConditionType.HERALD_RULE:
            try:
                return all(
                    context.rules[r].conditions_match(context) for r in self.value
                )
            except KeyError as exc:
                logger.exception(f"Sub-Herald rule not found: {exc!s}")  # noqa: TRY401
                return False

        if self.type == ConditionType.DIFFERENTIAL_AFFECTED_FILES:
            return self.operator.apply(context.changed_files, self.value, context)

        if self.type in self.SHIMMED_TYPES_TRUE:
            logger.debug(f"Shimmed condition type {self.type} -> True")
            return True

        if self.type in self.SHIMMED_TYPES_FALSE:
            logger.debug(f"Shimmed condition type {self.type} -> False")
            return False

        logger.debug(f"Unsupported condition type {self.type}")
        return None


class RuleAction(BaseModel):
    type: ActionType
    reviewers: list[ActionReviewer] | None = Field(default=None)

    @model_validator(mode="after")
    def validate_reviewers(self) -> Self:
        if self.type == ActionType.ADD_REVIEWERS and self.reviewers is None:
            raise ValueError("Undefined reviewers on `add-reviewers` action")
        return self

    @model_validator(mode="after")
    def warn_on_handled_action(self) -> Self:
        if self.type != ActionType.ADD_REVIEWERS:
            logger.debug(f"Unsupported (but known) action {self.type}")
        return self


class ActionType(str, Enum):
    ADD_COMMENT = "add-comment"
    ADD_PROJECTS = "add-projects"
    ADD_REVIEWERS = "add-reviewers"
    ADD_SUBSCRIBERS = "add-subscribers"
    REMOVE_PROJECTS = "remove-projects"
    REQUIRE_SECURE_EMAIL = "require-secure-mail"
    RUN_BUILD_PLAN = "run-build-plan"
    SEND_EMAIL = "send-email"
    UNKNOWN = "unknown"


class ActionReviewer(BaseModel):
    target: str
    is_group: bool = False
    blocking: bool = False


class Rules(Sized):
    """Representation of Phabricator Herald Rules.

    This can be directly subscripted by rule-id, returning the related Rule.
    """

    errors: RulesErrors

    _raw_rules: RulesData

    def __init__(self, rules: RulesData):
        self._raw_rules = rules
        self.errors = defaultdict(list)

    def __len__(self) -> int:
        """Forward length queries to the underlying data.

        This allows an empty Rule-set to be falsey."""
        return len(self.rules)

    def __getitem__(self, subscript: str) -> Rule:
        """Forward subscription  queries to the underlying data."""
        return self.rules[subscript]

    def get(self, key: Any, default: Any = None) -> Rule:
        """Forward get queries to the underlying data."""
        return self.rules.get(key, default)

    @classmethod
    def from_file(cls, rules_file: str) -> Self:
        with open(rules_file) as f:
            return cls(json.load(f))

    @property
    def user_map(self) -> UserMap:
        return self._raw_rules.get("github_users", {})

    def collect_reviewers(
        self,
        patch: Patch,
        repos: Collection[str],
        excluded_reviewers_names: Collection[str] | None = None,
    ) -> Collection[Reviewer]:
        """Return set of Reviewers from matching rules.

        Excluded reviewers names are expected to be all lowercase, but not enforced.
        """

        changed_files = set(patch.get_changed_files())
        reviewers: dict[Reviewer, Reviewer] = {}
        excluded_reviewers_names = (
            set(excluded_reviewers_names) if excluded_reviewers_names else set()
        )

        repos = set(repos)
        if not repos:
            logger.info(
                "No repositories specified, repository filters will be ignored."
            )

        for rule in self.rules.values():
            context = RuleContext(repos=repos, changed_files=changed_files, rules=self)

            if rule.conditions_match(context):
                logger.info(f"Rule {rule.id} ({rule.name}) matches")
                rule_reviewers = self.get_rule_reviewers(rule, excluded_reviewers_names)
                added_reviewers = {r: r for r in rule_reviewers if r not in reviewers}
                updated_reviewers = [r for r in rule_reviewers if r in reviewers]
                for r in updated_reviewers:
                    reviewers[r] = reviewers[r].merge(r)
                reviewers.update(added_reviewers)
            else:
                logger.info(f"Rule {rule.id} ({rule.name}) doesn't match")

            if context.errors:
                self.errors[rule.id].extend(context.errors)

        return set(reviewers.values())

    @cached_property
    def rules(self) -> Mapping[str, Rule]:
        rules = {}
        for rule_data in self._raw_rules.get("rules", []):
            try:
                rule = Rule(**rule_data)
            except ValueError:
                logger.exception(f"Invalid rule {rule_data}")
                continue
            rules[rule.id] = rule

        return rules

    def populate_groups(self, reviewers: Iterable[Reviewer]) -> set[Reviewer]:
        """Populate members attribute of GroupReviewers based on the Rule-set."""
        # We need a dict so we can access and update existing entries.
        rdict = {r: r for r in reviewers}

        rules_groups = self._raw_rules.get("groups", {})

        updated_reviewers = {}
        for group in rdict:
            if not isinstance(group, GroupReviewer):
                continue

            if not rules_groups.get(group.name):
                logger.warning(f"Cannot resolve members of {group.name}")
                continue

            group_members = set(rules_groups.get(group.name, {}).get("members") or {})
            if not group_members:
                logger.warning(f"Empty or missing members for {group.name}")
                continue

            updated_reviewers[group] = group.mutate(
                members=group.members | group_members
            )

        rdict.update(updated_reviewers)

        return set(rdict.values())

    @classmethod
    def get_rule_reviewers(
        cls, rule: Rule, excluded_reviewers_names: set[str] | None = None
    ) -> Iterable[Reviewer]:
        """Extract reviewers from rule's add-reviewers action.

        Each entry is unique.

        Reviewer whose name is present in the excluded_reviewers set will not be
        returned.

        Excluded reviewers names are expected to be all lowercase, but not enforced.

        CAVEAT: exclusion works on name only, and ignores group status.
        """

        excluded_reviewers_names = excluded_reviewers_names or set()

        result: set[Reviewer] = set()
        for action in rule.actions:
            if action.type == ActionType.ADD_REVIEWERS:
                action_reviewers_set: set[str] = set()
                # We know action.reviewers is not None,
                # as it's enforced during validation.
                for reviewer in action.reviewers:
                    if reviewer.target in excluded_reviewers_names:
                        continue
                    is_group = reviewer.is_group
                    reviewer_class = GroupReviewer if is_group else UserReviewer
                    result.add(
                        reviewer_class(
                            name=reviewer.target,
                            blocking=reviewer.blocking,
                        )
                    )
                    action_reviewers_set.add(reviewer.target)
                logger.info(
                    f"Adding reviewers from rule {rule.id}: "
                    + (", ".join(action_reviewers_set))
                )
        return result
