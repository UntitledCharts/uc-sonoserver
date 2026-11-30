from datetime import datetime, timedelta, timezone


def time_ago(moment: datetime | None) -> str:
    """Describe how long ago a moment was with its largest unit.

    Args:
        moment: An aware time, None counts as now.

    Returns:
        str: Text like ``3d``, ``5h``, ``12m``, ``40s`` or ``0s`` for the future.
    """
    if moment is None:
        return "0s"
    delta = datetime.now(timezone.utc) - moment
    if delta >= timedelta(days=1):
        return f"{delta.days}d"
    if delta >= timedelta(hours=1):
        return f"{delta.seconds // 3600}h"
    if delta >= timedelta(minutes=1):
        return f"{delta.seconds // 60}m"
    if delta >= timedelta(seconds=1):
        return f"{delta.seconds}s"
    return "0s"


def time_until(moment: datetime) -> str:
    """Describe how far ahead a moment is with its largest unit, rounded to the nearest one.

    Args:
        moment: An aware time.

    Returns:
        str: Text like ``7d``, ``5h``, ``12m``, ``40s`` or ``0s`` for the past.
    """
    seconds = (moment - datetime.now(timezone.utc)).total_seconds()
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m"), (1, "s")):
        if seconds >= size:
            return f"{round(seconds / size)}{unit}"
    return "0s"


def epoch_ms(moment: datetime) -> int:
    """Convert a time to epoch milliseconds.

    Args:
        moment: An aware time.

    Returns:
        int: Milliseconds since the epoch.
    """
    return int(moment.timestamp() * 1000)
