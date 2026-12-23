import io
import json
import logging
import pathlib
import sys
from collections.abc import Callable
from typing import Any
from unittest import mock
from unittest.mock import Mock, PropertyMock, patch

import pytest
import requests

from reviewer_selector import cli
from reviewer_selector.cli import get_env_secret, get_tc_secret
from reviewer_selector.phabricator import PhabricatorRevision
from reviewer_selector.review import GroupReviewer
from reviewer_selector.rules import Rules
from tests.phabricator_double import PhabricatorDouble

MAIN_SCRIPT = "reviewer-selector"


def test_no_arguments(sample_diff: str, capsys: pytest.CaptureFixture):

    with pytest.raises(SystemExit, match="2"):
        _ = _run_cli([], sample_diff, capsys)

    outerr = capsys.readouterr()

    assert "arguments are required: rules_file" in outerr.err


def test_full_flow(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff: str,
):
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    outerr = _run_cli([rules_path], sample_diff, capsys)

    assert outerr.out.strip() == "#ent:fluent-reviewers #fluent-reviewers"


@mock.patch("logging.basicConfig")
@pytest.mark.parametrize(
    "logging_arg,expected_log_level",
    (
        ("--verbose", logging.INFO),
        ("--debug", logging.DEBUG),
    ),
)
def test_cli_log_level(
    mock_logging_basicconfig: mock.Mock,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff: str,
    logging_arg: str,
    expected_log_level: int,
):
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    _run_cli([logging_arg, rules_path], sample_diff, capsys)
    _, args = mock_logging_basicconfig.call_args_list[0]
    assert args["level"] == expected_log_level


@pytest.mark.parametrize("sensitive", (True, False))
@mock.patch("logging.basicConfig", wraps=logging.basicConfig)
@mock.patch(
    "reviewer_selector.cli.StdoutReviewable.sensitive", new_callable=PropertyMock
)
def test_cli_log_level_secure(
    mock_reviewable: mock.Mock,
    mock_logging_basicconfig: mock.Mock,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_patch: str,
    caplog: pytest.LogCaptureFixture,
    sensitive: bool,
):
    # We need to force the level before the first run of basicConfig,
    # because it doesn't have force=True.
    # The level should be reset by the second call for sensitive Reviewables.
    caplog.set_level(logging.DEBUG)

    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    files = ["remote/test.ftl"]  # from sample_patch
    reviewers = [
        "ent:lando-reviewers",  # commit message from sample_patch
        "fluent-reviewers",  # H1 from sample_rules_data
        "jsmith",  # H2 from sample_rules_data
        "ent:fluent-reviewers",  # H4 from sample_rules_data
    ]
    rules = ["H1", "H2", "H4"]

    mock_reviewable.return_value = sensitive

    _run_cli(
        [
            "--debug",  # Overriden by the caplog level.
            rules_path,
        ],
        sample_patch,
        capsys,
    )

    if sensitive:
        assert mock_logging_basicconfig.call_count == 2, (
            "logging.basicConfig should have been called a second time"
        )
        assert mock_logging_basicconfig.call_args == mock.call(
            level=logging.WARNING, force=True
        ), "The last logging.basicConfig call should force the level to WARNING"
        assert (
            "Reviewable is marked sensitive. Disabling <WARNING logging" in caplog.text
        ), "<WARNING logging should have been disabled for sensitive reviewable"

        for fn in files:
            assert fn not in caplog.text, (
                f"File {fn} on sensitive Reviewable should not have been logged"
            )
        for rev in reviewers:
            assert rev not in caplog.text, (
                f"Reviewer {rev} on sensitive Reviewable should not have been logged"
            )
        for rule in rules:
            assert rule not in caplog.text, (
                f"Rule {rule} on sensitive Reviewable should not have been logged"
            )
    else:
        # Non-sensitive case to make sure the test doesn't drift with no-longer valid
        # values.
        for fn in files:
            assert fn in caplog.text, (
                f"File {fn} on non-sensitive Reviewable should have been logged; did the fixtures change?"
            )
        for rev in reviewers:
            assert rev in caplog.text, (
                f"Reviewer {rev} on non-sensitive Reviewable should have been logged; did the fixtures change?"
            )
        for rule in rules:
            assert rule in caplog.text, (
                f"Rule {rule} on non-sensitive Reviewable should have been logged; did the fixtures change?"
            )


def test_repo_filter(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff_remote: str,
):
    repo = "firefox-autoland"
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    outerr = _run_cli(
        [
            rules_path,
            "--repo",
            repo,
        ],
        sample_diff_remote,
        capsys,
    )

    assert outerr.out.strip() == "jsmith-gh", (
        f"The rules for firefox-autoland should have been applied for {repo}"
    )


def test_group_prefix(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff: str,
):
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    outerr = _run_cli(
        [rules_path, "--group-prefix", "@"],
        sample_diff,
        capsys,
    )

    assert outerr.out.strip() == "@ent:fluent-reviewers @fluent-reviewers"


@mock.patch("reviewer_selector.review.Reviewable.ready_for_review")
def test_reviewable_not_ready_for_review(
    mock_ready_for_review: Mock,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    caplog: pytest.LogCaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff: str,
):
    mock_ready_for_review.return_value = False

    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    _run_cli([rules_path], sample_diff, capsys)

    assert "Reviewable is not ready for review." in caplog.text


def test_subject_reviewer(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_patch: str,
):
    rules_path = _write_rules(tmp_path / "rules.json", {})

    outerr = _run_cli(
        [rules_path, "--group-prefix", "@"],
        sample_patch,
        capsys,
    )

    assert outerr.out.strip() == "@ent:lando-reviewers!"


@mock.patch("reviewer_selector.patch.Patch.get_subject_reviewers")
@mock.patch("reviewer_selector.rules.Rules.collect_reviewers")
def test_subject_reviewer_blocking(
    mock_rules_collect_reviewers: mock.Mock,
    mock_patch_get_subject_reviewers: mock.Mock,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_patch: str,
):
    """Test that blocking and non-blocking requests for the same reviewer are flattened
    to only a blocking one."""
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    mock_patch_get_subject_reviewers.return_value = {
        GroupReviewer("ent:lando-reviewers", blocking=False)
    }
    mock_rules_collect_reviewers.return_value = {
        GroupReviewer("ent:lando-reviewers", blocking=True)
    }

    outerr = _run_cli(
        [rules_path, "--group-prefix", "@"],
        sample_patch,
        capsys,
    )

    assert outerr.out.strip() == "@ent:lando-reviewers!"


#
# GitHub CLI tests
#


def test_github(
    tmp_path: pathlib.Path,
    configurable_mocked_github_request: Callable,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff: str,
):
    # Empty rules. The real ones should be coming from in-tree.
    rules_path = _write_rules(tmp_path / "rules.json", {})

    with configurable_mocked_github_request() as mock:
        patch_url = "https://github.com/mozilla-conduit/reviewer-selector/pull/18.patch"
        mock.get(patch_url, text=sample_diff)

        rules_url = "https://github.com/mozilla-conduit/reviewer-selector/raw/refs/heads/test-branch/herald_rules.json"
        mock.get(rules_url, text=json.dumps(sample_rules_data))

        outerr = _run_cli(
            [
                "--pr-url",
                "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
                rules_path,
            ],
            "",
            capsys,
        )

    assert outerr.out.strip() == "ent:fluent-reviewers fluent-reviewers"
    # Redundant assertion, but make this contract explicit.
    assert "/ent:fluent-reviewers" not in outerr.out, (
        "Enterprise team name should have been normalised"
    )


@mock.patch("reviewer_selector.GitHubPR.fetch_rules")
@mock.patch(
    "reviewer_selector.github.GitHubPatchSource.patch", new_callable=PropertyMock
)
@mock.patch("reviewer_selector.Rules.collect_reviewers")
def test_github_repo_added(
    mock_collect_reviewers: mock.Mock,
    mock_patch: mock.Mock,
    mock_fetch_rules: mock.Mock,
    tmp_path: pathlib.Path,
    configurable_mocked_github_request: Callable,
    capsys: pytest.CaptureFixture,
    sample_diff: str,
):
    # Empty rules. The real ones should be coming from in-tree.
    rules_path = _write_rules(tmp_path / "rules.json", {})

    rules_resp = requests.Response()
    rules_resp.status_code = 404
    rules_resp.encoding = "utf-8"
    mock_fetch_rules.return_value = rules_resp

    mock_patch.return_value = sample_diff

    with configurable_mocked_github_request():
        _run_cli(
            [
                rules_path,
                "--pr-url",
                "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
            ],
            "",
            capsys,
        )

    assert "reviewer-selector-test-branch" in mock_collect_reviewers.call_args[0][1], (
        "The GitHub repo name was not passed to the Rules.collect_reviewers method"
    )
    assert "reviewer-selector-main" in mock_collect_reviewers.call_args[0][1], (
        "The GitHub main branch was not passed to the Rules.collect_reviewers method"
    )


@pytest.fixture(autouse=True)
def mock_sentry_sdk_init():
    m = mock.patch("sentry_sdk.init")
    return m


@mock.patch("reviewer_selector.taskcluster.TaskclusterConfig")
@mock.patch("reviewer_selector.taskcluster.load_secrets")
@pytest.mark.parametrize(
    "env,secret,expected",
    (
        (None, None, None),
        ("env", None, "env"),
        (None, "secret", "secret"),
        ("env", "secret", "env"),
    ),
)
def test_get_env_secret(
    mock_tc_load_secrets: mock.Mock,
    _mock_tc_taskclusterconfig: mock.Mock,
    monkeypatch: pytest.MonkeyPatch,
    env: str | None,
    secret: str | None,
    expected: str | None,
):
    var_name = "TEST_VAR"

    if env:
        monkeypatch.setenv(var_name, env)

    if secret:
        mock_tc_load_secrets.return_value = {var_name: secret}
    else:
        mock_tc_load_secrets.return_value = None

    assert get_env_secret(mock.Mock(), var_name) == expected


@mock.patch("reviewer_selector.github.GitHubApp")
@mock.patch("reviewer_selector.taskcluster.TaskclusterConfig")
@mock.patch("reviewer_selector.taskcluster.load_secrets")
@pytest.mark.parametrize(
    "env_github_token,env_gh_token,env_app_id,env_app_privkey,env_tc_secret_id,tc_app_id,tc_app_privkey,expected_app_credentials,needs_tc_secrets,env_sentry_dsn,tc_sentry_dsn,needs_tc_sentry_dsn",
    (
        (
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            ("", ""),
            False,
            "http://user@pass@ENV_SENTRY_DSN/42",
            "",
            False,
        ),
        (
            "",
            "",
            "",
            "",
            "",
            "TC_APP_ID",
            "TC_APP_PRIVKEY",
            ("", ""),
            False,
            "http://user@pass@ENV_SENTRY_DSN/42",
            "",
            False,
        ),
        # Support immediate GitHub tokens.
        (
            "GITHUB_TOKEN",
            "",
            "",
            "",
            "",
            "",
            "",
            ("", "", "GITHUB_TOKEN"),
            False,
            "http://user@pass@ENV_SENTRY_DSN/42",
            "",
            False,
        ),
        (
            "",
            "GH_TOKEN",
            "",
            "",
            "",
            "",
            "",
            ("", "", "GH_TOKEN"),
            False,
            "http://user@pass@ENV_SENTRY_DSN/42",
            "",
            False,
        ),
        # TC secrets are used only if env missing.
        (
            "",
            "",
            "ENV_APP_ID",
            "ENV_APP_PRIVKEY",
            "ENV_TC_SECRET_ID",
            "TC_APP_ID",
            "TC_APP_PRIVKEY",
            ("ENV_APP_ID", "ENV_APP_PRIVKEY"),
            False,
            "http://user@pass@ENV_SENTRY_DSN/42",
            "",
            False,
        ),
        (
            "",
            "",
            "",
            "",
            "ENV_TC_SECRET_ID",
            "TC_APP_ID",
            "TC_APP_PRIVKEY",
            ("TC_APP_ID", "TC_APP_PRIVKEY"),
            True,
            "http://user@pass@ENV_SENTRY_DSN/42",
            "",
            False,
        ),
        # Some env takes priority over TC secrets.
        (
            "",
            "",
            "ENV_APP_ID",
            "",
            "ENV_TC_SECRET_ID",
            "TC_APP_ID",
            "TC_APP_PRIVKEY",
            ("ENV_APP_ID", "TC_APP_PRIVKEY"),
            True,
            "http://user@pass@ENV_SENTRY_DSN/42",
            "",
            False,
        ),
        (
            "",
            "",
            "",
            "ENV_APP_PRIVKEY",
            "ENV_TC_SECRET_ID",
            "TC_APP_ID",
            "TC_APP_PRIVKEY",
            ("TC_APP_ID", "ENV_APP_PRIVKEY"),
            True,
            "http://user@pass@ENV_SENTRY_DSN/42",
            "",
            False,
        ),
        (
            "",
            "",
            "",
            "ENV_APP_PRIVKEY",
            "ENV_TC_SECRET_ID",
            "TC_APP_ID",
            "TC_APP_PRIVKEY",
            ("TC_APP_ID", "ENV_APP_PRIVKEY"),
            True,
            "",
            "http://user@pass@TC_SENTRY_DSN/42",
            True,
        ),
    ),
)
def test_github_env(
    mock_tc_load_secrets: mock.Mock,
    _mock_tc_taskclusterconfig: mock.Mock,
    mock_github_app: mock.Mock,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    configurable_mocked_github_request: Callable,
    capsys: pytest.CaptureFixture,
    sample_rules_data: str,
    sample_diff: str,
    env_github_token: str,
    env_gh_token: str,
    env_app_id: str,
    env_app_privkey: str,
    env_tc_secret_id: str,
    tc_app_id: str,
    tc_app_privkey: str,
    expected_app_credentials: tuple[str, str],
    needs_tc_secrets: bool,
    env_sentry_dsn: str,
    tc_sentry_dsn: str,
    needs_tc_sentry_dsn: bool,
    caplog: pytest.LogCaptureFixture,
):
    """Test precedence between environment and TC secrets, including for incomplete data."""
    rules_path = _write_rules(tmp_path / "rules.json", {})

    monkeypatch.setenv("GITHUB_TOKEN", env_github_token)
    monkeypatch.setenv("GH_TOKEN", env_gh_token)
    monkeypatch.setenv("GITHUB_APP_ID", env_app_id)
    monkeypatch.setenv("GITHUB_APP_PRIVKEY", env_app_privkey)
    monkeypatch.setenv("TC_SECRET_ID", env_tc_secret_id)
    monkeypatch.setenv("SENTRY_DSN", env_sentry_dsn)
    mock_tc_load_secrets.return_value = {
        "GITHUB_APP_ID": tc_app_id,
        "GITHUB_APP_PRIVKEY": tc_app_privkey,
        "SENTRY_DSN": tc_sentry_dsn,
    }

    with configurable_mocked_github_request() as mock:
        patch_url = "https://github.com/mozilla-conduit/reviewer-selector/pull/18.patch"
        mock.get(patch_url, text=sample_diff)

        rules_url = "https://github.com/mozilla-conduit/reviewer-selector/raw/refs/heads/test-branch/herald_rules.json"
        mock.get(rules_url, text=json.dumps(sample_rules_data))

        requested_reviewers_url = "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/requested_reviewers"
        mock_requested_reviewers = mock.post(requested_reviewers_url, text="{}")

        _run_cli(
            [
                rules_path,
                "--pr-url",
                "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
            ],
            "",
            capsys,
        )

    if (has_app_creds := all(expected_app_credentials)) or any(
        [env_github_token, env_gh_token]
    ):
        if has_app_creds:
            mock_github_app.assert_called_with(
                *expected_app_credentials, "mozilla-conduit", "reviewer-selector"
            )
        # Initial check, check after adding, and final check at the end.
        assert mock_requested_reviewers.call_count == 3, (
            "Incorrect number of requests to the requested reviewers endpoint"
        )
        requested_reviewers_request = mock_requested_reviewers.request_history[0].json()
        assert requested_reviewers_request.get("reviewers", None) == [], (
            "Incorrect payload in request the requested reviewers endpoint"
        )
        for team in ["fluent-reviewers", "ent:fluent-reviewers"]:
            assert team in requested_reviewers_request.get("team_reviewers", []), (
                f"Missing {team} in request the requested reviewers endpoint"
            )
    else:
        assert mock_github_app.call_count == 0, (
            "The GitHubApp was unexpectedly initialised"
        )
        assert mock_requested_reviewers.call_count == 0, (
            "Unexpected requests to the requested reviewers endpoint were made"
        )

    if needs_tc_sentry_dsn:
        # The call is lru_cached.
        assert mock_tc_load_secrets.call_count == 1, (
            "Use of load_secrets doesn't match expectation (w/ tc_sentry_dsn)"
        )
    else:
        assert mock_tc_load_secrets.call_count == (1 if needs_tc_secrets else 0), (
            "Use of load_secrets doesn't match expectation"
        )


@patch("reviewer_selector.github.Rules")
@patch("reviewer_selector.github.GitHubReviewable.add_new_reviewers")
@patch("reviewer_selector.github.GitHubReviewable.reviewers", new_callable=PropertyMock)
@patch("reviewer_selector.cli.tc_task_url")
@pytest.mark.parametrize(
    "type", ("error", "warning", "success", "success-rule-warning")
)
def test_github_reports(
    mock_tc_task_url: Mock,
    mock_reviewers: Mock,
    mock_add_new_reviewers: Mock,
    mock_rules: Mock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    configurable_mocked_github_request: Callable,
    register_mock_issue_comment_handler: Callable,
    register_mock_check_handlers: Callable,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff: str,
    type: str,
):
    monkeypatch.setenv("GH_TOKEN", "gh_token")

    def mocked_rules(rules_dict: dict[str, Any]):
        """Build rules with a controlled errors attribute.

        Skipped for the fully successful test case.
        """
        rules = Rules(rules_dict)
        if type != "success":
            rules.errors = {"H1": ["some error", "another error"]}
        return rules

    mock_rules.side_effect = mocked_rules

    if type == "error":
        mock_add_new_reviewers.side_effect = Exception(type)
        mock_reviewers.return_value = []
    elif type == "warning":
        mock_add_new_reviewers.side_effect = Exception(type)
        # After an error, returning any non-empty set of reviewers is sufficient.
        mock_reviewers.return_value = [GroupReviewer("fluent-reviewers")]
    elif type == "success" or type == "success-rule-warning":
        mock_reviewers.return_value = [
            GroupReviewer("ent:fluent-reviewers"),
            GroupReviewer("fluent-reviewers"),
        ]
    else:
        raise ValueError(f"{type=} is not supported")

    mock_tc_task_url.return_value = "https://some.tc.url"

    # Empty rules. The real ones should be coming from in-tree.
    rules_path = _write_rules(tmp_path / "rules.json", {})

    with configurable_mocked_github_request() as mock:
        register_mock_issue_comment_handler(mock)
        register_mock_check_handlers(mock, 4, 200, {})

        patch_url = "https://github.com/mozilla-conduit/reviewer-selector/pull/18.patch"
        mock.get(patch_url, text=sample_diff)

        rules_url = "https://github.com/mozilla-conduit/reviewer-selector/raw/refs/heads/test-branch/herald_rules.json"
        mock.get(rules_url, text=json.dumps(sample_rules_data))

        _run_cli(
            [
                rules_path,
                "--pr-url",
                "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
            ],
            "",
            capsys,
        )

        assert mock_add_new_reviewers.call_count == 1

        assert mock.mock_post_check_run.call_count == 1

        additional_warnings = "\n\nIn addition, the following warnings were reported."
        rules_warnings = (
            "Some rules reported exceptions:\n\n * H1: some error; another error"
        )
        tc_trailer = "\n\n[See task in Taskcluster](https://some.tc.url)"

        check_json = mock.mock_post_check_run.request_history[0].json()
        if type == "error":
            assert check_json["conclusion"] == "failure"
            assert (
                check_json["output"]["summary"]
                == f"No reviewer currently assigned.{additional_warnings}\n\n{rules_warnings}{tc_trailer}"
            )

        if type == "warning":
            assert check_json["conclusion"] == "action_required"
            assert (
                check_json["output"]["summary"]
                == f"Not all reviewers were added.\n\nMissing/unresolved: `ent:fluent-reviewers`.\n\n{rules_warnings}{tc_trailer}"
            )

        if type == "success":
            assert check_json["conclusion"] == "success"
            assert (
                check_json["output"]["summary"]
                == f"Reviewers successfully assigned.{tc_trailer}"
            )

        if type == "success-rule-warning":
            assert check_json["conclusion"] == "action_required"
            assert check_json["output"]["summary"] == f"{rules_warnings}{tc_trailer}"


@mock.patch("reviewer_selector.review.Reviewable.report_warning")
def test_rule_error_report(
    mock_report_warning: Mock,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff: str,
):
    sample_rules_data["rules"][0]["conditions"][0]["value"] = "^/(bad regex"
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    _run_cli([rules_path], sample_diff, capsys)

    assert mock_report_warning.call_count == 1, (
        "Unexpected number of calls to report_warning"
    )
    mock_report_warning.assert_called_once_with(
        "Some rules reported exceptions:\n\n * H1: Problematic pattern: `@^/(bad regex@`",
    )


#
# Phabricator CLI tests
#


@mock.patch("reviewer_selector.phabricator.PhabricatorRevision.edit_transaction")
@pytest.mark.parametrize(
    "args",
    (
        (
            "--phabricator-revision-url",
            # "https://phabricator.services.mozilla.com/D315228",
            "http://phabricator.test/D1",
        ),
        ("--phabricator-revision-phid", "PHID-DREV-0"),
    ),
)
def test_phabricator_revision(
    mock_edit_transaction: mock.Mock,
    mock_phabricator_base_url: str,
    mock_phabricator_api_token: str,
    tmp_path: pathlib.Path,
    phabdouble: PhabricatorDouble,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
    sample_diff: str,
    args: list[str],
):
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    repo = phabdouble.repo(name="infra-testing-autoland")
    phabdouble.project("fluent-reviewers")
    phabdouble.project("ent:fluent-reviewers")
    diff = phabdouble.diff(rawdiff=sample_diff)
    phabdouble.revision(
        repo=repo, diff=diff, status=PhabricatorRevision.Status.NEEDS_REVIEW
    )

    _run_cli(
        [
            *args,
            rules_path,
        ],
        "",
        capsys,
    )

    # The PhabricatorDouble doesn't update the data based on the transactions,
    # so the next request to check if there are any reviewers still returns empty.
    # As a result, a second transaction is sent during this test, to report that no
    # reviewers are currently assigned. This as due to the test setup, and not a
    # behaviour that should be expected in this case, so we assert a bit more loosely.
    assert mock_edit_transaction.call_count > 1, (
        "Should have at least one call to edit.transation"
    )
    first_tx = mock_edit_transaction.call_args_list[0][0]

    assert first_tx[0] == "reviewers.add", "First transaction should be reviewers.add"
    assert set(first_tx[1]) == {"PHID-PROJ-0", "PHID-PROJ-1"}, (
        "reviewer.add transaction should add two reviewers"
    )


@mock.patch("reviewer_selector.cli.PHAB_SECURE_WAIT_DELAY_SECONDS")
@mock.patch("reviewer_selector.phabricator.PhabricatorRevision.from_phid")
@pytest.mark.usefixtures(
    "mock_phabricator_api_token",
    "mock_phabricator_base_url",
)
def test_phabricator_from_phid_retry_sleep(
    mock_phabrev_from_phid: mock.Mock,
    mock_phad_wait_delay: mock.Mock,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    sample_rules_data: dict[str, Any],
):
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    mock_phabrev_from_phid.side_effect = PhabricatorRevision.RevisionNotFound()
    mock_phad_wait_delay.return_value = 0

    with pytest.raises(PhabricatorRevision.RevisionNotFound):
        _run_cli(
            [
                "--phabricator-revision-phid",
                "PHID-DREV-0",
                rules_path,
            ],
            "",
            capsys,
        )

    assert mock_phabrev_from_phid.call_count == 2, (
        "PhabricatorRevision.from_phid should have been retried"
    )


@mock.patch("reviewer_selector.cli.PhabricatorRevision", wraps=PhabricatorRevision)
def test_phabricator_cli_overrides(
    mock_phabricator_revision: mock.Mock,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture,
    phabdouble: PhabricatorDouble,
    sample_rules_data: dict[str, Any],
):
    rules_path = _write_rules(tmp_path / "rules.json", sample_rules_data)

    repo = phabdouble.repo(name="infra-testing-autoland")
    phabdouble.revision(repo=repo, status=PhabricatorRevision.Status.DRAFT)

    args = (
        "--phabricator-base-url",
        "http://other-phabricator",
        "--phabricator-api-token",
        "other-token",
        "--phabricator-revision-phid",
        "PHID-DREV-0",
    )

    _run_cli(
        [
            *args,
            rules_path,
        ],
        "",
        capsys,
    )

    assert mock_phabricator_revision.method_calls == [
        mock.call.from_phid("http://other-phabricator", "PHID-DREV-0", "other-token")
    ], "The revision should have been initialised from CLI arguments"


#
# Test utilities
#


def _write_rules(rules_path: pathlib.Path, rules_data: dict) -> str:
    with rules_path.open(mode="w") as f:
        json.dump(rules_data, f)

    return str(rules_path)


def _run_cli(args: list[str], stdin: str, capsys: pytest.CaptureFixture):
    """Run the cli entry point in the same process to record coverage."""

    get_tc_secret.cache_clear()

    with (
        mock.patch.object(sys, "argv", [MAIN_SCRIPT] + args),
        mock.patch.object(sys, "stdin", io.StringIO(stdin)),
    ):
        cli()

    return capsys.readouterr()
