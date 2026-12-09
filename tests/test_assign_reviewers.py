from unittest import mock

import pytest

from reviewer_selector import GroupReviewer, UserReviewer
from reviewer_selector.assign_reviewers import assign_reviewers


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
    mock_patch_source.get_patch_subject.return_value = "patch subject"
    mock_patch_source.patch = "patch"

    mock_patch.return_value = mock_patch
    # We abuse as_groups here to make sure it's preserved and flattened.
    subject_user = UserReviewer(
        "user-from-subject", blocking=False, as_groups={"subject"}
    )
    subject_group = GroupReviewer("group-from-subject")
    mock_patch.get_subject_reviewers.return_value = {subject_group, subject_user}

    mock_rules = mock.MagicMock()
    # Ditto re: as_groups.
    blocking_user = UserReviewer(
        "user-from-rules", blocking=True, as_groups={"collect"}
    )
    collect_group = GroupReviewer("group-from-rules")
    mock_rules.collect_reviewers.return_value = {collect_group, blocking_user}
    mock_rules.populate_groups.side_effect = lambda reviewers_set: {
        r.mutate(members={"populated-members"}) if r.is_group else r
        for r in reviewers_set
    }

    mock_mots_rules = mock.MagicMock()
    mots_collect_group = GroupReviewer("group-from-mots")
    mock_mots_rules.collect_reviewers.return_value = {mots_collect_group}
    mock_mots_rules.populate_groups.side_effect = lambda reviewers_set: {
        r.mutate(members={"populated-members-from-mots"}) if r.is_group else r
        for r in reviewers_set
    }

    mock_repos = {"repo1", "repo2"}

    mock_resolver = mock.MagicMock()
    mock_resolver.resolve_reviewers.side_effect = lambda reviewers_set: {
        r.mutate(name=f"resolved-{r.name}") for r in reviewers_set
    }
    inverted_user = UserReviewer("inverted-reviewer")
    mock_resolver.invert_reviewers.return_value = {inverted_user}
    mock_strategy = mock.MagicMock()
    strategy_reviewer = UserReviewer("user-from-strategy", as_groups={"strategy"})
    mock_strategy.apply.side_effect = lambda reviewers_set, _: (
        reviewers_set | {strategy_reviewer}
    )

    assign_reviewers(
        mock_reviewable,
        mock_patch_source,
        mock_rules,
        extra_info=["extra_info"],
        mots_rules=mock_mots_rules,
        repos=mock_repos,
        resolver=mock_resolver,
        strategy=mock_strategy,
    )

    mock_patch.assert_called_with("patch", "patch subject")
    mock_patch.get_subject_reviewers.assert_called_once()

    mock_reviewable.ready_for_review.assert_called_once()

    mock_rules.collect_reviewers.assert_called_once_with(mock_patch, mock_repos)
    mock_rules.populate_groups.assert_called_once_with(
        {subject_user, subject_group, blocking_user, collect_group}
    )

    mock_mots_rules.collect_reviewers.assert_called_once_with(mock_patch, mock_repos)
    mock_mots_rules.populate_groups.assert_called_once_with(
        {subject_user, subject_group, mots_collect_group}
    )

    mock_resolver.invert_reviewers.assert_called_once_with(mock_reviewable.reviewers)

    mock_strategy.apply.assert_called_with(
        {subject_group, subject_user, blocking_user, collect_group, mots_collect_group},
        {inverted_user},
    )

    mock_resolver.resolve_reviewers.assert_called_once_with(
        {
            subject_group,
            subject_user,
            blocking_user,
            collect_group,
            mots_collect_group,
            strategy_reviewer,
        }
    )

    mock_reviewable.add_new_reviewers.assert_called_once()
    for rev in mock_reviewable.add_new_reviewers.call_args.args[0]:
        if rev.name == "resolved-group-from-rules":
            assert rev.members == {"populated-members"}, (
                f"Missing populated members on herald group {rev}"
            )
        elif rev.name in ["resolved-group-from-mots"]:
            assert rev.members == {"populated-members-from-mots"}, (
                f"Missing populated members on mots group {rev}"
            )
        elif rev.name == "resolved-group-from-subject":
            assert rev.members == {
                "populated-members",
                "populated-members-from-mots",
            }, f"Missing (mots- and herald-)populated members on subjects group {rev}"
        elif rev.name == "resolved-user-from-rules":
            assert rev.blocking, (
                f"Reviewer {rev} should have been flattened as blocking"
            )
        elif rev.name == "resolved-user-from-subject":
            assert rev.as_groups == {"subject"}, (
                f"Reviewer {rev} should retain as_groups"
            )
        else:
            assert rev.name == "resolved-user-from-strategy", (
                f"Unexpected reviewer {rev}"
            )


def test_assign_reviewers_mots():
    pytest.fail("implement me")
