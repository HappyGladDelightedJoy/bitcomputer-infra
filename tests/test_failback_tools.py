import importlib.util
from datetime import datetime, timezone
import sys
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FailbackToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = load("failback_db", "scripts/failback_db.py")
        cls.schema = load("failback_schema", "scripts/failback_schema.py")
        cls.validation = load("failback_validate", "scripts/failback_validate.py")
        cls.business = load("failback_business", "scripts/failback_business.py")
        cls.route53 = load("route53_cutover", "scripts/route53_cutover.py")

    def test_dms_start_is_explicit_and_task_scoped(self):
        base = "arn:aws:dms:ap-northeast-2:123456789012:"
        plan = self.db.commands(base + "task:task-1", base + "rep:rep-1", base + "endpoint:source-1", base + "endpoint:target-1")
        self.assertEqual(plan["start"][-3:], ["start-replication", "--output", "json"])
        self.assertIn(base + "task:task-1", plan["start"])

    def test_schema_review_rejects_rows_and_database_drop(self):
        self.assertTrue(self.schema.schema_only("CREATE TABLE visits (id INT);"))
        for value in ("INSERT INTO visits VALUES (1);", "DROP DATABASE bitcomputer;"):
            with self.assertRaises(self.schema.SchemaError):
                self.schema.schema_only(value)

    def test_validation_requires_dms_business_and_file_agreement(self):
        dms = {"FullLoadProgressPercent": 100, "TablesErrored": 0, "ValidationFailedRecords": 0,
               "ValidationPendingRecords": 0, "CDCLatencySource": 0, "CDCLatencyTarget": 1}
        result = self.validation.evaluate(dms, {"passed": True, "orphan_count": 0},
                                          {"source_manifest_sha256": "a", "target_manifest_sha256": "a", "final_delta": True})
        self.assertEqual(result["result"], "failback-data-validated")
        dms["ValidationFailedRecords"] = 1
        with self.assertRaises(self.validation.ValidationError):
            self.validation.evaluate(dms, {"passed": True, "orphan_count": 0},
                                     {"source_manifest_sha256": "a", "target_manifest_sha256": "a", "final_delta": True})

    def test_validation_accepts_aws_cli_task_and_table_statistics(self):
        dms = {
            "ReplicationTasks": [{"ReplicationTaskStats": {
                "FullLoadProgressPercent": 100, "TablesErrored": 0,
            }}],
            "TableStatistics": [
                {"ValidationFailedRecords": 0, "ValidationPendingRecords": 0},
                {"ValidationFailedRecords": 0, "ValidationPendingRecords": 0},
            ],
            "CDCLatencySource": 1,
            "CDCLatencyTarget": 2,
        }
        result = self.validation.evaluate(
            dms,
            {"passed": True, "orphan_count": 0},
            {"source_manifest_sha256": "a", "target_manifest_sha256": "a", "final_delta": True},
        )
        self.assertEqual(result["result"], "failback-data-validated")
        del dms["CDCLatencyTarget"]
        with self.assertRaises(self.validation.ValidationError):
            self.validation.evaluate(
                dms,
                {"passed": True, "orphan_count": 0},
                {"source_manifest_sha256": "a", "target_manifest_sha256": "a", "final_delta": True},
            )

    def test_validation_merges_unmodified_aws_cli_outputs(self):
        task = {"ReplicationTasks": [{"ReplicationTaskStats": {
            "FullLoadProgressPercent": 100, "TablesErrored": 0,
        }}]}
        tables = {"TableStatistics": [{"ValidationFailedRecords": 0, "ValidationPendingRecords": 0}]}
        merged = self.validation.merge_dms_evidence(task, tables, 0, 1)
        self.assertEqual(merged["TableStatistics"], tables["TableStatistics"])
        self.assertEqual(merged["CDCLatencyTarget"], 1)

    def test_business_validation_sums_named_relationship_orphans(self):
        clean = self.business.parse("waiting.patient\t0\nhistory.patient\t0\n")
        self.assertTrue(clean["passed"])
        broken = self.business.parse("waiting.patient\t2\nhistory.patient\t1\n")
        self.assertEqual(broken["orphan_count"], 3)
        self.assertFalse(broken["passed"])

    def test_route53_change_is_atomic_delete_then_create(self):
        old = {"Name": "www.example.com.", "Type": "A", "TTL": 60, "ResourceRecords": [{"Value": "203.0.113.10"}]}
        batch = self.route53.change_batch("www.example.com", old, "d123.cloudfront.net", "203.0.113.10")
        self.assertEqual([item["Action"] for item in batch["Changes"]], ["DELETE", "CREATE"])
        self.assertEqual(batch["Changes"][1]["ResourceRecordSet"]["Type"], "CNAME")
        with self.assertRaises(self.route53.CutoverError):
            self.route53.change_batch("www.example.com", old, "d123.cloudfront.net", "203.0.113.11")

    def test_route53_requires_fresh_failback_readiness(self):
        now = datetime(2026, 9, 22, 0, 30, tzinfo=timezone.utc)
        ready = {"result": "operator-evidence-complete", "direction": "failback", "target": "aws",
                 "evaluated_at": "2026-09-22T00:00:00Z", "project_id": "emr-dr"}
        self.assertTrue(self.route53.approved_readiness(ready, now))
        for patch in ({"direction": "failover"}, {"evaluated_at": "2026-09-21T20:00:00Z"}):
            with self.subTest(patch=patch), self.assertRaises(self.route53.CutoverError):
                self.route53.approved_readiness({**ready, **patch}, now)


if __name__ == "__main__":
    unittest.main()
