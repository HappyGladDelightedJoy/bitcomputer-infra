import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ConfigError
from fixtures import config, live_cluster
from test_cluster import FakeCloud
from smoke import inspect_cluster


def nodes():
    return {"items": [{"metadata": {"name": zone + "-node", "labels": {"topology.kubernetes.io/zone": zone}}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}} for zone in config()["cluster"]["node_locations"]]}


def deployments():
    return {"items": [{"metadata": {"name": name, "generation": 3}, "spec": {"replicas": 1}, "status": {"observedGeneration": 3, "replicas": 1, "readyReplicas": 1, "availableReplicas": 1, "updatedReplicas": 1}} for name in ("frontend", "spring-boot")]}


class SmokeTests(unittest.TestCase):
    def test_active_reads_only_the_named_context_and_reports_ready(self):
        cloud = FakeCloud([live_cluster(), nodes(), deployments(), {"items": []}])
        result = inspect_cluster(config(), "active", "isolated-kubeconfig", cloud)
        self.assertEqual(result["result"], "ready")
        self.assertEqual(result["nodes_by_zone"], {"asia-northeast3-a": 1, "asia-northeast3-c": 1})
        self.assertEqual(result["deployments"], ["frontend", "spring-boot"])
        for args in cloud.calls[1:]:
            self.assertIn("--context=gke_emr-dr-example_asia-northeast3_emr-platform-dr", args)
            self.assertIn("get", args)
            self.assertNotIn("apply", args)

    def test_ready_zero_does_not_pass(self):
        data = deployments()
        data["items"][0]["spec"]["replicas"] = 0
        cloud = FakeCloud([live_cluster(), nodes(), data])
        with self.assertRaisesRegex(ConfigError, "frontend"):
            inspect_cluster(config(), "active", "kubeconfig", cloud)

    def test_old_generation_and_partial_rollout_do_not_pass(self):
        for field in ("observedGeneration", "readyReplicas", "updatedReplicas", "availableReplicas"):
            data = deployments()
            data["items"][0]["status"][field] = 0
            with self.subTest(field=field), self.assertRaisesRegex(ConfigError, "frontend"):
                inspect_cluster(config(), "active", "kubeconfig", FakeCloud([live_cluster(), nodes(), data]))

    def test_old_ready_pod_cannot_mask_an_unready_new_pod(self):
        data = deployments()
        data["items"][0]["status"]["replicas"] = 2
        with self.assertRaisesRegex(ConfigError, "frontend"):
            inspect_cluster(config(), "active", "kubeconfig", FakeCloud([live_cluster(), nodes(), data, {"items": []}]))

    def test_missing_workload_is_not_ignored(self):
        with self.assertRaisesRegex(ConfigError, "spring-boot"):
            inspect_cluster(config(), "active", "kubeconfig", FakeCloud([live_cluster(), nodes(), {"items": deployments()["items"][:1]}]))

    def test_missing_zone_and_not_ready_node_fail(self):
        for mode in ("zone", "ready"):
            data = nodes()
            if mode == "zone":
                data["items"].pop()
            else:
                data["items"][0]["status"]["conditions"][0]["status"] = "False"
            with self.subTest(mode=mode), self.assertRaises(ConfigError):
                inspect_cluster(config(), "active", "kubeconfig", FakeCloud([live_cluster(), data]))

    def test_unbound_required_pvc_fails(self):
        settings = config()
        settings["kubernetes"]["required_claims"] = ["certificates"]
        for claims in ([], [{"metadata": {"name": "certificates"}, "status": {"phase": "Pending"}}]):
            with self.subTest(claims=claims), self.assertRaisesRegex(ConfigError, "certificates"):
                inspect_cluster(settings, "active", "kubeconfig", FakeCloud([live_cluster(), nodes(), deployments(), {"items": claims}]))

    def test_standby_requires_zero_nodes_and_disabled_autoscaler(self):
        result = inspect_cluster(config(), "standby", "kubeconfig", FakeCloud([live_cluster(), {"items": []}]))
        self.assertEqual(result["result"], "standby")
        with self.assertRaises(ConfigError):
            inspect_cluster(config(), "standby", "kubeconfig", FakeCloud([live_cluster(), nodes()]))
        live = live_cluster()
        live["nodePools"][0]["autoscaling"] = {"enabled": True}
        with self.assertRaisesRegex(ConfigError, "autoscaling"):
            inspect_cluster(config(), "standby", "kubeconfig", FakeCloud([live]))

    def test_platform_does_not_require_an_app_already_installed(self):
        result = inspect_cluster(config(), "platform", "kubeconfig", FakeCloud([live_cluster(), nodes()]))
        self.assertEqual(result["result"], "ready")
        self.assertNotIn("deployments", result)


if __name__ == "__main__":
    unittest.main()
