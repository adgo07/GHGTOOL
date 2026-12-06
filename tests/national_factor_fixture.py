"""Parse synthetic National Factor assets using the production validator."""

from packages.standards.national_default_factors import _parse_asset


def load_test_asset(content):
    return _parse_asset(content)[1]
