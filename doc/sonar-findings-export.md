# sonar-findings-export
(Also available as `sonar-issues-export` for backward compatibility, but **deprecated**)

Exports a list of issues as CSV, JSON or SARIF format. The export is sent to standard output or into a file
Plenty of issue filters can be specified from the command line, type `sonar-findings-export -h` for details.
:warning: On large SonarQube Server or Cloud instances with a lot of issues, it can be stressful for the instance (many API calls) and very long to export all issues. It's recommended to define filters that will only export a subset of all issues (see examples below).

Basic Usage: `sonar-findings-export [--format csv|json|sarif] [--sarifNoCustomProperties] [-k <keyList>] ...`

- `--format csv|json|sarif`: Choose export format. Default is based on output file extension, and csv in last - `--sarifNoCustomProperties`: For SARIF export. By default all Sonar custom properties are exported which makes the SARIF export quite verbose. Use this option to not export the Sonar custom properties (only the SARIF standard ones)
- `--statuses <statusList>`: Only export findings with given statuses, comma separated among OPEN,CONFIRMED,REOPENED,RESOLVED,CLOSED,IN_SANDBOX,TO_REVIEW,REVIEWED
- `--resolutions <resolutionList>`: Only export findings with given resolution, comma separated among FALSE-POSITIVE,WONTFIX,FIXED,REMOVED,ACCEPTED,SAFE,ACKNOWLEDGED,FIXED
- `--severities <severityList>`: Only export findings with given resolution, comma separated among BLOCKER,CRITICAL,MAJOR,MINOR,INFO
- `--types <typeList>`: Only export findings with given type, comma separated among BUG,VULNERABILITY,CODE_SMELL,SECURITY_HOTSPOT,DEPENDENCY_RISK. `DEPENDENCY_RISK` is exclusive of all other type values and exports SCA dependency risks (requires the SonarQube Advanced Security add-on, available on SonarQube Server 2025.4+ Enterprise/Data Center editions and on SonarQube Cloud)
- `--createdAfter <YYYY-MM-DD>`: Only export findings created after a given date
- `--createdBefore <YYYY-MM-DD>`: Only export findings created before a given date
- `--lastChangeDays <days>`: Only export issues and hotspots last modified in the given number of days. Not supported with `DEPENDENCY_RISK`
- `--tags <tagList>`: Comma separated list of tags corresponding to issues
- `--languages <languageList>`: Comma separated list of languages from whom findings should be exported
- `--useFindings`: Use SonarQube Server `api/projects/export_findings` whenever possible, No effect with SonarQube Cloud
- `-k <keyList>`: Comma separated list of keys of objects to export (all objects if not specified)
- `-b <branchList>`: For projects and apps, comma separated list of branches to export (Use * for all branches)
- `--datesWithoutTime`: Reports timestamps only with date, not time
- `-h`, `-u`, `-t`, `-o`, `-v`, `-l`, `--httpTimeout`, `--threads`, `--clientCert`, `--skipCertVerify`: See **sonar-tools** [common parameters](https://github.com/okorach/sonar-tools/blob/master/README.md)


## Required Permissions

`sonar-findings-export` needs `Browse` permission on all projects, applications or portfolios for which findings are exported

## Requirements and Installation

`sonar-findings-export` is installed through the **sonar-tools** [general installation](https://github.com/okorach/sonar-tools/blob/master/README.md#install)

## Common command line parameters

`sonar-config` accepts all the **sonar-tools** [common parameters](https://github.com/okorach/sonar-tools/blob/master/README.md)

## Examples
```
export SONAR_HOST_URL=https://sonar.acme-corp.com
export SONAR_TOKEN=squ_83356c9b2db891d45da2a119a29cdc4d03fe654e

# Exports all issues (main branch). This can be very long and stressful for SonarQube APIs
sonar-findings-export >all_issues.csv

# Exports all issues of project myProjectKey
sonar-findings-export -k myProjectKey -f project_issues.csv

# Exports all false positive and won't fix issues across all projects
sonar-findings-export -r FALSE-POSITIVE,WONTFIX -f fp_wf.json

# Exports all issues created in 2020
sonar-findings-export -a 2020-01-01 -b 2020-12-31 -f issues_created_in_2020.csv

# Exports all vulnerabilities and bugs
sonar-findings-export -types VULNERABILITY,BUG --format json >bugs_and_vulnerabilities.json

# Exports all vulnerabilities and bugs in SARIF format
sonar-findings-export -types VULNERABILITY,BUG --format sarif >bugs_and_vulnerabilities.sarif.json

# Export all findings of project myProjectKey in SARIF format without the custom Sonar properties
sonar-findings-export -k myProjectKey ----sarifNoCustomProperties -f myProjectKey.sarif

# Export all SCA dependency risks (vulnerable dependencies, prohibited licenses, malware)
# Requires the SonarQube Advanced Security add-on
sonar-findings-export --types DEPENDENCY_RISK -f dependency_risks.csv

# Export dependency risks of a specific project on a given branch as JSON
sonar-findings-export --types DEPENDENCY_RISK -k myProjectKey -b main --format json >risks.json
```

## SCA dependency risks

When `--types DEPENDENCY_RISK` is used, `sonar-findings-export` queries the SCA `api/v2/sca/issues-releases` endpoint instead of the regular issues/hotspots endpoints. The export schema differs from regular findings and includes package metadata (name, version, package manager, transitivity, scope) along with vulnerability identifiers (CVE) and CVSS score.

CSV columns: `key, projectKey, projectName, type, quality, severity, status, headline, CVE, cvssScore, packageName, packageVersion, packageManager, transitivity, scope, newlyIntroduced, assignee, branch, pullRequest, createdAt`.

Notes:
- `--types DEPENDENCY_RISK` cannot be combined with other type values.
- For applications, the export is automatically expanded to the underlying project members (SCA risks are queried per-project).
- Pull requests and branches are supported via the standard `-b` / PR options.

## <a name="docker"></a>Using with Docker

See the [general Docker documentation](docker.md) for installation and background. Below are `sonar-findings-export`-specific examples.

```sh
# Export findings to stdout
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-findings-export

# Redirect stdout to a local file (works on Linux, macOS and Windows PowerShell)
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-findings-export > findings.csv

# Write to a file using -f: mount the current directory so the file appears on the host
# Linux / macOS:
docker run --rm -v "$(pwd):/output" -w /output \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-findings-export -f findings.json
# Windows (PowerShell):
docker run --rm -v "${PWD}:/output" -w /output `
  -e SONAR_TOKEN=$SONAR_TOKEN `
  -e SONAR_HOST_URL=https://sonar.acme.com `
  olivierkorach/sonar-tools sonar-findings-export -f findings.json

# If SonarQube Server runs on localhost:
# Linux:
docker run --rm --network host \
  -e SONAR_TOKEN=$SONAR_TOKEN -e SONAR_HOST_URL=http://localhost:9000 \
  olivierkorach/sonar-tools sonar-findings-export
# macOS / Windows:
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN -e SONAR_HOST_URL=http://host.docker.internal:9000 \
  olivierkorach/sonar-tools sonar-findings-export
```
