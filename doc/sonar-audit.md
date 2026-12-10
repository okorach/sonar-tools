# sonar-audit

Command line tool to audit a SonarQube instance and output warning logs whenever a suspicious or incorrect setting/situation is found.
The detail of what is audited is listed at the bottom of this page

## Required Permissions

`sonar-audit` needs `Browse` and `Administer` permission on more or less everything that may be audited

## Requirements and Installation

`sonar-audit` is installed through the **sonar-tools** [general installation](https://github.com/okorach/sonar-tools/blob/master/README.md#install)

## Common command line parameters

`sonar-audit` accepts all the **sonar-tools** [common parameters](https://github.com/okorach/sonar-tools/blob/master/README.md)

## Usage

`sonar-audit [--what <auditSelection>] [--sif <SIF>] [-f <file>] [--format [json|csv]]`

`--what` can be followed by a list of comma separated items to audit.
When `--what` is not specified, everything is audited

- `--what settings`: Audits global settings and general system data (system info in particular)
- `--what qp`: Audits quality profiles
- `--what qg`: Audits quality gates
- `--what projects`: Audits all projects. This can be a fairly long operation
- `--what users`: Audits users and their tokens
- `--what groups`: Audits groups
- `--what portfolios`: Audits portfolios
- `--what apps`: Audits applications
- `-f <file>`: Sends audit output to `<file>`, `stdout` is the default. The output format is deducted from
  the file extension (JSON or CSV), except if `--format` is specified
- `--severities`: The audit output will only reports problems of the given severities to pass as comma separated (LOW, MEDIUM, HIGH, CRITICAL)
- `--types`: The audit output will only reports problems of the given types to pass as comma separated (BAD_PRACTICE, GOVERNANCE, HOUSEKEEPING, OPERATIONS, PERFORMANCE, SECURITY as of today, more may be added in the future)
- `--problems`: The audit output will only report problems whose key match the given regexp. The key is the 2nd column of the CSV or the "problem" field of the JSON
- `--sif <SystemInfoFile>`: Will audit the input SIF file, instead of connecting to a SonarQube Server or Cloud platform.
  In that case:
  - URL and token are not needed
  - Much less is audited (because SIF does not provide as much information as a live platform)
- `--format [json|csv]`: Generates output in JSON or CSV format (CSV is the default)
- `--csvSeparator <separator>`: Allows to select the separator character for CSV, `,` is the default
- `-h`: Displays help and exits
- `-h`, `-u`, `-t`, `-o`, `-v`, `-l`, `--httpTimeout`, `--threads`, `--clientCert`, `--skipCertVerify`: See **sonar-tools** [common parameters](https://github.com/okorach/sonar-tools/blob/master/README.md)

## Configuration file

`sonar-audit` can be configured with a configuration file to select what to audit and some different
other audit parameters.
You can create a default config file in the user home directory by running `sonar-audit --config >.sonar-audit.properties`

See [sonar-audit configuration](https://github.com/okorach/sonar-tools/blob/master/doc/audit-settings.md) for the details of parameters

## Example
```
export SONAR_HOST_URL=https://sonar.acme-corp.com
export SONAR_TOKEN=squ_83356c9b2db891d45da2a119a29cdc4d03fe654e

# Audits everything, send results to stdout in CSV format
sonar-audit

# Audits everything, send results to fullAudit.json in JSON format
sonar-audit -f fullAudit.json

# Audits global settings, quality profiles and quality gates
sonar-audit --what settings,qg,qp

# Audits SIF, send results to stdout in CSV format
sonar-audit --sif systemInfoFile.json

# Audits projects, send results to projectsAudit.csv in CSV format with ; as separator
sonar-audit --what projects -f projectsAudit.csv --csvSeparator ';'
```

## List of audited stuff

- General checks: (if `audit.globalSettings = yes`, default `yes`)
  - The `admin` user password is the default value `admin`
  - The platform is of version lower than LTA (ex-LTS)
  - The platform is not on most recent LTA (ex-LTS) patch level
  - The instance is not an official distribution
  - The log4shell fix is has not been implemented (either with recent enough SonarQube patch level or the `-Dlog4j2.formatMsgNoLookups=true` option)
  - Commercial edition but not using branch analysis
  - Projects with undetected SCM
  - 3rd party plugins installed and not listed in a whitelist (`audit.plugins.whitelist`)
  - Available disk space is at least 4 x search store size and at least 10 GB
  - DCE: Different plugins are installed on different app nodes
  - DCE: Different version of SonarQube running on different app nodes
  - DCE: Some nodes are not in GREEN status
  - DCE: App Cluster no longer HA (only 1 node up left)
  - DCE: Search cluster no longer HA (only 2 nodes up left)
  - DCE: Search cluster with more than 3 search nodes
  - DCE: Search cluster with even number of nodes (unsafe configuration)
  - DCE: Very unbalanced search nodes index sizes
- General global settings: (if `audit.globalSettings = yes`, default `yes`)
  - `sonar.forceAuthentication` is `false`
  - `sonar.cpd.cross_project` is `true`
  - `sonar.core.serverBaseURL` is not set
  - `sonar.global.exclusions` is not empty
  - `sonar.auth.token.max.allowed.lifetime` setting is `No expiration`
  - `sonar.auth.token.max.allowed.lifetime` setting is higher than the audit setting `audit.tokens.maxAge` (90 days by default)
  - Project default visibility is `public`
  - SonarQube Server uses the built-in H2 database
  - SonarQube Server uses an external database on same host as SonarQube Server itself
- Global permissions: (if `audit.globalSettings.permissions = yes`, default `yes`)
  - More than 3 users with global `admin`, `admin quality gates`, `admin quality profiles` or `create project` permission
  - More than 10 users with any global permissions (excluding groups)
  - Group `Anyone` has some global permissions
  - Group `sonar-users` has `Admin`, `Admin QG`, `Admin QP` or `Create Projects` permissions
  - More than 2 groups with global `admin`, `admin quality gates`, `admin quality profiles` permissions
  - More than 3 groups with `create project` permission
  - More than 10 groups with any global permissions
- Permission Templates: (if `audit.projects.permissions = yes`, default `yes`)
    - Permissions Templates with no permissions granted
    - More than `audit.permissions.maxUsers` different users with direct permissions (default 5)
    - More than `audit.permissions.maxAdminUsers` users with Project admin permission (default 2)
    - More than `audit.permissions.maxGroups` different groups with permissions on project (default 5)
    - More than `audit.projects.permissions.maxAdminGroups` groups with project admin permission (default 2)
    - More than `audit.projects.permissions.maxScanGroups` group with execute analysis permission (default 1)
    - More than `audit.projects.permissions.maxIssueAdminGroups` groups with issue admin permission (default 2)
    - More than `audit.projects.permissions.maxHotspotAdminGroups` groups with hotspot admin permission (default 2)
    - `sonar-users` group with elevated project permissions
    - `Anyone` group with any project permissions
    - No projectKeyPattern for a template that is not a default
    - Suspicious projectKeyPattern (a pattern that is likely to not select more than 1 key) for instance:
      - `my_favorite_project` (no `.` in pattern)
      - `BUXXXX-*` (Likely confusion between wildcards and regexp)
- DB Cleaner: (if `audit.globalSettings = yes`, default `yes`)
  - Delay to delete inactive short lived branches (7.9) or branches (8.0+) not between 10 and 60 days
  - Delay to delete closed issues not between 10 and 60 days
  - `sonar.dbcleaner.hoursBeforeKeepingOnlyOneSnapshotByDay` is not between 12 and 240 hours (0.5 to 10 days)
  - `sonar.dbcleaner.weeksBeforeKeepingOnlyOneSnapshotByWeek` is not between 2 and 12 weeks (0.5 to 3 months)
  - `sonar.dbcleaner.weeksBeforeKeepingOnlyOneSnapshotByMonth` is not between 26 and 104 weeks (0.5 year to 2 years)
  - `sonar.dbcleaner.weeksBeforeDeletingAllSnapshots` is not between 104 and 260 weeks (2 to 5 years)
- Maintainability rating grid: (if `audit.globalSettings = yes`, default `yes`)
  - A maintainability rating threshold is not between 3% and 5%
  - B maintainability rating threshold is not between 7% and 10%
  - C maintainability rating threshold is not between 15% and 20%
  - D maintainability rating threshold is not between 40% and 50%
- Environment: (if `audit.globalSettings = yes`, default `yes`)
  - Web process heap (`-Xmx`) is not between 1 GB and 2 GB for CE, DE and EE, between 2 and 4 GB for DCE
  - CE process heap (`-Xmx`) is not between 512 MB per worker and 2 GB per worker
  - More than 4 CE workers
  - CE background tasks failure rate is more than 1%
  - Background tasks are piling up: More than 100 pending CE background tasks or more than 20 or 10 x Nbr workers
  - Search process heap (`-Xmx`) is less than twice the ES index size (small indexes) or less than ES index size + 1 GB (large indexes)
  - Web, CE or ES heap (`-Xmx`) not specified
- Logs: (if `audit.logs = yes`, default `yes`)
  - Errors or Warnings in logs (sonar.log, web.log, ce.log, deprecation.log)
- Permissions on Quality Gates, Quality Profiles, Projects, Applications and Portfolios:
  - More than `audit.permissions.maxAdminUsers` users with admin permission (default 2)
  - More than `audit.permissions.maxAdminGroups` groups with admin permission (default 2)
  - Admin permission granted to `sonar-users` group
  - Any permission granted to `Anyone` group
  
- Quality Gates: (if `audit.qualityGates = yes`, default `yes`)
  - Unused QG
  - QG with 0 conditions or more than 8 conditions (10 if Advanced Security conditions used)
  - QG not using the recommended metrics: `reliability`, `security`, `maintainibility`, `coverage`, `duplication`,
    `security review rating on new code`, `new bugs`, `new vulnerabilities`, `new hotspots`, `new blocker issues`, `new critical issues`, `new major issues`
    and `reliability rating on overall code` and `security rating on overall code`
  - QG thresholds for the above metrics not consistent (non `A` for ratings on new code, non `0` for numeric count of issues,
    coverage not between 20% and 90%, duplication not between 1% and 3%, security and reliability on overall code lower than D)
  - More than `audit.qualitygates.maxNumber` quality gates (default 5)
  - Redundant equivalent conditions (e.g. 0 `new_vulnerabilities` and `new_security_rating` A are equivalent)
  - Quality gate conditions not matching the platform issue mode (MQR vs Standard Experience) - SonarQube Server 10.8+
  - Duplicate quality gates
- Quality Profiles: (if `audit.qualityProfiles = yes`, default `yes`)
  - Non built-in QP not modified in 6 months
  - QP with less than 50% of all the available rules activated
  - QP not used by any projects
  - QP not used since more than 6 months
  - QP using deprecated rules
  - More than 5 QP for a given language
  - Duplicate quality profiles
- Projects: (if `audit.projects = yes`, default `yes`)
  - Projects provisioned but never analyzed
  - Projects key not matching a pattern defined in the `audit.projects.keyPattern` setting
  - Projects with a suspiciously high proportion (> 50%, and over 100K LoCs) of utility languages (XML, JSON, YAML, HTML) (`PROJ_UTILITY_LOCS`, if `audit.projects.utilityLocs = yes`)
  - Projects analyzing source code that is likely not to be first party code (if `audit.projects.suspiciousCode = yes`, default `yes`). Each case is a distinct audit problem, raised only if the matching files have LoCs:
    - `PROJ_SUSPICIOUS_BUILD_ARTIFACTS`: files in directories hinting at build artifacts (`target`, `build`, `bin`, `obj`, `dist`, `out`)
    - `PROJ_SUSPICIOUS_GENERATED_CODE`: files in directories (`gen`, `generated`, `__generated__`, `generated-sources`...) or with names (`*.pb.go`, `*_pb2.py`, `*.g.cs`, `*.Designer.cs`, `*.min.js`, `zz_generated*.go`, `*.g.dart`...) hinting at generated code
    - `PROJ_SUSPICIOUS_3RD_PARTY_CODE`: files in directories hinting at 3rd party libraries (`node_modules`, `vendor`, `bower_components`, `site-packages`, `includes`, `contrib`, `.venv`...)
    - `PROJ_SUSPICIOUS_TEST_CODE`: files with non zero LoCs in directories hinting at test code (`test`, `tests`, `__tests__`, `spec`, `e2e`...) 
  - Projects not analyzed since `audit.projects.maxLastAnalysisAge` days (on any branch) (default 180 days)
  - Project branches not kept permanently and not analyzed since `audit.projects.branches.maxLastAnalysisAge` (default 30 days)
  - Pull requests not analyzed since `audit.projects.pullRequests.maxLastAnalysisAge`(default 30 days)
  - Projects with `public` visibility
  - Permissions: (if `audit.projects.permissions = yes`, default `yes`)
    - More than `audit.permissions.maxUsers` different users with direct permissions (default 5)
    - More than `audit.permissions.maxGroups` different groups with permissions on project (default 5)
    - More than `audit.projects.permissions.maxScanGroups` group with execute analysis permission (default 1)
    - More than `audit.projects.permissions.maxIssueAdminGroups` groups with issue admin permission (default 2)
    - More than `audit.projects.permissions.maxHotspotAdminGroups` groups with hotspot admin permission (default 2)
    - Group `sonar-users` has elevated permissions on a project (Admin, Admin Issue, Admin hotspots or Analyze)
    - Group `Anyone` has any project permissions
  - Project bindings (if `audit.projects.bindings = yes`, default `yes`)
    - 2 projects (not part of same monorepo) bound to the same DevOps platform repository
    - Invalid project binding (if `audit.projects.bindings = yes`, default `false`).
      This audit is turned off by default because it takes 1 to 3 seconds to validate a binding which can be too time consuming for platforms with large number of bound projects
  - Suspicious exclusions: (if `audit.projects.exclusions = yes`, default `yes`)
    - Usage of `**/<directory>/**/*`, `**`, `**/*`, `**/*.<extension>` pattern
      (Exceptions: `__pycache__`, `node_modules`, `vendor`, `lib`, `libs` directories)
    - Above patterns and exceptions are configurable
  - Projects with `sonar.scm.disabled` set to `true`
  - Projects with both a `main` and a `master` branch
  - Project, branches or PRs last background task with analysis warnings
  - Project, branches or PRs last background task with failed SCM detection
  - Project, branches or PRs last background task `FAILED`
  - Last analysis with an obsolete scanner version (by default more than 2 years old)
  - Last analysis was with Scanner for .Net 9.2.x that has a vulnerability
  - Projects analyzed with apparently a wrong scanner (Can't be certain in all cases)
  - Projects or branches with too many analysis history data points (due to wrong housekeeping settings
    or wrong usage of `sonar.projectVersion`)
  - Projects or branches with too many accepted or false positive issues (Projects > 10K LoC and more than 1 accepted/FP issue
    per 500 LoC)
  - Project or branches with too much new code (More than 25,000 lines by default, configurable)
- Branches: (if `audit.project.branches = yes`, default `yes`)
  - Branches never analyzed but marked as "keep when inactive"
- Portfolios: (if `audit.applications = yes`, default `yes`)
  - Empty portfolios (with no projects) if `audit.portfolios.empty` is `yes`
  - Portfolios composed of a single project if `audit.portfolios.singleton` is `yes`
  - Last recomputation `FAILED`
  - Portfolios with no permissions
  - Group `sonar-users` has admin permission on a portfolio
  - Group `Anyone` has any portfolio permissions
- Applications: (if `audit.applications = yes`, default `yes`)
  - Empty applications (with no projects) if `audit.applications.empty` is `yes`
  - Applications composed of a single project if `audit.applications.singleton` is `yes`
  - Last recomputation `FAILED`
  - Applications with no permissions
  - Group `sonar-users` has admin permission on an App
  - Group `Anyone` has any app permissions
- Users: (if `audit.users = yes`, default `yes`)
  - Users that did not login on the platform since `audit.users.maxLoginAge` days (default 180 days)
  - Tokens older than `audit.tokens.maxAge` days (default 90 days)
  - Tokens created but never used after `audit.tokens.maxUnusedAge` days (default 30 days)
  - Tokens not used for `audit.tokens.maxUnusedAge` days (default 30 days)
  - Tokens without expiration date
  - Users with too many active (unexpired) tokens
- Groups: (if `audit.groups = yes`, default `yes`)
  - Empty groups
- WebHooks:
  - Failed webhooks deliveries
</details>

# <a name="docker"></a>Using with Docker

See the [general Docker documentation](docker.md) for installation and background. Below are `sonar-audit`-specific examples.

```sh
# Audit a SonarQube instance — output to stdout
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-audit

# Redirect output to a local file (works on Linux, macOS and Windows PowerShell)
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-audit > audit.csv

# Write to a file using -f: mount the current directory so the file appears on the host
# Linux / macOS:
docker run --rm -v "$(pwd):/output" -w /output \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-audit -f audit.json
# Windows (PowerShell):
docker run --rm -v "${PWD}:/output" -w /output `
  -e SONAR_TOKEN=$SONAR_TOKEN `
  -e SONAR_HOST_URL=https://sonar.acme.com `
  olivierkorach/sonar-tools sonar-audit -f audit.json

# Audit using a local SIF (Support Info File): mount the directory containing it
# Linux / macOS:
docker run --rm -v "$(pwd):/data" -w /data \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-audit --sif support-info.json
# Windows (PowerShell):
docker run --rm -v "${PWD}:/data" -w /data `
  -e SONAR_TOKEN=$SONAR_TOKEN `
  -e SONAR_HOST_URL=https://sonar.acme.com `
  olivierkorach/sonar-tools sonar-audit --sif support-info.json

# If SonarQube Server runs on localhost:
# Linux:
docker run --rm --network host \
  -e SONAR_TOKEN=$SONAR_TOKEN -e SONAR_HOST_URL=http://localhost:9000 \
  olivierkorach/sonar-tools sonar-audit
# macOS / Windows:
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN -e SONAR_HOST_URL=http://host.docker.internal:9000 \
  olivierkorach/sonar-tools sonar-audit
```

# License

Copyright (C) 2019-2026 Olivier Korach
mailto:olivier.korach AT gmail DOT com

This program is free software; you can redistribute it and/or
modify it under the terms of the GNU Lesser General Public
License as published by the Free Software Foundation; either
version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General Public License
along with this program; if not, write to the Free Software Foundation,
Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
