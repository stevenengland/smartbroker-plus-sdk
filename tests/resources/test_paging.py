"""Pure-unit tests for the shared Paging value object."""

import pytest

from smartbroker_plus_sdk import Paging


class TestPagingDefaults:
    """Default values and query-param serialization keys."""

    def test_defaults(self) -> None:
        p = Paging()
        assert p.page_offset == 1
        assert p.page_size == 20

    def test_to_query_params_keys(self) -> None:
        p = Paging(page_offset=3, page_size=10)
        params = p.to_query_params()
        assert params == {"pageOffset": "3", "pageSize": "10"}

    def test_to_query_params_defaults(self) -> None:
        params = Paging().to_query_params()
        assert params == {"pageOffset": "1", "pageSize": "20"}


class TestPagingForPage:
    """``for_page`` converts a page ordinal into a row cursor."""

    def test_first_page_starts_at_the_first_row(self) -> None:
        assert Paging.for_page(1, 50) == Paging(page_offset=1, page_size=50)

    @pytest.mark.parametrize(
        ("page_ordinal", "expected_offset"),
        [(1, 1), (2, 51), (3, 101), (10, 451)],
        ids=["first", "second", "third", "tenth"],
    )
    def test_successive_pages_advance_by_the_page_size(
        self,
        page_ordinal: int,
        expected_offset: int,
    ) -> None:
        assert Paging.for_page(page_ordinal, 50).page_offset == expected_offset

    def test_defaults_to_the_default_page_size(self) -> None:
        assert Paging.for_page(2) == Paging(page_offset=21, page_size=20)

    @pytest.mark.parametrize(
        "page_ordinal",
        [0, -1, -100],
        ids=["zero", "minus-one", "large-negative"],
    )
    def test_rejects_non_positive_ordinal(self, page_ordinal: int) -> None:
        with pytest.raises(ValueError, match="page_ordinal"):
            Paging.for_page(page_ordinal, 50)


class TestPagingValidation:
    """Paging rejects invalid offset and size at construction."""

    @pytest.mark.parametrize(
        "page_offset",
        [0, -1, -100],
        ids=["zero", "minus-one", "large-negative"],
    )
    def test_rejects_non_positive_offset(self, page_offset: int) -> None:
        with pytest.raises(ValueError, match="page_offset"):
            Paging(page_offset=page_offset)

    @pytest.mark.parametrize(
        "page_size",
        [0, -1, -50],
        ids=["zero", "minus-one", "large-negative"],
    )
    def test_rejects_non_positive_size(self, page_size: int) -> None:
        with pytest.raises(ValueError, match="page_size"):
            Paging(page_size=page_size)

    def test_accepts_offset_one(self) -> None:
        p = Paging(page_offset=1)
        assert p.page_offset == 1

    def test_accepts_large_valid_values(self) -> None:
        p = Paging(page_offset=999, page_size=100)
        assert p.page_offset == 999
        assert p.page_size == 100
