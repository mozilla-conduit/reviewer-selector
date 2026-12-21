import io
import re
from unittest import mock

import pytest
from requests.exceptions import HTTPError

from reviewer_selector import (
    GroupReviewer,
    Reviewable,
    Reviewer,
    RoundRobinStrategy,
    Rules,
    StdinPatchSource,
    UserReviewer,
)
from reviewer_selector.assign_reviewers import assign_reviewers
from reviewer_selector.review import InMemoryReviewable, MappingUserResolver


@mock.patch("reviewer_selector.assign_reviewers.Patch")
def test_assign_reviewers(mock_patch: mock.Mock):
    """Make sure everything is exercised and wired through.

    We mock all parameters, so we control what they return, and ensure that this is what
    is used next in the resolution chain.
    """
    mock_reviewable = mock.MagicMock()
    mock_reviewable.ready_for_review.return_value = True
    mock_reviewable.reviewers = set()

    mock_patch_source = mock.MagicMock()
    mock_patch_source.subject = "patch subject"
    mock_patch_source.authors = ["patch authors"]
    mock_patch_source.patch = "patch"

    mock_patch.return_value = mock_patch
    # We abuse as_groups here to make sure it's preserved and flattened.
    non_blocking_user = UserReviewer("user", blocking=False, as_groups={"subject"})
    subject_group = GroupReviewer("group-from-subject")
    mock_patch.get_subject_reviewers.return_value = {subject_group, non_blocking_user}

    mock_rules = mock.MagicMock()
    # Ditto re: as_groups.
    blocking_user = UserReviewer("user", blocking=True, as_groups={"collect"})
    collect_group = GroupReviewer("group-from-rules")
    mock_rules.collect_reviewers.return_value = {collect_group, blocking_user}
    mock_rules.populate_groups.side_effect = lambda reviewers_set: {
        r.mutate(members={"populated-members"}) if r.is_group else r
        for r in reviewers_set
    }

    mock_repos = {"repo1", "repo2"}

    mock_resolver = mock.MagicMock()
    mock_resolver.resolve_reviewers.side_effect = lambda reviewers_set: {
        r.mutate(name=f"resolved-{r.name}") for r in reviewers_set
    }
    inverted_user = UserReviewer("inverted-reviewer")
    mock_resolver.invert_reviewers.return_value = {inverted_user}
    inverted_author_name = "inverted_author"
    mock_resolver.invert_name.return_value = inverted_author_name
    mock_strategy = mock.MagicMock()
    strategy_reviewer = UserReviewer("user-from-strategy", as_groups={"strategy"})
    mock_strategy.apply.side_effect = lambda reviewers_set, _existing, _excluded: (
        reviewers_set | {strategy_reviewer}
    )

    assign_reviewers(
        mock_reviewable,
        mock_patch_source,
        mock_rules,
        extra_info=["extra_info"],
        repos=mock_repos,
        resolver=mock_resolver,
        strategy=mock_strategy,
    )

    mock_patch.assert_called_with("patch", "patch subject")
    mock_patch.get_subject_reviewers.assert_called_once()

    mock_reviewable.ready_for_review.assert_called_once()

    mock_rules.collect_reviewers.assert_called_once_with(
        mock_patch, mock_repos, [inverted_author_name]
    )
    mock_rules.populate_groups.assert_called_once_with(
        {subject_group, non_blocking_user, collect_group}
    )

    mock_resolver.invert_reviewers.assert_called_once_with(mock_reviewable.reviewers)

    mock_strategy.apply.assert_called_with(
        {subject_group, non_blocking_user, collect_group},
        {inverted_user},
        [inverted_author_name],
    )

    mock_resolver.resolve_reviewers.assert_called_once_with(
        {subject_group, non_blocking_user, collect_group, strategy_reviewer}
    )

    mock_reviewable.add_new_reviewers.assert_called_once()
    for rev in mock_reviewable.add_new_reviewers.call_args.args[0]:
        if rev.name in ["resolved-group-from-rules", "resolved-group-from-subject"]:
            assert rev.members == {"populated-members"}, (
                f"Missing populated members on group {rev}"
            )
        elif rev.name == "resolved-user":
            assert rev.blocking, (
                f"Reviewer {rev} should have been flattened as blocking"
            )
        else:
            assert rev.name == "resolved-user-from-strategy", (
                f"Unexpected reviewer {rev}"
            )


@mock.patch("reviewer_selector.assign_reviewers.Patch")
def test_assign_reviewers_patch_failure(mock_patch: mock.Mock):

    mock_reviewable = mock.MagicMock()
    mock_reviewable.ready_for_review.return_value = True
    mock_reviewable.reviewers = set()

    mock_patch.side_effect = HTTPError("fake HTTPError")

    mock_patch_source = mock.MagicMock()

    mock_rules = mock.MagicMock()

    assign_reviewers(mock_reviewable, mock_patch_source, mock_rules)

    assert mock_reviewable.report_error.call_count == 1, (
        "An error should have been reported"
    )
    assert (
        "patch: Could not fetch patch data"
        in mock_reviewable.report_error.call_args.args[0]
    )


@mock.patch("reviewer_selector.assign_reviewers.Patch")
def test_reviewable_permission_error(mock_patch: mock.Mock):
    mock_reviewable = mock.MagicMock(spec=Reviewable)
    mock_reviewable.ready_for_review.return_value = True
    mock_reviewable.reviewers = set()
    mock_reviewable.add_new_reviewers.side_effect = Reviewable.PermissionError(
        "No permission to add reviewers"
    )

    mock_patch_source = mock.MagicMock()
    mock_patch_source.get_patch_subject.return_value = "patch subject"
    mock_patch_source.patch = "patch"

    mock_patch.return_value = mock_patch
    # We abuse as_groups here to make sure it's preserved and flattened.
    non_blocking_user = UserReviewer("user", blocking=False, as_groups={"subject"})
    subject_group = GroupReviewer("group-from-subject")
    mock_patch.get_subject_reviewers.return_value = {subject_group, non_blocking_user}

    mock_patch_source = mock.MagicMock()

    mock_rules = mock.MagicMock()

    with pytest.raises(
        Reviewable.PermissionError, match="No permission to add reviewers"
    ):
        assign_reviewers(mock_reviewable, mock_patch_source, mock_rules)

    assert not mock_reviewable.report_error.called, (
        "Permission errors should not be reported on the Reviewable"
    )


@pytest.mark.parametrize(
    "author, expected_reviewers",
    (
        ("Bob", {UserReviewer("alice-uthor")}),
        ("A. uthor <Author@example.net>", {GroupReviewer("reviewers-rotation")}),
    ),
)
def test_assign_reviewers_no_author(
    monkeypatch: pytest.MonkeyPatch,
    sample_patch: str,
    author: str,
    expected_reviewers: set[Reviewer],
):
    """Test that reviewer selection and rotation don't assign the author as reviewer.

    This also tests case-sensitivity and user-mapping.
    """

    reviewable = InMemoryReviewable()

    sample_patch = re.sub("From: .*", f'From: "{author}"', sample_patch)
    sample_patch = re.sub(
        "Subject: .*", "Subject: no reviewers in subject", sample_patch
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(sample_patch))
    patch_source = StdinPatchSource()

    rules_data = {
        "rules": [
            {
                "id": "test_assign_reviewers_no_author",
                "name": "test_assign_reviewers_no_author",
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
                            {"target": "author", "is_group": False},
                            {"target": "reviewers-rotation", "is_group": True},
                        ],
                    }
                ],
            },
        ],
        "groups": {
            "reviewers-rotation": {"members": ["author"]},
        },
        "github_users": {
            "AUthor": {"username": "Alice-Uthor"},
        },
    }
    rules = Rules(rules_data)
    resolver = MappingUserResolver(group_prefix="", user_map=rules_data["github_users"])

    assign_reviewers(
        reviewable,
        patch_source,
        rules,
        resolver=resolver,
        strategy=RoundRobinStrategy(),
    )

    assert reviewable.reviewers == expected_reviewers
