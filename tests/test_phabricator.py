from unittest import mock
from unittest.mock import PropertyMock

import pytest

from reviewer_selector import Reviewable
from reviewer_selector.lib.phabricator import (
    PhabricatorAPIException,
    PhabricatorRevisionStatus,
)
from reviewer_selector.phabricator import PhabricatorRevision
from reviewer_selector.review import GroupReviewer, Reviewer, UserReviewer
from tests.phabricator_double import PhabricatorDouble


@mock.patch("reviewer_selector.phabricator.PhabricatorRevision.get_token_from_env")
@pytest.mark.parametrize(
    "base_url,rest_path,valid",
    (
        ("https://phabricator.services.mozilla.com", "D315229", True),
        ("https://github.com", "mozilla-conduit/reviewer_selector/pulls/18", False),
    ),
)
def test_url_parsing(
    _mock_get_token_from_env: mock.Mock, base_url: str, rest_path: str, valid: bool
):

    url = f"{base_url}/{rest_path}"

    if not valid:
        with pytest.raises(ValueError, match="Not a valid Phabricator revision URL"):
            rev = PhabricatorRevision(url)
        return

    rev = PhabricatorRevision(url)

    assert rev.base_url == base_url
    assert rev.rev_monogram == rest_path


@pytest.mark.usefixtures("mock_phabricator_api_token")
def test_phabricator_patch_source(
    mock_phabricator_base_url: str,
    phabdouble: PhabricatorDouble,
):
    patch_text = "Imaa patch!"
    subject = "reviewer_selector: add Phabricator support (bug 2040264)"

    diff = phabdouble.diff(rawdiff=patch_text)
    double_revision = phabdouble.revision(title=subject, diff=diff)
    phabrev = PhabricatorRevision.from_phid(
        mock_phabricator_base_url, double_revision["phid"]
    )

    assert phabrev.patch_source.get_patch_subject() == subject, (
        "Unexpected patch subject"
    )
    assert phabrev.patch_source.patch == patch_text, "Unexpected patch text"


@pytest.mark.parametrize(
    "status,expected",
    (
        ("abandoned", False),
        ("changes-planned", True),
        ("published", False),
        ("draft", True),
        ("", True),  # Ensure we tolerate invalid values.
        ("needs-review", True),
    ),
)
@pytest.mark.usefixtures("mock_phabricator_api_token")
def test_phabricator_reviewable_ready_for_review(
    mock_phabricator_base_url: str,
    phabdouble: PhabricatorDouble,
    status: str,
    expected: bool,
):
    if not status:
        status = PhabricatorRevisionStatus.UNEXPECTED_STATUS
    else:
        status = PhabricatorRevisionStatus(status)

    double_revision = phabdouble.revision(status=status)

    phab_rev = PhabricatorRevision.from_phid(
        mock_phabricator_base_url, double_revision["phid"]
    )

    assert phab_rev.reviewable.ready_for_review() == expected, (
        "Unexpected review-readiness state"
    )


@mock.patch("reviewer_selector.phabricator.PhabricatorRevision.edit_transaction")
@pytest.mark.parametrize(
    "initial_reviewers,new_reviewers",
    (
        (
            (),
            (
                UserReviewer("test-reviewer"),
                UserReviewer("jsmith"),
                GroupReviewer("fluent-reviewers"),
                GroupReviewer("ent:fluent-reviewers"),
            ),
        ),
        (
            (
                UserReviewer("test-reviewer"),
                GroupReviewer("fluent-reviewers"),
            ),
            (
                UserReviewer("jsmith"),
                GroupReviewer("ent:fluent-reviewers"),
            ),
        ),
        (
            (
                UserReviewer("test-reviewer"),
                UserReviewer("jsmith"),
                GroupReviewer("fluent-reviewers"),
                GroupReviewer("ent:fluent-reviewers"),
            ),
            (),
        ),
    ),
)
@pytest.mark.usefixtures("mock_phabricator_api_token")
def test_phabricator_reviewable(
    mock_edit_transaction: mock.Mock,
    mock_phabricator_base_url: str,
    phabdouble: PhabricatorDouble,
    initial_reviewers: list[Reviewer],
    new_reviewers: list[Reviewer],
):
    double_revision = phabdouble.revision()

    all_reviewers = initial_reviewers + new_reviewers
    for reviewer in all_reviewers:
        if reviewer.is_group:
            double_reviewer = phabdouble.project(reviewer.name)
        else:
            double_reviewer = phabdouble.user(username=reviewer.name)

        if reviewer in initial_reviewers:
            phabdouble.reviewer(double_revision, double_reviewer)

    phab_rev = PhabricatorRevision.from_phid(
        mock_phabricator_base_url, double_revision["phid"]
    )

    # initial reviewers present
    for reviewer in initial_reviewers:
        assert reviewer in phab_rev.reviewable.reviewers

    phab_rev.reviewable.add_new_reviewers(new_reviewers)

    reviewer_phids = [r.metadata.get("phid") for r in new_reviewers]

    assert all(reviewer_phids), (
        "All PHIDs should be resolved and recorded when adding new reviewers"
    )

    if new_reviewers:
        mock_edit_transaction.assert_called_once_with("reviewers.add", reviewer_phids)


@mock.patch("reviewer_selector.phabricator.PhabricatorRevision.edit_transaction")
@pytest.mark.usefixtures("mock_phabricator_api_token")
def test_phabricator_reviewable_blocking(
    mock_edit_transaction: mock.Mock,
    mock_phabricator_base_url: str,
    phabdouble: PhabricatorDouble,
):
    individual = UserReviewer("individual", blocking=True)
    group = GroupReviewer("group", blocking=True)

    user = phabdouble.user(username=individual.name)
    project = phabdouble.project(group.name)

    double_revision = phabdouble.revision()

    phab_rev = PhabricatorRevision.from_phid(
        mock_phabricator_base_url, double_revision["phid"]
    )
    phab_rev.reviewable.add_new_reviewers([individual, group])

    blocking_phids = [f"blocking({user['phid']})", f"blocking({project['phid']})"]

    mock_edit_transaction.assert_called_once_with("reviewers.add", blocking_phids)


@mock.patch("reviewer_selector.phabricator.PhabricatorRevision.edit_transaction")
@pytest.mark.parametrize(
    "message, expected_exception",
    (
        ("[Access Denied]", Reviewable.PermissionError),
        ("Some other Phabricator error", PhabricatorAPIException),
    ),
)
@pytest.mark.usefixtures("mock_phabricator_api_token")
def test_phabricator_reviewable_add_reviewers_permission_error(
    mock_edit_transaction: mock.Mock,
    mock_phabricator_base_url: str,
    phabdouble: PhabricatorDouble,
    message: str,
    expected_exception: type[Exception],
):
    reviewer = UserReviewer("alice")
    phabdouble.user(username=reviewer.name)

    double_revision = phabdouble.revision()

    phab_rev = PhabricatorRevision.from_phid(
        mock_phabricator_base_url, double_revision["phid"]
    )

    mock_reviewers = PropertyMock()
    mock_reviewers.return_value = set()
    mock.patch.object(phab_rev.reviewable, "reviewers", new_callable=mock_reviewers)
    mock_edit_transaction.side_effect = PhabricatorAPIException(message)

    with pytest.raises(expected_exception):
        phab_rev.reviewable.add_reviewers([reviewer])


@mock.patch("reviewer_selector.phabricator.PhabricatorRevision.edit_transaction")
@pytest.mark.usefixtures("mock_phabricator_api_token")
def test_phabricator_reviewable_reports(
    mock_edit_transaction: mock.Mock,
    mock_phabricator_base_url: str,
    phabdouble: PhabricatorDouble,
):
    double_revision = phabdouble.revision()

    phab_rev = PhabricatorRevision.from_phid(
        mock_phabricator_base_url,
        double_revision["phid"],
        build_target_phid="PHID-HMBT-0",
    )

    phab_rev.reviewable.report_info("info")
    phab_rev.reviewable.report_warning("warning")

    mock_edit_transaction.assert_has_calls(
        [
            mock.call("comment", "(NOTE) info"),
            mock.call("comment", "(WARNING) warning"),
        ]
    )

    # harbormaster.sendmessage is not implemented on the PhabricatorDouble.
    phab_rev.phab.call_conduit = mock.Mock()

    phab_rev.reviewable.report_success("success")
    phab_rev.reviewable.report_error("error")

    phab_rev.phab.call_conduit.assert_has_calls(
        [
            mock.call(
                "harbormaster.sendmessage",
                receiver="PHID-HMBT-0",
                type="pass",
                unit=[
                    {
                        "name": "reviewer-selector",
                        "result": "pass",
                        "details": "success",
                    }
                ],
            ),
            mock.call(
                "harbormaster.sendmessage",
                receiver="PHID-HMBT-0",
                type="fail",
                unit=[
                    {
                        "name": "reviewer-selector",
                        "result": "skip",
                        "details": "(IMPORTANT) error",
                    }
                ],
            ),
        ]
    )

    phab_rev.phab.call_conduit.reset_mock()
    phab_rev.build_target_phid = None

    phab_rev.reviewable.report_error("error")

    assert phab_rev.phab.call_conduit.call_count == 0, (
        "No status should be reported when build_target_phid is not provided"
    )
