import copy
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import replication_poc as poc

class ReplicationSafetyTests(unittest.TestCase):
    def setUp(self):
        self.config = {"gcp_project_id":"test-project", "source_name":"poc-source", "replica_name":"poc-replica", "source_host":"10.0.21.7", "replication_username":"emr_gcp_poc", "psa_cidr":"10.90.0.0/16"}
        self.source = {"name":"poc-source", "project":"test-project", "instanceType":"ON_PREMISES_INSTANCE", "onPremisesConfiguration":{"hostPort":"10.0.21.7:3306", "username":"emr_gcp_poc", "caCertificate":"test", "selectedObjects":[{"database":"emrreplicationpoc"}]}}
        self.replica = {"name":"poc-replica", "project":"test-project", "instanceType":"READ_REPLICA_INSTANCE", "masterInstanceName":"test-project:poc-source", "ipAddresses":[{"type":"PRIVATE", "ipAddress":"10.90.0.7"}], "settings":{"ipConfiguration":{"ipv4Enabled":False}}}

    def test_accepts_only_matching_private_replica(self):
        poc.validate_pair(self.config,self.source,self.replica)

    def test_wrong_master_or_primary_cannot_be_started(self):
        for patch in [{"masterInstanceName":"other"},{"instanceType":"CLOUD_SQL_INSTANCE"},{"project":"other"},{"name":"application-primary"}]:
            with self.subTest(patch=patch), self.assertRaises(poc.PocError):
                poc.validate_pair(self.config,self.source,{**self.replica,**patch})

    def test_source_identity_and_tls_cannot_silently_change(self):
        for field,value in [("hostPort","10.0.99.1:3306"),("username","admin"),("caCertificate","")]:
            source=copy.deepcopy(self.source)
            source["onPremisesConfiguration"][field]=value
            with self.subTest(field=field), self.assertRaises(poc.PocError):
                poc.validate_pair(self.config,source,self.replica)

    def test_public_target_is_rejected(self):
        target=copy.deepcopy(self.replica)
        target["ipAddresses"].append({"type":"PRIMARY","ipAddress":"34.1.2.3"})
        with self.assertRaises(poc.PocError): poc.validate_pair(self.config,self.source,target)

    def test_scope_empty_means_all_databases_and_is_rejected(self):
        for selection in [[],[{"database":"bitcomputer"}],[{"database":"emrreplicationpoc"},{"database":"bitcomputer"}]]:
            with self.subTest(selection=selection),self.assertRaises(poc.PocError): poc.require_scope(selection)

    def test_failed_verification_never_starts_replication(self):
        calls=[]
        def api(method,path,body=None):
            calls.append(path)
            return {"errors":[{"type":"CONNECTION_FAILURE"}]}
        with self.assertRaises(poc.PocError): poc.start_verified(api,"poc-replica")
        self.assertEqual(calls,["instances/poc-replica/verifyExternalSyncSettings"])

    def test_start_does_not_skip_verification_or_overwrite_target(self):
        calls=[]
        def api(method,path,body=None):
            calls.append((method,path,body))
            return {"kind":"sql#externalSyncSettingErrorList"} if len(calls)==1 else {"name":"op-1"}
        self.assertEqual(poc.start_verified(api,"poc-replica"),{"name":"op-1"})
        self.assertEqual(calls[1][2],{"syncMode":"ONLINE","skipVerification":False})

    def test_unsupported_source_password_is_rejected_before_database_write(self):
        for password in ["short", "a" * 33]:
            with self.subTest(length=len(password)), patch.object(poc,"source_connection") as connect:
                with self.assertRaises(poc.PocError):
                    poc.prepare_source({**self.config,"binlog_retention_hours":24},{"replication_password":password})
                connect.assert_not_called()

    def test_measure_rechecks_scope_before_opening_database_connections(self):
        source=copy.deepcopy(self.source)
        source["onPremisesConfiguration"]["selectedObjects"]=[]
        def api(method,path,body=None):
            return source if path == "instances/poc-source" else self.replica
        with patch.object(poc,"SqlApi",return_value=api), patch.object(poc,"source_connection") as connect:
            with self.assertRaisesRegex(poc.PocError,"scope"):
                poc.measure(self.config,{"observer_password":"unused"})
            connect.assert_not_called()

    def test_tls_downgrade_is_rejected_before_authentication(self):
        class Base:
            authenticated = False
            def _request_authentication(self): self.authenticated = True
        connection_type = poc.tls_required_connection_type(Base, 2048)
        for tls_enabled, capabilities in [(True, 0), (False, 2048)]:
            connection = connection_type()
            connection.ssl, connection.server_capabilities = tls_enabled, capabilities
            with self.subTest(tls=tls_enabled, capabilities=capabilities), self.assertRaises(poc.PocError):
                connection._request_authentication()
            self.assertFalse(connection.authenticated)
        connection = connection_type()
        connection.ssl, connection.server_capabilities = True, 2048
        connection._request_authentication()
        self.assertTrue(connection.authenticated)

if __name__ == "__main__": unittest.main()
