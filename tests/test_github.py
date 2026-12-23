import itertools
import json
import logging
from collections.abc import Callable
from unittest.mock import Mock, PropertyMock, patch

import pytest
import requests
import requests_mock
from requests.exceptions import HTTPError
from requests_mock.mocker import Mocker

from reviewer_selector.github import GITHUB_PILOT_REPO, GITHUB_PILOT_TEAM, GitHubPR
from reviewer_selector.review import (
    AddReviewersStatus,
    GroupReviewer,
    Reviewer,
    UserReviewer,
)
from reviewer_selector.rules import Rules


def test_github_url_handling():
    gh = GitHubPR("https://github.com/mozilla-conduit/reviewer-selector/pull/18")
    assert gh.owner == "mozilla-conduit"
    assert gh.repository == "reviewer-selector"
    assert gh.repo_url == "https://github.com/mozilla-conduit/reviewer-selector"
    assert gh.pr_number == 18
    assert (
        gh.patch_url
        == "https://github.com/mozilla-conduit/reviewer-selector/pull/18.patch"
    )
    assert gh.repo_full_name == "mozilla-conduit/reviewer-selector"


def test_github_url_handling_invalid():
    with pytest.raises(ValueError, match="Can't parse GitHub PR URL.*"):
        _ = GitHubPR("https://example.com")


def test_github__target_branch_name(mocked_github_request: Mocker):
    with mocked_github_request as mock:
        gh = GitHubPR("https://github.com/mozilla-conduit/reviewer-selector/pull/18")

        _ = gh.target_branch_name
        request_count = mock.call_count
        assert gh.target_branch_name == "test-branch"

        assert mock.call_count == request_count, (
            "Second access to branch name triggered a new request"
        )


def test_github_patch_source(mocked_github_request: Mocker):
    patch_text = "Imaa patch!"
    with mocked_github_request as mock:
        patch_url = "https://github.com/mozilla-conduit/reviewer-selector/pull/18.patch"
        mock.get(patch_url, text=patch_text)
        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )

        assert (
            gh.patch_source.get_patch_subject()
            == "reviewer_selector: add GitHub Site support (bug 2030600)"
        ), "Unexpected patch subject"
        assert gh.patch_source.patch == patch_text, "Unexpected patch text"


def test_github_rules_caching(mocked_github_request: Mocker, sample_rules_data: dict):
    with mocked_github_request as mock:
        rules_url = "https://github.com/mozilla-conduit/reviewer-selector/raw/refs/heads/test-branch/herald_rules.json"
        mock.get(
            rules_url,
            json=sample_rules_data,
        )
        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
            Rules({"github_users": {"jsmith": {"username": "jsmith-default"}}}),
        )

        _ = gh.rules
        request_count = mock.call_count
        _ = gh.rules

        assert mock.call_count == request_count, (
            "A second access to rules triggered a new requests"
        )


@pytest.mark.parametrize("in_tree_status", (200, 404, 500))
def test_github_user_resolver(
    mocked_github_request: Mocker, sample_rules_data: dict, in_tree_status
):
    with mocked_github_request as mock:
        rules_url = "https://github.com/mozilla-conduit/reviewer-selector/raw/refs/heads/test-branch/herald_rules.json"
        if in_tree_status == 200:
            mock.get(
                rules_url,
                json=sample_rules_data,
            )
        else:
            mock._adapter.register_uri("GET", rules_url, status_code=in_tree_status)

        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
            Rules({"github_users": {"jsmith": {"username": "jsmith-default"}}}),
        )
        reviewers = {
            UserReviewer("jsmith"),
            GroupReviewer("fluent-reviewers"),
            GroupReviewer("ent:fluent-reviewers"),
        }

        resolved = gh.user_resolver.resolve_reviewers(reviewers)

    if in_tree_status == 200:
        assert UserReviewer("jsmith-gh") in resolved, "GitHub user should be mapped"
    else:
        assert UserReviewer("jsmith-default") in resolved, (
            "GitHub user should be mapped to the default rules"
        )
    assert GroupReviewer("fluent-reviewers") in resolved, (
        "Review group should not be prefixed"
    )
    assert GroupReviewer("ent:fluent-reviewers") in resolved, (
        "Enterprise teams should be unchanged"
    )


def test_github_api_request_errors(caplog: pytest.LogCaptureFixture):

    def callback(request: requests.Request, context: requests_mock.response._Context):
        context.status_code = 422
        return "422 Client Error: Unprocessable Entity for test"

    with Mocker() as mock:
        mock.get(
            "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18",
            text=callback,
        )

        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        with pytest.raises(HTTPError):
            gh.api_request()

        assert "Unprocessable Entity for test" in caplog.text


@pytest.mark.parametrize(
    "initial_reviewers,new_reviewers,expected_post_call_count,expected_get_call_count",
    (
        (
            (),
            (
                UserReviewer("test-reviewer"),
                UserReviewer("jsmith"),
                GroupReviewer("fluent-reviewers"),
                GroupReviewer("ent:fluent-reviewers"),
            ),
            # Only new reviewers.
            1,
            1,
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
            # Initial + new reviewers.
            2,
            2,
        ),
        (
            (
                UserReviewer("test-reviewer"),
                UserReviewer("jsmith"),
                GroupReviewer("fluent-reviewers"),
                GroupReviewer("ent:fluent-reviewers"),
            ),
            (),
            # Only initial reviewers.
            1,
            # Initial reviewers + check whether new are needed.
            # Note: the @cached_property applies to mocked method too, and they are not
            # called again.
            2,
        ),
    ),
)
@patch("reviewer_selector.github.GitHubApp.generate_token")
def test_github_reviewable(
    mock_gh_generate_token: Mock,
    configurable_mocked_github_request: Callable,
    register_mock_teams_members: Callable,
    initial_reviewers: list[Reviewer],
    new_reviewers: list[Reviewer],
    expected_post_call_count: int,
    expected_get_call_count: int,
):
    with configurable_mocked_github_request() as mock:
        register_mock_teams_members(
            mock,
            nonempty_team_name="fluent-reviewers",
            empty_team_name="ent:fluent-reviewers",
        )

        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        mock_gh_generate_token.return_value = "THE_TOKEN"
        gh.set_app_credentials(app_id="THE_APP_ID", app_privkey="THE_APP_PRIVKEY")

        all_reviewers = set(initial_reviewers + new_reviewers)
        init_added = gh.reviewable.add_reviewers(initial_reviewers)
        assert init_added == len(initial_reviewers)

        status = gh.reviewable.add_new_reviewers(all_reviewers)

        assert status == AddReviewersStatus(
            len(set(new_reviewers) - set(initial_reviewers)), True
        )
        assert mock.requested_reviewers_post.call_count == expected_post_call_count, (
            "Unexpected number of POST requests to requested_reviewers"
        )
        assert mock.requested_reviewers_get.call_count == expected_get_call_count, (
            "Unexpected number of GET requests to requested_reviewers"
        )

        if expected_post_call_count > 0:
            assert (
                "application/vnd.github+json"
                == mock.requested_reviewers_post.last_request.headers["Accept"]
            ), "Incorrect Accept header in request"
            assert (
                "Bearer THE_TOKEN"
                == mock.requested_reviewers_post.last_request.headers["Authorization"]
            ), "Incorrect Authorization header in request"
            assert (
                "2026-03-10"
                == mock.requested_reviewers_post.last_request.headers[
                    "X-GitHub-Api-Version"
                ]
            ), "Incorrect X-GitHub-Api-Version header in request"

        if expected_post_call_count > 1:
            # Make sure new reviewers were requested.
            for user_name in [r.name for r in new_reviewers if not r.is_group]:
                assert (
                    user_name
                    in mock.requested_reviewers_post.last_request.json()["reviewers"]
                ), f"Missing reviewer in request: {user_name}"
            for group_name in [r.name for r in new_reviewers if r.is_group]:
                assert (
                    group_name
                    in mock.requested_reviewers_post.last_request.json()[
                        "team_reviewers"
                    ]
                ), f"Missing reviewer group in request: {group_name}"

            # Make user existing reviewers weren't re-requested.
            for user_name in [r.name for r in initial_reviewers if not r.is_group]:
                assert (
                    user_name
                    not in mock.requested_reviewers_post.last_request.json()[
                        "reviewers"
                    ]
                ), f"Existing reviewer re-requested: {user_name}"
            for group_name in [r.name for r in initial_reviewers if not r.is_group]:
                assert (
                    group_name
                    not in mock.requested_reviewers_post.last_request.json()[
                        "team_reviewers"
                    ]
                ), f"Existing reviewer re-requested: {group_name}"

        # Make sure all reviewers are now present.
        for user in [r for r in all_reviewers if not r.is_group]:
            assert user in gh.reviewable.reviewers, (
                f"Missing user reviewer: {user.name}"
            )
        for group in [r for r in all_reviewers if r.is_group]:
            assert group in gh.reviewable.reviewers, (
                f"Missing group reviewer: {group.name}"
            )

        # Check that the team-emptiness checks ran
        assert mock.mock_get_teams_members_nonempty.called
        assert mock.mock_get_teams_members_empty.called

        # When we run this a second time, no new network requests should happen.
        mock.requested_reviewers_post.reset()
        mock.requested_reviewers_get.reset()

        status = gh.reviewable.add_new_reviewers(all_reviewers)

        assert status == AddReviewersStatus(0, True)
        assert mock.requested_reviewers_post.call_count == 0, (
            "Unexpected new POST requests to requested_reviewers on NOOP request"
        )
        assert mock.requested_reviewers_get.call_count == 0, (
            "Unexpected number of GET requests to requested_reviewers on NOOP request"
        )


@pytest.mark.parametrize("private", (True, False, None))
@patch("reviewer_selector.github.GitHubApp.generate_token")
def test_github_reviewable_sensitive(
    mock_gh_generate_token: Mock,
    mocked_github_request: Mocker,
    github_api_response_repo: str,
    private: bool | None,
):

    with mocked_github_request as mock:
        if private is None:
            mock.reviews_get = mock.get(
                "https://api.github.com/repos/mozilla-conduit/reviewer-selector",
                status_code=404,
            )
            # Update the expectation.
            private = True
        else:
            repo_metadata = json.loads(github_api_response_repo)
            # Ensure the metadata field we rely on exists prior to us modifying it.
            assert not repo_metadata["private"]
            repo_metadata["private"] = private
            mock.reviews_get = mock.get(
                "https://api.github.com/repos/mozilla-conduit/reviewer-selector",
                text=json.dumps(repo_metadata),
            )

        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        mock_gh_generate_token.return_value = "THE_TOKEN"
        gh.set_app_credentials(app_id="THE_APP_ID", app_privkey="THE_APP_PRIVKEY")

        assert gh.reviewable.sensitive == private, (
            f"Incorrect sensitive status for repo with private={private}"
        )


@patch("reviewer_selector.github.GitHubApp.generate_token")
def test_github_reviewable_reviewers_already_reviewed(
    mock_gh_generate_token: Mock,
    mocked_github_request: Callable,
    github_api_response_pull_request_reviews: Callable,
):
    """Ensure that reviewers who already provided a review are still found."""
    with mocked_github_request as mock:
        mock.reviews_get = mock.get(
            "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/reviews",
            text=github_api_response_pull_request_reviews,
        )

        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        mock_gh_generate_token.return_value = "THE_TOKEN"
        gh.set_app_credentials(app_id="THE_APP_ID", app_privkey="THE_APP_PRIVKEY")

        assert gh.reviewable.reviewers == {
            UserReviewer("test-reviewer"),
            UserReviewer("already-reviewed"),
        }


@patch("reviewer_selector.github.GitHubApp.generate_token")
def test_github_reviewable_add_reviewers_retry(
    mock_gh_generate_token: Mock,
    configurable_mocked_github_request: Callable,
    register_mock_issue_comment_handler: Callable,
    register_mock_teams_members: Callable,
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO)

    rejected_enterprise_team = GroupReviewer("ent:fluent-reviewers")
    expected_reviewers = [
        UserReviewer("test-reviewer"),
        UserReviewer("jsmith"),
        GroupReviewer("fluent-reviewers"),
    ]
    reviewers = expected_reviewers + [rejected_enterprise_team]

    with configurable_mocked_github_request() as mock:
        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        mock_gh_generate_token.return_value = "THE_TOKEN"
        gh.set_app_credentials(app_id="THE_APP_ID", app_privkey="THE_APP_PRIVKEY")

        def matcher(request: requests.Request):
            if (
                request.method != "POST"
                or request.url
                != "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/requested_reviewers"
            ):
                return None

            payload = request.json()
            # Reject requests with the enterprise team.
            if rejected_enterprise_team.name in payload.get("team_reviewers", []):
                resp = requests.Response()
                resp.request = request
                resp.status_code = 422
                resp.encoding = "utf-8"
                # Insert a recognisable error response.
                resp._content = (
                    b"Rejected in test_github_reviewable_add_reviewers_retry"
                )
                return resp

            # Delegate to pre-existing matchers.
            return None

        mock._adapter.add_matcher(matcher)
        register_mock_issue_comment_handler(mock)
        register_mock_teams_members(
            mock,
            nonempty_team_name="ent:fluent-reviewers",
            empty_team_name="fluent-reviewers",
        )

        status = gh.reviewable.add_new_reviewers(reviewers)

        assert status == AddReviewersStatus(len(reviewers) - 1, False)
        assert "Adding one reviewer at a time ..." in caplog.text
        assert f"Failed to add reviewer {rejected_enterprise_team.name}" in caplog.text

        with pytest.raises(HTTPError):
            # Requesting only a rejected reviewers should raise an exception.
            gh.reviewable.add_new_reviewers([rejected_enterprise_team])

        # The original mock doesn't see the requests summarily rejected by the matcher we added.
        assert mock.requested_reviewers_post.call_count == len(expected_reviewers)

        # Missing review request, empty teams
        assert mock.mock_post_issue_comment.call_count == 2, (
            "Unexpected number of comments posted"
        )
        assert (
            mock.mock_post_issue_comment.request_history[0].json()["body"]
            == "> [!WARNING]\n> The following requested teams have no members: `fluent-reviewers`"
        )
        assert (
            mock.mock_post_issue_comment.request_history[1].json()["body"]
            == "> [!WARNING]\n> Failed to request reviews from the following reviewers: `ent:fluent-reviewers`"
        )

        # Make sure all reviewers are now present.
        for user in [r for r in expected_reviewers if not r.is_group]:
            assert user in gh.reviewable.reviewers, (
                f"Missing user reviewer: {user.name}"
            )
        for group in [r for r in expected_reviewers if r.is_group]:
            assert group in gh.reviewable.reviewers, (
                f"Missing group reviewer: {group.name}"
            )

        assert rejected_enterprise_team not in gh.reviewable.reviewers, (
            "Test logic error: The rejected group reviewer was added"
        )


@patch("reviewer_selector.github.GitHubApp.generate_token")
def test_github_reviewable_add_reviewers_noretry(
    mock_gh_generate_token: Mock,
    configurable_mocked_github_request: Callable,
    caplog: pytest.LogCaptureFixture,
):
    rejected_enterprise_team = GroupReviewer("ent:fluent-reviewers")
    expected_reviewers = [
        UserReviewer("test-reviewer"),
        UserReviewer("jsmith"),
        GroupReviewer("fluent-reviewers"),
    ]
    reviewers = expected_reviewers + [rejected_enterprise_team]

    with configurable_mocked_github_request() as mock:
        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        mock_gh_generate_token.return_value = "THE_TOKEN"
        gh.set_app_credentials(app_id="THE_APP_ID", app_privkey="THE_APP_PRIVKEY")

        mock_post = mock.post(
            "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/requested_reviewers",
            status_code=500,
        )

        with pytest.raises(HTTPError):
            gh.reviewable.add_new_reviewers(reviewers)

        assert "Adding one reviewer at a time ..." not in caplog.text
        assert mock_post.call_count == 1


@pytest.mark.parametrize("failure", (False, True))
@patch("reviewer_selector.github.GitHubApp.generate_token")
def test_github_reviewable_report_info(
    mock_gh_generate_token: Mock,
    configurable_mocked_github_request: Callable,
    register_mock_issue_comment_handler: Callable,
    caplog: pytest.LogCaptureFixture,
    failure: bool,
):
    with configurable_mocked_github_request() as mock:
        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        mock_gh_generate_token.return_value = "THE_TOKEN"
        gh.set_app_credentials(app_id="THE_APP_ID", app_privkey="THE_APP_PRIVKEY")

        if failure:
            register_mock_issue_comment_handler(mock, 422)
        else:
            register_mock_issue_comment_handler(mock, 201)

        gh.reviewable.report_info("info report")

        if failure:
            assert "Failed to report" in caplog.text
            return

        assert "Failed to report" not in caplog.text

        assert mock.mock_post_issue_comment.call_count == 1, (
            "New comment wasn't created"
        )


@pytest.mark.parametrize(
    "type,existing,failure",
    tuple(itertools.product(("warning", "error"), (False, True), (False, True))),
)
@patch("reviewer_selector.github.GitHubApp.generate_token")
@patch("reviewer_selector.github.tc_task_url")
def test_github_reviewable_reports(
    mock_tc_task_url: Mock,
    mock_gh_generate_token: Mock,
    configurable_mocked_github_request: Callable,
    register_mock_check_handlers: Callable,
    caplog: pytest.LogCaptureFixture,
    type: str,
    existing: bool,
    failure: bool,
):
    check_id = 4

    mock_tc_task_url.return_value = "https://some.tc.url"

    with configurable_mocked_github_request() as mock:
        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        mock_gh_generate_token.return_value = "THE_TOKEN"
        gh.set_app_credentials(app_id="THE_APP_ID", app_privkey="THE_APP_PRIVKEY")

        get_status_code = 418
        get_json = {"teapot": True}
        if failure:
            get_status_code = 422
            get_json = {"error": "fixture configured to fail"}

        elif existing:
            get_status_code = 200
            get_json = {"check_runs": [{"id": check_id}]}

        else:
            get_status_code = 200
            get_json = {"check_runs": []}

        register_mock_check_handlers(mock, check_id, get_status_code, get_json)

        if type == "warning":
            gh.reviewable.report_warning(f"{type} report")
        elif type == "error":
            gh.reviewable.report_error(f"{type} report")
        else:
            raise ValueError(f"{type=} is not supported")

        if failure:
            assert "Failed to report" in caplog.text
            return

        assert "Failed to report" not in caplog.text

        assert mock.mock_get_check_run.call_count == 1, "Check existence wasn't checked"

        expected_conclusion = "failure" if type == "error" else "action_required"
        if existing:
            assert mock.mock_post_check_run.call_count == 0, (
                "New check was created when one already existed"
            )
            assert mock.mock_patch_check_run.call_count == 1, (
                "Existing check wasn't updated"
            )
            check_request = mock.mock_patch_check_run.last_request.json()
            assert check_request["conclusion"] == expected_conclusion
        else:
            assert mock.mock_post_check_run.call_count == 1, "New check wasn't created"
            assert mock.mock_patch_check_run.call_count == 0, (
                "Attempted to update a non-existent check"
            )
            check_request = mock.mock_post_check_run.last_request.json()
            assert check_request["conclusion"] == expected_conclusion

            assert check_request["details_url"] == "https://some.tc.url"


@pytest.mark.parametrize(
    "readiness_type", (("closed", "draft", "non-pilot", "in-pilot", "error-pilot"))
)
@patch("reviewer_selector.github.GitHubPR.repo_full_name", new_callable=PropertyMock)
@patch("reviewer_selector.github.GitHubApp.generate_token")
def test_github_ready_for_review(
    mock_gh_generate_token: Mock,
    mock_repo_full_name: Mock,
    github_api_response_pull_request: str,
    configurable_mocked_github_request: Callable,
    caplog: pytest.LogCaptureFixture,
    readiness_type: str,
):

    mock_repo_full_name.return_value = GITHUB_PILOT_REPO

    if readiness_type == "closed":
        mutated_metadata = _mutate_pr_metadata(
            github_api_response_pull_request, '"state": "open",', '"state": "closed",'
        )

    elif readiness_type == "draft":
        mutated_metadata = _mutate_pr_metadata(
            github_api_response_pull_request, '"draft": false,', '"draft": true,'
        )

    elif readiness_type.endswith("-pilot"):
        # We rely on the repo_full_name being to provide the target repo name.
        mutated_metadata = github_api_response_pull_request

    else:
        raise AssertionError(f"Unknown readiness_type: {readiness_type}")

    with configurable_mocked_github_request() as mock:
        # Replace existing metadata mock.
        mock.pull_request_get = mock.get(
            "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18",
            text=mutated_metadata,
        )

        if readiness_type == "non-pilot":
            mock.membership_get = mock.get(
                f"https://api.github.com/orgs/mozilla-conduit/teams/{GITHUB_PILOT_TEAM}/memberships/conduit-test-user",
                status_code=404,
            )
        elif readiness_type == "error-pilot":
            mock.membership_get = mock.get(
                f"https://api.github.com/orgs/mozilla-conduit/teams/{GITHUB_PILOT_TEAM}/memberships/conduit-test-user",
                status_code=418,
            )
        else:
            mock.membership_get = mock.get(
                f"https://api.github.com/orgs/mozilla-conduit/teams/{GITHUB_PILOT_TEAM}/memberships/conduit-test-user",
                json={"state": "active", "role": "member", "url": "...."},
            )

        gh = GitHubPR(
            "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
        )
        mock_gh_generate_token.return_value = "THE_TOKEN"
        gh.set_app_credentials(app_id="THE_APP_ID", app_privkey="THE_APP_PRIVKEY")

        is_ready = gh.reviewable.ready_for_review()

        # On membership-check error, we err on the side of caution.
        if readiness_type in ["in-pilot", "error-pilot"]:
            assert mock.membership_get.call_count == 1, (
                "Should have checked author membership"
            )
            assert is_ready, f"{readiness_type} PR should be ready for review "

        else:
            assert not is_ready, f"{readiness_type} PR should be not ready for review "
            if readiness_type == "closed":
                assert "PR is closed" in caplog.text

            elif readiness_type == "draft":
                assert "PR is a draft" in caplog.text

            elif readiness_type == ("non-pilot"):
                assert mock.membership_get.call_count == 1, (
                    "Should have checked author membership"
                )
                assert "Author is not part of the pilot" in caplog.text


def _mutate_pr_metadata(response: str, pattern: str, repl: str):
    return response.replace(pattern, repl)
