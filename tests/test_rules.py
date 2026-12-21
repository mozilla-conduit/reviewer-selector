import itertools
import logging
from typing import Any
from unittest import mock

import pytest

from reviewer_selector.review import GroupReviewer, UserReviewer
from reviewer_selector.rules import (
    ActionReviewer,
    ActionType,
    ConditionOperator,
    ConditionType,
    Rule,
    RuleAction,
    RuleCondition,
    RuleConditionMode,
    RuleContext,
    Rules,
    RulesData,
)


def test_rule():
    rule_data = {
        "id": "H196",
        "name": "Blocked by Webdriver Reviewers #4",
        "author": "dkl_admin",
        "status": "active",
        "type": "differential-revision",
        "condition_mode": "all",
        "conditions": [
            {
                "type": "differential-affected-files",
                "operator": "matches-regexp",
                "value": "^/remote/",
            },
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["mozilla-central", "firefox-autoland"],
            },
            {
                "type": "differential-revision-status",
                "operator": "is-not-any-of",
                "value": ["Closed", "Abandoned", "Draft", "Changes Planned"],
            },
        ],
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [
                    {
                        "target": "webdriver-reviewers-rotation",
                        "blocking": True,
                        "is_group": True,
                    }
                ],
            },
            {
                "type": "add-reviewers",
                "reviewers": [
                    {
                        "target": "webdriver-reviewers",
                        "blocking": False,
                        "is_group": True,
                    }
                ],
            },
        ],
    }

    rule = Rule(**rule_data)

    assert rule.id == rule_data["id"]
    assert rule.name == rule_data["name"]
    assert rule.author == rule_data["author"]
    assert rule.status == rule_data["status"]
    assert rule.type == rule_data["type"]
    assert rule.condition_mode == RuleConditionMode.ALL

    assert len(rule.conditions) == len(rule_data["conditions"])
    assert rule.conditions[0].type == ConditionType.DIFFERENTIAL_AFFECTED_FILES
    assert rule.conditions[0].operator == ConditionOperator.MATCHES_REGEXP
    assert rule.conditions[0].value == "^/remote/"

    assert rule.conditions[1].type == ConditionType.REPOSITORY
    assert rule.conditions[1].operator == ConditionOperator.IS_ANY_OF
    assert rule.conditions[1].value == ["mozilla-central", "firefox-autoland"]

    assert len(rule.actions) == len(rule_data["actions"])
    assert rule.actions[0].type == ActionType.ADD_REVIEWERS
    assert rule.actions[0].reviewers
    assert len(rule.actions[0].reviewers) == len(rule_data["actions"][0]["reviewers"])
    assert rule.actions[0].reviewers[0] == ActionReviewer(
        target="webdriver-reviewers-rotation", is_group=True, blocking=True
    )


def test_rule_defaults():
    rule_data = {
        "id": "H196",
    }

    rule = Rule(**rule_data)

    assert rule.id == rule_data["id"]
    assert rule.name == "no name"
    assert rule.author == "no author"
    assert rule.status == "no status"
    assert rule.type == "no type"
    assert rule.condition_mode == RuleConditionMode.ALL

    assert len(rule.conditions) == 0
    assert len(rule.actions) == 0


def test_rule_action_validation():
    with pytest.raises(ValueError, match="Undefined reviewers"):
        RuleAction(type="add-reviewers")


@pytest.mark.parametrize(
    "rules_data,expected_length",
    (
        ({}, 0),
        ({"rules": []}, 0),
        (
            {
                "rules": [
                    {
                        "id": "test_no_repo_flag_always_matches",
                        "name": "test_no_repo_flag_always_matches",
                        "conditions": [
                            {
                                "type": "repository",
                                "operator": "is-any-of",
                                "value": ["firefox-autoland"],
                            }
                        ],
                    },
                    {
                        "id": "test_no_repo_flag_always_matches2",
                        "name": "test_no_repo_flag_always_matches2",
                        "conditions": [
                            {
                                "type": "repository",
                                "operator": "is-any-of",
                                "value": ["firefox-autoland"],
                            }
                        ],
                    },
                    {
                        "id": "test_no_repo_flag_always_matches_invalid",
                        "name": "test_no_repo_flag_always_matches_invalid",
                        "conditions": [
                            {
                                "type": "repository",
                                "value": ["firefox-autoland"],
                            }
                        ],
                    },
                ]
            },
            2,
        ),
    ),
)
def test_rules_length(rules_data: RulesData, expected_length):
    rules = Rules(rules_data)

    assert len(rules) == expected_length, (
        "Length of Rules doesn't match underlying data"
    )
    assert bool(rules) == (expected_length != 0), (
        "Truthyness of Rules doesn't match underlying data"
    )

    assert rules or "fallback" == (rules if expected_length > 0 else "fallback"), (
        "Falseyness of Rules falls back to or condition"
    )


def test_rules_get():
    rules_data = {
        "rules": [
            {
                "id": "test_rules_get",
                "name": "test_rules_get",
                "conditions": [
                    {
                        "type": "repository",
                        "operator": "is-any-of",
                        "value": ["firefox-autoland"],
                    }
                ],
            },
        ]
    }
    rules = Rules(rules_data)

    with pytest.raises(KeyError):
        rules["non_existent"]

    assert rules.get("non_existent") is None, (
        "Should have gotten None for non-existent rule"
    )
    assert rules.get("non_existent", "default") == "default", (
        "Should have gotten specified default for non-existent rule"
    )

    rule = rules["test_rules_get"]
    assert rule, "Should have gotten something for existing rule"
    assert isinstance(rule, Rule), "Existing rule should be a Rule"


@pytest.mark.parametrize(
    "mode, context_paths, expected_match",
    (
        ("all", (), False),
        ("all", ("/first/",), False),
        ("all", ("/second/",), False),
        ("all", ("/first/", "/second/"), True),
        ("any", (), False),
        ("any", ("/first/",), True),
        ("any", ("/second/",), True),
        ("any", ("/first/", "/second/"), True),
    ),
)
def test_rule_condition_mode(mode: str, context_paths: list[str], expected_match: bool):
    path_patterns = ["^/first/", "^/second/"]
    rule_data = {
        "id": "test_rule_condition_mode",
        "condition_mode": mode,
        "conditions": [
            {
                "type": "differential-affected-files",
                "operator": "matches-regexp",
                "value": pattern,
            }
            for pattern in path_patterns
        ],
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [
                    {
                        "target": "webdriver-reviewers-rotation",
                        "blocking": True,
                        "is_group": True,
                    }
                ],
            },
        ],
    }
    rule = Rule(**rule_data)

    context = RuleContext(repos=[], changed_files=list(context_paths))

    match = rule.conditions_match(context)
    assert match == expected_match


# ConditionOperator matching.


@pytest.mark.parametrize(
    "value, operator, expected_match",
    (
        ("firefox-autoland", ConditionOperator.IS_ANY_OF, True),
        (["firefox-autoland"], ConditionOperator.IS_ANY_OF, True),
        ("comm-central", ConditionOperator.IS_ANY_OF, False),
        (["comm-central"], ConditionOperator.IS_ANY_OF, False),
        ("firefox-autoland", ConditionOperator.IS_NOT_ANY_OF, False),
        (["firefox-autoland"], ConditionOperator.IS_NOT_ANY_OF, False),
        ("comm-central", ConditionOperator.IS_NOT_ANY_OF, True),
        (["comm-central"], ConditionOperator.IS_NOT_ANY_OF, True),
    ),
)
def test_condition_operator_apply_array_value(
    value: Any, operator: ConditionOperator, expected_match: bool
):
    context = RuleContext(repos=[], changed_files=[])
    assert (
        operator.apply(value, ["firefox-autoland", "firefox-beta"], context)
        == expected_match
    )


@pytest.mark.parametrize(
    "value, operator, expected_match",
    (
        ("test-str", ConditionOperator.CONTAINS, True),
        ("non-matching", ConditionOperator.CONTAINS, False),
        ("test-str", ConditionOperator.DOES_NOT_CONTAIN, False),
        ("non-matching", ConditionOperator.DOES_NOT_CONTAIN, True),
        ("my test-string", ConditionOperator.MATCHES_REGEXP, True),
        ("non-matching", ConditionOperator.MATCHES_REGEXP, False),
        ("my test-string", ConditionOperator.DOES_NOT_MATCH_REGEXP, False),
        ("non-matching", ConditionOperator.DOES_NOT_MATCH_REGEXP, True),
        ("test-string", ConditionOperator.IS, True),
        (["test-string", "other-string"], ConditionOperator.IS_ANY_OF, True),
        (["other-test-string", "other-string"], ConditionOperator.IS_ANY_OF, False),
        (["test-string", "other-string"], ConditionOperator.IS_NOT_ANY_OF, False),
        (["other-test-string", "other-string"], ConditionOperator.IS_NOT_ANY_OF, True),
    ),
)
def test_condition_operator_apply_single_to_match(
    value: Any, operator: ConditionOperator, expected_match: bool
):
    context = RuleContext(repos=[], changed_files=[])
    assert operator.apply(value, "test-string", context) == expected_match


@pytest.mark.parametrize(
    "value, operator, expected_match",
    (
        (["test-string", "test-string2"], ConditionOperator.INCLUDE_ALL_OF, True),
        (
            ["test-string", "test-string2", "test-string3"],
            ConditionOperator.INCLUDE_ALL_OF,
            False,
        ),
        (["test-string", "other-string"], ConditionOperator.INCLUDE_ANY_OF, True),
        (["other-string", "other-string2"], ConditionOperator.INCLUDE_ANY_OF, False),
        (["test-string", "other-string"], ConditionOperator.INCLUDE_NONE_OF, False),
        (["other-string", "other-string2"], ConditionOperator.INCLUDE_NONE_OF, True),
        # Contains should support substring matches in arrays.
        ("test-str", ConditionOperator.CONTAINS, True),
        ("non-matching", ConditionOperator.CONTAINS, False),
        ("test-str", ConditionOperator.DOES_NOT_CONTAIN, False),
        ("non-matching", ConditionOperator.DOES_NOT_CONTAIN, True),
    ),
)
def test_condition_operator_apply_list_to_match(
    value: Any, operator: ConditionOperator, expected_match: bool
):
    context = RuleContext(repos=[], changed_files=[])
    assert (
        operator.apply(value, ["test-string", "test-string2"], context)
        == expected_match
    )


def test_condition_operator_apply_exists():

    operator = ConditionOperator.EXISTS
    context = RuleContext(repos=[], changed_files=[])

    assert operator.apply(["some"], True, context), "Non-empty list should exist"
    assert not operator.apply([], True, context), "Empty list should not not exist"
    assert operator.apply([], False, context), "Empty list should not-exist"
    assert not operator.apply(["some"], False, context), (
        "Non-empty list should not not-exist"
    )


# Condition validation.test_rule_action_validation


def test_condition_validation():
    for operator in ConditionOperator.single_valued_operators():
        with pytest.raises(ValueError, match="expects single `value`"):
            RuleCondition(
                type=ConditionType.DIFFERENTIAL_AFFECTED_FILES,
                operator=operator,
                value=["a", "list"],
            )

    for operator in (
        set(RuleCondition.SUPPORTED_OPERATORS)
        - ConditionOperator.single_valued_operators()
    ):
        with pytest.raises(ValueError, match="expects array-like `value`"):
            RuleCondition(
                type=ConditionType.DIFFERENTIAL_AFFECTED_FILES,
                operator=operator,
                value="a string",
            )


@pytest.mark.parametrize(
    "cond_type,expected_return,expected_error_substring",
    tuple(
        itertools.product(
            (
                ConditionType.DIFFERENTIAL_PROJECT_TAGS_ADDED,
                ConditionType.DIFFERENTIAL_TITLE,
                ConditionType.UNKNOWN,
            ),
            (False,),
            ("-> False",),
        )
    )
    + tuple(
        itertools.product(
            (
                ConditionType.DIFFERENTIAL_PROJECT_TAGS,
                ConditionType.DIFFERENTIAL_REVISION_STATUS,
            ),
            (True,),
            ("-> True",),
        ),
    ),
)
def test_conditions_failover(
    cond_type: ConditionType,
    expected_return: bool | None,
    expected_error_substring: str,
    caplog: pytest.LogCaptureFixture,
):
    """Some condition types that don't need to be implemented have a default behaviour."""
    caplog.set_level(logging.DEBUG)

    context = RuleContext(repos=[], changed_files=[])
    assert (
        RuleCondition(
            type=cond_type, operator=ConditionOperator.CONTAINS, value=mock.Mock()
        ).matches(context)
        is expected_return
    ), "Unexpected failover condition"
    assert expected_error_substring in caplog.text


# Repo conditions matching.


def test_rule_no_conditions_match():
    rule_data = {
        "id": "test_no_repo_flag_always_matches",
        "name": "test_no_repo_flag_always_matches",
        "conditions": [],
    }
    rule = Rule(**rule_data)
    context = RuleContext(repos=[], changed_files=[])
    match = rule.conditions_match(context)
    assert match, "Empty condition should always match"
    assert not context.errors, "No error should have been reported"


def test_rule_no_repo_flag_condition_always_matches():
    rule_data = {
        "id": "test_no_repo_flag_always_matches",
        "name": "test_no_repo_flag_always_matches",
        "conditions": [
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["firefox-autoland"],
            }
        ],
    }
    rule = Rule(**rule_data)
    context = RuleContext(repos=[], changed_files=[])
    match = rule.conditions_match(context)
    assert match, "No repo information should always match"
    assert not context.errors, "No error should have been reported"


def test_rule_matching_repos_condition_matches():
    rule_data = {
        "id": "test_matching_repos",
        "name": "test_matching_repos",
        "conditions": [
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["firefox-autoland"],
            }
        ],
    }
    rule = Rule(**rule_data)
    context = RuleContext(repos=["firefox-autoland"], changed_files=[])
    match = rule.conditions_match(context)
    assert match, "Matching repos should match"
    assert not context.errors, "No error should have been reported"


def test_rule_without_repo_condition_matches():
    rule_data = {
        "id": "test_rule_without_repo_condition_matches",
        "name": "test_rule_without_repo_condition_matches",
        "conditions": [
            {
                "type": "differential-affected-files",
                "operator": "matches-regexp",
                "value": ".*",
            }
        ],
    }
    rule = Rule(**rule_data)
    context = RuleContext(repos=["firefox-autoland"], changed_files=["some-file"])
    match = rule.conditions_match(context)
    assert match, "No repo condition should match"
    assert not context.errors, "No error should have been reported"


def test_rule_non_matching_repo():
    rule_data = {
        "id": "test_non_matching_repo",
        "name": "test_non_matching_repo",
        "conditions": [
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["comm-central"],
            }
        ],
    }
    rule = Rule(**rule_data)
    context = RuleContext(repos=["firefox-autoland"], changed_files=["some-file"])
    match = rule.conditions_match(context)
    assert not match, "Repo mismatch should not match"
    assert not context.errors, "No error should have been reported"


@pytest.mark.parametrize(
    "context_repo, expected_match",
    (
        ("firefox-autoland", True),
        ("firefox-beta", True),
        ("comm-central", False),
    ),
)
def test_rule_multiple_repos(context_repo: str, expected_match: bool):
    rule_data = {
        "id": "test_multiple_repos_in_rule",
        "name": "test_multiple_repos_in_rule",
        "conditions": [
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["firefox-autoland", "firefox-beta"],
            }
        ],
    }
    rule = Rule(**rule_data)
    context = RuleContext(repos=[context_repo], changed_files=["some-file"])
    match = rule.conditions_match(context)
    assert match is expected_match, "Unexpected condition result with multiple repos"
    assert not context.errors, "No error should have been reported"


def test_rule_multiple_repos_in_flag():
    rule_data = {
        "id": "test_multiple_repos_in_flag",
        "name": "test_multiple_repos_in_flag",
        "conditions": [
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["firefox-autoland"],
            }
        ],
    }
    rule = Rule(**rule_data)
    context = RuleContext(
        repos=["firefox-beta", "firefox-autoland"], changed_files=["some-file"]
    )
    match = rule.conditions_match(context)
    assert match, "One of the multiple repos should match"
    assert not context.errors, "No error should have been reported"


@pytest.mark.parametrize(
    "repo, expected_match", (("firefox-autoland", True), ("comm-central", False))
)
def test_rules_herald_matches(repo: str, expected_match: bool):
    rules_data = {
        "rules": [
            {
                "id": "test_rules_herald_matches",
                "name": "test_multiple_repos_in_flag",
                "conditions": [
                    {
                        "type": "herald-rule",
                        "operator": "matches",
                        "value": ["test_rules_herald_matches_sub"],
                    }
                ],
            },
            {
                "id": "test_rules_herald_matches_sub",
                "name": "test_multiple_repos_in_flag",
                "conditions": [
                    {
                        "type": "repository",
                        "operator": "is-any-of",
                        "value": ["firefox-autoland"],
                    }
                ],
            },
        ]
    }
    rules = Rules(rules_data)
    context = RuleContext(
        repos=[repo],
        changed_files=["some-file"],
        rules=rules,
    )
    match = rules["test_rules_herald_matches"].conditions_match(context)
    assert match == expected_match, "Unexpected sub-herald rule result"


def test_rules_herald_missing(caplog: pytest.LogCaptureFixture):
    rules_data = {
        "rules": [
            {
                "id": "test_rules_herald_matches",
                "name": "test_multiple_repos_in_flag",
                "conditions": [
                    {
                        "type": "herald-rule",
                        "operator": "matches",
                        "value": ["test_rules_herald_matches_sub"],
                    }
                ],
            },
        ]
    }
    rules = Rules(rules_data)
    context = RuleContext(
        repos=["firefox-autoland"],
        changed_files=["some-file"],
        rules=rules,
    )
    assert rules["test_rules_herald_matches"].conditions_match(context) == False, (
        "Rule with missing sub-rule should not match"
    )
    assert "test_rules_herald_matches_sub" in caplog.text, (
        "Missing rule should be mentioned in the logs"
    )


# File condition matching.

rule_py = {
    "id": "test_matching_regex",
    "name": "test_matching_regex",
    "conditions": [
        {
            "type": "differential-affected-files",
            "operator": "matches-regexp",
            "value": r"\.py$",
        }
    ],
}

rule_h498 = {
    "id": "H498",
    "name": "Needs review from #layout-reviewers (main)",
    "author": "dkl_admin",
    "status": "active",
    "type": "differential-revision",
    "conditions": [
        {"type": "repository", "operator": "is-any-of", "value": ["firefox-autoland"]},
        {
            "type": "differential-affected-files",
            "operator": "matches-regexp",
            "value": "^/layout/(?!style/|svg/)",
        },
    ],
    "actions": [
        {
            "type": "add-reviewers",
            "reviewers": [
                {"target": "layout-reviewers", "blocking": False, "is_group": True}
            ],
        }
    ],
}


@pytest.mark.parametrize(
    "rule_data,files",
    (
        (
            rule_py,
            ["/src/main.py"],
        ),
        (
            rule_h498,
            ["/layout/printing/nsPrintJob.cpp"],
        ),
    ),
)
def test_rule_matching_regex(rule_data: dict, files: list[str]):
    rule = Rule(**rule_data)
    context = RuleContext(repos=[], changed_files=files)
    match = rule.conditions_match(context)
    assert match, f"Rule {rule.id} should have matched for {files}"
    assert not context.errors, "No error should have been reported"


@pytest.mark.parametrize(
    "rule_data,files",
    (
        (
            rule_py,
            ["/src/main.js"],
        ),
    ),
)
def test_rule_non_matching_regex(rule_data: dict, files: list[str]):
    rule = Rule(**rule_data)
    context = RuleContext(repos=[], changed_files=files)
    match = rule.conditions_match(context)
    assert not match, f"Rule {rule.id} should NOT have matched for {files}"
    assert not context.errors, "No error should have been reported"


def test_rule_erroneous_regex(caplog: pytest.LogCaptureFixture):
    bad_pattern = "/(?missing closing paren"
    rule_data = {
        "id": "H401",
        "name": "Blocked by places-reviewers",
        "author": "dkl_admin",
        "status": "active",
        "type": "differential-revision",
        "conditions": [
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["mozilla-central", "firefox-autoland"],
            },
            {
                "type": "differential-affected-files",
                "operator": "matches-regexp",
                "value": bad_pattern,
            },
        ],
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [
                    {"target": "places-reviewers", "blocking": True, "is_group": True}
                ],
            }
        ],
    }
    files = ["/whatever"]
    rule = Rule(**rule_data)

    match = rule.conditions_match(RuleContext(repos=[], changed_files=files))

    assert not match, (
        f"Rule {rule.id} should NOT have matched for {files} (without exception)"
    )
    assert bad_pattern in caplog.text, "Bad pattern not present in log"

    assert "Problematic pattern" in caplog.text, (
        "Problematic pattern exception not logged"
    )
    assert "regex._regex_core.error: unknown extension at position 8" in caplog.text, (
        "regex._regex_core.error exception not detailed"
    )


def test_rule_look_behind():
    rule_data = {
        "id": "H401",
        "name": "Blocked by places-reviewers",
        "author": "dkl_admin",
        "status": "active",
        "type": "differential-revision",
        "conditions": [
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["mozilla-central", "firefox-autoland"],
            },
            {
                "type": "differential-affected-files",
                "operator": "matches-regexp",
                "value": "/(?<!application-services/components/|mobile/android/android-components/components/browser/storage-sync/src/test/java/mozilla/components/browser/storage/sync/)([Pp]laces|browser-places\\.js$|default-bookmarks\\.html$|default-bookmarks\\.ftl$|browser/components/pagedata)",
            },
        ],
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [
                    {"target": "places-reviewers", "blocking": True, "is_group": True}
                ],
            }
        ],
    }
    rule = Rule(**rule_data)

    should_not_match = [
        "/mobile/android/android-components/components/browser/storage-sync/src/test/java/mozilla/components/browser/storage/sync/browser-places.js"
    ]
    context = RuleContext(repos=[], changed_files=should_not_match)
    match = rule.conditions_match(context)

    assert not match, f"Rule {rule.id} should NOT have matched for {should_not_match}"
    assert not context.errors, "No error should have been reported"

    should_match = ["/another/browser-places.js"]
    match = rule.conditions_match(RuleContext(repos=[], changed_files=should_match))
    assert match, f"Rule {rule.id} should have matched for {should_match}"
    assert not context.errors, "No error should have been reported"


def test_rule_any_file_matches():
    rule_data = {
        "id": "test_any_file_matches",
        "name": "test_any_file_matches",
        "conditions": [
            {
                "type": "differential-affected-files",
                "operator": "matches-regexp",
                "value": r"\.py$",
            }
        ],
    }
    rule = Rule(**rule_data)
    files = ["README.md", "src/main.py", "config.json"]
    context = RuleContext(repos=[], changed_files=files)
    match = rule.conditions_match(context)

    assert match, f"Rule {rule.id} should have matched for {files}"
    assert not context.errors, "No error should have been reported"


@pytest.mark.xfail(reason="This used to pass, but seems to be an incorrect assertion.")
def test_rule_no_affected_files_condition():
    rule_data = {
        "id": "test_no_affected_files_condition",
        "name": "test_no_affected_files_condition",
        "conditions": [
            {
                "type": "repository",
                "operator": "is-any-of",
                "value": ["firefox-autoland"],
            }
        ],
    }
    rule = Rule(**rule_data)
    files = ["anything.txt"]
    context = RuleContext(repos=[], changed_files=files)
    match = rule.conditions_match(context)

    assert not match, f"Rule {rule.id} should NOT have matched for {files}"
    assert not context.errors, "No error should have been reported"


# --- Rules.get_rule_reviewers tests ---


def test_rule_extracts_reviewers():
    rule_data = {
        "id": "test_extracts_reviewers",
        "name": "test_extracts_reviewers",
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [{"target": "jsmith", "is_group": False}],
            }
        ],
    }
    rule = Rule(**rule_data)
    reviewers = Rules.get_rule_reviewers(rule)
    assert UserReviewer("jsmith") in reviewers


def test_rule_extracts_groups():
    rule_data = {
        "id": "test_extracts_groups",
        "name": "test_extracts_groups",
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [{"target": "my-group", "is_group": True}],
            }
        ],
    }
    rule = Rule(**rule_data)
    reviewers = Rules.get_rule_reviewers(rule)
    assert GroupReviewer("my-group") in reviewers


def test_rule_extracts_blocking():
    rule_data = {
        "id": "test_extracts_blocking",
        "name": "test_extracts_blocking",
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [
                    {"target": "my-group", "is_group": True, "blocking": True}
                ],
            }
        ],
    }
    rule = Rule(**rule_data)
    reviewers = Rules.get_rule_reviewers(rule)
    assert GroupReviewer("my-group", blocking=True) in reviewers


def test_rule_multiple_reviewers():
    rule_data = {
        "id": "test_multiple_reviewers",
        "name": "test_multiple_reviewers",
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [
                    {"target": "user1", "is_group": False},
                    {"target": "group1", "is_group": True},
                ],
            }
        ],
    }
    rule = Rule(**rule_data)
    reviewers = Rules.get_rule_reviewers(rule)
    assert len(list(reviewers)) == 2


def test_rule_ignores_non_reviewer_actions():
    rule_data = {
        "id": "test_ignores_non_reviewer_actions",
        "name": "test_ignores_non_reviewer_actions",
        "actions": [
            {"type": "send-email", "target": "someone"},
            {
                "type": "add-reviewers",
                "reviewers": [{"target": "jsmith", "is_group": False}],
            },
        ],
    }
    rule = Rule(**rule_data)
    reviewers = Rules.get_rule_reviewers(rule)
    assert len(list(reviewers)) == 1


# --- Rules.collect_reviewers tests ---


def test_rule_collects_from_matching_rules(sample_rules_data: dict):
    rules = Rules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["/testing/locales/en/messages.ftl"]

    reviewers = list(rules.collect_reviewers(patch, []))

    assert GroupReviewer("fluent-reviewers") in reviewers  # H1
    assert GroupReviewer("ent:fluent-reviewers") in reviewers  # H4
    assert UserReviewer("jdoe") in reviewers  # H3
    assert GroupReviewer("test-reviewers") in reviewers  # H3


def test_rule_collects_exclude_reviewers(sample_rules_data: dict):
    rules = Rules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["/testing/locales/en/messages.ftl"]

    reviewers = list(rules.collect_reviewers(patch, [], ["jdoe", "test-reviewers"]))

    assert UserReviewer("jdoe") not in reviewers, (
        "Excluded user reviewer should not be selected"
    )
    assert GroupReviewer("test-reviewers") not in reviewers, (
        "Excluded group reviewer should not be selected"
    )


@mock.patch("reviewer_selector.rules.RuleContext")
def test_rule_collects_context_errors(
    mock_rule_context: mock.Mock, sample_rules_data: dict
):

    mock_context = mock.Mock(spec=RuleContext)
    mock_context.repos = []
    mock_context.changed_files = []
    mock_context.errors = ["some", "errors"]
    mock_rule_context.return_value = mock_context

    rules = Rules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["/testing/locales/en/messages.ftl"]

    rules.collect_reviewers(patch, [])

    assert rules.errors, "Context errors should have been reported"
    for v in rules.errors.values():
        assert v == mock_context.errors, (
            "Mock context errors should have been reported for every rule"
        )


def test_rule_respects_repo_filter(sample_rules_data: dict):
    rules = Rules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["/remote/protocol.js"]

    reviewers = list(rules.collect_reviewers(patch, ["firefox-autoland"]))

    assert UserReviewer("jsmith") in reviewers


def test_rule_collect_condition_mode_any(sample_rules_data: dict):
    rules = Rules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["locales/en/messages.ftl"]

    reviewers = list(rules.collect_reviewers(patch, []))

    assert GroupReviewer("ent:fluent-reviewers") in reviewers, "H3 should fire for ftl"

    patch.get_changed_files = lambda: ["/locales/en/messages.not-ftl-at-all"]

    reviewers = list(rules.collect_reviewers(patch, []))

    assert GroupReviewer("ent:fluent-reviewers") in reviewers, (
        "H3 should fire for not-ftl-at-all"
    )


def test_rule_excludes_non_matching_repo(sample_rules_data: dict):
    rules = Rules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["/remote/protocol.js"]

    reviewers = list(rules.collect_reviewers(patch, ["comm-central"]))

    assert UserReviewer("jsmith") not in reviewers


def test_rule_deduplicates_reviewers(sample_rules_data: dict):
    # If the same reviewer appears in multiple rules, it should only appear once.
    # If one is blocking, it's the one that should be retained.
    sample_rules_data["rules"].append(
        {
            "id": "H99",
            "name": "H99",
            "conditions": [
                {
                    "type": "differential-affected-files",
                    "operator": "matches-regexp",
                    "value": r".*$",
                }
            ],
            "actions": [
                {
                    "type": "add-reviewers",
                    "reviewers": [
                        {
                            "target": "fluent-reviewers",
                            "is_group": True,
                            "blocking": True,
                        }
                    ],
                }
            ],
        },
    )
    rules = Rules(sample_rules_data)

    patch = mock.MagicMock()
    patch.get_changed_files = lambda: [
        "/testing/test.ftl"
    ]  # matches H1 (.ftl) and H3 (testing/)

    reviewers = list(rules.collect_reviewers(patch, []))

    # Count occurrences
    fluent_reviewers = [r for r in reviewers if r.name == "fluent-reviewers"]
    assert len(fluent_reviewers) == 1, "Reviewers should be deduplicated"
    assert fluent_reviewers[0].blocking == True, (
        "Blocking reviewers should be retained when collecting reviewers"
    )


def test_rule_populate_groups(sample_rules_data: dict):
    rules = Rules(sample_rules_data)

    fluent_reviewers = GroupReviewer("fluent-reviewers")
    ent_fluent_reviewers = GroupReviewer("ent:fluent-reviewers")
    alice = UserReviewer("alice")
    bob = UserReviewer("bob")  # Test that missing reviewers are added.
    charlie = UserReviewer("charlie")
    confusingly_named_user = UserReviewer(
        "ent:fluent-reviewers"
    )  # This user should not collide with the group by the same name.
    reviewers = [
        alice,
        charlie,
        fluent_reviewers,
        ent_fluent_reviewers,
        confusingly_named_user,
    ]

    updated_reviewers = rules.populate_groups(reviewers)

    assert all(r in updated_reviewers for r in reviewers), (
        "All existing reviewers should still be present"
    )
    # Get the updated frozen dataclass from the set. There should be exactly one.
    updated_fluent_reviewers = next(
        r for r in updated_reviewers if r.name == fluent_reviewers.name
    )
    assert isinstance(updated_fluent_reviewers, GroupReviewer), (
        "Updated fluent-reviewers is not a GroupReviewer"
    )
    assert all(r in updated_fluent_reviewers.members for r in [alice.name, bob.name]), (
        "All group members should have been populated on the fluent-reviewers object"
    )
    updated_ent_fluent_reviewers = next(
        r
        for r in updated_reviewers
        if r.name == ent_fluent_reviewers.name
        if r.is_group
    )
    assert all(r in updated_ent_fluent_reviewers.members for r in [bob.name]), (
        "All group members should have been populated on the ent:fluent-reviewers object"
    )


@pytest.mark.parametrize(
    "pattern,expected",
    (
        ("alice", "`@alice@`"),
        ("eve`-- drop table bob;", "`@eve\\`-- drop table bob;@`"),
    ),
)
def test_safe_pattern(pattern: str, expected: str):
    assert ConditionOperator._safe_pattern(pattern) == expected, (
        f"Unexpected pattern after sanitisation of {pattern}"
    )
