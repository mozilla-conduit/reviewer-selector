import logging
from collections.abc import Collection

from requests.exceptions import HTTPError

from reviewer_selector.patch import Patch, PatchSource
from reviewer_selector.review import (
    AddReviewersStatus,
    MappingUserResolver,
    Reviewable,
    Reviewer,
    UserResolver,
)
from reviewer_selector.rules import Rules, RulesErrors
from reviewer_selector.strategies import Strategy

logger = logging.getLogger(__name__)


def assign_reviewers(
    reviewable: Reviewable,
    patch_source: PatchSource,
    rules: Rules,
    *,
    extra_info: list[str] | None = None,
    no_report: bool = False,
    repos: set[str] | None = None,
    resolver: UserResolver | None = None,
    strategy: Strategy | None = None,
) -> set[Reviewer] | None:
    """Main reviewer selection logic.

    Returns: set[Reviewer] | None

        The set of all reviewers that should be present on the Reviewable, or None if
    the Reviewable is not ready for review.
    """
    repos = repos or set()
    # Use a no-op mapping resolver if none was provided.
    resolver = resolver or MappingUserResolver("", {})

    if not reviewable.ready_for_review():
        logger.warning("Reviewable is not ready for review.")
        return

    try:
        patch = Patch(patch_source.patch, patch_source.subject)
    except HTTPError:
        error = "Could not fetch patch data"
        logger.exception(error)
        errors = {"patch": [error]}
        report_status(
            reviewable,
            AddReviewersStatus(0, False),
            set(),
            errors,
            extra_info=extra_info,
        )
        return set()

    # Author(s) in the base (Phab) namespace.
    author_names = [resolver.invert_name(a) for a in patch_source.authors]

    reviewers = Reviewer.flatten(
        set(patch.get_subject_reviewers()),
        set(rules.collect_reviewers(patch, repos, author_names)),
    )

    reviewers = rules.populate_groups(reviewers)

    if strategy:
        reviewers = strategy.apply(
            reviewers,
            resolver.invert_reviewers(reviewable.reviewers),
            author_names,
        )

    reviewers = set(resolver.resolve_reviewers(reviewers))

    logger.debug("Desired reviewers: " + ", ".join(str(r) for r in reviewers))
    try:
        status = reviewable.add_new_reviewers(reviewers)
    except PermissionError:
        logger.exception("Error adding new reviewers")
        # This error should bubble up so as not to add comments.
        raise
    except Exception:
        logger.exception("Error adding new reviewers")
        status = AddReviewersStatus(0, False)

    if not no_report:
        report_status(
            reviewable, status, reviewers, rules.errors, extra_info=extra_info
        )

    return reviewers


def report_status(
    reviewable: Reviewable,
    status: AddReviewersStatus,
    requested_reviewers: Collection[Reviewer],
    rules_errors: RulesErrors,
    extra_info: list[str] | None = None,
):
    extra_info = extra_info or []

    # report_warning may alter the whole state of the Reviewable (e.g., GitHub checks),
    # so it should only be used once.
    warnings = []
    if rules_errors:
        rule_errors = "\n".join(
            f" * {rule_id}: {'; '.join(errors)}"
            for rule_id, errors in rules_errors.items()
        )
        warnings.append(f"Some rules reported exceptions:\n\n{rule_errors}")

    if not reviewable.reviewers:
        errors = ["No reviewer currently assigned."]
        if warnings:
            errors.extend(
                ["", "In addition, the following warnings were reported.", ""]
            )
            errors.extend(warnings)

        errors.extend(extra_info)
        reviewable.report_error("\n".join(errors))
    elif not status.all_new_reviewer_added or warnings:
        # Put the most important warning first.
        if not status.all_new_reviewer_added:
            missing_reviewers = ", ".join(
                f"`{r.name}`"
                for r in set(requested_reviewers) - set(reviewable.reviewers)
            )
            for line in reversed(
                [
                    "Not all reviewers were added.",
                    "",
                    f"Missing/unresolved: {missing_reviewers}.",
                    "",
                ]
            ):
                warnings.insert(0, line)

        warnings.extend(extra_info)
        reviewable.report_warning("\n".join(warnings))
    else:
        success = ["Reviewers successfully assigned."]
        success.extend(extra_info)
        reviewable.report_success("\n".join(success))
