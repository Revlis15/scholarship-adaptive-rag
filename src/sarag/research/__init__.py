"""Research-only baseline evaluation over the local corpus (owner decision, 2026-11-05).

This is not an index build and not a serving path. Nothing here creates a build record, an
admission, a release or a signature, and nothing here goes through ``IndexBuilder``: the candidate
gates stay as they are and keep refusing. Results are labelled AI_REVIEWED_EXPLORATORY and
NON_BENCHMARK.
"""
