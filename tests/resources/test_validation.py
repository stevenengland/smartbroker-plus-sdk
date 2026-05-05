"""Tests for shared path-segment validation."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import pytest

from smartbroker_plus_sdk._resources._validation import validate_path_segment


class TestValidatePathSegment:
    """validate_path_segment rejects unsafe inputs and accepts safe ones."""

    @pytest.mark.parametrize(
        "bad_id",
        [
            "../admin",
            "P-1/../../secret",
            "P 1",
            "",
            "P\x001",
            "P-1\n",
            "ok\r",
            "tab\there",
        ],
    )
    def test_rejects_unsafe_segments(self, bad_id: str) -> None:
        with pytest.raises(ValueError, match="invalid characters"):
            validate_path_segment(bad_id, "test_label")

    @pytest.mark.parametrize(
        "good_id",
        ["P-1", "portfolio_123", "ABC", "123", "a-b-c", "under_score"],
    )
    def test_accepts_valid_segments(self, good_id: str) -> None:
        assert validate_path_segment(good_id, "test_label") == good_id
