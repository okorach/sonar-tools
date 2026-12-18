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

SYNC_PROJECT_KEY="TESTSYNC"

function create_fresh_project {
    key="${1}"
    url="${2}"
    usertoken="${3}"
    token="${4}"
    shift 4
    opts=("$@")
    opt_org=""
    if [[ "${url}" = "https://sonarcloud.io" ]]; then
        opt_org="-Dsonar.organization=okorach-oss"
    fi
    opt_token="-Dsonar.token=${token}"
    if [[ "${url}" = "${SONAR_HOST_URL_99}" ]]; then
        opt_token="-Dsonar.login=${token}"  
    fi
    curl -X POST -u "${usertoken}:" "${url}/api/projects/delete?project=${key}"
    tools/run_scanner.sh "${opts[@]}" -Dsonar.projectKey="${key}" -Dsonar.projectName="${key}" -Dsonar.host.url="${url}" "${opt_token}" "${opt_org}" 
    tools/run_scanner.sh "${opts[@]}" -Dsonar.projectKey="${key}" -Dsonar.projectName="${key}" -Dsonar.host.url="${url}" "${opt_token}" "${opt_org}" -Dsonar.branch.name=develop
    tools/run_scanner.sh "${opts[@]}" -Dsonar.projectKey="${key}" -Dsonar.projectName="${key}" -Dsonar.host.url="${url}" "${opt_token}" "${opt_org}" -Dsonar.branch.name=release-3.x
    return 0
}

tools/run_linters.sh

if [[ $# -eq 0 ]]; then
    sqs_list="latest cb 99 20251 cloud test"
else
    sqs_list="$@"
fi

if [[ "${sqs_list}" == *"test"* ]]; then
    create_fresh_project "${SYNC_PROJECT_KEY}" "${SONAR_HOST_URL_TEST:?}" "${SONAR_TOKEN_TEST_ADMIN_USER}" "${SONAR_TOKEN_TEST_ADMIN_ANALYSIS}"
fi
if [[ "${sqs_list}" == *"latest"* ]]; then
    create_fresh_project "${SYNC_PROJECT_KEY}" "${SONAR_HOST_URL_LATEST:?}" "${SONAR_TOKEN_LATEST_ADMIN_USER}" "${SONAR_TOKEN_LATEST_ADMIN_ANALYSIS}"
fi
if [[ "${sqs_list}" == *"cb"* ]]; then
    create_fresh_project "${SYNC_PROJECT_KEY}" "${SONAR_HOST_URL_CB:?}" "${SONAR_TOKEN_CB_ADMIN_USER}" "${SONAR_TOKEN_CB_ADMIN_ANALYSIS}"
fi
if [[ "${sqs_list}" == *"99"* ]]; then
    create_fresh_project "${SYNC_PROJECT_KEY}" "${SONAR_HOST_URL_99:?}" "${SONAR_TOKEN_99_ADMIN_USER}" "${SONAR_TOKEN_99_ADMIN_ANALYSIS}"
fi
#if [[ "${sqs_list}" == *"20251"* ]]; then
#    create_fresh_project "${SYNC_PROJECT_KEY}" "${SONAR_HOST_URL_20251:?}" "${SONAR_TOKEN_20251_ADMIN_USER}" "${SONAR_TOKEN_20251_ADMIN_ANALYSIS}"
#fi
if [[ "${sqs_list}" == *"20261"* ]]; then
    create_fresh_project "${SYNC_PROJECT_KEY}" "${SONAR_HOST_URL_20261:?}" "${SONAR_TOKEN_20261_ADMIN_USER}" "${SONAR_TOKEN_20261_ADMIN_ANALYSIS}"
fi
if [[ "${sqs_list}" == *"cloud"* ]]; then
    create_fresh_project "${SYNC_PROJECT_KEY}" "https://sonarcloud.io" "${SONAR_TOKEN_SONARCLOUD}" "${SONAR_TOKEN_SONARCLOUD}"
fi

for pr in 5 7; do
    feature="${pr}"
    [[ $pr -eq 5 ]] && feature="Add parameter to choose UI language"
    [[ $pr -eq 7 ]] && feature="Redesign login page"
#    if [[ "${sqs_list}" == *"test"* ]]; then
#        sonar-scanner -Dsonar.host.url="${SONAR_HOST_URL_TEST:?}" -Dsonar.pullrequest.key="${pr}" -Dsonar.pullrequest.branch="feature/${feature}" -Dsonar.token="${SONAR_TOKEN_TEST_ADMIN_ANALYSIS}"
#    fi
    if [[ "${sqs_list}" == *"latest"* ]]; then
         sonar-scanner -Dsonar.host.url="${SONAR_HOST_URL_LATEST:?}" -Dsonar.pullrequest.key="${pr}" -Dsonar.pullrequest.branch="feature/${feature}" -Dsonar.token="${SONAR_TOKEN_LATEST_ADMIN_ANALYSIS}"
    fi
#    if [[ "${sqs_list}" == *"20261"* ]]; then
#        sonar-scanner -Dsonar.host.url="${SONAR_HOST_URL_20261:?}" -Dsonar.pullrequest.key="${pr}" -Dsonar.pullrequest.branch="feature/${feature}" -Dsonar.token="${SONAR_TOKEN_20261_ADMIN_ANALYSIS}"
#    fi
    if [[ "${sqs_list}" == *"20251"* ]]; then
        sonar-scanner -Dsonar.host.url="${SONAR_HOST_URL_20251:?}" -Dsonar.pullrequest.key="${pr}" -Dsonar.pullrequest.branch="feature/${feature}" -Dsonar.token="${SONAR_TOKEN_20251_ADMIN_ANALYSIS}"
    fi
#    if [[ "${sqs_list}" == *"cb"* ]]; then
#        sonar-scanner -Dsonar.host.url="${SONAR_HOST_URL_CB:?}" -Dsonar.pullrequest.key="${pr}" -Dsonar.pullrequest.branch="feature/${feature}" -Dsonar.token="${SONAR_TOKEN_CB_ADMIN_ANALYSIS}"
#    fi
#    if [[ "${sqs_list}" == *"99"* ]]; then
#        sonar-scanner -Dsonar.host.url="${SONAR_HOST_URL_99:?}" -Dsonar.pullrequest.key="${pr}" -Dsonar.pullrequest.branch="feature/${feature}" -Dsonar.login="${SONAR_TOKEN_9_ADMIN_ANALYSIS}"
#    fi
#    if [[ "${sqs_list}" == *"cloud"* ]]; then
#        sonar-scanner -Dsonar.host.url="https://sonarcloud.io" -Dsonar.pullrequest.key="${pr}" -Dsonar.pullrequest.branch="feature/${feature}" -Dsonar.token="${SONAR_TOKEN_SONARCLOUD}"
#    fi
done
# Format for 10.x and 9.x is different, file was generated for 10.x, so removing for 9.9

rm build/external-issues*
for pr in 5 7; do
    sonar-scanner -Dsonar.host.url="${SONAR_HOST_URL_99:?}" -Dsonar.pullrequest.key="${pr}" -Dsonar.pullrequest.branch="feature/${pr}" -Dsonar.login="${SONAR_TOKEN_99_ADMIN_ANALYSIS}"
done