# <a name="sonar-measures-export"></a>sonar-measures-export

Exports one or all projects with all (or some selected) measures in a CSV file.
The CSV is sent to standard output.
Plenty of issue filters can be specified from the command line, type `sonar-measures-export -h` for details

Basic Usage: `sonar-measures-export -m _main [-f <file>] [--format csv|json] [-b] [-r] [-p] [-d] [-d] [-n] [-a] [--withURL] [--analyzedAfter <date> | --lastAnalysisDays <days>]`
- `-m | --metricKeys`: comma separated list of metrics to export
  - `-m _main` is a shortcut to list all main metrics. It's the recommended option
  - `-m _all` is a shortcut to list all metrics, including the most obscure ones
  - When the SonarQube Advanced Security (SCA) add-on is enabled on the platform, all SCA metrics (`domain: DependencyRisks`, e.g. `sca_count_any_issue`, `sca_rating_vulnerability`, ...) are automatically included in `_main`
- `-f`: Define file for output (default stdout). File extension is used to deduct expected format (json if file.json, csv otherwise)
- `--format`: Choose export format between csv (default) and json
- `-b | --withBranches`: Exports measures for all project branches (by default only export measures of the main branch)
- `-r | --ratingsAsNumbers`: Converts ratings as numbers (by default ratings are exported as letters between A and E)
- `-p | --percentsAsString`: Converts percentages as strings "xy.z%" (by default percentages are exported as floats between 0 and 1)
- `-d | --datesWithoutTime`: Outputs dates without time
- `-n | --withName`: Outputs the project or portfolio name in addition to the key
- `-a | --withLastAnalysis`: Output the last analysis date (all branches and PR taken into account) in addition to the LOCs
- `--analyzedAfter <date>`: Only select projects whose last analysis (most recent of all branches and pull requests) is equal or after the given date. Accepted formats: `YYYY-MM-DD` (00:00:00 local time of the machine running the tool), `YYYY-MM-DDTHH:mm:ss` (local time of the machine running the tool) or `YYYY-MM-DDTHH:mm:ss+HH:MM` (with timezone), e.g. `--analyzedAfter 2026-10-21T10:00:00+02:00`. Useful for incremental extractions
- `--lastAnalysisDays <days>`: Only select projects whose last analysis (most recent of all branches and pull requests) is in the last given number of days. Exclusive of `--analyzedAfter`
- `--withURL`: Outputs the URL of the project or portfolio for each record
- `--history`: Export measures history instead of only the last value
- `-h`, `-u`, `-t`, `-o`, `-v`, `-l`, `--httpTimeout`, `--threads`, `--clientCert`, `--skipCertVerify`: See **sonar-tools** [common parameters](https://github.com/okorach/sonar-tools/blob/master/README.md)


## Required Permissions

`sonar-measures-export` needs `Browse` permission on all projects of the SonarQube Server or Cloud instance

## Requirements and Installation

`sonar-measures-export` is installed through the **sonar-tools** [general installation](https://github.com/okorach/sonar-tools/blob/master/README.md#install)

## Common command line parameters

`sonar-measures-export` accepts all the **sonar-tools** [common parameters](https://github.com/okorach/sonar-tools/blob/master/README.md)


## Examples
```
export SONAR_HOST_URL=https://sonar.acme-corp.com
export SONAR_TOKEN=squ_83356c9b2db891d45da2a119a29cdc4d03fe654e

# Exports LoCs, nbr of bugs and number of vulnerabilities of all projects main branch
sonar-measures-export -m ncloc,bugs,vulnerabilities >measures.csv

# Exports main metrics of all projects and all their branches
sonar-measures-export -m _main -b -f measures.json

# Exports all metrics of projects myProjectKey1 and myOtherProjectKey main branch. Convert ratings to letters
sonar-measures-export -k myProjectKey1,myOtherProjectKey -m _all -r -f all_measures.csv

# On a platform with the SonarQube Advanced Security (SCA) add-on enabled, the default _main export
# automatically includes the SCA dependency-risk metrics (counts and ratings for vulnerabilities,
# licenses, malware, security and any-issue, with current and new-code variants)
sonar-measures-export -m _main -f measures_with_sca.csv

# Limit to specific SCA metrics
sonar-measures-export -m sca_count_vulnerability,sca_rating_vulnerability,new_sca_count_vulnerability -f sca.csv
```

## <a name="docker"></a>Using with Docker

See the [general Docker documentation](docker.md) for installation and background. Below are `sonar-measures-export`-specific examples.

```sh
# Export measures to stdout
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-measures-export -m _main

# Redirect stdout to a local file (works on Linux, macOS and Windows PowerShell)
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-measures-export -m _main > measures.csv

# Write to a file using -f: mount the current directory so the file appears on the host
# Linux / macOS:
docker run --rm -v "$(pwd):/output" -w /output \
  -e SONAR_TOKEN=$SONAR_TOKEN \
  -e SONAR_HOST_URL=https://sonar.acme.com \
  olivierkorach/sonar-tools sonar-measures-export -m _main -f measures.csv
# Windows (PowerShell):
docker run --rm -v "${PWD}:/output" -w /output `
  -e SONAR_TOKEN=$SONAR_TOKEN `
  -e SONAR_HOST_URL=https://sonar.acme.com `
  olivierkorach/sonar-tools sonar-measures-export -m _main -f measures.csv

# If SonarQube Server runs on localhost:
# Linux:
docker run --rm --network host \
  -e SONAR_TOKEN=$SONAR_TOKEN -e SONAR_HOST_URL=http://localhost:9000 \
  olivierkorach/sonar-tools sonar-measures-export -m _main
# macOS / Windows:
docker run --rm \
  -e SONAR_TOKEN=$SONAR_TOKEN -e SONAR_HOST_URL=http://host.docker.internal:9000 \
  olivierkorach/sonar-tools sonar-measures-export -m _main
```
