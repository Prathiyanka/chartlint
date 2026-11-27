import chartlint


def test_version_is_exposed() -> None:
    assert chartlint.__version__ == "0.1.0"
