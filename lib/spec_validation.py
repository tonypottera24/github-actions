"""Offline validation helpers for specification catalogs and PR declarations."""

import json
import os
import re
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit


class PolicyError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise PolicyError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def read_json(path):
    value = json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=unique_object
    )
    require(isinstance(value, dict), "expected a JSON object")
    return value


def local_file(root, relative):
    require(isinstance(relative, str) and bool(relative), "missing relative path")
    parts = PurePosixPath(relative)
    require(not parts.is_absolute() and ".." not in parts.parts, "unsafe relative path")
    path = root / parts
    require(path.is_file() and not path.is_symlink(), "missing file or symlink")
    require(path.resolve().is_relative_to(root.resolve()), "path escapes repository")
    return path


def prose(text):
    return re.sub(r"```.*?```", "", text, flags=re.S)


def load_catalog(root, *, specification_id, rule_prefix):
    data = read_json(local_file(root, "catalog.json"))
    require(
        type(data.get("version")) is int and data["version"] == 1,
        "unsupported catalog version",
    )
    entries = data.get("specifications")
    require(isinstance(entries, list) and entries, "empty specification catalog")
    by_id, all_rules, paths, prefixes = {}, set(), set(), set()
    for entry in entries:
        require(
            isinstance(entry, dict) and set(entry) == {"id", "path", "prefix", "rules"},
            "invalid catalog entry",
        )
        identity, path, prefix, rules = (
            entry[key] for key in ("id", "path", "prefix", "rules")
        )
        require(
            isinstance(identity, str) and re.fullmatch(specification_id, identity),
            "invalid specification ID",
        )
        require(
            isinstance(prefix, str) and re.fullmatch(rule_prefix, prefix),
            "invalid rule prefix",
        )
        document = local_file(root, path)
        require(
            identity not in by_id and path not in paths and prefix not in prefixes,
            "duplicate specification",
        )
        text = prose(document.read_text(encoding="utf-8"))
        found = re.findall(rf"^#{{2,3}} ({rule_prefix}-[0-9]{{3}})\b", text, flags=re.M)
        require(isinstance(rules, list) and rules, "missing rule IDs")
        rule_pattern = re.escape(prefix) + r"-[0-9]{3}"
        require(
            all(
                isinstance(rule, str) and re.fullmatch(rule_pattern, rule)
                for rule in rules
            ),
            "invalid rule ID",
        )
        require(
            len(set(rules)) == len(rules) and not all_rules.intersection(rules),
            "duplicate rule ID",
        )
        require(found == rules, "catalog and rule headings differ")
        by_id[identity] = entry
        all_rules.update(rules)
        paths.add(path)
        prefixes.add(prefix)
    return by_id, all_rules


def check_links(root):
    for path in root.rglob("*.md"):
        if ".git" in path.relative_to(root).parts:
            continue
        require(not path.is_symlink(), "Markdown symlinks are not supported")
        for target in re.findall(
            r"\]\(([^\s)]+)\)", prose(path.read_text(encoding="utf-8"))
        ):
            url = urlsplit(target)
            if url.scheme or url.netloc:
                require(
                    url.scheme == "https" and bool(url.netloc),
                    "external links must use HTTPS",
                )
                continue
            linked = (
                (path.parent / unquote(url.path)).resolve()
                if url.path
                else path.resolve()
            )
            require(
                linked.is_relative_to(root.resolve()) and linked.is_file(),
                "broken relative Markdown link",
            )
            if url.fragment and linked.suffix == ".md":
                headings = re.findall(
                    r"^#{1,6} (.+)$",
                    prose(linked.read_text(encoding="utf-8")),
                    flags=re.M,
                )
                anchors = {
                    re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
                    for heading in headings
                }
                require(
                    unquote(url.fragment) in anchors, "broken relative heading anchor"
                )


def parse_declaration(body, rules, allowed_impacts):
    # An edited PR body can contain CRLF or CR newlines.
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    fields = {}
    for key in ("impact", "rules", "change", "reason", "evidence"):
        values = re.findall(r"^Spec-" + key + r":[ \t]*([^\r\n]*)$", body, flags=re.M)
        require(len(values) == 1, "PR must contain one Spec-" + key + " field")
        value = values[0].strip()
        require(
            value
            and value.lower()
            not in {"todo", "tbd", "...", "explain here", "replace me"},
            "unfinished Spec-" + key,
        )
        fields[key] = value
    require(fields["impact"] in allowed_impacts, "invalid specification impact")
    selected = (
        []
        if fields["rules"] == "none"
        else [rule.strip() for rule in fields["rules"].split(",")]
    )
    require(
        len(set(selected)) == len(selected) and set(selected) <= rules,
        "unknown or duplicate PR rule ID",
    )
    if fields["impact"] != "none":
        require(bool(selected), "behavior work must reference adopted rules")
        require(fields["evidence"] != "none", "behavior work must link evidence")
    return fields


def pull_request_body(repository):
    if os.environ.get("GITHUB_EVENT_NAME") != "pull_request":
        return None
    event = read_json(Path(os.environ["GITHUB_EVENT_PATH"]))
    origin = event.get("repository")
    require(
        isinstance(origin, dict) and origin.get("full_name") == repository,
        "event repository mismatch",
    )
    request = event.get("pull_request")
    require(isinstance(request, dict), "invalid pull request event")
    body = request.get("body")
    require(body is None or isinstance(body, str), "invalid pull request body")
    return body or ""


def adopted_rules(consumer, catalog, *, repository, specs_repository, revision):
    require(
        bool(re.fullmatch(r"[a-f0-9]{40}", revision)),
        "specs revision must be a full commit SHA",
    )
    data = read_json(local_file(consumer, ".github/specs.json"))
    fields = {
        "version",
        "repository",
        "specs_repository",
        "specs_revision",
        "adoption",
        "specifications",
    }
    require(set(data) == fields, "invalid adoption fields")
    require(
        type(data["version"]) is int and data["version"] == 1,
        "unsupported adoption version",
    )
    require(
        data["repository"] == repository
        and data["specs_repository"] == specs_repository,
        "adoption repository mismatch",
    )
    require(data["specs_revision"] == revision, "manifest and action revision differ")
    require(
        data["adoption"] == "reference-only",
        "adoption must not claim delivery or conformance",
    )
    entries = data["specifications"]
    require(isinstance(entries, list) and entries, "missing adopted specifications")
    ids, selected = set(), set()
    for entry in entries:
        require(
            isinstance(entry, dict) and set(entry) == {"id", "rules", "scope"},
            "invalid adopted specification",
        )
        identity = entry["id"]
        require(
            isinstance(identity, str) and identity in catalog and identity not in ids,
            "unknown or duplicate adopted specification",
        )
        require(
            isinstance(entry["scope"], str) and entry["scope"].strip(),
            "missing adoption scope",
        )
        rules = entry["rules"]
        require(
            isinstance(rules, list)
            and rules
            and all(isinstance(rule, str) for rule in rules),
            "invalid adopted rule list",
        )
        require(len(set(rules)) == len(rules), "duplicate adopted rule")
        require(set(rules) <= set(catalog[identity]["rules"]), "unknown adopted rule")
        ids.add(identity)
        selected.update(rules)
    return ids, selected
