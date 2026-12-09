import logging
from collections.abc import Collection

from reviewer_selector.patch import Patch, PatchSource
from reviewer_selector.review import (
    AddReviewersStatus,
    MappingUserResolver,
    Reviewable,
    Reviewer,
    UserResolver,
)
from reviewer_selector.rules import MotsRules, Rules, RulesErrors
from reviewer_selector.strategies import Strategy

logger = logging.getLogger(__name__)


def assign_reviewers(
    reviewable: Reviewable,
    patch_source: PatchSource,
    rules: Rules,
    *,
    extra_info: list[str] | None = None,
    mots_rules: MotsRules | None = None,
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
    mots_rules = mots_rules or MotsRules({})

    # Use a no-op mapping resolver if none was provided.
    resolver = resolver or MappingUserResolver("", {})

    if not reviewable.ready_for_review():
        logger.warning("Reviewable is not ready for review.")
        return

    patch = Patch(patch_source.patch, patch_source.get_patch_subject())

    # Give both herald rules and mots the opportunity to populate groups from subject_reviewers.
    subject_reviewers = set(patch.get_subject_reviewers())
    herald_reviewers = rules.populate_groups(
        Reviewer.flatten(subject_reviewers, rules.collect_reviewers(patch, repos))
    )
    mots_reviewers = mots_rules.populate_groups(
        Reviewer.flatten(subject_reviewers, mots_rules.collect_reviewers(patch, repos))
    )

    reviewers = Reviewer.flatten(
        herald_reviewers,
        mots_reviewers,
    )

    if strategy:
        reviewers = strategy.apply(
            reviewers, resolver.invert_reviewers(reviewable.reviewers)
        )

    reviewers = set(resolver.resolve_reviewers(reviewers))

    try:
        status = reviewable.add_new_reviewers(reviewers)
    except Exception:
        logger.exception("Error adding new reviewers")
        status = AddReviewersStatus(0, False)

    report_status(reviewable, status, reviewers, rules.errors, extra_info=extra_info)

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
