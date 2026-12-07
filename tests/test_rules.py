import json
from unittest import mock

import pytest

from reviewer_selector.review import GroupReviewer, UserReviewer
from reviewer_selector.rules import (
    HeraldRules,
    HeraldRulesData,
    MotsRules,
    RuleReviewGroup,
)
from reviewer_selector.types import User


def test_rules_from_json(sample_rules_data):
    rules_json = json.dumps(sample_rules_data)
    rules = HeraldRules.from_json(rules_json)

    assert rules.get_rules(), "Should have a non-empty rule-set"
    assert rules.get_rules().get("rules"), "Should have non-empty rules"
    assert "test-reviewers" in rules.groups, "Should have a test_reviewers group"
    assert "jdoe" in rules.users, "Should have a jdoe user"


@pytest.mark.parametrize(
    "rules",
    (
        ({}),
        (
            {
                "rules": {
                    "id": "test_no_repo_flag_always_matches",
                    "name": "test_no_repo_flag_always_matches",
                    "conditions": [
                        {"type": "repository", "value": ["firefox-autoland"]}
                    ],
                }
            }
        ),
    ),
)
def test_rules_length(rules: HeraldRulesData):
    assert len(HeraldRules(rules)) == len(rules), (
        "Length of Rules doesn't match underlying data"
    )
    assert bool(HeraldRules(rules)) == bool(rules), (
        "Truthyness of Rules doesn't match underlying data"
    )


# --- Rules.rule_matches_repos tests ---


def test_rule_herald_no_repo_flag_always_matches():
    rule = {
        "id": "test_no_repo_flag_always_matches",
        "name": "test_no_repo_flag_always_matches",
        "conditions": [{"type": "repository", "value": ["firefox-autoland"]}],
    }
    rules = HeraldRules({"rules": [rule]})
    assert rules.rule_matches_repos(rule, []) is True


def test_rule_herald_without_repo_condition_matches():
    rule = {
        "id": "test_rule_herald_without_repo_condition_matches",
        "name": "test_rule_herald_without_repo_condition_matches",
        "conditions": [{"type": "differential-affected-files", "value": ".*"}],
    }
    rules = HeraldRules({"rules": [rule]})
    assert rules.rule_matches_repos(rule, ["firefox-autoland"]) is True


def test_rule_herald_matching_repos():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})
    assert rules.rule_matches_repos(rule, ["firefox-autoland"]) is True


def test_rule_herald_non_matching_repo():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})
    assert rules.rule_matches_repos(rule, ["firefox-autoland"]) is False


def test_rule_herald_multiple_repos():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})
    assert rules.rule_matches_repos(rule, ["firefox-beta"]) is True


def test_rule_herald_multiple_repos_in_flag():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})
    assert rules.rule_matches_repos(rule, ["firefox-beta", "firefox-autoland"]) is True


# --- Rules.rule_matches_files tests ---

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
            "type": "differential-revision-status",
            "operator": "is-not-any-of",
            "value": ["Closed", "Abandoned", "Draft", "Changes Planned"],
        },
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
    "rule,files",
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
def test_rule_herald_matching_regex(rule: dict, files: list[str]):
    rules = HeraldRules({"rules": [rule]})
    assert rules.rule_matches_files(rule, files), (
        f"Rule {rule['id']} should have matched for {files}"
    )


@pytest.mark.parametrize(
    "rule,files",
    (
        (
            rule_py,
            ["/src/main.js"],
        ),
    ),
)
def test_rule_herald_non_matching_regex(rule: dict, files: list[str]):
    rules = HeraldRules({"rules": [rule]})
    assert not rules.rule_matches_files(rule, files), (
        f"Rule {rule['id']} should NOT have matched for {files}"
    )


def test_rule_herald_erroneous_regex(caplog: pytest.LogCaptureFixture):
    bad_pattern = "/(?missing closing paren"
    rule_id = "H401"
    rule = {
        "id": rule_id,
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
    rules = HeraldRules({"rules": [rule]})

    files = ["/whatever"]
    assert not rules.rule_matches_files(rule, files), (
        f"Rule {rule['id']} should NOT have matched for {files} (without exception)"
    )
    assert "Problematic pattern in H401" in caplog.text, (
        "Problematic pattern exception not logged"
    )
    assert "regex._regex_core.error: unknown extension at position 8" in caplog.text, (
        "regex._regex_core.error exception not detailed"
    )

    assert rule_id in rules.errors, "The error was not reported for the ruleset"
    assert bad_pattern in rules.errors[rule_id][0], "Bad pattern not present in errors"


def test_rule_herald_look_behind():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})

    should_not_match = [
        "/mobile/android/android-components/components/browser/storage-sync/src/test/java/mozilla/components/browser/storage/sync/browser-places.js"
    ]
    assert not rules.rule_matches_files(rule, should_not_match), (
        f"Rule {rule['id']} should not have matched for {should_not_match}"
    )

    should_match = ["/another/browser-places.js"]
    assert rules.rule_matches_files(rule, should_match), (
        f"Rule {rule['id']} should have matched for {should_match}"
    )


def test_rule_herald_any_file_matches():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})

    assert (
        rules.rule_matches_files(rule, ["README.md", "src/main.py", "config.json"])
        is True
    )


def test_rule_herald_no_affected_files_condition():
    rule = {
        "id": "test_no_affected_files_condition",
        "name": "test_no_affected_files_condition",
        "conditions": [{"type": "repository", "value": ["firefox-autoland"]}],
    }
    rules = HeraldRules({"rules": [rule]})
    assert rules.rule_matches_files(rule, ["anything.txt"]) is False


# --- Rules.get_rule_reviewers tests ---


def test_rule_herald_extracts_reviewers():
    rule = {
        "id": "test_extracts_reviewers",
        "name": "test_extracts_reviewers",
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [{"target": "jsmith", "is_group": False}],
            }
        ],
    }
    rules = HeraldRules({"rules": [rule]})
    reviewers = rules.get_rule_reviewers(rule)
    assert UserReviewer("jsmith") in reviewers


def test_rule_herald_extracts_groups():
    rule = {
        "id": "test_extracts_groups",
        "name": "test_extracts_groups",
        "actions": [
            {
                "type": "add-reviewers",
                "reviewers": [{"target": "my-group", "is_group": True}],
            }
        ],
    }
    rules = HeraldRules({"rules": [rule]})
    reviewers = rules.get_rule_reviewers(rule)
    assert GroupReviewer("my-group") in reviewers


def test_rule_herald_extracts_blocking():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})
    reviewers = rules.get_rule_reviewers(rule)
    assert GroupReviewer("my-group", blocking=True) in reviewers


def test_rule_herald_multiple_reviewers():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})
    reviewers = rules.get_rule_reviewers(rule)
    assert len(list(reviewers)) == 2


def test_rule_herald_ignores_non_reviewer_actions():
    rule = {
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
    rules = HeraldRules({"rules": [rule]})
    reviewers = rules.get_rule_reviewers(rule)
    assert len(list(reviewers)) == 1


# --- Rules.collect_reviewers tests ---


def test_rule_herald_collects_from_matching_rules(sample_rules_data: dict):
    rules = HeraldRules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["/testing/locales/en/messages.ftl"]

    reviewers = list(rules.collect_reviewers(patch, []))

    assert GroupReviewer("fluent-reviewers") in reviewers  # H1
    assert GroupReviewer("ent:fluent-reviewers") in reviewers  # H4
    assert GroupReviewer("test-reviewers") in reviewers  # H3
    assert UserReviewer("jdoe") in reviewers  # H3


def test_rule_herald_respects_repo_filter(sample_rules_data: dict):
    rules = HeraldRules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["/remote/protocol.js"]

    reviewers = list(rules.collect_reviewers(patch, ["firefox-autoland"]))

    assert UserReviewer("jsmith") in reviewers


def test_rule_herald_excludes_non_matching_repo(sample_rules_data: dict):
    rules = HeraldRules(sample_rules_data)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["/remote/protocol.js"]

    reviewers = list(rules.collect_reviewers(patch, ["comm-central"]))

    assert UserReviewer("jsmith") not in reviewers


def test_rule_herald_deduplicates_reviewers(sample_rules_data: dict):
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
    rules = HeraldRules(sample_rules_data)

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


def test_rule_herald_populate_groups(sample_rules_data: dict):
    rules = HeraldRules(sample_rules_data)

    fluent_reviewers = GroupReviewer("fluent-reviewers")
    ent_fluent_reviewers = GroupReviewer("ent:fluent-reviewers")
    alice = UserReviewer("alice")
    bob = UserReviewer("bob")  # Test that missing reviewers are added.
    charlie = UserReviewer("charlie")
    confusingly_named_user = UserReviewer(
        "ent:fluent-reviewers"
    )  # This user should not collide with the group by the same name.
    missing_group = GroupReviewer("missing-group")
    reviewers = [
        alice,
        charlie,
        fluent_reviewers,
        ent_fluent_reviewers,
        confusingly_named_user,
        missing_group,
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
    assert missing_group in updated_reviewers, (
        "A review group missing from mots rules should be left as is"
    )


def test_rule_herald_groups(sample_rules_data):
    rules = HeraldRules(sample_rules_data)

    rule_groups = rules.groups

    for name in sample_rules_data["groups"]:
        assert name in rule_groups, f"Missing groups {name}"

    assert rule_groups["fluent-reviewers"] == RuleReviewGroup(
        id="fluent-reviewers", display_name="Fluent reviewers", members=["alice", "bob"]
    )
    assert rule_groups["test-reviewers"] == RuleReviewGroup(
        id="test-reviewers", display_name="test-reviewers", members=["charlie"]
    )
    assert rule_groups["ent:fluent-reviewers"] == RuleReviewGroup(
        id="enterprise-team", display_name="enterprise-team", members=["bob"]
    )


def test_rule_herald_users(sample_rules_data):
    rules = HeraldRules(sample_rules_data)

    rule_users = rules.users

    for name in sample_rules_data["github_users"]:
        assert name in rule_users, f"Missing user {name}"

    assert (
        User(nick="alice", github_name="alice-gh", github_id=None)
        in rule_users.values()
    )


@pytest.mark.parametrize(
    "pattern,expected",
    (
        ("alice", "`@alice@`"),
        ("eve`-- drop table bob;", "`@eve\\`-- drop table bob;@`"),
    ),
)
def test_safe_pattern(pattern: str, expected: str):
    assert HeraldRules._safe_pattern(pattern) == expected, (
        f"Unexpected pattern after sanitisation of {pattern}"
    )


def test_rules_mots(sample_mots_yaml: str):
    mots_rules = MotsRules.from_yaml(sample_mots_yaml)

    assert mots_rules.users == {
        "alice": User("alice"),
        "bob": User("bob"),
        "charlie": User("charlie"),
        "jsmith": User("jsmith"),
        "jdoe": User("jdoe"),
    }, "mots users should have been extracted"

    assert mots_rules.groups == {
        "fluent-reviewers": RuleReviewGroup("fluent-reviewers", {"alice", "bob"}),
        "test-reviewers": RuleReviewGroup("test-reviewers", {"jdoe", "charlie"}),
    }, "Review groups should have been build from mots data"

    assert all(
        k in mots_rules.path_rules for k in ["fluent-reviewers", "test-reviewers"]
    ), "Should have two review groups with path rules"
    assert len(mots_rules) == 2, (
        "The length of the rules should match the number of groups"
    )

    assert mots_rules.path_rules["fluent-reviewers"].matches_filename(
        "path/to/something.ftl"
    ), "fluent-reviewers path rules should match their path"
    assert not mots_rules.path_rules["fluent-reviewers"].matches_filename(
        "path/to/something"
    ), "fluent-reviewers path rules should not match unrelated path"

    assert mots_rules.path_rules["test-reviewers"].matches_filename(
        "testing/something"
    ), "testing-reviewers path rules should match their path"
    assert not mots_rules.path_rules["test-reviewers"].matches_filename("something"), (
        "testing-reviewers path rules should not match unrelated path"
    )


def test_rule_mots_populate_groups(sample_mots_yaml: str):
    rules = MotsRules.from_yaml(sample_mots_yaml)

    fluent_reviewers = GroupReviewer("fluent-reviewers")
    alice = UserReviewer("alice")
    bob = UserReviewer("bob")  # Test that missing reviewers are added.
    charlie = UserReviewer("charlie")
    missing_group = GroupReviewer("missing-group")
    reviewers = [
        alice,
        charlie,
        fluent_reviewers,
        missing_group,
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
    assert missing_group in updated_reviewers, (
        "A review group missing from mots rules should be left as is"
    )


def test_rule_mots_collects_from_matching_rules(sample_mots_yaml: str):
    rules = MotsRules.from_yaml(sample_mots_yaml)
    patch = mock.MagicMock()
    patch.get_changed_files = lambda: ["testing/locales/en/messages.ftl"]

    reviewers = list(rules.collect_reviewers(patch, []))

    assert GroupReviewer("fluent-reviewers") in reviewers  # H1
    assert GroupReviewer("test-reviewers") in reviewers  # H3
