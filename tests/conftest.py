"""Shared test setup: keep test runs out of the pipeline log."""

import os

# Set before any test imports tools.printer; subprocesses inherit it.
os.environ["PIPELINE_LOG"] = "0"
