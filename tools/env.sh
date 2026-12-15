#!/bin/bash
#
# sonar-tools
# Copyright (C) 2026 Olivier Korach
# mailto:olivier.korach AT gmail DOT com
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 3 of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#

VERSION=$(grep PACKAGE_VERSION "${ROOT_DIR}/src/sonar/version.py" | cut -d "=" -f 2 | cut -d '"' -f 2)
BUILD_DIR="${ROOT_DIR}/build"

PYLINT_REPORT="${BUILD_DIR}/pylint-report.out"
# banditReport="${BUILD_DIR}/bandit-report.json"
FLAKE8_REPORT="${BUILD_DIR}/flake8-report.out"
SHELLCHECK_REPORT="${BUILD_DIR}/external-issues-shellcheck.json"
TRIVY_REPORT="${BUILD_DIR}/external-issues-trivy.json"
RUFF_REPORT="${BUILD_DIR}/external-issues-ruff.json"

# Python used to deploy locally: active virtualenv, else project .venv, else system python3
if [[ -n "${VIRTUAL_ENV}" ]]; then
    PYTHON="${VIRTUAL_ENV}/bin/python3"
elif [[ -x "${ROOT_DIR}/.venv/bin/python3" ]]; then
    PYTHON="${ROOT_DIR}/.venv/bin/python3"
else
    PYTHON="python3"
fi
