import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lib import spec_validation as validation


class SpecificationValidationTests(unittest.TestCase):
    def test_catalog_uses_the_callers_identifier_rules(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "topic.md").write_text(
                "# Topic\n\n## D2-001 Example\n", encoding="utf-8"
            )
            catalog = {
                "version": 1,
                "specifications": [
                    {
                        "id": "data-2",
                        "path": "topic.md",
                        "prefix": "D2",
                        "rules": ["D2-001"],
                    },
                ],
            }
            (root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
            _, rules = validation.load_catalog(
                root, specification_id=r"[a-z][a-z0-9-]*", rule_prefix=r"[A-Z][A-Z0-9]*"
            )
            self.assertEqual(rules, {"D2-001"})
            with self.assertRaisesRegex(validation.PolicyError, "invalid rule prefix"):
                validation.load_catalog(
                    root, specification_id=r"[a-z][a-z0-9-]*", rule_prefix=r"[A-Z]+"
                )

    def test_declaration_uses_the_callers_allowed_impacts(self):
        body = (
            "Spec-impact: emergency\r\nSpec-rules: A-001\r\n"
            "Spec-change: follow-up\r\nSpec-reason: Restore availability\r\nSpec-evidence: evidence\r\n"
        )
        self.assertEqual(
            validation.parse_declaration(body, {"A-001"}, {"emergency"})["change"],
            "follow-up",
        )
        with self.assertRaisesRegex(
            validation.PolicyError, "invalid specification impact"
        ):
            validation.parse_declaration(body, {"A-001"}, {"changes"})

    def test_manifest_cannot_change_the_trusted_source_or_revision(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / ".github/specs.json"
            manifest.parent.mkdir()
            data = {
                "version": 1,
                "repository": "example/service",
                "specs_repository": "example/specs",
                "specs_revision": "a" * 40,
                "adoption": "reference-only",
                "specifications": [
                    {"id": "example", "rules": ["A-001"], "scope": "Example scope"}
                ],
            }
            catalog = {"example": {"rules": ["A-001"]}}
            parameters = {
                "repository": "example/service",
                "specs_repository": "example/specs",
                "revision": "a" * 40,
            }
            manifest.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(
                validation.adopted_rules(root, catalog, **parameters),
                ({"example"}, {"A-001"}),
            )
            for key, value in (
                ("specs_repository", "other/specs"),
                ("specs_revision", "b" * 40),
            ):
                manifest.write_text(json.dumps({**data, key: value}), encoding="utf-8")
                with self.subTest(key=key), self.assertRaises(validation.PolicyError):
                    validation.adopted_rules(root, catalog, **parameters)
