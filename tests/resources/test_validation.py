"""Tests for shared path-segment validation."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import pytest

from smartbroker_plus_sdk._resources._validation import (
    validate_pagination,
    validate_path_segment,
)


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


class TestValidatePagination:
    """validate_pagination raises for invalid values and is a no-op for None."""

    def test_both_none_is_noop(self) -> None:
        validate_pagination(None, None)

    def test_boundary_values_pass(self) -> None:
        validate_pagination(0, 1)

    @pytest.mark.parametrize(
        "offset,size,match",
        [
            pytest.param(-1, None, r"page_offset.*>=\s*0.*-1", id="negative-offset"),
            pytest.param(None, 0, r"page_size.*>\s*0.*0", id="zero-size"),
            pytest.param(None, -5, r"page_size.*>\s*0.*-5", id="negative-size"),
            pytest.param(True, None, "page_offset.*int", id="offset-bool-true"),
            pytest.param(False, None, "page_offset.*int", id="offset-bool-false"),
            pytest.param(None, True, "page_size.*int", id="size-bool-true"),
            pytest.param(cast(int, "1"), None, "page_offset.*int", id="offset-str"),
            pytest.param(None, cast(int, 1.5), "page_size.*int", id="size-float"),
        ],
    )
    def test_invalid_values_raise(
        self, offset: int | None, size: int | None, match: str
    ) -> None:
        with pytest.raises(ValueError, match=match):
            validate_pagination(offset, size)
