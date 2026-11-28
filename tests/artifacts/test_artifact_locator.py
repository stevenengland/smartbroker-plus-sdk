"""The artifact tier refuses to pass when the artifacts it should judge are absent."""

import pytest

from tests.artifacts.conftest import DIST_ENV, locate_artifact


def test_an_empty_dist_directory_fails_the_tier(tmp_path, monkeypatch):
    # given
    monkeypatch.setenv(DIST_ENV, str(tmp_path))

    # when / then
    with pytest.raises(pytest.fail.Exception, match="no wheel"):
        locate_artifact("wheel")


def test_a_dist_directory_missing_one_format_fails_for_that_format(
    tmp_path, monkeypatch
):
    # given
    (tmp_path / "smartbroker_plus_sdk-1.0.1-py3-none-any.whl").touch()
    monkeypatch.setenv(DIST_ENV, str(tmp_path))

    # when / then
    with pytest.raises(pytest.fail.Exception, match="no sdist"):
        locate_artifact("sdist")


def test_more_than_one_artifact_of_a_kind_fails_the_tier(tmp_path, monkeypatch):
    # given
    (tmp_path / "smartbroker_plus_sdk-1.0.0-py3-none-any.whl").touch()
    (tmp_path / "smartbroker_plus_sdk-1.0.1-py3-none-any.whl").touch()
    monkeypatch.setenv(DIST_ENV, str(tmp_path))

    # when / then
    with pytest.raises(pytest.fail.Exception, match="more than one wheel"):
        locate_artifact("wheel")
