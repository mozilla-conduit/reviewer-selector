import pytest

from reviewer_selector.review import GroupReviewer, UserReviewer
from reviewer_selector.strategies import RoundRobinStrategy


def test_strategy_split_groups():
    u1 = UserReviewer("u1")
    u2 = UserReviewer("u2")
    g1 = GroupReviewer("g1")
    g2 = GroupReviewer("g2")

    strategy = RoundRobinStrategy()

    users, groups = strategy._split_groups([u1, g1, u2, g2])

    assert users == [u1, u2], (
        "Users should have been splits from groups, preserving order"
    )
    assert groups == [g1, g2], (
        "Groups should have been split from users, preserving order"
    )


def test_round_robin_strategy():
    alice = UserReviewer("alice")
    bob = UserReviewer("bob")
    charlie = UserReviewer("charlie")

    members = {alice, bob}

    group = GroupReviewer("group-rotation", members={m.name for m in members})

    rrs = RoundRobinStrategy()

    selected_reviewers = rrs.apply([group], [])

    assert len(selected_reviewers) == 1, "Only one reviewer should have been selected"
    assert any(r in selected_reviewers for r in members), (
        "Should have selected a reviewer from the members"
    )

    selected_reviewers = rrs.apply([group, charlie], [])

    assert len(selected_reviewers) == 2, (
        "Should have one individual reviewers and one group stand-in"
    )
    assert charlie in selected_reviewers, "Individual reviewer should still be present"
    assert any(r in selected_reviewers for r in members), (
        "Should have selected a reviewer from the members"
    )


def test_round_robin_strategy_coverage():
    """Ensure that all members are selectable."""
    alice = UserReviewer("alice")
    bob = UserReviewer("bob")
    charlie = UserReviewer("charlie")

    members = {alice, bob, charlie}

    group = GroupReviewer("group-rotation", members={m.name for m in members})

    rrs = RoundRobinStrategy()

    # With 3 members, the likelihood of missing one in n tries is (2/3)^n.
    tries = 23  # less than 1/1000
    all_selected = set()
    for _ in range(tries):
        all_selected |= rrs.apply([group], [])

    assert all_selected == members, (
        "Not all possible reviewers got selected (flacky test, rerun)"
    )


def test_round_robin_strategy_exclude_reviewer_coverage():
    """Ensure that all members are selectable."""
    alice = UserReviewer("alice")
    bob = UserReviewer("bob")
    charlie = UserReviewer("charlie")

    members = {alice, bob, charlie}

    group = GroupReviewer("group-rotation", members={m.name for m in members})

    rrs = RoundRobinStrategy()

    # With 3 members, the likelihood of missing one in n tries is (2/3)^n.
    tries = 23  # less than 1/1000
    all_selected = set()
    for _ in range(tries):
        all_selected |= rrs.apply([group], [], ["charlie"])

    assert charlie not in all_selected, (
        "Excluded user charlie should not have been selected (failures of this test may be flacky, and will require thorough investigation)"
    )
    assert all_selected == {alice, bob}, (
        "Not all possible reviewers got selected (flacky test, rerun)"
    )


@pytest.mark.parametrize(
    "existing_users, new_users, new_groups",
    (
        # Pre-existing user reviewer.
        (["alice"], [], {"group1-rotation": {"alice", "bob", "charlie"}}),
        # Just-selected stand-in for another group.
        (
            [],
            [],
            {
                "group21-rotation": {"alice"},
                "group22-rotation": {"alice", "bob", "charlie"},
            },
        ),
        # Just-selected user reviewer.
        (["alice"], [], {"group3-rotation": {"alice", "bob", "charlie"}}),
    ),
)
def test_round_robin_strategy_no_reassign_coverage(
    existing_users: list[str], new_users: list[str], new_groups: dict[str, set[str]]
):
    """If a reviewer from a group has already been requested, don't re-request review from another."""
    # All test cases should be expected to choose alice.
    alice = UserReviewer("alice")

    existing_users_reviewers = [UserReviewer(u) for u in existing_users]
    new_user_reviewers = [UserReviewer(u) for u in new_users]
    new_group_reviewers = [
        GroupReviewer(group, members=members) for group, members in new_groups.items()
    ]

    rrs = RoundRobinStrategy()

    # With 3 members, the likelihood of only having one in n (failing) tries is (1/3)^n.
    tries = 9  # less than 1/1000
    all_selected = set()
    for _ in range(tries):
        # This test relies on the ordering of the groups being maintained within the
        # `apply` method (via `_split_groups`). This ensure alice is selected first for
        # group1, which means they should always be selected for group2, too.
        all_selected |= rrs.apply(
            new_user_reviewers + new_group_reviewers, existing_users_reviewers
        )

    assert all_selected == {alice}, (
        "Only alice should ever be selected when already present (failures of this test may be flacky, and will require thorough investigation)"
    )

    assert next(iter(all_selected)).as_groups == {
        g.name for g in new_group_reviewers
    }, "Alice should be recorded as standing in for all groups"


def test_round_robin_strategy_flatten():
    """Ensure that all members are selectable."""
    alice = UserReviewer("alice")
    bob = UserReviewer("bob")

    group1 = GroupReviewer("group1-rotation", members={alice.name})
    group2 = GroupReviewer("group2-rotation", blocking=True, members={alice.name})
    group3 = GroupReviewer("group3-rotation")

    rrs = RoundRobinStrategy()

    selected = rrs.apply([group1, group2, group3, bob], [])

    assert len(selected) == 3, "Selected reviewers should have been flattened"
    assert alice in selected, (
        "Invididual reviewers should have been selected from group"
    )
    assert bob in selected, "Explicit individual reviewer should remain"
    assert group3 in selected, "Group with no explicit members should remain in list"

    # Look through set for the reviewer we need to check.
    for rev in selected:
        if rev == alice:
            assert isinstance(rev, UserReviewer), (
                "Selected alice user is not a UserReviewer"
            )
            assert rev.as_groups == {group1.name, group2.name}, (
                "Selected individual should record which groups contributed"
            )
            assert rev.blocking, (
                "Selected individual should retain blocking status of group"
            )
            break
