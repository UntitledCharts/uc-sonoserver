STAFF_PICK_TIER = 1
SPOTLIGHT_TIER = 2
# the staff rating tiers players filter charts by, in the order the checkboxes show them
RATED_TIERS: dict[str, int] = {
    "unrated": 0,
    "staff_pick": STAFF_PICK_TIER,
    "spotlight": SPOTLIGHT_TIER,
}
ALL_TIERS = frozenset(RATED_TIERS.values())
RATED = frozenset({STAFF_PICK_TIER, SPOTLIGHT_TIER})
# the old staff pick setting and filters, still in saved configurations and playlist names
LEGACY: dict[str, frozenset[int]] = {
    "off": ALL_TIERS,
    "default": ALL_TIERS,
    "true": RATED,
    "false": frozenset({0}),
}
# stored for nothing checked, a blank value means the default instead
NONE = "none"


def parse_rated(value: str | None) -> frozenset[int] | None:
    """Read checked tier names, or an old staff pick value.

    Args:
        value: Comma-separated tier names, ``none``, an old ``off``/``true``/``false``, or None.

    Returns:
        frozenset[int] | None: The tiers, None when there's no value.
    """
    if value is None:
        return None
    if value in LEGACY:
        return LEGACY[value]
    return frozenset(RATED_TIERS[name] for name in value.split(",") if name in RATED_TIERS)


def rated_names(tiers: frozenset[int]) -> frozenset[str]:
    """Name checked tiers.

    Args:
        tiers: Tiers.

    Returns:
        frozenset[str]: Their names.
    """
    return frozenset(name for name, tier in RATED_TIERS.items() if tier in tiers)


def dump_rated(tiers: frozenset[int]) -> str:
    """Encode checked tiers for storing, ``none`` when nothing is checked.

    Args:
        tiers: Tiers.

    Returns:
        str: Comma-separated names.
    """
    return ",".join(name for name, tier in RATED_TIERS.items() if tier in tiers) or NONE


def tiers_query(tiers: frozenset[int]) -> str | None:
    """Build the backend's chart_tiers filter.

    Args:
        tiers: Tiers to show.

    Returns:
        str | None: Comma-separated tiers, empty for none, None when every tier shows.
    """
    if tiers >= ALL_TIERS:
        return None
    return ",".join(str(tier) for tier in sorted(tiers))
