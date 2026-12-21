from collections.abc import Iterable
from unittest import mock

import pytest

from reviewer_selector import StdoutReviewable
from reviewer_selector.review import (
    AddReviewersStatus,
    GroupReviewer,
    MappingUserResolver,
    Reviewer,
    UserReviewer,
)


def test_reviewer_hashable():
    r = UserReviewer("bob")
    rbis = UserReviewer("bob")
    rcaps = UserReviewer("BOB")
    rblocking = UserReviewer("bob", blocking=True)
    rgroup = GroupReviewer("bob")
    rgroupbis = GroupReviewer("bob", members={r.name})

    assert not r.is_group, "UserReviewer should not have is_group set"
    assert r == rbis, "Equal reviewers don't compare as equal"
    assert rcaps == r, "Equal reviewers with case differences don't compare as equal"
    assert rcaps in {r}, "Equal reviewers with case differences don't hash as equal"
    assert len({r, rbis}) == 1, "Equal reviewers duplicated in set"
    assert r != rgroup, "User and group with the same name should be different"
    assert len({r, rgroup}) == 2, (
        "User and group with the same name should be retained in set"
    )
    assert rblocking == r, (
        "Blocking and non-blocking version of the same reviewer should compare equal"
    )

    assert rgroup.is_group, "GroupReviewer should have is_group set"
    assert rgroup == rgroupbis, (
        "Identical review groups with different members should compare the same"
    )


@pytest.mark.parametrize(
    "r1,r2,expected",
    (
        (
            UserReviewer("alice"),
            UserReviewer("alice", blocking=True),
            UserReviewer("alice", blocking=True),
        ),
        (
            UserReviewer("alice", blocking=True),
            UserReviewer("alice"),
            UserReviewer("alice", blocking=True),
        ),
        (
            UserReviewer("alice", as_groups={"group1"}),
            UserReviewer("alice", blocking=True, as_groups={"group2"}),
            UserReviewer("alice", blocking=True, as_groups={"group1", "group2"}),
        ),
        (
            UserReviewer("alice", blocking=True, as_groups={"group2"}),
            UserReviewer("alice", as_groups={"group1"}),
            UserReviewer("alice", blocking=True, as_groups={"group1", "group2"}),
        ),
        (
            GroupReviewer("group"),
            GroupReviewer("group", blocking=True),
            GroupReviewer("group", blocking=True),
        ),
        (
            GroupReviewer("group", blocking=True),
            GroupReviewer("group"),
            GroupReviewer("group", blocking=True),
        ),
        (
            GroupReviewer("group", members={"alice"}),
            GroupReviewer("group", blocking=True, members={"bob"}),
            GroupReviewer("group", blocking=True, members={"alice", "bob"}),
        ),
        (
            GroupReviewer("group", blocking=True, members={"bob"}),
            GroupReviewer("group", members={"alice"}),
            GroupReviewer("group", blocking=True, members={"alice", "bob"}),
        ),
        (
            UserReviewer("alice", metadata={"phid": None}),
            UserReviewer("alice", metadata={"phid": "PHID-USER-1"}),
            UserReviewer("alice", metadata={"phid": "PHID-USER-1"}),
        ),
        (
            UserReviewer("alice", metadata={"phid": "PHID-USER-1"}),
            UserReviewer("alice", metadata={"phid": "PHID-USER-2"}),
            UserReviewer("alice", metadata={"phid": "PHID-USER-2"}),
        ),
        (
            UserReviewer("alice", metadata={"phid": "PHID-USER-1"}),
            UserReviewer("alice", metadata={"phid": None}),
            UserReviewer("alice", metadata={"phid": "PHID-USER-1"}),
        ),
    ),
)
def test_reviewer_merge(r1, r2, expected):
    merged = r1.merge(r2)

    assert merged == expected, "Merged Reviewer doesn't match expected"
    assert merged.blocking == expected.blocking, (
        "Merged Reviewer blocking flag doesn't match expected"
    )
    if isinstance(expected, UserReviewer):
        assert merged.as_groups == expected.as_groups, (
            "Merge UserReviewer as_groups doesn't match expected"
        )
    elif isinstance(expected, GroupReviewer):
        assert merged.members == expected.members, (
            "Merged GroupReviewer as_groups doesn't match expected"
        )

    assert merged.metadata == expected.metadata, (
        "Merged metadata doesn't match expected"
    )


def test_reviewer_merge_errors():

    alice = UserReviewer("alice")
    bob = UserReviewer("bob")
    alice_group = GroupReviewer("alice")
    bob_group = GroupReviewer("bob")

    with pytest.raises(ValueError, match="Group status mismatch"):
        alice.merge(alice_group)

    with pytest.raises(ValueError, match="Group status mismatch"):
        bob_group.merge(bob)

    with pytest.raises(ValueError, match="Name mismatch"):
        bob.merge(alice)

    with pytest.raises(ValueError, match="Name mismatch"):
        alice_group.merge(bob_group)


@pytest.mark.parametrize(
    "input,expected",
    (
        (
            [{UserReviewer("alice")}, {UserReviewer("bob", blocking=True)}],
            {UserReviewer("alice"), UserReviewer("bob", blocking=True)},
        ),
        (
            [{UserReviewer("alice")}, {UserReviewer("alice", blocking=True)}],
            {UserReviewer("alice", blocking=True)},
        ),
        (
            [
                {UserReviewer("alice", as_groups={"group-1"})},
                {UserReviewer("alice", as_groups={"group-2"})},
            ],
            {UserReviewer("alice", as_groups={"group-1", "group-2"})},
        ),
        (
            [
                {GroupReviewer("group", members={"alice"})},
                {GroupReviewer("group", members={"bob"})},
            ],
            {GroupReviewer("group", members={"alice", "bob"})},
        ),
    ),
)
def test_reviewer_flatten(input: Iterable[set[Reviewer]], expected: set[Reviewer]):
    flattened = Reviewer.flatten(*input)
    assert len(flattened) == len(expected), (
        "Incorrect number of reviewers after flattening"
    )
    for rev in flattened:
        for exp_rev in expected:
            if rev == exp_rev:
                assert rev.blocking == exp_rev.blocking, (
                    "Unexpected blocking flag after flattening"
                )
                assert rev.is_group == exp_rev.is_group, (
                    "is_group mismatch after flattening"
                )
                if isinstance(rev, GroupReviewer) and isinstance(
                    exp_rev, GroupReviewer
                ):
                    assert rev.members == exp_rev.members, (
                        "Unexpected members after flattening"
                    )
                elif isinstance(rev, UserReviewer) and isinstance(
                    exp_rev, UserReviewer
                ):
                    assert rev.as_groups == exp_rev.as_groups, (
                        "Unexpected as_groups after flattening"
                    )
                else:
                    raise AssertionError("type mismatch after flattening")

    assert flattened == expected, "Flattened set differs from expected reviewer(s)"


@pytest.mark.parametrize(
    "input,expected",
    (
        ([{UserReviewer("alice")}], UserReviewer("alice")),
        (
            [{UserReviewer("alice")}, {UserReviewer("alice", blocking=True)}],
            UserReviewer("alice", blocking=True),
        ),
        (
            [
                {UserReviewer("alice")},
                {UserReviewer("alice", as_groups={"some-group"})},
            ],
            UserReviewer("alice", as_groups={"some-group"}),
        ),
        (
            [
                [
                    GroupReviewer("group", members={"alice"}),
                    GroupReviewer("group", members={"bob"}),
                ]
            ],
            GroupReviewer("group", members={"alice", "bob"}),
        ),
    ),
)
def test_reviewer_flatten_properties(
    input: Iterable[set[Reviewer]], expected: Reviewer
):
    flattened = next(iter(Reviewer.flatten(*input)))
    assert flattened == expected, "Reviewers were incorrectly flattened"
    assert flattened.blocking == expected.blocking, (
        "Reviewers blocking were incorrectly flattened"
    )
    assert flattened.is_group == isinstance(flattened, GroupReviewer), (
        "is_group doesn't match type"
    )
    if isinstance(flattened, GroupReviewer):
        assert flattened.members == expected.members, (
            "Group Reviewers members were incorrectly flattened"
        )
    elif isinstance(flattened, UserReviewer):
        assert flattened.as_groups == expected.as_groups, (
            "Individeal Reviewers as_groups were incorrectly flattened"
        )
    else:
        raise TypeError("Unexpected reviewer type after flattening")


def test_reviewer_mutate():
    r = UserReviewer("alice", metadata={"meta": "data"})
    r2 = r.mutate(name="bob")

    assert r.name == "alice", "Original data changed"
    assert r2.name == "bob", "Unexpected data in mutated copy"
    assert r2.metadata == r.metadata, "Reviewer.metadata not preserved via mutate"


def test_user_map_lowercase():
    user_map = {
        "Alice": {
            "username": "ALICE-GH",
            "other-string": "OTHER-STRING",
        }
    }
    resolver = MappingUserResolver(group_prefix="IS_A_GROUP:", user_map=user_map)

    assert resolver._user_map["alice"]["username"] == "alice-gh", (
        "Usernames should be lowercased in the UserMap"
    )
    assert resolver._user_map["alice"]["other-string"] == "OTHER-STRING", (
        "Non-username strings should NOT be touched in the UserMap"
    )


def test_user_resolves_user_with_map(sample_rules_data: dict):
    resolver = MappingUserResolver(
        group_prefix="IS_A_GROUP:", user_map=sample_rules_data["github_users"]
    )
    reviewers = {
        UserReviewer("jsmith"),
        GroupReviewer("fluent-reviewers"),
    }

    resolved = resolver.resolve_reviewers(reviewers)

    assert UserReviewer("jsmith-gh") in resolved
    assert GroupReviewer("IS_A_GROUP:fluent-reviewers") in resolved


def test_user_prefixes_groups(sample_rules_data: dict):
    resolver = MappingUserResolver()
    reviewers = {
        GroupReviewer("fluent-reviewers"),
    }

    resolved = resolver.resolve_reviewers(reviewers)

    assert GroupReviewer("#fluent-reviewers") in resolved


def test_user_custom_group_prefix(sample_rules_data: dict):
    resolver = MappingUserResolver("@", sample_rules_data["github_users"])
    reviewers = {
        GroupReviewer("fluent-reviewers"),
    }

    resolved = resolver.resolve_reviewers(reviewers)

    assert GroupReviewer("@fluent-reviewers") in resolved


def test_user_mixed_users_and_groups(sample_rules_data: dict):
    resolver = MappingUserResolver()
    reviewers = {UserReviewer("jsmith"), GroupReviewer("fluent-reviewers")}

    resolved = resolver.resolve_reviewers(reviewers)

    assert UserReviewer("jsmith") in resolved
    assert GroupReviewer("#fluent-reviewers") in resolved


def test_user_resolver_invert(sample_rules_data: dict):
    resolver = MappingUserResolver(
        group_prefix="IS_A_GROUP:", user_map=sample_rules_data["github_users"]
    )

    mapped_user = UserReviewer("jsmith-gh", blocking=True, as_groups={"group"})
    inverted_user_name = resolver.invert_name(mapped_user.name)
    assert inverted_user_name == "jsmith", "Mapped user name should be restored"
    inverted_user = resolver.invert_one(mapped_user)
    assert inverted_user == UserReviewer("jsmith"), "Mapped user should be restored"
    assert inverted_user.blocking == mapped_user.blocking, (
        "Mapped user blocking flag should not be changed"
    )
    assert isinstance(inverted_user, UserReviewer), (
        "Mapped user should not have changed type"
    )
    assert inverted_user.as_groups == mapped_user.as_groups, (
        "Mapper user as_groups should not be changed"
    )

    # We don't map group members within the groups.
    mapped_group = GroupReviewer("IS_A_GROUP:group", blocking=True, members={"jsmith"})
    inverted_group = resolver.invert_one(mapped_group)
    assert inverted_group == GroupReviewer("group"), "Mapped group should be restored"
    assert inverted_group.blocking == mapped_group.blocking, (
        "Mapped group blocking flag should not be changed"
    )
    assert isinstance(inverted_group, GroupReviewer), (
        "Mapped group should not have changed type"
    )
    assert inverted_group.members == mapped_group.members, (
        "Mapper group as_groups should not be changed"
    )

    assert resolver.invert_one(UserReviewer("not-mapped")) == UserReviewer(
        "not-mapped"
    ), "Unmapped user should not be changed"

    assert resolver.invert_reviewers([mapped_user, mapped_group]) == {
        inverted_user,
        inverted_group,
    }


def test_stdout_reviewable_add_reviewers(capsys: pytest.CaptureFixture):
    sr = StdoutReviewable()

    r = UserReviewer("bob")

    added = sr.add_reviewers([r])

    outerr = capsys.readouterr()

    assert added == 1
    assert r in sr.reviewers
    assert outerr.out.strip() == "bob"


def test_stdout_reviewable_add_new_reviewers():
    sr = StdoutReviewable()

    alice = UserReviewer("alice")
    sr.add_reviewers([alice])

    sr.add_reviewers = mock.MagicMock()
    sr.add_reviewers.return_value = 1

    bob = UserReviewer("bob")
    status = sr.add_new_reviewers([alice, bob])

    sr.add_reviewers.assert_called_with([bob])
    assert status == AddReviewersStatus(1, True)


def test_reviewable_promote_blocking_reviewer():
    sr = StdoutReviewable()

    alice = UserReviewer("alice")
    sr.add_reviewers([alice])

    sr.add_reviewers = mock.MagicMock()
    sr.add_reviewers.return_value = 1

    alice_blocking = UserReviewer("alice", blocking=True)
    status = sr.add_new_reviewers([alice_blocking])

    sr.add_reviewers.assert_called_with([alice_blocking])
    assert status == AddReviewersStatus(1, True)
    assert alice_blocking in sr.reviewers, (
        "Blocking reviewer was not added over non-blocking one"
    )
