"""Pure-unit tests for the shared Paging value object."""

import pytest

from smartbroker_plus_sdk._models._paging import Paging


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
