import copy
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ConfigError, CommandError
from cluster import command_plan, execute_operation, main, validate_live_cluster
from fixtures import config, live_cluster


class FakeCloud:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        if not self.responses:
            raise AssertionError("Unexpected cloud call: " + repr(argv))
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class ClusterTests(unittest.TestCase):
    def test_node_metadata_identity_is_required_for_eso_and_sql_proxy(self):
        self.assertIn('--workload-metadata=GKE_METADATA', command_plan(config(), 'create')[0])
        live = live_cluster()
        live['nodePools'][0]['config']['workloadMetadataConfig'] = {'mode': 'GCE_METADATA'}
        with self.assertRaises(ConfigError):
            validate_live_cluster(config(), live)

    def test_create_has_private_identity_and_named_ranges(self):
        commands = command_plan(config(), "create")
        self.assertEqual(len(commands), 1)
        args = commands[0]
        for flag in ("--enable-private-nodes", "--enable-private-endpoint", "--no-enable-dns-access", "--enable-authorized-networks-on-private-endpoint", "--master-authorized-networks=10.80.0.2/32", "--cluster-secondary-range-name=pods", "--services-secondary-range-name=services", "--workload-pool=emr-dr-example.svc.id.goog", "--gateway-api=standard", "--logging=SYSTEM"):
            self.assertIn(flag, args)
        self.assertNotIn("WORKLOAD", " ".join(args))
        self.assertIn("--num-nodes=1", args)
        self.assertIn("--node-locations=asia-northeast3-a,asia-northeast3-c", args)

    def test_standby_disables_autoscaling_before_zeroing_nodes(self):
        commands = command_plan(config(), "standby")
        self.assertIn("--no-enable-autoscaling", commands[0])
        self.assertIn("resize", commands[1])
        self.assertIn("--num-nodes=0", commands[1])
        self.assertTrue(all("--node-pool=default-pool" in cmd for cmd in commands))

    def test_activate_restores_autoscaling_after_resize_if_requested(self):
        value = config()
        value["cluster"]["autoscaling"]["enabled"] = True
        commands = command_plan(value, "activate")
        self.assertIn("--no-enable-autoscaling", commands[0])
        self.assertIn("--num-nodes=1", commands[1])
        self.assertIn("--enable-autoscaling", commands[2])
        self.assertIn("--min-nodes=1", commands[2])
        self.assertIn("--max-nodes=3", commands[2])

    def test_wrong_project_confirmation_prevents_every_cloud_call(self):
        cloud = FakeCloud([])
        with self.assertRaisesRegex(ConfigError, "confirm-project"):
            execute_operation(config(), "create", cloud, confirm_project="other-project")
        self.assertEqual(cloud.calls, [])

    def test_standby_without_traffic_confirmation_prevents_every_cloud_call(self):
        cloud = FakeCloud([])
        with self.assertRaisesRegex(ConfigError, "production-traffic"):
            execute_operation(config(), "standby", cloud, confirm_project="emr-dr-example")
        self.assertEqual(cloud.calls, [])

    def test_delete_requires_failback_and_no_traffic_confirmations(self):
        cloud = FakeCloud([])
        with self.assertRaisesRegex(ConfigError, "failback-complete"):
            execute_operation(
                config(), "delete", cloud,
                confirm_project="emr-dr-example",
                confirm_no_production_traffic=True,
            )
        self.assertEqual(cloud.calls, [])

        with self.assertRaisesRegex(ConfigError, "production-traffic"):
            execute_operation(
                config(), "delete", cloud,
                confirm_project="emr-dr-example",
                confirm_failback_complete=True,
            )
        self.assertEqual(cloud.calls, [])

    def test_delete_removes_existing_cluster_after_both_confirmations(self):
        cloud = FakeCloud([live_cluster(), {}])
        result = execute_operation(
            config(), "delete", cloud,
            confirm_project="emr-dr-example",
            confirm_no_production_traffic=True,
            confirm_failback_complete=True,
        )
        self.assertEqual(result, {"result": "deleted", "cluster": "emr-platform-dr"})
        self.assertIn("delete", cloud.calls[1])
        self.assertIn("--quiet", cloud.calls[1])

    def test_permission_error_is_not_treated_as_absent_cluster(self):
        cloud = FakeCloud([CommandError("permission denied")])
        with self.assertRaises(CommandError):
            execute_operation(config(), "create", cloud, confirm_project="emr-dr-example")
        self.assertEqual(len(cloud.calls), 1)

    def test_create_is_idempotent_for_matching_cluster(self):
        live = live_cluster()
        cloud = FakeCloud([[{"name": live["name"], "location": live["location"]}], live])
        result = execute_operation(config(), "create", cloud, confirm_project="emr-dr-example")
        self.assertEqual(result["result"], "already-exists")
        self.assertFalse(any("create" in argv for argv in cloud.calls))

    def test_absent_cluster_is_created_and_rechecked(self):
        from cluster_policy import DEFAULTS
        value = config()
        value['cluster']['provisioning'] = dict(DEFAULTS, version='1.34.4-gke.1234567')
        cloud = FakeCloud([[], {}, live_cluster()])
        result = execute_operation(value, "create", cloud, confirm_project="emr-dr-example")
        self.assertEqual(result["result"], "created")
        self.assertIn("create", cloud.calls[1])
        self.assertIn("describe", cloud.calls[2])

    def test_new_cluster_without_reviewed_version_is_not_created(self):
        cloud = FakeCloud([[]])
        with self.assertRaisesRegex(ConfigError, 'provisioning.version'):
            execute_operation(config(), 'create', cloud, confirm_project='emr-dr-example')
        self.assertEqual(len(cloud.calls), 1)

    def test_other_location_same_name_is_not_silently_duplicated(self):
        cloud = FakeCloud([[{"name": "emr-platform-dr", "location": "us-central1"}]])
        with self.assertRaises(ConfigError):
            execute_operation(config(), "create", cloud, confirm_project="emr-dr-example")
        self.assertEqual(len(cloud.calls), 1)

    def test_public_or_foreign_cluster_is_not_reused(self):
        for field in ("public", "network", "service_account", "pod_range", "authorized", "dns"):
            live = live_cluster()
            if field == "public":
                live["privateClusterConfig"]["enablePrivateEndpoint"] = False
            elif field == "network":
                live["network"] = "other-vpc"
            elif field == "service_account":
                live["nodePools"][0]["config"]["serviceAccount"] = "default"
            elif field == "pod_range":
                live["ipAllocationPolicy"]["clusterSecondaryRangeName"] = "other-pods"
            elif field == "authorized":
                live["masterAuthorizedNetworksConfig"]["cidrBlocks"] = [{"cidrBlock": "0.0.0.0/0"}]
            else:
                live["controlPlaneEndpointsConfig"]["dnsEndpointConfig"]["allowExternalTraffic"] = True
            with self.subTest(field=field), self.assertRaises(ConfigError):
                validate_live_cluster(config(), live)

    def test_extra_node_pool_blocks_standby_ambiguity(self):
        live = live_cluster()
        extra = copy.deepcopy(live["nodePools"][0])
        extra["name"] = "unmanaged"
        live["nodePools"].append(extra)
        cloud = FakeCloud([live])
        with self.assertRaises(ConfigError):
            execute_operation(config(), "standby", cloud, confirm_project="emr-dr-example", confirm_no_production_traffic=True)
        self.assertEqual(len(cloud.calls), 1)

    def test_node_auto_provisioning_blocks_standby_and_reuse(self):
        live = live_cluster()
        live["autoscaling"] = {"enableNodeAutoprovisioning": True}
        with self.assertRaisesRegex(ConfigError, "자동 프로비저닝"):
            validate_live_cluster(config(), live)
        self.assertIn("--no-enable-autoprovisioning", command_plan(config(), "create")[0])

    def test_credentials_use_an_isolated_file_and_allow_gcloud_text(self):
        calls = []
        def cloud(argv, **kwargs):
            calls.append((argv, kwargs))
            return live_cluster() if "describe" in argv else None
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "kubeconfig"
            result = execute_operation(config(), "credentials", cloud, confirm_project="emr-dr-example", kubeconfig=target)
        self.assertEqual(calls[-1][1]["env"]["KUBECONFIG"], str(target.resolve()))
        self.assertFalse(calls[-1][1]["expect_json"])
        self.assertEqual(result["result"], "credentials-written")

    def test_symlink_kubeconfig_is_refused(self):
        cloud = FakeCloud([live_cluster()])
        with patch.object(Path, "is_symlink", autospec=True, side_effect=lambda path: path == Path("ignored-config")), self.assertRaises(ConfigError):
            execute_operation(config(), "credentials", cloud, confirm_project="emr-dr-example", kubeconfig="ignored-config")
        self.assertEqual(len(cloud.calls), 1)

    def test_default_cli_only_prints_a_plan(self):
        with patch("cluster.read_config", return_value=config()), patch("cluster.execute_operation") as execute, patch("sys.stdout", new_callable=io.StringIO) as output:
            main(["standby", "--config", "not-read.json"])
        execute.assert_not_called()
        self.assertIn("--num-nodes=0", output.getvalue())

    def test_delete_dry_run_prints_cluster_delete_command(self):
        with patch("cluster.read_config", return_value=config()), patch("cluster.execute_operation") as execute, patch("sys.stdout", new_callable=io.StringIO) as output:
            main(["delete", "--config", "not-read.json"])
        execute.assert_not_called()
        self.assertIn("clusters delete", output.getvalue())


if __name__ == "__main__":
    unittest.main()
