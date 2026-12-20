#
# sonar-tools
# Copyright (C) 2019-2026 Olivier Korach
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
"""Abstraction of the SonarQube "rule" concept"""

from __future__ import annotations

import concurrent.futures
import json
from typing import TYPE_CHECKING, Any, Optional

import sonar.logging as log
import sonar.util.misc as util
import sonar.utilities as sutil
from sonar import exceptions, languages
from sonar.api.manager import ApiOperation as Oper
from sonar.sqobject import SqObject
from sonar.util import cache
from sonar.util import constants as c
from sonar.util import issue_defs as idefs
from sonar.util import rule_helper as rhelp

if TYPE_CHECKING:
    from sonar.platform import Platform
    from sonar.util.types import ApiPayload, ConfigSettings, KeyList, ObjectJsonRepr

TYPE_TO_QUALITY = {
    idefs.TYPE_BUG: idefs.QUALITY_RELIABILITY,
    idefs.TYPE_VULN: idefs.QUALITY_SECURITY,
    idefs.TYPE_HOTSPOT: idefs.QUALITY_SECURITY,
    idefs.TYPE_CODE_SMELL: idefs.QUALITY_MAINTAINABILITY,
}

SONAR_REPOS = {
    "abap",
    "ansible",
    "apex",
    "apexdre",
    "azureresourcemanager",
    "c",
    "cloudformation",
    "cobol",
    "cpp",
    "csharpsquid",
    "roslyn.sonaranalyzer.security.cs",
    "css",
    "dart",
    "docker",
    "flex",
    "go",
    "gosecurity",
    "godre",
    "githubactions",
    "java",
    "javaarchitecture",
    "javabugs",
    "javasecurity",
    "javascript",
    "jsarchitecture",
    "jssecurity",
    "jcl",
    "kotlin",
    "kotlinsecurity",
    "kubernetes",
    "objc",
    "php",
    "phpsecurity",
    "pli",
    "plsql",
    "python",
    "pythonbugs",
    "pythonenterprise",
    "pythonsecurity",
    "ipython",
    "ipythonenterprise",
    "ipythonsecurity",
    "rpg",
    "ruby",
    "rubydre",
    "rust",
    "scala",
    "secrets",
    "shell",
    "shelldre",
    "swift",
    "terraform",
    "text",
    "tsql",
    "typescript",
    "tsarchitecture",
    "tssecurity",
    "vb",
    "vbnet",
    "vbnetsecurity",
    "Web",
    "xml",
}

EXTERNAL_REPOS = {
    "external_pylint": "py",
    "external_bandit": "py",
    "external_flake8": "py",
    "external_mypy": "py",
    "external_ruff": "py",
    "external_shellcheck": "shell",
    "external_tflint": "terraform",
    "external_hadolint": "docker",
    "external_eslint_repo": "js",
    "external_tslint_repo": "ts",
    "external_psalm": "php",
    "external_phpstan": "php",
    "external_detekt": "kotlin",
    "external_ktlint": "kotlin",
    "external_govet": "go",
    "external_gometalinter": "go",
    "external_golangci-lint": "go",
    "external_golint": "go",
    "external_valgrind-cpp": "cpp",
    "external_rubocop": "ruby",
    "external_pmd": "java",
    "external_checkstyle": "java",
    "external_spotbugs": "java",
    "fb-contrib": "java",
    "findbugs": "java",
    "external_scalastyle": "scala",
    "external_scapegoat": "scala",
    "external_roslyn": "cs",
    "external_swiftLint": "swift",
    "external_stylelint": "css",
}

CSV_EXPORT_FIELDS = [
    "key",
    "language",
    "repo",
    "securityImpact",
    "reliabilityImpact",
    "maintainabilityImpact",
    "name",
    "ruleType",
    "tags",
    "legacySeverity",
    "legacyType",
]

LEGACY_CSV_EXPORT_FIELDS = ["key", "language", "repo", "type", "severity", "name", "ruleType", "tags"]


def _build_description(data: dict) -> Optional[str]:
    """Builds the rule HTML description from the api/rules/search payload.

    Recent SonarQube versions return the description in ``descriptionSections``
    (an array of ``{key, content}`` entries) and no longer in ``description``.
    Behaviour:

    * If ``descriptionSections`` is present and contains a single entry with
      ``key == "default"``, the description is just that entry's ``content``.
    * If ``descriptionSections`` is present with multiple entries, the
      description is the concatenation of ``<h1>{key}</h1>{content}`` for each.
    * Otherwise, fall back to the legacy ``description`` field.
    """
    sections = data.get("descriptionSections")
    if sections:
        if len(sections) == 1 and sections[0].get("key") == "default":
            return sections[0].get("content", "")
        return "".join(f"<h1>{s.get('key', '')}</h1>{s.get('content', '')}" for s in sections)
    return data.get("description")


class Rule(SqObject):
    """Abstraction of the Sonar Rule concept"""

    CACHE = cache.Cache()

    def __init__(self, endpoint: Platform, data: ApiPayload) -> None:
        super().__init__(endpoint, data)
        self.key = data["key"]
        log.debug("Loading rule object '%s'", self.key)
        self.severity = data.get("severity")
        self.repo = data.get("repo")
        self.type = data.get("type")
        self._impacts = {}
        if "impacts" in data:
            self._impacts = {imp["softwareQuality"]: imp["severity"] for imp in data["impacts"]}
        elif self.type in idefs.STD_TYPES:
            self._impacts = {TYPE_TO_QUALITY[self.type]: self.severity}

        self.tags: Optional[list[str]] = None if len(data.get("tags", [])) == 0 else data["tags"]
        self.systags = data.get("sysTags", [])
        self.name = data.get("name", None)
        self.language = data.get("lang", None)
        if not self.language:
            log.debug("Guessing rule '%s' language from repo '%s'", self.key, str(data.get("repo", "")))
            self.language = EXTERNAL_REPOS.get(data.get("repo", ""), "UNKNOWN")
        self.template_key = data.get("templateKey")
        self.description = _build_description(data)
        self.custom_desc = data.get("mdDesc" if self.template_key else "mdNote")
        self.created_at = data["createdAt"]
        self.is_template = data.get("isTemplate", False)
        self._clean_code_attribute = {
            "attribute": data.get("cleanCodeAttribute", None),
            "attribute_category": data.get("cleanCodeAttributeCategory", None),
        }
        log.debug("Loaded rule %s", self.key)
        self.__class__.CACHE.put(self)

    def __str__(self) -> str:
        return f"rule key '{self.key}'"

    @classmethod
    def get_object(cls, endpoint: Platform, key: str, use_cache: bool = True) -> Rule:
        """Returns a rule object from it key

        :param endpoint: The SonarQube reference
        :param key: The rule key
        :param use_cache: Whether to use cached object, default True
        :return: The Rule object corresponding to the input rule key
        :raises: ObjectNotFound if rule does not exist
        """
        if len(cls.CACHE.from_platform(endpoint)) == 0:
            cls.search(endpoint, threads=8, use_cache=False, include_external=True)
        if use_cache and (o := cls.CACHE.get(endpoint.local_url, key)):
            return o
        cls.get_paginated(endpoint=endpoint, params={"include_external": True, "q": key})
        if o := cls.CACHE.get(endpoint.local_url, key):
            return o
        raise exceptions.ObjectNotFound(key, f"Rule key '{key}' not found")

    @classmethod
    def get_external_rule(cls, endpoint: Platform, key: str) -> Rule:
        """Returns an external rule object from it key, that may not be listed by a search

        :param endpoint: The SonarQube reference
        :param key: The rule key
        :return: The Rule object corresponding to the input rule key
        :raises: ObjectNotFound if rule does not exist
        """
        if o := cls.CACHE.get(endpoint.local_url, key):
            return o
        api, _, api_params, ret = endpoint.api.get_details(Rule, Oper.GET, key=key, actives="true")
        rule_data = json.loads(endpoint.get(api, params=api_params).text)[ret]
        rule_data["key"] = key
        return Rule(endpoint, rule_data)

    @classmethod
    def create(cls, endpoint: Platform, key: str, **kwargs: Any) -> Rule:
        """Creates a rule object

        :param endpoint: The SonarQube reference
        :param key: The rule key
        :param kwargs: Additional parameters to create the rule
        :return: The created rule object
        :raises: UnsupportedOperation if the rule creation is not supported on SonarQube Cloud
        :raises: SonarException if the rule creation fails
        """
        if endpoint.is_sonarcloud():
            raise exceptions.UnsupportedOperation("Can't create or extend rules on SonarQube Cloud")
        params = kwargs.copy()
        (_, params["customKey"]) = key.split(":")
        params["impacts"] = ";".join([f"{k}={v}" for k, v in params.get("impacts", {}).items()])
        log.debug("Creating rule key '%s'", key)
        params.pop("severity" if endpoint.is_mqr_mode() else "impacts", None)
        api, _, api_params, _ = endpoint.api.get_details(cls, Oper.CREATE, **params)
        endpoint.post(api, params=api_params)
        created_rule = cls.get_object(endpoint=endpoint, key=key)
        created_rule.custom_desc = kwargs.get("markdownDescription", "NO DESCRIPTION")
        return created_rule

    @classmethod
    def instantiate(cls, endpoint: Platform, key: str, template_key: str, data: ObjectJsonRepr) -> Rule:
        """Instantiates a rule from a rule template, with a certain number of parameters defined in data"""
        if endpoint.is_sonarcloud():
            raise exceptions.UnsupportedOperation("Can't instantiate rules on SonarQube Cloud")
        try:
            rule = Rule.get_object(endpoint, key)
            log.info("Rule key '%s' already exists, instantiation skipped..., returning %s", key, rule)
            return rule
        except exceptions.ObjectNotFound:
            pass
        log.info("Instantiating rule key '%s' from template key '%s'", key, template_key)
        rule_params = ";".join(
            [f"{p['key']}={str(p.get('value', '')).lower() if isinstance(p['value'], bool) else p.get('value', '')}" for p in data["params"]]
        )
        return Rule.create(
            key=key,
            endpoint=endpoint,
            templateKey=template_key,
            name=data.get("name", key),
            impacts={k.upper(): v.upper() for k, v in data.get("impacts", {}).items()} if "impacts" in data else None,
            severity=data.get("severity").upper() if "severity" in data else None,
            params=rule_params,
            markdownDescription=data.get("description", "NO DESCRIPTION"),
        )

    @classmethod
    def search_quality_profile(
        cls, endpoint: Platform, quality_profile_id: str, language: str, use_cache: bool = True, threads: int = 4
    ) -> dict[str, Rule]:
        """Searches rules in a quality profile

        :param endpoint: The SonarQube reference
        :param quality_profile_id: The quality profile ID
        :param use_cache: Whether to use local cache or query SonarQube, default True (use cache)
        :param threads: Number of threads to use for parallel search, default 4
        :return: Dict of rules indexed by rule key
        """
        if use_cache and not cls.CACHE.is_complete(endpoint):
            return cls.search(endpoint, use_cache=False, threads=threads)
        if use_cache and cls.CACHE.is_complete(endpoint):
            log.info("Searching rules in quality profile '%s' for language '%s': Cache hit!", quality_profile_id, language)
            return {rule.key: rule for rule in cls.CACHE.from_platform(endpoint).values() if rule.is_active_in_quality_profile(quality_profile_id)}
        log.info("Searching rules in quality profile '%s' for language '%s': Cache miss, querying SonarQube", quality_profile_id, language)
        return cls.search(endpoint, qprofile=quality_profile_id, languages=language, use_cache=use_cache, threads=threads)

    @classmethod
    def search(cls, endpoint: Platform, use_cache: bool = False, threads: int = 4, **search_params: Any) -> dict[str, Rule]:
        """Searches rules with optional filtergrep s

        :param endpoint: The SonarQube reference
        :param use_cache: Whether to use local cache or query SonarQube, default True (use cache)
        :param threads: Number of threads to use for parallel search, default 4
        :param search_params: Search filters (see api/rules/search parameters)
        :return: Dict of rules indexed by rule key
        """
        log.debug("Searching rules with params %s", search_params)
        if endpoint.is_sonarcloud():
            search_params |= {"with_organization": True}
        tmp_params = {k: v for k, v in search_params.items() if k not in ("include_external", "activation")}
        if use_cache and len(tmp_params) == 0 and cls.CACHE.is_complete(endpoint):
            log.debug("Searching rules from cache")
            return cls.CACHE.from_platform(endpoint)
        langs = search_params.pop("languages", None)
        lang_list = util.csv_to_list(langs) if langs else list(languages.Language.search(endpoint).keys())
        for lang_key in lang_list:
            if not languages.Language.exists(endpoint, language=lang_key):
                raise exceptions.ObjectNotFound(key=lang_key, message=f"Language '{lang_key}' does not exist")
        log.info("Getting rules for %d languages", len(lang_list))
        rule_list: dict[str, Rule] = {}
        # Groups languages by 15 to accelerate searches (groups must not overlap, else rules are fetched several times)
        lang_groups = [lang_list[i : i + 15] for i in range(0, len(lang_list), 15)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(threads, len(lang_groups)), thread_name_prefix="RuleSearch") as executor:
            futures = [
                executor.submit(cls.get_paginated, endpoint, threads=threads, params=search_params | {"languages": lang_group, "activation": "true"})
                for lang_group in lang_groups
            ]
            for future in concurrent.futures.as_completed(futures):
                try:
                    rule_list |= future.result(timeout=120)
                except Exception as e:
                    log.error("Error searching rules by language group: %s", e)
        log.info("Rule search returning a list of %d rules", len(rule_list))
        if len(tmp_params) == 0:
            log.info("Rule search is complete, marking cache as complete")
            cls.CACHE.set_complete(endpoint=endpoint, is_complete=True)
        elif not cls.CACHE.is_complete(endpoint):
            log.info("Rule search is partial, can't mark cache as complete")
        return rule_list

    def refresh(self, use_cache: bool = True) -> Rule:
        """Refreshes a rule object from the platform

        :param use_cache: If True, will use the cache to avoid unnecessary calls
        :return: The object
        """
        if use_cache and "actives" in self.sq_json:
            return self

        try:
            api, _, api_params, _ = self.endpoint.api.get_details(self, Oper.GET, key=self.key, actives="true")
            data = json.loads(self.get(api, params=api_params).text)
        except exceptions.ObjectNotFound:
            self.__class__.CACHE.pop(self)
            raise
        self.sq_json.update(data["rule"])
        self.sq_json["actives"] = data["actives"].copy()
        return self

    def delete(self) -> bool:
        """Deletes a rule, returns whether the operation succeeded"""
        return self.delete_object(key=self.key)

    def is_extended(self) -> bool:
        """Returns True if the rule has been extended with tags or a custom description, False otherwise"""
        return self.tags is not None or (not self.template_key and self.custom_desc is not None)

    def is_instantiated(self) -> bool:
        """Returns True if the rule is instantiated from a template, False otherwise"""
        return self.template_key is not None

    def to_json(self) -> ObjectJsonRepr:
        """Returns the JSON representation of the rule"""
        return util.remove_nones(self.sq_json | {"templateKey": self.template_key})

    def to_csv(self) -> list[str]:
        data = vars(self)
        tags = self.systags + (self.tags if self.tags else [])
        data["tags"] = ",".join(sorted(tags))
        data["ruleType"] = "STANDARD"
        if self.is_template:
            data["ruleType"] = "TEMPLATE"
        elif self.template_key:
            data["ruleType"] = "INSTANTIATED"
        if self.endpoint.is_mqr_mode():
            data["legacySeverity"] = data.pop("severity", "")
            data["legacyType"] = data.pop("type", "")
            for qual in idefs.MQR_QUALITIES:
                data[qual.lower() + "Impact"] = self._impacts.get(qual, "")
            return [data[key] for key in CSV_EXPORT_FIELDS]
        return [data[key] for key in LEGACY_CSV_EXPORT_FIELDS]

    def export(self, full: bool = False) -> ObjectJsonRepr:
        """Returns the JSON corresponding to a rule export"""
        rule = self.to_json()
        d = {"severity": rule.get("severity", ""), "impacts": self.impacts(), "description": self.custom_desc}
        if len(rule.get("params", [])) > 0:
            params = util.sort_list_by_key(rule["params"], "key")
            d["params"] = {p["key"]: p for p in params} if full else {p["key"]: p.get("defaultValue", "") for p in params}
        mapping = {"isTemplate": "isTemplate", "tags": "tags", "lang": "language", "templateKey": "templateKey"}
        d |= {newkey: rule[oldkey] for oldkey, newkey in mapping.items() if oldkey in rule}
        if not d["isTemplate"]:
            d.pop("isTemplate", None)
        if full:
            d.update({f"_{k}": v for k, v in rule.items() if k not in ("severity", "params", "isTemplate", "tags", "mdNote", "lang")})
            d.pop("_key", None)
        return util.remove_nones(d)

    def set_tags(self, tags: list[str]) -> bool:
        """Sets rule custom tags"""
        log.info("Setting %s custom tags to '%s' ", str(self), str(tags))
        api, _, api_params, _ = self.endpoint.api.get_details(self, Oper.UPDATE, key=self.key, tags=util.list_to_csv(tags))
        if ok := self.post(api, params=api_params).ok:
            self.tags = sorted(tags) if len(tags) > 0 else None
        return ok

    def reset_tags(self) -> bool:
        """Removes all custom tags from the rule"""
        log.debug("Removing custom tags from %s", str(self))
        return self.set_tags([])

    def set_description(self, description: str) -> bool:
        """Extends rule description"""
        if self.endpoint.is_sonarcloud():
            raise exceptions.UnsupportedOperation("Can't extend rules description on SonarQube Cloud")
        log.info("Setting %s custom description to '%s'", str(self), description)
        api, _, api_params, _ = self.endpoint.api.get_details(self, Oper.UPDATE, key=self.key, markdown_note=description)
        if ok := self.post(api, params=api_params).ok:
            self.custom_desc = description if description != "" else None
        return ok

    def reset_description(self) -> bool:
        """Resets rule custom description"""
        return self.set_description("")

    def clean_code_attribute(self) -> dict[str, str]:
        """Returns the rule clean code attributes"""
        return self._clean_code_attribute

    def __get_quality_profile_data(self, quality_profile_id: str) -> Optional[dict[str, str]]:
        """Returns the data of a quality profile if the rule is active in it"""
        self.refresh()
        return next((qp for qp in self.sq_json.get("actives", []) if qp["qProfile"] == quality_profile_id), None)

    def is_active_in_quality_profile(self, quality_profile_id: str) -> bool:
        """Returns True if the rule is active in a given quality profile, False otherwise"""
        self.refresh()
        return bool(self.__get_quality_profile_data(quality_profile_id))

    def is_prioritized_in_quality_profile(self, quality_profile_id: str) -> bool:
        """Returns True if the rule is a prioritized rule in a given quality profile, False otherwise"""
        if (found_qp := self.__get_quality_profile_data(quality_profile_id)) is None:
            return False
        return found_qp.get("prioritizedRule", False)

    def impacts(self, quality_profile_id: Optional[str] = None, substitute_with_default: bool = True) -> dict[str, str]:
        """Returns the rule clean code attributes"""
        if not quality_profile_id or not self.is_active_in_quality_profile(quality_profile_id):
            return self._impacts if len(self._impacts) > 0 else {TYPE_TO_QUALITY[self.type]: self.severity}
        qp = self.__get_quality_profile_data(quality_profile_id)
        if self.endpoint.is_mqr_mode():
            qp_impacts = {imp["softwareQuality"]: imp["severity"] for imp in qp["impacts"]}
            default_impacts = self._impacts
        else:
            qp_impacts = {TYPE_TO_QUALITY[self.type]: self.severity}
            default_impacts = {TYPE_TO_QUALITY[self.type]: self.severity}

        if substitute_with_default:
            return {k: c.DEFAULT if qp_impacts[k] == default_impacts.get(k, qp_impacts[k]) else v for k, v in qp_impacts.items()}
        return qp_impacts

    def rule_severity(self, quality_profile_id: Optional[str] = None, substitute_with_default: bool = True) -> str:
        """Returns the severity, potentially customized in a QP"""
        if not quality_profile_id or not self.is_active_in_quality_profile(quality_profile_id):
            return c.DEFAULT if substitute_with_default else self.severity
        found_qp = self.__get_quality_profile_data(quality_profile_id)
        return c.DEFAULT if substitute_with_default and found_qp["severity"] == self.severity else found_qp["severity"]

    def custom_parameters_in_quality_profile(self, quality_profile_id: str) -> Optional[dict[str, str]]:
        """Returns the rule custom params in the QP if any, else None"""
        if (found_qp := self.__get_quality_profile_data(quality_profile_id)) is None:
            return None
        return None if "params" not in found_qp or len(found_qp["params"]) == 0 else {p["key"]: p.get("value", "") for p in found_qp["params"]}


def get_facet(facet: str, endpoint: Platform) -> dict[str, str]:
    """Returns a facet as a count per item in the facet"""
    api, _, api_params, _ = endpoint.api.get_details(Rule, Oper.SEARCH, ps=1, facets=facet)
    data = json.loads(endpoint.get(api, params=api_params).text)
    return {f["val"]: f["count"] for f in data["facets"][0]["values"]}


def count(endpoint: Platform, **params: Any) -> int:
    """Count number of rules that correspond to certain filters"""
    api, _, api_params, _ = endpoint.api.get_details(Rule, Oper.SEARCH, **{**params, "ps": 1})
    return json.loads(endpoint.get(api, params=api_params).text)["total"]


def export(endpoint: Platform, export_settings: ConfigSettings, **kwargs: Any) -> ObjectJsonRepr:
    """Returns a JSON export of all rules"""
    log.info("Exporting rules")
    full = export_settings.get("FULL_EXPORT", False)
    threads = export_settings.get("threads", 16 if endpoint.is_sonarcloud() else 8)
    all_rules = Rule.search(endpoint=endpoint, use_cache=False, threads=threads).items()
    if full:
        # The details (1 API call per rule) only add the quality profiles activations, that are exported with the full export only.
        # Everything else needed by the export (params, tags, notes, impacts...) is in the api/rules/search payload
        get_all_rules_details(endpoint=endpoint, threads=threads)

    rule_list = {}
    rule_list["instantiated"] = {k: rule.export(full) for k, rule in all_rules if rule.is_instantiated()}
    rule_list["extended"] = {k: rule.export(full) for k, rule in all_rules if rule.is_extended()}
    if not full:
        rule_list["extended"] = util.remove_nones(
            {
                k: {"tags": v.get("tags", None), "description": v.get("description", None)}
                for k, v in rule_list["extended"].items()
                if "tags" in v or "description" in v
            }
        )
    if full:
        rule_list["standard"] = {k: rule.export(full) for k, rule in all_rules if not rule.is_instantiated() and not rule.is_extended()}

    for k in ("instantiated", "extended", "standard", "thirdParty"):
        if len(rule_list.get(k, {})) == 0:
            rule_list.pop(k, None)
    rule_list = rhelp.convert_rules_json(rule_list)
    if write_q := kwargs.get("write_q", None):
        write_q.put(rule_list)
        write_q.put(sutil.WRITE_END)
    return rule_list


def import_config(endpoint: Platform, config_data: ObjectJsonRepr, key_list: KeyList = None) -> bool:
    """Imports a sonar-config configuration"""
    if not (rule_data := config_data.get("rules")):
        log.info("No customized rules (custom tags, extended description) to import")
        return True
    if endpoint.is_sonarcloud():
        raise exceptions.UnsupportedOperation("Can't import rules in SonarQube Cloud")
    Rule.search(endpoint=endpoint, use_cache=False)
    log.info("Importing extended rules (custom tags, extended description)")
    converted_data = util.list_to_dict(rule_data.get("extended", []), "key")
    for key, custom in converted_data.items():
        log.info("Importing rule key '%s' with customization %s", key, custom)
        try:
            rule = Rule.get_object(endpoint, key)
        except exceptions.ObjectNotFound:
            log.warning("Rule key '%s' does not exist, can't import it", key)
            continue
        if "description" in custom:
            rule.set_description(custom["description"])
        if "tags" in custom:
            rule.set_tags(util.csv_to_list(custom["tags"]))

    log.info("Importing custom rules (instantiated from rule templates)")
    converted_data = util.list_to_dict(rule_data.get("instantiated", []), "key")
    for key, instantiation_data in converted_data.items():
        log.info("Importing instantiated rule key '%s' with instantiation data %s", key, instantiation_data)
        try:
            rule = Rule.get_object(endpoint, key)
            log.debug("Instantiated rule key '%s' already exists, instantiation skipped", key)
            continue
        except exceptions.ObjectNotFound:
            pass
        try:
            template_rule = Rule.get_object(endpoint, instantiation_data["templateKey"])
        except exceptions.ObjectNotFound:
            log.warning("Rule template key '%s' does not exist, can't instantiate it", key)
            continue
        except KeyError:
            log.warning("Template key information is mission in config JSON for instantiated rule '%s', rule creation skipped", key)
            continue
        Rule.instantiate(endpoint=endpoint, key=key, template_key=template_rule.key, data=instantiation_data)
    return True


def _collect_qp_actives(endpoint: Platform, qp_key: str, language: str) -> Optional[dict[str, list[ApiPayload]]]:
    """Collects the rules activations of a quality profile with api/rules/search?qprofile=<key>&activation=true,
    that returns the activations of all the rules of the profile in the "actives" field of the response (1 call per page of 500 rules)

    :return: The activations of the profile as {<rule_key>: [<activation>]}, or None if the response does not contain the "actives" field
    """
    actives: dict[str, list[ApiPayload]] = {}
    page, nb_pages = 1, 1
    while page <= nb_pages:
        api, _, params, _ = endpoint.api.get_details(Rule, Oper.SEARCH, qprofile=qp_key, activation="true", languages=language, ps=500, p=page)
        data = json.loads(endpoint.get(api, params=params, **({"with_organization": True} if endpoint.is_sonarcloud() else {})).text)
        if "actives" not in data and data.get("rules"):
            log.warning(
                "api/rules/search?qprofile=%s&activation=true returned no 'actives' field, response fields are %s", qp_key, sorted(data.keys())
            )
            return None
        for rule_key, activations in data.get("actives", {}).items():
            actives.setdefault(rule_key, []).extend(a for a in activations if a.get("qProfile", qp_key) == qp_key)
        nb_pages = sutil.nbr_pages(data)
        page += 1
    return actives


def get_all_rules_details(endpoint: Platform, threads: int = 8) -> bool:
    """Collects all rules details (the activations of the rules in quality profiles)

    The activations are collected with 1 search per quality profile (a few calls in total) instead of 1 api/rules/show call per rule.
    If a search response does not contain the activations, falls back to 1 api/rules/show call per rule.

    :param Platform endpoint: The SonarQube Server or Cloud platform
    :param int threads: Number of threads to parallelize the process
    :return: Whether all rules collection succeeded
    """
    from sonar import qualityprofiles  # pylint: disable=import-outside-toplevel

    rule_list = Rule.search(endpoint=endpoint, use_cache=True, threads=threads).values()
    if all("actives" in r.sq_json for r in rule_list):
        return True
    all_actives: dict[str, list[ApiPayload]] = {}
    try:
        qps = list(qualityprofiles.QualityProfile.search(endpoint, use_cache=False).values())
        log.info("Collecting rules activations for %d quality profiles", len(qps))
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(threads, max(len(qps), 1)), thread_name_prefix="QPActives") as executor:
            futures = [executor.submit(_collect_qp_actives, endpoint, qp.key, qp.language) for qp in qps]
            for future in futures:
                qp_actives = future.result(timeout=300)
                if qp_actives is None:
                    raise exceptions.UnsupportedOperation("api/rules/search does not return the activations")
                for rule_key, activations in qp_actives.items():
                    all_actives.setdefault(rule_key, []).extend(activations)
        for rule in rule_list:
            rule.sq_json["actives"] = all_actives.get(rule.key, [])
        return True
    except Exception as e:  # pylint: disable=broad-exception-caught
        log.warning("Could not collect rules activations from quality profiles searches (%s), collecting them rule by rule", e)
    return _get_rules_details_one_by_one(endpoint, rule_list, threads)


def _get_rules_details_one_by_one(endpoint: Platform, rule_list: Any, threads: int) -> bool:
    """Collects all rules details with 1 api/rules/show call per rule"""
    ok = True
    if endpoint.is_sonarcloud():
        threads = max(threads, 32)
    log.info("Collecting rules details for %d rules with %d threads", len(rule_list), threads)
    with concurrent.futures.ThreadPoolExecutor(max_workers=threads, thread_name_prefix="RuleDetails") as executor:
        futures = [executor.submit(Rule.refresh, rule, True) for rule in rule_list]
        i, nb_rules = 0, len(futures)
        for future in concurrent.futures.as_completed(futures):
            try:
                future.result(timeout=10)
                i += 1
                if i % 100 == 0 or i == nb_rules:
                    log.info("Collected rules details for %d rules out of %d (%d%%)", i, nb_rules, int(100 * i / nb_rules))
            except Exception as e:
                log.error(f"{e!s} for {future!s}.")
                ok = False
    return ok


def convert_rule_list_for_yaml(rule_list: ObjectJsonRepr) -> list[ObjectJsonRepr]:
    """Converts a rule dict (key: data) to prepare for yaml by adding severity and key"""
    return util.dict_to_list(rule_list, "key", "severity")


def third_party(endpoint: Platform) -> list[Rule]:
    """Returns the list of rules coming from 3rd party plugins"""
    return [
        r
        for r in Rule.search(endpoint, use_cache=True, include_external=True).values()
        if r.repo and r.repo not in SONAR_REPOS and not r.repo.startswith("external_")
    ]


def instantiated(endpoint: Platform) -> list[Rule]:
    """Returns the list of rules that are instantiated"""
    return [r for r in Rule.search(endpoint, use_cache=True).values() if r.template_key is not None]


def severities(endpoint: Platform, json_data: dict[str, Any]) -> Optional[dict[str, str]]:
    """Returns the list of severities from a given rule JSON data"""
    if endpoint.is_mqr_mode():
        return {impact["softwareQuality"]: impact["severity"] for impact in json_data.get("impacts", [])}
    return json_data.get("severity")
