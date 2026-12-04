import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jsonschema import Draft202012Validator

from packdelta.policy import Policy, PathBudget
from test_release_06 import ROOT, invoke

SCHEMA = ROOT / "schemas" / "policy-v1.schema.json"


class PolicyValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.policy = self.root / "policy.json"
        self.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.validator = Draft202012Validator(self.schema)

    def test_schema_covers_every_rule_and_example(self):
        Draft202012Validator.check_schema(self.schema)
        self.assertEqual(set(self.schema["properties"]), set(Policy.__dataclass_fields__))
        self.assertEqual(set(self.schema["$defs"]["pathBudget"]["properties"]), set(PathBudget.__dataclass_fields__))
        for p in (ROOT / "examples").glob("*policy.json"):
            with self.subTest(path=p):
                self.validator.validate(json.loads(p.read_text(encoding="utf-8")))
                code, out, err = invoke("validate-policy", p, "--format", "json")
                self.assertEqual(code, 0, err)
                self.assertTrue(json.loads(out)["valid"])

    def test_requirements_match_check_without_scanning(self):
        cases = [
            ({}, False, "any", "any"),
            ({"max_archive_bytes": 0}, False, "archive", "any"),
            ({"max_growth_bytes": 0}, True, "any", "any"),
            ({"deny_new_extensions": True}, True, "any", "any"),
            ({"max_non_file_bytes": 0}, False, "zip", "any"),
            ({"max_compressed_growth_bytes": 0}, True, "zip", "zip"),
            ({"path_budgets": [{"pattern": "src/**", "max_growth_bytes": 0}]}, True, "any", "any"),
            ({"path_budgets": [{"pattern": "src/**", "max_compressed_bytes": 0}]}, False, "zip", "any"),
            ({"path_budgets": [{"pattern": "src/**", "max_compressed_growth_bytes": 0}]}, True, "zip", "zip"),
        ]
        for data, required, artifact, baseline in cases:
            with self.subTest(policy=data):
                self.policy.write_text(json.dumps(data), encoding="utf-8")
                with patch("packdelta.cli.scan", side_effect=AssertionError("unexpected scan")):
                    code, out, err = invoke("validate-policy", self.policy, "--format", "json")
                self.assertEqual(code, 0, err)
                report = json.loads(out)
                self.assertEqual((report["baseline_required"], report["artifact_format"], report["baseline_format"]),
                                 (required, artifact, baseline))
                self.assertEqual(Policy.load(self.policy).requirements(), {k: report[k] for k in
                                 ("baseline_required", "artifact_format", "baseline_format")})
        for fmt in ("text", "markdown", "html"):
            code, out, err = invoke("validate-policy", self.policy, "--format", fmt)
            self.assertEqual(code, 0, err)
            self.assertIn("VALID", out)
            self.assertIn("Baseline: required (zip)", out)

    def test_invalid_policies_use_same_loader_as_check(self):
        invalid = [
            '{"unknown":1}', '{"max_archive_bytes":true}', '{"max_archive_bytes":-1}', '{"deny_new_extensions":0}',
            '{"require":["x","x"]}', '{"forbid":["../x"]}', '{"allow_sensitive":["a//b"]}',
            '{"path_budgets":[{"pattern":"a","max_expanded_bytes":0},{"pattern":"a","max_growth_bytes":0}]}',
            '{"path_budgets":[{"pattern":"a"}]}', '{"path_budgets":[{"pattern":"a","max_archive_bytes":0}]}',
            '{"max_archive_bytes":1,"max_archive_bytes":2}',
            '{"path_budgets":[{"pattern":"a","pattern":"b","max_growth_bytes":0}]}',
            '{"require":["a\\n"]}', '{"require":["a\\u0000"]}', '{"require":["/a"]}', '{"require":["a/"]}',
            '{"max_file_bytes":1.0}', '{"max_file_bytes":NaN}', '{"max_file_bytes":null}', '{"require":',
            '[]',
        ]
        for value in invalid:
            with self.subTest(value=value):
                self.policy.write_text(value, encoding="utf-8")
                code, out, err = invoke("validate-policy", self.policy, "--format", "json")
                self.assertEqual(code, 2)
                self.assertFalse(out)
                self.assertTrue(err)
                # Policy loading precedes scanning even for a missing artifact.
                check_code, _, check_err = invoke("check", self.root / "missing", "--policy", self.policy)
                self.assertEqual(check_code, 2)
                self.assertEqual(check_err, err)
        for data in ({"unknown": 1}, {"require": ["x", "x"]}, {"forbid": ["../x"]},
                     {"forbid": ["a//b"]}, {"path_budgets": [{"pattern": "a"}]},
                     {"max_file_bytes": -1}, {"deny_sensitive_paths": "true"}):
            self.assertFalse(self.validator.is_valid(data), data)

    def test_legacy_literal_brackets_and_distinct_lists(self):
        data = {"require": ["build/[raw", "a[[]b"], "allow_sensitive": ["a[[]b"]}
        self.policy.write_text(json.dumps(data), encoding="utf-8")
        self.validator.validate(data)
        code, _, err = invoke("validate-policy", self.policy)
        self.assertEqual(code, 0, err)
