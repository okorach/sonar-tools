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

"""Detection of suspicious paths (build artifacts, generated code, 3rd party code, test code) in a project source tree"""

import re

UTILITY_LANGUAGES = ("xml", "json", "yaml", "html")

# Directory names (matched on any segment of the path) that hint at build artifacts
BUILD_ARTIFACT_DIRS = frozenset({"target", "build", "bin", "obj", "dist", "out"})

# Directory names (matched on any segment of the path) that hint at 3rd party libraries
THIRD_PARTY_DIRS = frozenset({"node_modules", "vendor", "vendors", "bower_components", "site-packages", "includes", "contrib", ".venv", "venv"})

# Directory names (matched on any segment of the path) that hint at generated code
GENERATED_DIRS = frozenset({"gen", "generated", "auto-generated", "__generated__", "generated-sources", "openapi-generated", ".dart_tool"})

# Directory names (matched on any segment of the path) that hint at test code
TEST_DIRS = frozenset({"test", "tests", "__tests__", "spec", "specs", "testing", "it", "e2e"})

# File name patterns (matched on the file name only) that hint at generated code
GENERATED_FILE_PATTERNS = tuple(
    re.compile(p)
    for p in (
        r".*\.pb\.go$",
        r".*_grpc\.pb\.go$",
        r".*\.pb\.gw\.go$",
        r".*_pb2(_grpc)?\.pyi?$",
        r".*_grpc_pb\.js$",
        r".*_pb\.(js|d\.ts)$",
        r".*\.pb\.(h|cc)$",
        r".*(OuterClass|Grpc)\.java$",
        r".*\.(g|g\.i|Designer|generated)\.cs$",
        r".*(AssemblyInfo|AssemblyAttributes)\.cs$",
        r".*_Impl\.java$",
        r".*MapperImpl\.java$",
        r"ObjectFactory\.java$",
        r"(BuildConfig|R)\.java$",
        r".*_(gen|string)\.go$",
        r".*\.gen\.go$",
        r"zz_generated.*\.go$",
        r"(mock_.*|.*_mock)\.go$",
        r"(wire_gen|bindata)\.go$",
        r".*\.(generated|gen)\.tsx?$",
        r".*\.min\.js$",
        r".*\.bundle\.js$",
        r".*\.js\.map$",
        r".*_generated\.py$",
        r"ui_.*\.py$",
        r".*_rc\.py$",
        r".*\.generated\.rs$",
        r".*\.generated\.swift$",
        r".*\.(g|freezed|gr)\.dart$",
        r"__CG__.*\.php$",
    )
)


def _dir_segments(path: str, is_dir: bool) -> list[str]:
    """Returns the directory segments of a path (the last segment is excluded for files)"""
    parts = [p for p in path.split("/") if p]
    return parts if is_dir else parts[:-1]


def has_dir_in(path: str, names: frozenset[str], is_dir: bool = False) -> bool:
    """Returns whether any directory segment of a path (case insensitive) is one of the given names"""
    return any(seg.lower() in names for seg in _dir_segments(path, is_dir))


def is_build_artifact(path: str, is_dir: bool = False) -> bool:
    """Returns whether a path looks like a build artifact"""
    return has_dir_in(path, BUILD_ARTIFACT_DIRS, is_dir)


def is_third_party(path: str, is_dir: bool = False) -> bool:
    """Returns whether a path looks like a 3rd party library"""
    return has_dir_in(path, THIRD_PARTY_DIRS, is_dir)


def is_generated(path: str, is_dir: bool = False) -> bool:
    """Returns whether a path looks like generated code"""
    if has_dir_in(path, GENERATED_DIRS, is_dir):
        return True
    if is_dir:
        return False
    name = path.rsplit("/", maxsplit=1)[-1]
    return any(p.match(name) for p in GENERATED_FILE_PATTERNS)


def is_test(path: str, is_dir: bool = False) -> bool:
    """Returns whether a path looks like test code"""
    return has_dir_in(path, TEST_DIRS, is_dir)
