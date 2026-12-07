"""Pick the Home Assistant release to test against.

Run by the pytest and mypy jobs and by the test image. Prints two lines
for ``$GITHUB_OUTPUT``::

    ha=2026.12.0
    plugin=2026.12.0

``plugin`` is the version of ``pytest-homeassistant``, Home Assistant's
own test plugin, which core publishes with every release and beta under
the same version number and which pins that one Home Assistant. So the
choice of test target is made by choosing a plugin version, and a static
constraint goes stale the moment Home Assistant ships a new month.
Asking PyPI at run time is what keeps the gate pointed at what users
actually run.

``--channel stable`` picks the newest plugin release for a final Home
Assistant, ``--channel beta`` the newest release overall, which is a beta
except in the days right after a final release lands.

Until November 2026 the plugin was the community package
``pytest-homeassistant-custom-component``. Its last release pins Home
Assistant 2026.10.4, and this script kept resolving to it for six weeks
without a complaint. ``_check_not_behind`` is there so that the next
package that stops does not go unnoticed the same way.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

PLUGIN_INDEX = "https://pypi.org/pypi/pytest-homeassistant/json"
PLUGIN_RELEASE = "https://pypi.org/pypi/pytest-homeassistant/{version}/json"
HA_INDEX = "https://pypi.org/pypi/homeassistant/json"

# A Home Assistant version: 2026.12.0, or a beta such as 2026.12.0b7.
# The project name is older than core's plugin: releases 0.1.0 to 0.1.3
# from 2020 belong to someone else and do not match, nor does anything
# before core began publishing it with 2026.11.
_VERSION = re.compile(r"^(\d{4})\.(\d{1,2})\.(\d+)(?:b(\d+))?$")
FIRST_PLUGIN_MONTH = (2026, 11)

# How long a new month of Home Assistant may be on PyPI without its
# plugin. 2026.11.0 waited about 19 hours for it, every release since
# then seconds.
PLUGIN_GRACE = datetime.timedelta(days=3)


def _get(url: str) -> dict[str, object]:
    with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310
        return json.load(response)


def _sort_key(version: str) -> tuple[int, int, int, int, int] | None:
    """Order Home Assistant versions, a beta before its final release.

    Returns None for anything that is not a Home Assistant version.
    """
    match = _VERSION.match(version)
    if match is None:
        return None
    year, month, patch, beta = match.groups()
    # A final release sorts after every beta of the same version.
    stage = (0, int(beta)) if beta is not None else (1, 0)
    return (int(year), int(month), int(patch), *stage)


def _released(index_url: str) -> list[tuple[str, datetime.datetime]]:
    """Return the Home Assistant versions with files on PyPI, newest first.

    Each comes with the time its first file was uploaded.
    """
    releases = _get(index_url)["releases"]
    if not isinstance(releases, dict):
        raise RuntimeError(f"PyPI returned no release list for {index_url}")
    keyed = [
        (key, version, datetime.datetime.fromisoformat(files[0]["upload_time_iso_8601"]))
        for version, files in releases.items()
        if files and (key := _sort_key(version)) is not None
    ]
    return [(version, uploaded) for _, version, uploaded in sorted(keyed, reverse=True)]


def _is_beta(version: str) -> bool:
    return "b" in version


def _pinned_ha(plugin_version: str) -> str:
    """Return the Home Assistant version a plugin release requires."""
    info = _get(PLUGIN_RELEASE.format(version=plugin_version))["info"]
    requirements = info.get("requires_dist") or [] if isinstance(info, dict) else []
    for requirement in requirements:
        if isinstance(requirement, str) and requirement.lower().startswith("homeassistant=="):
            return requirement.split("==", 1)[1].strip()
    raise RuntimeError(f"pytest-homeassistant {plugin_version} pins no homeassistant")


def _check_not_behind(plugin_version: str) -> None:
    """Raise RuntimeError when the plugin trails the newest final release by a month.

    Only the month is compared, and only once the first release of that
    month has been on PyPI for PLUGIN_GRACE, because Home Assistant can
    reach PyPI before its plugin does.
    """
    finals = [(v, u) for v, u in _released(HA_INDEX) if not _is_beta(v)]
    newest_ha = finals[0][0]
    plugin_key = _sort_key(plugin_version)
    ha_key = _sort_key(newest_ha)
    if plugin_key is None or ha_key is None:
        raise RuntimeError(f"cannot compare {plugin_version} with {newest_ha}")
    # Timed from the month's first release, so that a patch release does
    # not start the grace period again while the plugin stays behind.
    month_began = min(u for v, u in finals if (key := _sort_key(v)) and key[:2] == ha_key[:2])
    waited = datetime.datetime.now(datetime.UTC) - month_began
    if plugin_key[:2] < ha_key[:2] and waited > PLUGIN_GRACE:
        raise RuntimeError(
            f"pytest-homeassistant stops at {plugin_version}, Home Assistant is at "
            f"{newest_ha}; the test plugin may have moved to another package"
        )


def resolve(channel: str) -> tuple[str, str]:
    """Return ``(ha_version, plugin_version)`` for the channel.

    Raises RuntimeError if PyPI answers but nothing matches, which means
    the assumption behind this script no longer holds and the workflow
    should stop rather than silently test something else.
    """
    candidates = [
        version
        for version, _ in _released(PLUGIN_INDEX)
        if (key := _sort_key(version)) is not None and key[:2] >= FIRST_PLUGIN_MONTH
    ]
    if channel == "stable":
        candidates = [version for version in candidates if not _is_beta(version)]
    if not candidates:
        raise RuntimeError(f"pytest-homeassistant has no {channel} release")
    plugin_version = candidates[0]
    _check_not_behind(plugin_version)
    return _pinned_ha(plugin_version), plugin_version


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", choices=("stable", "beta"), default="stable")
    args = parser.parse_args()

    ha_version, plugin_version = resolve(args.channel)

    lines = [f"ha={ha_version}", f"plugin={plugin_version}"]
    print("\n".join(lines))

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (urllib.error.URLError, RuntimeError) as exc:
        # Loud on purpose. A resolution that quietly falls back to a
        # default is how the gate ends up on a release nobody runs.
        print(f"could not resolve versions: {exc}", file=sys.stderr)
        sys.exit(1)
