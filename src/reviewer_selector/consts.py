# This module is the authoritative one from where `version` should be imported.
from importlib.metadata import version as metadata_version

version = metadata_version("reviewer-selector")

USER_AGENT = f"reviewer-selector/{version}"

# Number of seconds to wait before retrying access to a secure revision.
PHAB_SECURE_WAIT_DELAY_SECONDS = 90
