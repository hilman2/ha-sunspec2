# Test image. Mirrors the pytest job in .github/workflows/ci.yml, so a
# green run here means a green gate.
#
# The dependency set is duplicated from the workflow rather than shared
# through a requirements file, because the versions are resolved at build
# time. Change one, change the other.
FROM python:3.14-slim

# Home Assistant needs a compiler for a couple of wheels that have no
# musl/slim build, and git for packages that resolve to a VCS URL.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc git \
    && rm -rf /var/lib/apt/lists/*

# Tests that make a file unwritable and then assert on it pass silently
# as root. Run as somebody who can actually be denied.
RUN useradd --create-home --uid 1000 runner

USER runner
ENV PATH="/home/runner/.local/bin:${PATH}"

# Which Home Assistant to test against. "stable" is what the CI gate
# uses; build with --build-arg HA_CHANNEL=beta to reproduce what the
# weekly HA beta workflow sees.
ARG HA_CHANNEL=stable

# The versions are resolved from PyPI at build time by the same script
# the workflows call, so this image and the gate agree without a version
# written down in two places. Docker caches the layer, so a rebuild after
# a new HA release needs --no-cache to actually move.
COPY .github/scripts/resolve_ha_versions.py /tmp/resolve_ha_versions.py
COPY .github/scripts/ha_requirements.py /tmp/ha_requirements.py

# Same install as the workflow, same reasons. pytest-homeassistant is Home
# Assistant's own test plugin and pins pytest and the rest exactly.
#
# voluptuous-serialize is imported directly by tests/test_config_flow.py.
# The last two are the runtime requirements of manifest.json:
# modbus-connection with its tmodbus backend, named twice because Home
# Assistant ignores a package's extras when it checks what is installed
# (home-assistant-libs/modbus-connection#182).
#
# Then the core modbus integration's own pins, pymodbus among them: the
# manifest depends on it for the shared connection, and Home Assistant
# installs an integration's requirements only when it loads it.
RUN python /tmp/resolve_ha_versions.py --channel "${HA_CHANNEL}" > /tmp/versions \
    && HA=$(sed -n 's/^ha=//p' /tmp/versions) \
    && PLUGIN=$(sed -n 's/^plugin=//p' /tmp/versions) \
    && echo "Testing against homeassistant ${HA} via pytest-homeassistant ${PLUGIN}" \
    && pip install --no-cache-dir --user \
        "homeassistant==${HA}" \
        "pytest-homeassistant==${PLUGIN}" \
        pytest-cov \
        pytest-mock \
        pytest-timeout \
        pytest-xdist \
        voluptuous-serialize \
        "modbus-connection[tmodbus]>=4.12.0,<5" \
        "tmodbus>=0.6.2" \
    && python /tmp/ha_requirements.py modbus | xargs -d '\n' pip install --no-cache-dir --user

WORKDIR /src

# The source is mounted read-only, so keep every write out of it.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTEST_ADDOPTS="-p no:cacheprovider --timeout=60" \
    COVERAGE_FILE=/tmp/.coverage

CMD ["pytest", "tests/", "-q", "--cov"]
