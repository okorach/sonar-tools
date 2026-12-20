#
# sonar-tools
# Copyright (C) 2022-2026 Olivier Korach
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
"""Cmd line options"""

import os
import random
import sys
from argparse import ArgumentParser
from typing import Any, Optional

import sonar.logging as log
import sonar.util.misc as util
import sonar.utilities as sutil
from sonar import errcodes, exceptions, version
from sonar.util import rate_limiter

# Command line options

URL_SHORT = "u"
URL = "url"

URL_TARGET_SHORT = "U"
URL_TARGET = "urlTarget"

TOKEN_SHORT = "t"
TOKEN = "token"
TOKEN_TARGET_SHORT = "T"
TOKEN_TARGET = "tokenTarget"

ORG_SHORT = "o"
ORG = "organization"
ENTERPRISE = "enterprise"
ORG_TARGET_SHORT = "O"
ORG_TARGET = "organizationTarget"

VERBOSE_SHORT = "v"
VERBOSE = "verbosity"

HTTP_TIMEOUT = "httpTimeout"
RATE_LIMITING = "rate_limiting"
SKIP_VERSION_CHECK = "skipVersionCheck"
CERT_SHORT = "c"
CERT = "clientCert"
SKIP_CERT_VERIFY = "skipCertVerify"

REPORT_FILE_SHORT = "f"
REPORT_FILE = "file"

KEY_REGEXP_SHORT = "k"
KEY_REGEXP = "projectKeys"

EXPORT = "export"
EXPORT_SHORT = "e"
IMPORT = "import"
IMPORT_SHORT = "i"
VALIDATE_FILE = "validate"
CONVERT_FROM = "convertFrom"
CONVERT_TO = "convertTo"

METRIC_KEYS_SHORT = "m"
METRIC_KEYS = "metricKeys"

RESOLUTIONS = "resolutions"
SEVERITIES = "severities"
STATUSES = "statuses"
TYPES = "types"


NBR_THREADS = "threads"

BRANCHES_SHORT = "b"
BRANCHES = "branches"

TAGS = "tags"

PULL_REQUESTS_SHORT = "p"
PULL_REQUESTS = "pullRequests"

BRANCH_REGEXP_SHORT = "b"
BRANCH_REGEXP = "branches"

LANGUAGES = "languages"
QP = "qualityProfiles"

FORMAT = "format"
WITH_URL = "withURL"
WITH_NAME_SHORT = "n"
WITH_NAME = "withName"
WITH_LAST_ANALYSIS_SHORT = "a"
WITH_LAST_ANALYSIS = "withLastAnalysis"
WITH_TAGS = "withTags"
SORT_BY = "sortby"
SORT_BY_CHOICES = ("key+", "key-", "ncloc+", "ncloc-", "lastAnalysis+", "lastAnalysis-")

DATE_AFTER = "createdAfter"
DATE_BEFORE = "createdBefore"
DATES_WITHOUT_TIME_SHORT = "d"
DATES_WITHOUT_TIME = "datesWithoutTime"
ANALYZED_AFTER = "analyzedAfter"
LAST_ANALYSIS_DAYS = "lastAnalysisDays"
LAST_CHANGE_DAYS = "lastChangeDays"

LOGFILE_SHORT = "l"
LOGFILE = "logfile"

CSV_SEPARATOR = "csvSeparator"
USE_FINDINGS = "useFindings"

__DEFAULT_CSV_SEPARATOR = ","


OPT_MODE = "mode"
DRY_RUN = "dryrun"
CONFIRM = "confirm"
BATCH = "batch"
RUN_MODE = DRY_RUN

LANGUAGE_MAPPING = {
    "python": "py",
    "csharp": "cs",
    "c#": "cs",
    "javascript": "js",
    "typescript": "ts",
    "objective-c": "objc",
    "objectivec": "objc",
    "html": "web",
    "pl1": "pli",
}

WITH_HISTORY = "history"

WHAT = "what"
WHAT_SETTINGS = "settings"
WHAT_USERS = "users"
WHAT_GROUPS = "groups"
WHAT_GATES = "qualitygates"
WHAT_RULES = "rules"
WHAT_PROFILES = "qualityprofiles"
WHAT_PROJECTS = "projects"
WHAT_APPS = "applications"
WHAT_PORTFOLIOS = "portfolios"
WHAT_LICENSE_PROFILES = "licenseprofiles"

MULTI_VALUED_OPTS = (METRIC_KEYS, RESOLUTIONS, SEVERITIES, STATUSES, TYPES, TAGS, WHAT)

COMPONENT_TYPE = "compType"
PROJECTS = "projects"
PORTFOLIOS = "portfolios"
APPS = "apps"
COMPONENT_TYPES = (PROJECTS, APPS, PORTFOLIOS)


class ArgumentsError(exceptions.SonarException):
    """Arguments error"""

    def __init__(self, message: str) -> None:
        super().__init__(message, errcodes.ARGS_ERROR)


def __convert_args_to_lists(kwargs: dict[str, str]) -> dict[str, str]:
    """Converts arguments that may be CSV into lists"""
    for argname in MULTI_VALUED_OPTS:
        if argname in kwargs and kwargs[argname] is not None and isinstance(kwargs[argname], (str, list)) and len(kwargs[argname]) > 0:
            kwargs[argname] = util.csv_to_list(kwargs[argname])
    if kwargs.get(LANGUAGES) not in (None, ""):
        kwargs[LANGUAGES] = [lang.lower() for lang in util.csv_to_list(kwargs[LANGUAGES])]
        kwargs[LANGUAGES] = [LANGUAGE_MAPPING.get(lang, lang) for lang in util.csv_to_list(kwargs[LANGUAGES])]
    return kwargs


def __check_file_writeable(file: Optional[str]) -> None:
    """If not stdout, verifies that the chosen output file is writeable"""
    if file and file != "-":
        try:
            with open(file, mode="w", encoding="utf-8"):
                pass
        except (PermissionError, FileNotFoundError) as e:
            raise exceptions.SonarException(f"Can't write to file '{file}': {e}", errcodes.OS_ERROR) from e
        os.remove(file)


def __check_org_or_enterprise(kwargs: dict[str, Any]) -> None:
    """Checks the consistency of the organization and enterprise options"""
    if kwargs.get(ENTERPRISE) and kwargs[ORG]:
        raise ArgumentsError(f"Options --{ENTERPRISE} and -{ORG_SHORT} are mutually exclusive")
    is_sqc = sutil.is_sonarcloud_url(kwargs[URL])
    if kwargs.get(ENTERPRISE) and not is_sqc:
        raise ArgumentsError(f"Option --{ENTERPRISE} is only supported for SonarQube Cloud")
    if is_sqc and kwargs[ORG] is None and not kwargs.get(ENTERPRISE):
        raise ArgumentsError(f"Organization (-{ORG_SHORT}) option is mandatory for SonarQube Cloud (or use --{ENTERPRISE})")


def parse_and_check(parser: ArgumentParser, logger_name: Optional[str] = None, verify_token: bool = True) -> object:
    """Parses arguments, applies default settings and perform common environment checks"""
    try:
        args = parser.parse_args()
    except SystemExit:
        sys.exit(errcodes.ARGS_ERROR)

    kwargs = vars(args)
    log.set_logger(filename=kwargs[LOGFILE], logger_name=logger_name)
    log.set_debug_level(kwargs.pop(VERBOSE))
    if (max_calls := kwargs.pop(RATE_LIMITING, None)) is not None:
        if max_calls < 1:
            raise ArgumentsError(f"CLI argument --{RATE_LIMITING} value must be a strictly positive number of calls per 5 minutes")
        rate_limiter.set_max_calls(max_calls)

    log.info("sonar-tools version %s", version.PACKAGE_VERSION)

    if os.getenv("IN_DOCKER", "No") == "Yes":
        kwargs[URL] = kwargs[URL].replace("http://localhost", "http://host.docker.internal")
    kwargs = __convert_args_to_lists(kwargs=kwargs)
    log.debug("CLI arguments = %s", util.json_dump(sutil.redact_tokens(kwargs)))
    if kwargs.get(VALIDATE_FILE, False):
        if not kwargs.get(REPORT_FILE, False):
            raise ArgumentsError(f"File (--{REPORT_FILE} option) is mandatory with options --{VALIDATE_FILE}")
        return args
    if kwargs.get(CONVERT_FROM, False):
        if not kwargs.get(CONVERT_TO, False):
            __check_file_writeable(kwargs.get(CONVERT_TO))
        return args
    if not kwargs.get(IMPORT, False):
        __check_file_writeable(kwargs.get(IMPORT))
    # Verify version randomly once every 10 runs
    if not kwargs[SKIP_VERSION_CHECK] and random.randrange(10) == 0:
        sutil.check_last_version("https://pypi.org/simple/sonar-tools")
    kwargs.pop(SKIP_VERSION_CHECK, None)
    __check_org_or_enterprise(kwargs)
    if URL_TARGET in kwargs and kwargs[URL_TARGET] is None:
        kwargs[URL_TARGET] = kwargs[URL]
    if TOKEN_TARGET in kwargs and kwargs[TOKEN_TARGET] is None:
        kwargs[TOKEN_TARGET] = kwargs[TOKEN]
    if ORG_TARGET in kwargs and kwargs[ORG_TARGET] is None:
        kwargs[ORG_TARGET] = kwargs[ORG]
    if URL_TARGET in kwargs and sutil.is_sonarcloud_url(kwargs[URL_TARGET]) and kwargs[ORG_TARGET] is None:
        raise ArgumentsError(f"Organization (-{ORG_TARGET_SHORT}) option is mandatory for SonarQube Cloud")
    if verify_token:
        sutil.check_token(args.token, sutil.is_sonarcloud_url(kwargs[URL]))
    for opt in (LAST_ANALYSIS_DAYS, LAST_CHANGE_DAYS):
        if kwargs.get(opt) is not None and kwargs[opt] < 1:
            raise ArgumentsError(f"CLI argument --{opt} value must be a strictly positive number of days")
    if ANALYZED_AFTER in kwargs and kwargs[ANALYZED_AFTER] is not None:
        kwargs[ANALYZED_AFTER] = sutil.parse_timestamp(kwargs[ANALYZED_AFTER])
        if kwargs[ANALYZED_AFTER] is None:
            raise ArgumentsError(
                f"CLI argument --{ANALYZED_AFTER} value is not in the expected 'YYYY-MM-DD', 'YYYY-MM-DDTHH:mm:ss' or 'YYYY-MM-DDTHH:mm:ss+HH:MM' format"
            )
    if kwargs.get(LAST_ANALYSIS_DAYS) is not None:
        # Both options are exclusive of each other, a number of days is just another way to define the date
        kwargs[ANALYZED_AFTER] = sutil.days_ago(kwargs[LAST_ANALYSIS_DAYS])
    return args


def add_optional_arg(parser: ArgumentParser, *args: Any, **kwargs: Any) -> ArgumentParser:
    """Adds the branch argument to the parser"""
    kwargs = {"required": False, "default": None} | kwargs
    if kwargs.get("action") == "store_true":
        kwargs["default"] = False
    parser.add_argument(*args, **kwargs)
    return parser


def add_thread_arg(parser: ArgumentParser, action: str, default_value=8) -> ArgumentParser:
    """Adds the threads argument for CLI"""
    args = [f"--{NBR_THREADS}"]
    help_str = f"Define number of threads for {action}, default {default_value}"
    return add_optional_arg(parser, *args, type=int, default=default_value, help=help_str)


def add_branch_arg(parser: ArgumentParser) -> ArgumentParser:
    """Adds the branch argument to the parser"""
    args = [f"-{BRANCH_REGEXP_SHORT}", f"--{BRANCH_REGEXP}"]
    return add_optional_arg(parser, *args, type=str, help="Regexp to select branches that should be extracted")


def add_pull_request_arg(parser: ArgumentParser) -> ArgumentParser:
    """Adds the PR argument to the parser"""
    args = [f"-{PULL_REQUESTS_SHORT}", f"--{PULL_REQUESTS}"]
    return add_optional_arg(parser, *args, help="Use .* to export for all PRs.")


def add_dateformat_arg(parser: ArgumentParser) -> ArgumentParser:
    """Adds the date format argument to the parser"""
    args = [f"-{DATES_WITHOUT_TIME_SHORT}", f"--{DATES_WITHOUT_TIME}"]
    return add_optional_arg(parser, *args, action="store_true", help="Reports timestamps only with date, not time")


def add_url_arg(parser: ArgumentParser) -> ArgumentParser:
    """Adds the option to export URL of objects"""
    return add_optional_arg(parser, f"--{WITH_URL}", action="store_true", help="Also list the URL of the objects")


def add_analyzed_after_arg(parser: ArgumentParser) -> ArgumentParser:
    """Adds the options to filter components analyzed after a given date, or in the last given number of days"""
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        f"--{ANALYZED_AFTER}",
        default=None,
        help="Will only select projects whose last analysis (of any branch or pull request) is equal or after the given date or datetime "
        "(YYYY-MM-DD, YYYY-MM-DDTHH:mm:ss or YYYY-MM-DDTHH:mm:ss+HH:MM). Without timezone, local time is assumed",
    )
    group.add_argument(
        f"--{LAST_ANALYSIS_DAYS}",
        type=int,
        default=None,
        help="Will only select projects whose last analysis (of any branch or pull request) is in the last given number of days",
    )
    return parser


def add_import_export_arg(parser: ArgumentParser, topic: str, import_opt: bool = True, export_opt: bool = True) -> ArgumentParser:
    """Adds the CLI params for export/import"""
    group = parser.add_mutually_exclusive_group()
    if export_opt:
        msg = f" (exclusive of --{IMPORT})" if import_opt else ""
        group.add_argument(f"-{EXPORT_SHORT}", f"--{EXPORT}", required=False, default=False, action="store_true", help=f"To export {topic}{msg}")
    if import_opt:
        msg = f" (exclusive of --{EXPORT})" if export_opt else ""
        group.add_argument(f"-{IMPORT_SHORT}", f"--{IMPORT}", required=False, default=False, action="store_true", help=f"To import {topic}{msg}")
    return parser


def set_common_args(desc: str) -> ArgumentParser:
    """Parses options common to all sonar-tools scripts"""
    parser = ArgumentParser(description=desc)
    args = [f"-{TOKEN_SHORT}", f"--{TOKEN}"]
    help_str = """Token to authenticate to the source SonarQube, default is environment variable $SONAR_TOKEN
        - Unauthenticated usage is not possible"""
    parser = add_optional_arg(parser, *args, default=os.getenv("SONAR_TOKEN", None), help=help_str)

    args = [f"-{URL_SHORT}", f"--{URL}"]
    help_str = """Root URL of the source SonarQube Server or Cloud platform,
        default is environment variable $SONAR_HOST_URL or http://localhost:9000 if not set"""
    parser = add_optional_arg(parser, *args, help=help_str, default=os.getenv("SONAR_HOST_URL", "http://localhost:9000"))

    args = [f"-{ORG_SHORT}", f"--{ORG}"]
    parser = add_optional_arg(parser, *args, help="Organization when using sonar-tools with SonarQube Cloud")

    args = [f"-{VERBOSE_SHORT}", f"--{VERBOSE}"]
    parser = add_optional_arg(parser, *args, choices=["WARN", "INFO", "DEBUG"], default="INFO", help="Logging verbosity level")

    args = [f"-{CERT_SHORT}", f"--{CERT}"]
    parser = add_optional_arg(parser, *args, help="Optional client certificate file (as .pem file)")

    args = [f"--{HTTP_TIMEOUT}"]
    parser = add_optional_arg(parser, *args, default=10, help="HTTP timeout for requests to SonarQube, 10 by default (in seconds)")

    args = [f"--{RATE_LIMITING}"]
    parser = add_optional_arg(
        parser,
        *args,
        type=int,
        help="Max number of API calls per 5 minutes sent to SonarQube Cloud (ignored for SonarQube Server), default 8000. "
        "Calls are paused when reached, and resume when 6%% below",
    )

    args = [f"--{SKIP_CERT_VERIFY}"]
    parser = add_optional_arg(parser, *args, action="store_true", help="Skips SSL certificate verification (useful for self-signed certificates)")

    args = [f"--{SKIP_VERSION_CHECK}"]
    parser = add_optional_arg(parser, *args, action="store_true", help="Prevents sonar-tools to occasionnally check from more recent version")

    args = [f"-{LOGFILE_SHORT}", f"--{LOGFILE}"]
    return add_optional_arg(parser, *args, help="Define location of logfile, logs are only sent to stderr if not set")


def set_key_arg(parser: ArgumentParser) -> ArgumentParser:
    """Adds the cmd line parameter to select object keys"""
    args = [f"-{KEY_REGEXP_SHORT}", f"--{KEY_REGEXP}", "--keys", "--projectKey"]
    return add_optional_arg(parser, *args, type=str, help="Regexp to select projects, apps or portfolios keys")


def add_language_arg(parser: ArgumentParser, object_types: str) -> ArgumentParser:
    """Adds the language selection option"""
    parser.add_argument(f"--{LANGUAGES}", required=False, help=f"Commas separated list of language to filter {object_types}")
    return parser


def add_component_type_arg(parser: ArgumentParser, comp_types: tuple[str] = COMPONENT_TYPES) -> ArgumentParser:
    """Adds the component type selection option"""
    group = parser.add_mutually_exclusive_group()
    for c in comp_types:
        group.add_argument(f"--{c}", required=False, dest=COMPONENT_TYPE, action="store_const", const=c, help=f"Process {c}")
    parser.set_defaults(compType=COMPONENT_TYPES[0])
    return parser


def set_target_sonar_args(parser: ArgumentParser) -> ArgumentParser:
    """Sets the target SonarQube Server or Cloud CLI options"""
    args = [f"-{URL_TARGET_SHORT}", f"--{URL_TARGET}"]
    parser = add_optional_arg(parser, *args, help="Root URL of the target platform when using sonar-findings-sync")

    args = [f"-{TOKEN_TARGET_SHORT}", f"--{TOKEN_TARGET}"]
    help_str = "Token of target platform when using sonar-findings-sync - Unauthenticated usage is not possible"
    parser = add_optional_arg(parser, *args, help=help_str)

    args = [f"-{ORG_TARGET_SHORT}", f"--{ORG_TARGET}"]
    help_str = "Organization when using sonar-findings-sync with SonarQube Cloud as target platform"
    return add_optional_arg(parser, *args, help=help_str)


def set_output_file_args(parser: ArgumentParser, help_str: Optional[str] = None, allowed_formats: tuple[str, ...] = ("csv",)) -> ArgumentParser:
    """Sets the output file CLI options"""
    help_str = help_str or "Report file, stdout by default"
    parser.add_argument(f"-{REPORT_FILE_SHORT}", f"--{REPORT_FILE}", required=False, default=None, help=help_str)
    if len(allowed_formats) > 1:
        args = [f"--{FORMAT}"]
        help_str = "Output format for generated report.\nIf not specified, it is the output file extension if json, csv or yaml, then csv by default"
        parser = add_optional_arg(parser, *args, help=help_str)
    if "csv" in allowed_formats:
        args = [f"--{CSV_SEPARATOR}"]
        help_str = f"CSV separator (for CSV files), default '{__DEFAULT_CSV_SEPARATOR}'"
        parser = add_optional_arg(parser, *args, default=__DEFAULT_CSV_SEPARATOR, help=help_str)
    return parser


def set_what(parser: ArgumentParser, what_list: list[str], operation: str) -> ArgumentParser:
    """Sets the argument to select what to audit or to export as config"""
    args = ["-w", f"--{WHAT}"]
    return add_optional_arg(parser, *args, default="", help=f"What to {operation} {','.join(what_list)}")


def add_settings_arg(parser: ArgumentParser) -> ArgumentParser:
    """Adds the settings argument to the parser"""
    parser.add_argument(
        "-D",
        required=False,
        action="append",
        dest="settings",
        nargs="*",
        help="Pass configuration settings on command line (-D<setting>=<value>)",
    )
    return parser


def add_config_arg(parser: ArgumentParser, file: str) -> ArgumentParser:
    """Adds the config argument to the parser"""
    help_str = f"Creates the $HOME/{file} configuration file, if not already present or outputs to stdout if it already exist"
    add_optional_arg(parser, "--config", dest="config", action="store_true", help=help_str)
    return parser
