from collections.abc import Callable, Generator
from typing import Any
from unittest import mock

import pytest
import requests
import requests_mock

from reviewer_selector.github import GITHUB_CHECK_NAME

from .phabricator_double import PhabricatorDouble

#
# DIFF FIXTURES
#


SAMPLE_DIFF = """\
diff --git a/locales/en/messages.ftl b/locales/en/messages.ftl
index 1234567..abcdefg 100644
--- a/locales/en/messages.ftl
+++ b/locales/en/messages.ftl
@@ -1,3 +1,4 @@
+new-message = Hello
 old-message = World
"""


@pytest.fixture
def sample_diff() -> str:
    return SAMPLE_DIFF


SAMPLE_DIFF_MULTIPLE_FILES = """\
diff --git a/file1.py b/file1.py
index 1234567..abcdefg 100644
--- a/file1.py
+++ b/file1.py
@@ -1 +1 @@
-old
+new
diff --git a/dir/file2.js b/dir/file2.js
index 1234567..abcdefg 100644
--- a/dir/file2.js
+++ b/dir/file2.js
@@ -1 +1 @@
-old
+new
"""


@pytest.fixture
def sample_diff_multiple_files() -> str:
    return SAMPLE_DIFF_MULTIPLE_FILES


SAMPLE_DIFF_REMOTE = """\
diff --git a/remote/protocol.js b/remote/protocol.js
index 1234567..abcdefg 100644
--- a/remote/protocol.js
+++ b/remote/protocol.js
@@ -1 +1 @@
-old
+new
"""


@pytest.fixture
def sample_diff_remote() -> str:
    """A diff changing a file in the remote/ subdirectory."""
    return SAMPLE_DIFF_REMOTE


SAMPLE_PATCH = """\
From d633a65852a20879289e0e1f613b8efb5f9cc9be Mon Sep 17 00:00:00 2001
From: Olivier Mehani <omehani@mozilla.com>
Date: Tue, 14 Jul 2026 17:48:35 +1000
Subject: [PATCH] patch: support parsing r? from subject line r?#ent:lando-reviewers! (bug 2023719)

---
 remote/test.ftl | 2 +-
 1 file changed, 1 insertion(+), 1 deletion(-)

diff --git a/remote/test.ftl b/remote/test.ftl
index 529d85073f838..ead51b49da5ef 100644
--- a/remote/test.ftl
+++ b/remote/test.ftl
@@ -1 +1 @@
-14b4db08-8232-471e-8ba6-d9467607ef9f
+49fdaf00-2d64-41e9-86e3-cb5aec774930
"""


@pytest.fixture
def sample_patch() -> str:
    """A patch with metadata header."""
    return SAMPLE_PATCH


@pytest.fixture(autouse=True)
def hide_env_variables(
    monkeypatch: pytest.MonkeyPatch,
):
    """Shield the tests from real env variables."""
    for varname in [
        "GITHUB_APP_ID",
        "GITHUB_APP_PRIVKEY",
        "GITHUB_TOKEN",
        "GH_TOKEN",
        "SENTRY_DSN",
        "TASKCLUSTER_ROOT_URL",
        "TC_SECRET_ID",
    ]:
        monkeypatch.delenv(varname, raising=False)


#
# GITHUB FIXTURES
#
# JSON strings have been beautified and indented for legibility.
#


@pytest.fixture
def mock_gh_generate_token() -> Generator[mock.Mock]:
    with mock.patch("reviewer_selector.github.GitHubApp.generate_token") as m:
        m.return_value = "THE_TOKEN"
        yield m


GITHUB_API_PARTIAL_USER = """\
{
  "login": "test-reviewer",
  "id": 42,
  "node_id": "MDQ6VXNlcjQyCg==",
  "avatar_url": "https://avatars.githubusercontent.com/u/42?v=4",
  "gravatar_id": "",
  "url": "https://api.github.com/users/test-reviewer",
  "html_url": "https://github.com/test-reviewer",
  "followers_url": "https://api.github.com/users/test-reviewer/followers",
  "following_url": "https://api.github.com/users/test-reviewer/following{/other_user}",
  "gists_url": "https://api.github.com/users/test-reviewer/gists{/gist_id}",
  "starred_url": "https://api.github.com/users/test-reviewer/starred{/owner}{/repo}",
  "subscriptions_url": "https://api.github.com/users/test-reviewer/subscriptions",
  "organizations_url": "https://api.github.com/users/test-reviewer/orgs",
  "repos_url": "https://api.github.com/users/test-reviewer/repos",
  "events_url": "https://api.github.com/users/test-reviewer/events{/privacy}",
  "received_events_url": "https://api.github.com/users/test-reviewer/received_events",
  "type": "User",
  "user_view_type": "public",
  "site_admin": false
}
"""

GITHUB_API_RESPONSE_PULL_REQUEST = (
    """\
{
  "url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18",
  "id": 3801479461,
  "node_id": "PR_kwDORk2QWs7ilfkl",
  "html_url": "https://github.com/mozilla-conduit/reviewer-selector/pull/18",
  "diff_url": "https://github.com/mozilla-conduit/reviewer-selector/pull/18.diff",
  "patch_url": "https://github.com/mozilla-conduit/reviewer-selector/pull/18.patch",
  "issue_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/18",
  "number": 18,
  "state": "open",
  "locked": false,
  "title": "reviewer_selector: add GitHub Site support (bug 2030600)",
  "user": {
    "login": "conduit-test-user",
    "id": 1337,
    "node_id": "MDQ6VXNlcjEzMzc=",
    "avatar_url": "https://avatars.githubusercontent.com/u/1337?v=4",
    "gravatar_id": "",
    "url": "https://api.github.com/users/conduit-test-user",
    "html_url": "https://github.com/conduit-test-user",
    "followers_url": "https://api.github.com/users/conduit-test-user/followers",
    "following_url": "https://api.github.com/users/conduit-test-user/following{/other_user}",
    "gists_url": "https://api.github.com/users/conduit-test-user/gists{/gist_id}",
    "starred_url": "https://api.github.com/users/conduit-test-user/starred{/owner}{/repo}",
    "subscriptions_url": "https://api.github.com/users/conduit-test-user/subscriptions",
    "organizations_url": "https://api.github.com/users/conduit-test-user/orgs",
    "repos_url": "https://api.github.com/users/conduit-test-user/repos",
    "events_url": "https://api.github.com/users/conduit-test-user/events{/privacy}",
    "received_events_url": "https://api.github.com/users/conduit-test-user/received_events",
    "type": "User",
    "user_view_type": "public",
    "site_admin": false
  },
  "body": null,
  "created_at": "2026-06-04T08:01:22Z",
  "updated_at": "2026-06-10T05:18:28Z",
  "closed_at": null,
  "merged_at": null,
  "merge_commit_sha": "cc4d7465a33b2bec63827d0f1bab942543f37ab4",
  "assignees": [

  ],
  "requested_reviewers": ["""
    + GITHUB_API_PARTIAL_USER
    + """\
  ],
  "requested_teams": [

  ],
  "labels": [

  ],
  "milestone": null,
  "draft": false,
  "commits_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/commits",
  "review_comments_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/comments",
  "review_comment_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/comments{/number}",
  "comments_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/18/comments",
  "statuses_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/statuses/5c9487af01e52713fc6cb60b4177ce407ed4fe7f",
  "head": {
    "label": "mozilla-conduit:bug2030600/github-parameters-simplification",
    "ref": "bug2030600/github-parameters-simplification",
    "sha": "5c9487af01e52713fc6cb60b4177ce407ed4fe7f",
    "user": {
      "login": "mozilla-conduit",
      "id": 25333391,
      "node_id": "MDEyOk9yZ2FuaXphdGlvbjI1MzMzMzkx",
      "avatar_url": "https://avatars.githubusercontent.com/u/25333391?v=4",
      "gravatar_id": "",
      "url": "https://api.github.com/users/mozilla-conduit",
      "html_url": "https://github.com/mozilla-conduit",
      "followers_url": "https://api.github.com/users/mozilla-conduit/followers",
      "following_url": "https://api.github.com/users/mozilla-conduit/following{/other_user}",
      "gists_url": "https://api.github.com/users/mozilla-conduit/gists{/gist_id}",
      "starred_url": "https://api.github.com/users/mozilla-conduit/starred{/owner}{/repo}",
      "subscriptions_url": "https://api.github.com/users/mozilla-conduit/subscriptions",
      "organizations_url": "https://api.github.com/users/mozilla-conduit/orgs",
      "repos_url": "https://api.github.com/users/mozilla-conduit/repos",
      "events_url": "https://api.github.com/users/mozilla-conduit/events{/privacy}",
      "received_events_url": "https://api.github.com/users/mozilla-conduit/received_events",
      "type": "Organization",
      "user_view_type": "public",
      "site_admin": false
    },
    "repo": {
      "id": 1179488346,
      "node_id": "R_kgDORk2QWg",
      "name": "reviewer-selector",
      "full_name": "mozilla-conduit/reviewer-selector",
      "private": false,
      "owner": {
        "login": "mozilla-conduit",
        "id": 25333391,
        "node_id": "MDEyOk9yZ2FuaXphdGlvbjI1MzMzMzkx",
        "avatar_url": "https://avatars.githubusercontent.com/u/25333391?v=4",
        "gravatar_id": "",
        "url": "https://api.github.com/users/mozilla-conduit",
        "html_url": "https://github.com/mozilla-conduit",
        "followers_url": "https://api.github.com/users/mozilla-conduit/followers",
        "following_url": "https://api.github.com/users/mozilla-conduit/following{/other_user}",
        "gists_url": "https://api.github.com/users/mozilla-conduit/gists{/gist_id}",
        "starred_url": "https://api.github.com/users/mozilla-conduit/starred{/owner}{/repo}",
        "subscriptions_url": "https://api.github.com/users/mozilla-conduit/subscriptions",
        "organizations_url": "https://api.github.com/users/mozilla-conduit/orgs",
        "repos_url": "https://api.github.com/users/mozilla-conduit/repos",
        "events_url": "https://api.github.com/users/mozilla-conduit/events{/privacy}",
        "received_events_url": "https://api.github.com/users/mozilla-conduit/received_events",
        "type": "Organization",
        "user_view_type": "public",
        "site_admin": false
      },
      "html_url": "https://github.com/mozilla-conduit/reviewer-selector",
      "description": "Select reviewers based on a diff and a set of rules",
      "fork": false,
      "url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector",
      "forks_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/forks",
      "keys_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/keys{/key_id}",
      "collaborators_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/collaborators{/collaborator}",
      "teams_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/teams",
      "hooks_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/hooks",
      "issue_events_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/events{/number}",
      "events_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/events",
      "assignees_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/assignees{/user}",
      "branches_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/branches{/branch}",
      "tags_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/tags",
      "blobs_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/blobs{/sha}",
      "git_tags_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/tags{/sha}",
      "git_refs_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/refs{/sha}",
      "trees_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/trees{/sha}",
      "statuses_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/statuses/{sha}",
      "languages_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/languages",
      "stargazers_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/stargazers",
      "contributors_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/contributors",
      "subscribers_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/subscribers",
      "subscription_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/subscription",
      "commits_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/commits{/sha}",
      "git_commits_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/commits{/sha}",
      "comments_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/comments{/number}",
      "issue_comment_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/comments{/number}",
      "contents_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/contents/{+path}",
      "compare_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/compare/{base}...{head}",
      "merges_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/merges",
      "archive_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/{archive_format}{/ref}",
      "downloads_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/downloads",
      "issues_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues{/number}",
      "pulls_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls{/number}",
      "milestones_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/milestones{/number}",
      "notifications_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/notifications{?since,all,participating}",
      "labels_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/labels{/name}",
      "releases_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/releases{/id}",
      "deployments_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/deployments",
      "created_at": "2026-03-12T04:31:36Z",
      "updated_at": "2026-06-10T01:03:33Z",
      "pushed_at": "2026-06-10T07:21:44Z",
      "git_url": "git://github.com/mozilla-conduit/reviewer-selector.git",
      "ssh_url": "git@github.com:mozilla-conduit/reviewer-selector.git",
      "clone_url": "https://github.com/mozilla-conduit/reviewer-selector.git",
      "svn_url": "https://github.com/mozilla-conduit/reviewer-selector",
      "homepage": "",
      "size": 488,
      "stargazers_count": 1,
      "watchers_count": 1,
      "language": "Python",
      "has_issues": false,
      "has_projects": false,
      "has_downloads": true,
      "has_wiki": false,
      "has_pages": false,
      "has_discussions": false,
      "forks_count": 2,
      "mirror_url": null,
      "archived": false,
      "disabled": false,
      "open_issues_count": 3,
      "license": {
        "key": "mpl-2.0",
        "name": "Mozilla Public License 2.0",
        "spdx_id": "MPL-2.0",
        "url": "https://api.github.com/licenses/mpl-2.0",
        "node_id": "MDc6TGljZW5zZTE0"
      },
      "allow_forking": true,
      "is_template": false,
      "web_commit_signoff_required": false,
      "has_pull_requests": true,
      "pull_request_creation_policy": "all",
      "topics": [

      ],
      "visibility": "public",
      "forks": 2,
      "open_issues": 3,
      "watchers": 1,
      "default_branch": "test-branch"
    }
  },
  "base": {
    "label": "mozilla-conduit:test-branch",
    "ref": "test-branch",
    "sha": "1827bbb5e31c8a1b5f57e68fb5a65e85d9808b6e",
    "user": {
      "login": "mozilla-conduit",
      "id": 25333391,
      "node_id": "MDEyOk9yZ2FuaXphdGlvbjI1MzMzMzkx",
      "avatar_url": "https://avatars.githubusercontent.com/u/25333391?v=4",
      "gravatar_id": "",
      "url": "https://api.github.com/users/mozilla-conduit",
      "html_url": "https://github.com/mozilla-conduit",
      "followers_url": "https://api.github.com/users/mozilla-conduit/followers",
      "following_url": "https://api.github.com/users/mozilla-conduit/following{/other_user}",
      "gists_url": "https://api.github.com/users/mozilla-conduit/gists{/gist_id}",
      "starred_url": "https://api.github.com/users/mozilla-conduit/starred{/owner}{/repo}",
      "subscriptions_url": "https://api.github.com/users/mozilla-conduit/subscriptions",
      "organizations_url": "https://api.github.com/users/mozilla-conduit/orgs",
      "repos_url": "https://api.github.com/users/mozilla-conduit/repos",
      "events_url": "https://api.github.com/users/mozilla-conduit/events{/privacy}",
      "received_events_url": "https://api.github.com/users/mozilla-conduit/received_events",
      "type": "Organization",
      "user_view_type": "public",
      "site_admin": false
    },
    "repo": {
      "id": 1179488346,
      "node_id": "R_kgDORk2QWg",
      "name": "reviewer-selector",
      "full_name": "mozilla-conduit/reviewer-selector",
      "private": false,
      "owner": {
        "login": "mozilla-conduit",
        "id": 25333391,
        "node_id": "MDEyOk9yZ2FuaXphdGlvbjI1MzMzMzkx",
        "avatar_url": "https://avatars.githubusercontent.com/u/25333391?v=4",
        "gravatar_id": "",
        "url": "https://api.github.com/users/mozilla-conduit",
        "html_url": "https://github.com/mozilla-conduit",
        "followers_url": "https://api.github.com/users/mozilla-conduit/followers",
        "following_url": "https://api.github.com/users/mozilla-conduit/following{/other_user}",
        "gists_url": "https://api.github.com/users/mozilla-conduit/gists{/gist_id}",
        "starred_url": "https://api.github.com/users/mozilla-conduit/starred{/owner}{/repo}",
        "subscriptions_url": "https://api.github.com/users/mozilla-conduit/subscriptions",
        "organizations_url": "https://api.github.com/users/mozilla-conduit/orgs",
        "repos_url": "https://api.github.com/users/mozilla-conduit/repos",
        "events_url": "https://api.github.com/users/mozilla-conduit/events{/privacy}",
        "received_events_url": "https://api.github.com/users/mozilla-conduit/received_events",
        "type": "Organization",
        "user_view_type": "public",
        "site_admin": false
      },
      "html_url": "https://github.com/mozilla-conduit/reviewer-selector",
      "description": "Select reviewers based on a diff and a set of rules",
      "fork": false,
      "url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector",
      "forks_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/forks",
      "keys_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/keys{/key_id}",
      "collaborators_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/collaborators{/collaborator}",
      "teams_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/teams",
      "hooks_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/hooks",
      "issue_events_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/events{/number}",
      "events_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/events",
      "assignees_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/assignees{/user}",
      "branches_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/branches{/branch}",
      "tags_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/tags",
      "blobs_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/blobs{/sha}",
      "git_tags_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/tags{/sha}",
      "git_refs_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/refs{/sha}",
      "trees_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/trees{/sha}",
      "statuses_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/statuses/{sha}",
      "languages_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/languages",
      "stargazers_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/stargazers",
      "contributors_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/contributors",
      "subscribers_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/subscribers",
      "subscription_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/subscription",
      "commits_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/commits{/sha}",
      "git_commits_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/commits{/sha}",
      "comments_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/comments{/number}",
      "issue_comment_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/comments{/number}",
      "contents_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/contents/{+path}",
      "compare_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/compare/{base}...{head}",
      "merges_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/merges",
      "archive_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/{archive_format}{/ref}",
      "downloads_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/downloads",
      "issues_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues{/number}",
      "pulls_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls{/number}",
      "milestones_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/milestones{/number}",
      "notifications_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/notifications{?since,all,participating}",
      "labels_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/labels{/name}",
      "releases_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/releases{/id}",
      "deployments_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/deployments",
      "created_at": "2026-03-12T04:31:36Z",
      "updated_at": "2026-06-10T01:03:33Z",
      "pushed_at": "2026-06-10T07:21:44Z",
      "git_url": "git://github.com/mozilla-conduit/reviewer-selector.git",
      "ssh_url": "git@github.com:mozilla-conduit/reviewer-selector.git",
      "clone_url": "https://github.com/mozilla-conduit/reviewer-selector.git",
      "svn_url": "https://github.com/mozilla-conduit/reviewer-selector",
      "homepage": "",
      "size": 488,
      "stargazers_count": 1,
      "watchers_count": 1,
      "language": "Python",
      "has_issues": false,
      "has_projects": false,
      "has_downloads": true,
      "has_wiki": false,
      "has_pages": false,
      "has_discussions": false,
      "forks_count": 2,
      "mirror_url": null,
      "archived": false,
      "disabled": false,
      "open_issues_count": 3,
      "license": {
        "key": "mpl-2.0",
        "name": "Mozilla Public License 2.0",
        "spdx_id": "MPL-2.0",
        "url": "https://api.github.com/licenses/mpl-2.0",
        "node_id": "MDc6TGljZW5zZTE0"
      },
      "allow_forking": true,
      "is_template": false,
      "web_commit_signoff_required": false,
      "has_pull_requests": true,
      "pull_request_creation_policy": "all",
      "topics": [

      ],
      "visibility": "public",
      "forks": 2,
      "open_issues": 3,
      "watchers": 1,
      "default_branch": "test-branch"
    }
  },
  "_links": {
    "self": {
      "href": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18"
    },
    "html": {
      "href": "https://github.com/mozilla-conduit/reviewer-selector/pull/18"
    },
    "issue": {
      "href": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/18"
    },
    "comments": {
      "href": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/18/comments"
    },
    "review_comments": {
      "href": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/comments"
    },
    "review_comment": {
      "href": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/comments{/number}"
    },
    "commits": {
      "href": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/commits"
    },
    "statuses": {
      "href": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/statuses/5c9487af01e52713fc6cb60b4177ce407ed4fe7f"
    }
  },
  "author_association": "MEMBER",
  "auto_merge": null,
  "assignee": null,
  "active_lock_reason": null,
  "merged": false,
  "mergeable": true,
  "rebaseable": false,
  "mergeable_state": "clean",
  "merged_by": null,
  "comments": 0,
  "review_comments": 6,
  "maintainer_can_modify": false,
  "commits": 4,
  "additions": 132,
  "deletions": 21,
  "changed_files": 6
}
"""
)

GITHUB_API_RESPONSE_PULL_REQUEST_REQUESTED_REVIEWERS = (
    """\
{
  "users": ["""
    + GITHUB_API_PARTIAL_USER
    + """\
  ],
  "teams": [
  ]
}
"""
)

GITHUB_API_RESPONSE_PULL_REQUEST_REVIEWS = """\
[
  {
    "_links": {
      "html": {
        "href": "https://github.com/mozilla-conduit/reviewer-selector/pull/18#pullrequestreview-5439437173"
      },
      "pull_request": {
        "href": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18"
      }
    },
    "author_association": "MEMBER",
    "body": "",
    "commit_id": "d47d4e43a03f44864d8df7f320faee6a0081e1c5",
    "html_url": "https://github.com/mozilla-conduit/reviewer-selector/pull/18#pullrequestreview-5439437173",
    "id": 5439437173,
    "node_id": "PRR_kwDOKrAYJc8AAAABRDc5dQ",
    "pull_request_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18",
    "state": "COMMENTED",
    "submitted_at": "2026-10-07T08:11:32Z",
    "user": {
      "avatar_url": "https://avatars.githubusercontent.com/u/1337?v=4",
      "events_url": "https://api.github.com/users/already-reviewed/events{/privacy}",
      "followers_url": "https://api.github.com/users/already-reviewed/followers",
      "following_url": "https://api.github.com/users/already-reviewed/following{/other_user}",
      "gists_url": "https://api.github.com/users/already-reviewed/gists{/gist_id}",
      "gravatar_id": "",
      "html_url": "https://github.com/already-reviewed",
      "id": 1337,
      "login": "already-reviewed",
      "node_id": "MDQ6VXNlcjEzMzcK",
      "organizations_url": "https://api.github.com/users/already-reviewed/orgs",
      "received_events_url": "https://api.github.com/users/already-reviewed/received_events",
      "repos_url": "https://api.github.com/users/already-reviewed/repos",
      "site_admin": false,
      "starred_url": "https://api.github.com/users/already-reviewed/starred{/owner}{/repo}",
      "subscriptions_url": "https://api.github.com/users/already-reviewed/subscriptions",
      "type": "User",
      "url": "https://api.github.com/users/already-reviewed",
      "user_view_type": "public"
    }
  }
]
"""


GITHUB_API_RESPONSE_REPO = """\
{
    "allow_auto_merge": false,
    "allow_forking": true,
    "allow_merge_commit": false,
    "allow_rebase_merge": false,
    "allow_squash_merge": true,
    "allow_update_branch": true,
    "archive_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/{archive_format}{/ref}",
    "archived": false,
    "assignees_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/assignees{/user}",
    "blobs_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/blobs{/sha}",
    "branches_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/branches{/branch}",
    "clone_url": "https://github.com/mozilla-conduit/reviewer-selector.git",
    "collaborators_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/collaborators{/collaborator}",
    "comments_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/comments{/number}",
    "commits_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/commits{/sha}",
    "compare_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/compare/{base}...{head}",
    "contents_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/contents/{+path}",
    "contributors_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/contributors",
    "created_at": "2026-03-12T04:31:36Z",
    "custom_properties": {
        "circleci": "false",
        "github_actions": "true",
        "github_actions_lockfile": "false",
        "ssdlc_code_security_analysis_workflow": "false",
        "ssdlc_sbom_workflow": "true"
    },
    "default_branch": "main",
    "delete_branch_on_merge": true,
    "deployments_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/deployments",
    "description": "Select reviewers based on a diff and a set of rules",
    "disabled": false,
    "downloads_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/downloads",
    "events_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/events",
    "fork": false,
    "forks": 3,
    "forks_count": 3,
    "forks_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/forks",
    "full_name": "mozilla-conduit/reviewer-selector",
    "git_commits_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/commits{/sha}",
    "git_refs_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/refs{/sha}",
    "git_tags_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/tags{/sha}",
    "git_url": "git://github.com/mozilla-conduit/reviewer-selector.git",
    "has_discussions": false,
    "has_downloads": false,
    "has_issues": false,
    "has_pages": false,
    "has_projects": false,
    "has_pull_requests": true,
    "has_wiki": false,
    "homepage": "",
    "hooks_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/hooks",
    "html_url": "https://github.com/mozilla-conduit/reviewer-selector",
    "id": 1179488346,
    "is_template": false,
    "issue_comment_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/comments{/number}",
    "issue_events_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/events{/number}",
    "issues_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues{/number}",
    "keys_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/keys{/key_id}",
    "labels_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/labels{/name}",
    "language": "Python",
    "languages_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/languages",
    "license": {
        "key": "mpl-2.0",
        "name": "Mozilla Public License 2.0",
        "node_id": "MDc6TGljZW5zZTE0",
        "spdx_id": "MPL-2.0",
        "url": "https://api.github.com/licenses/mpl-2.0"
    },
    "merge_commit_message": "PR_TITLE",
    "merge_commit_title": "MERGE_MESSAGE",
    "merges_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/merges",
    "milestones_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/milestones{/number}",
    "mirror_url": null,
    "name": "reviewer-selector",
    "network_count": 3,
    "node_id": "R_kgDORk2QWg",
    "notifications_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/notifications{?since,all,participating}",
    "open_issues": 14,
    "open_issues_count": 14,
    "organization": {
        "avatar_url": "https://avatars.githubusercontent.com/u/25333391?v=4",
        "events_url": "https://api.github.com/users/mozilla-conduit/events{/privacy}",
        "followers_url": "https://api.github.com/users/mozilla-conduit/followers",
        "following_url": "https://api.github.com/users/mozilla-conduit/following{/other_user}",
        "gists_url": "https://api.github.com/users/mozilla-conduit/gists{/gist_id}",
        "gravatar_id": "",
        "html_url": "https://github.com/mozilla-conduit",
        "id": 25333391,
        "login": "mozilla-conduit",
        "node_id": "MDEyOk9yZ2FuaXphdGlvbjI1MzMzMzkx",
        "organizations_url": "https://api.github.com/users/mozilla-conduit/orgs",
        "received_events_url": "https://api.github.com/users/mozilla-conduit/received_events",
        "repos_url": "https://api.github.com/users/mozilla-conduit/repos",
        "site_admin": false,
        "starred_url": "https://api.github.com/users/mozilla-conduit/starred{/owner}{/repo}",
        "subscriptions_url": "https://api.github.com/users/mozilla-conduit/subscriptions",
        "type": "Organization",
        "url": "https://api.github.com/users/mozilla-conduit",
        "user_view_type": "public"
    },
    "owner": {
        "avatar_url": "https://avatars.githubusercontent.com/u/25333391?v=4",
        "events_url": "https://api.github.com/users/mozilla-conduit/events{/privacy}",
        "followers_url": "https://api.github.com/users/mozilla-conduit/followers",
        "following_url": "https://api.github.com/users/mozilla-conduit/following{/other_user}",
        "gists_url": "https://api.github.com/users/mozilla-conduit/gists{/gist_id}",
        "gravatar_id": "",
        "html_url": "https://github.com/mozilla-conduit",
        "id": 25333391,
        "login": "mozilla-conduit",
        "node_id": "MDEyOk9yZ2FuaXphdGlvbjI1MzMzMzkx",
        "organizations_url": "https://api.github.com/users/mozilla-conduit/orgs",
        "received_events_url": "https://api.github.com/users/mozilla-conduit/received_events",
        "repos_url": "https://api.github.com/users/mozilla-conduit/repos",
        "site_admin": false,
        "starred_url": "https://api.github.com/users/mozilla-conduit/starred{/owner}{/repo}",
        "subscriptions_url": "https://api.github.com/users/mozilla-conduit/subscriptions",
        "type": "Organization",
        "url": "https://api.github.com/users/mozilla-conduit",
        "user_view_type": "public"
    },
    "permissions": {
        "admin": true,
        "maintain": true,
        "pull": true,
        "push": true,
        "triage": true
    },
    "private": false,
    "pull_request_creation_policy": "all",
    "pulls_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls{/number}",
    "pushed_at": "2026-12-22T07:38:17Z",
    "releases_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/releases{/id}",
    "security_and_analysis": {
        "dependabot_security_updates": {"status": "disabled"},
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_ai_detection": {"status": "disabled"},
        "secret_scanning_delegated_alert_dismissal": {"status": "disabled"},
        "secret_scanning_delegated_bypass": {"status": "disabled"},
        "secret_scanning_non_provider_patterns": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
        "secret_scanning_validity_checks": {"status": "enabled"}
    },
    "size": 1295,
    "squash_merge_commit_message": "PR_BODY",
    "squash_merge_commit_title": "PR_TITLE",
    "ssh_url": "git@github.com:mozilla-conduit/reviewer-selector.git",
    "stargazers_count": 2,
    "stargazers_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/stargazers",
    "statuses_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/statuses/{sha}",
    "subscribers_count": 0,
    "subscribers_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/subscribers",
    "subscription_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/subscription",
    "svn_url": "https://github.com/mozilla-conduit/reviewer-selector",
    "tags_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/tags",
    "teams_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/teams",
    "temp_clone_token": "",
    "topics": [],
    "trees_url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector/git/trees{/sha}",
    "updated_at": "2026-11-09T04:20:21Z",
    "url": "https://api.github.com/repos/mozilla-conduit/reviewer-selector",
    "use_squash_pr_title_as_default": true,
    "visibility": "public",
    "watchers": 2,
    "watchers_count": 2,
    "web_commit_signoff_required": false
}
"""


@pytest.fixture
def github_api_response_pull_request() -> str:
    """Return basic pull request metadata.

    XXX: GitHub populates the requested_teams property, but it's dependent on the
    permissions of the requester.
    """
    return GITHUB_API_RESPONSE_PULL_REQUEST


@pytest.fixture
def github_api_response_pull_request_requested_reviewers() -> str:
    """Return pull request requested_reviewers data with one user and no team."""
    return GITHUB_API_RESPONSE_PULL_REQUEST_REQUESTED_REVIEWERS


@pytest.fixture
def github_api_response_pull_request_reviews() -> str:
    """Return non-empty pull request review data with one user."""
    return GITHUB_API_RESPONSE_PULL_REQUEST_REVIEWS


@pytest.fixture
def github_api_response_repo() -> str:
    """Return repo metadata."""
    return GITHUB_API_RESPONSE_REPO


@pytest.fixture
def mocked_github_request(
    github_api_response_pull_request: str,
    github_api_response_pull_request_requested_reviewers: str,
    github_api_response_repo: str,
) -> requests_mock.Mocker:
    mock = requests_mock.Mocker()
    mock.pull_request_get = mock.get(
        "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18",
        text=github_api_response_pull_request,
    )
    mock.repo_get = mock.get(
        "https://api.github.com/repos/mozilla-conduit/reviewer-selector",
        text=github_api_response_repo,
    )
    mock.requested_reviewers_get = mock.get(
        "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/requested_reviewers",
        text=github_api_response_pull_request_requested_reviewers,
    )
    mock.reviews_get = mock.get(
        "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/reviews",
        text="[]",
    )
    return mock


@pytest.fixture
def configurable_mocked_github_request(
    mocked_github_request,
) -> Callable[[list[str], list[str]], requests_mock.Mocker]:

    def _configurable_mocked_github_request(
        initial_reviewers: list[str] | None = None,
        initial_team_reviewers: list[str] | None = None,
    ) -> requests_mock.Mocker:
        initial_reviewers = initial_reviewers or []
        initial_team_reviewers = initial_team_reviewers or []
        # We store this data locally, so the POST callback can modify it, and the changes
        # are reflected in subsequent GET callbacks.
        requested_reviewers_data = {
            "users": [{"login": r} for r in initial_reviewers],
            "teams": [{"slug": r} for r in initial_team_reviewers],
        }

        def add_reviewers_callback(
            request: requests.Request, _context: requests_mock.response._Context
        ) -> dict[str, Any]:
            """Callback implementing side-effects of add_reviewers requests in memory.

            This does not create full user/team objects, but should be enough to satisfy the
            adapter.
            """
            payload = request.json()

            for r in payload["reviewers"]:
                requested_reviewers_data["users"].append({"login": r})
            for t in payload["team_reviewers"]:
                # As of 2026-07-09, the GitHub API requires a `/ent:` prefix when adding
                # reviewers, but returns them without a leading `/`. We normalise the
                # data to the latter.
                if t.startswith("/ent:"):
                    t = t.removeprefix("/")
                requested_reviewers_data["teams"].append({"slug": t})

            return {
                "requested_reviewers": requested_reviewers_data["users"],
                "requested_teams": requested_reviewers_data["teams"],
            }

        def get_reviewers_callback(
            _request: requests.Request, _context: requests_mock.response._Context
        ):
            """Callback returning our in-memory set of reviewers."""
            return requested_reviewers_data

        mock = mocked_github_request

        # Attach sub-mock and data to the mock, for easier inspection by the caller.
        mock.requested_reviewers_post = mock.post(
            "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/requested_reviewers",
            json=add_reviewers_callback,
        )
        mock.requested_reviewers_get = mock.get(
            "https://api.github.com/repos/mozilla-conduit/reviewer-selector/pulls/18/requested_reviewers",
            json=get_reviewers_callback,
        )
        mock.requested_reviewers_data = requested_reviewers_data

        return mock

    return _configurable_mocked_github_request


@pytest.fixture
def register_mock_issue_comment_handler() -> Callable:
    """Add handlers for posting comments to the GitHub PR.

    Register the handler as `mock.mock_post_issue_comment`, for later inspection.

    Best used on the configurable_mocked_github_request.
    """

    def register_handler(mock: requests_mock.Mocker, status_code: int = 201):
        issue_comment_url = "https://api.github.com/repos/mozilla-conduit/reviewer-selector/issues/18/comments"
        mock.mock_post_issue_comment = mock.post(
            issue_comment_url,
            status_code=status_code,
            text="{}",
        )

    return register_handler


@pytest.fixture
def register_mock_check_handlers() -> Callable:
    """Add handlers for managing checks on the GitHub PR.

    Register the handlers as `mock.mock_[get|patch|post]_check_run` for later inspection.

    Best used on the configurable_mocked_github_request.
    """

    def register_handlers(
        mock: requests_mock.Mocker,
        check_id: int,
        get_status_code: int,
        get_json: dict[str, Any],
    ):
        check_url = f"https://api.github.com/repos/mozilla-conduit/reviewer-selector/commits/5c9487af01e52713fc6cb60b4177ce407ed4fe7f/check-runs?check_name={GITHUB_CHECK_NAME}&filter=latest"

        mock.mock_get_check_run = mock.get(
            check_url,
            status_code=get_status_code,
            json=get_json,
        )

        mock.mock_patch_check_run = mock.patch(
            f"https://api.github.com/repos/mozilla-conduit/{GITHUB_CHECK_NAME}/check-runs/{check_id}",
            json={
                "id": check_id,
            },
        )
        mock.mock_post_check_run = mock.post(
            f"https://api.github.com/repos/mozilla-conduit/{GITHUB_CHECK_NAME}/check-runs",
            json={
                "id": check_id,
            },
        )

    return register_handlers


@pytest.fixture
def register_mock_teams_members() -> Callable:
    """Add handlers for checking team members on the GitHub PR.

    Register the handlers as `mock.mock_get_teams_members_[empty|nonempty]` for later inspection.

    Best used on the configurable_mocked_github_request.
    """

    def register_handlers(
        mock: requests_mock.Mocker,
        nonempty_team_name: str,
        empty_team_name: str,
    ):
        # For team-emptiness checks.
        mock.mock_get_teams_members_nonempty = mock.get(
            f"https://api.github.com/orgs/mozilla-conduit/teams/{nonempty_team_name}/members",
            json=[{"login": "reviewer-user"}],
        )
        mock.mock_get_teams_members_empty = mock.get(
            f"https://api.github.com/orgs/mozilla-conduit/teams/{empty_team_name}/members",
            json=[],
        )

    return register_handlers


#
# RULES FIXTURES
#


@pytest.fixture
def sample_rules_data() -> dict[str, Any]:
    return {
        "rules": [
            {
                "id": "H1",
                "name": "H1",
                "conditions": [
                    {
                        "type": "differential-affected-files",
                        "operator": "matches-regexp",
                        "value": r"\.ftl$",
                    }
                ],
                "actions": [
                    {
                        "type": "add-reviewers",
                        "reviewers": [{"target": "fluent-reviewers", "is_group": True}],
                    }
                ],
            },
            {
                "id": "H2",
                "name": "H2",
                "conditions": [
                    {
                        "type": "differential-affected-files",
                        "operator": "matches-regexp",
                        "value": r"^/?remote/",
                    },
                    {
                        "type": "repository",
                        "operator": "is-any-of",
                        "value": ["firefox-autoland"],
                    },
                ],
                "actions": [
                    {
                        "type": "add-reviewers",
                        "reviewers": [{"target": "jsmith", "is_group": False}],
                    }
                ],
            },
            {
                "id": "H3",
                "name": "H3",
                "conditions": [
                    {
                        "type": "differential-affected-files",
                        "operator": "matches-regexp",
                        "value": r"^/?testing/",
                    },
                ],
                "actions": [
                    {
                        "type": "add-reviewers",
                        "reviewers": [
                            {"target": "test-reviewers", "is_group": True},
                            {"target": "jdoe", "is_group": False},
                        ],
                    }
                ],
            },
            {
                "id": "H4",
                "name": "H4",
                "conditions": [
                    {
                        "type": "differential-affected-files",
                        "operator": "matches-regexp",
                        "value": r"\.ftl$",
                    }
                ],
                "actions": [
                    {
                        "type": "add-reviewers",
                        "reviewers": [
                            {"target": "ent:fluent-reviewers", "is_group": True},
                        ],
                    }
                ],
            },
        ],
        "groups": {
            "fluent-reviewers": {"members": ["alice", "bob"]},
            "test-reviewers": {"members": ["charlie"]},
            "ent:fluent-reviewers": {"members": ["bob"]},
        },
        "github_users": {
            "alice": {"username": "alice-gh"},
            "bob": {"username": "bob-gh"},
            "charlie": {"username": "charlie-gh"},
            "jsmith": {"username": "jsmith-gh"},
            "jdoe": {"username": "jdoe-gh"},
        },
        "unresolved_users": [],
    }


#
# PHABRICATOR FIXTURES
#


@pytest.fixture
def mock_phabricator_base_url(monkeypatch: pytest.MonkeyPatch) -> str:
    """Provide a base URL, and set it in the environment."""
    base_url = "http://phabricator.test"
    monkeypatch.setenv("PHABRICATOR_BASE_URL", base_url)
    return base_url


@pytest.fixture
def mock_phabricator_api_token(monkeypatch: pytest.MonkeyPatch) -> str:
    """Provide a base URL, and set it in the environment."""
    api_token = "api-TESTTESTTEST"

    monkeypatch.setenv("PHABRICATOR_API_TOKEN", api_token)
    return api_token


@pytest.fixture
def phabdouble(monkeypatch: pytest.MonkeyPatch) -> Generator[PhabricatorDouble]:
    phabdouble = PhabricatorDouble(monkeypatch)
    yield phabdouble
