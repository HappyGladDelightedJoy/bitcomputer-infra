"""Synthetic RDS -> Cloud SQL PoC. No application tables, promotion or DNS writes."""
from __future__ import annotations
import argparse
import hashlib
import ipaddress
import json
import math
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.request
import uuid

DATABASE = "emrreplicationpoc"
SYSTEM_DATABASES = {"mysql", "sys", "performance_schema", "information_schema"}

class PocError(ValueError): pass

def require(ok, reason):
    if not ok: raise PocError(reason)

def require_scope(selection):
    require(selection == [{"database": DATABASE}], "source_scope_must_be_synthetic_database_only")

def tls_required_connection_type(base, ssl_flag):
    class TlsRequiredConnection(base):
        def _request_authentication(self):
            require(self.ssl and self.server_capabilities & ssl_flag, "mysql_tls_required_before_authentication")
            return super()._request_authentication()
    return TlsRequiredConnection

def tls_connection(**kwargs):
    import pymysql
    return tls_required_connection_type(pymysql.Connection, pymysql.constants.CLIENT.SSL)(**kwargs)

def validate_pair(cfg, source, replica):
    require(source.get("name") == cfg["source_name"] and replica.get("name") == cfg["replica_name"], "instance_identity")
    require(source.get("project") == replica.get("project") == cfg["gcp_project_id"], "project_identity")
    require(source.get("instanceType") == "ON_PREMISES_INSTANCE" and replica.get("instanceType") == "READ_REPLICA_INSTANCE", "external_replica_required")
    require(replica.get("masterInstanceName", "").split(":")[-1] == cfg["source_name"], "replica_master")
    origin = source.get("onPremisesConfiguration", {})
    require(origin.get("hostPort") == cfg["source_host"] + ":3306", "source_endpoint")
    require(origin.get("username") == cfg["replication_username"] and bool(origin.get("caCertificate")), "source_auth_tls")
    require(not replica.get("settings", {}).get("ipConfiguration", {}).get("ipv4Enabled", True), "public_ip_enabled")
    ips = replica.get("ipAddresses", [])
    require(not any(x["type"] == "PRIMARY" for x in ips), "public_ip_present")
    require(any(x["type"] == "PRIVATE" and ipaddress.ip_address(x["ipAddress"]) in ipaddress.ip_network(cfg["psa_cidr"]) for x in ips), "private_psa_address")

def start_verified(api, replica):
    result = api("POST", f"instances/{replica}/verifyExternalSyncSettings", {"syncMode":"ONLINE", "selectedObjects":[{"database":DATABASE}], "verifyConnectionOnly":False, "verifyReplicationOnly":False})
    require(not result.get("errors"), "external_sync_verification_failed:" + json.dumps(result.get("errors", [])))
    return api("POST", f"instances/{replica}/startExternalSync", {"syncMode":"ONLINE", "skipVerification":False})

def cli(args):
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    require(result.returncode == 0, "cli_failed:" + args[1])
    return result.stdout

class SqlApi:
    def __init__(self, project):
        require(bool(re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project)), "project_format")
        self.base = "https://sqladmin.googleapis.com/v1/projects/" + project + "/"
        self.token = cli([shutil.which("gcloud.cmd") or "gcloud", "auth", "print-access-token"]).strip()

    def __call__(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, method=method, headers={"Authorization":"Bearer " + self.token,"Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(request, timeout=120) as response: return json.load(response)
        except urllib.error.HTTPError as exc:
            # Request bodies and authentication material are never included in errors.
            raise PocError(f"SQL API {method} {path}: HTTP {exc.code}") from None

    def wait(self, operation):
        deadline = time.monotonic() + 1800
        while operation.get("status") != "DONE":
            require(time.monotonic() < deadline, "operation_timeout")
            time.sleep(5)
            operation = self("GET", "operations/" + operation["name"])
        require(not operation.get("error"), "operation_failed:" + json.dumps(operation.get("error", {})))
        return {"name":operation["name"], "status":operation["status"]}

def source_connection(cfg):
    aws = shutil.which("aws")
    def call(*args): return json.loads(cli([aws,"--profile",cfg["aws_profile"],"--region",cfg["aws_region"],*args,"--output","json"]))
    require(call("sts","get-caller-identity")["Account"] == cfg["aws_account_id"], "aws_account_identity")
    db = call("rds","describe-db-instances","--db-instance-identifier",cfg["rds_instance"])["DBInstances"][0]
    require(db["Endpoint"]["Address"] == cfg["rds_endpoint"] and not db["PubliclyAccessible"], "rds_identity_or_public_access")
    secret = json.loads(call("secretsmanager","get-secret-value","--secret-id",db["MasterUserSecret"]["SecretArn"])["SecretString"])
    context = ssl.create_default_context(cafile=cfg["rds_ca_file"])
    connection = tls_connection(host=cfg["rds_endpoint"],user=secret["username"],password=secret["password"],ssl=context,autocommit=True,connect_timeout=15,read_timeout=30,defer_connect=True)
    # TLS still verifies the RDS hostname; only the socket is forwarded by SSM.
    connection.connect(sock=socket.create_connection(("127.0.0.1",cfg["source_tunnel_port"]),timeout=15))
    with connection.cursor() as cursor:
        cursor.execute("SELECT @@global.server_uuid, @@global.binlog_format, @@global.log_bin")
        server, fmt, enabled = cursor.fetchone()
        require(server == cfg["source_uuid"] and fmt == "ROW" and bool(enabled), "rds_server_or_binlog_precondition")
    return connection

def prepare_source(cfg, passwords):
    require(16 <= len(passwords["replication_password"]) <= 32, "source_password_length_16_to_32")
    require(bool(re.fullmatch(r"emr_gcp_[a-z0-9_]{1,20}",cfg["replication_username"])), "replication_user_namespace")
    network=ipaddress.ip_network(cfg["psa_cidr"])
    require(network.version == 4 and network.is_private and network.prefixlen >= 16, "replication_user_network")
    host=f"{network.network_address}/{network.netmask}"
    require(24 <= cfg["binlog_retention_hours"] <= 168, "binlog_retention_range")
    with source_connection(cfg) as connection, connection.cursor() as c:
        c.execute("CALL mysql.rds_set_configuration('binlog retention hours', %s)",(cfg["binlog_retention_hours"],))
        c.execute("CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s REQUIRE SSL",(cfg["replication_username"],host,passwords["replication_password"]))
        c.execute("ALTER USER %s@%s IDENTIFIED BY %s REQUIRE SSL",(cfg["replication_username"],host,passwords["replication_password"]))
        c.execute("GRANT REPLICATION SLAVE, EXECUTE, SELECT, SHOW VIEW, REPLICATION CLIENT, RELOAD, TRIGGER, LOCK TABLES ON *.* TO %s@%s",(cfg["replication_username"],host))
        c.execute(f"CREATE DATABASE IF NOT EXISTS {DATABASE} CHARACTER SET utf8mb4")
        c.execute(f"CREATE TABLE IF NOT EXISTS {DATABASE}.markers (id VARCHAR(64) PRIMARY KEY, phase INT NOT NULL, payload CHAR(64) NOT NULL) ENGINE=InnoDB")
        for number in range(10):
            c.execute(f"INSERT IGNORE INTO {DATABASE}.markers VALUES (%s,0,%s)",(f"initial-{number}",hashlib.sha256(str(number).encode()).hexdigest()))
        c.execute("CALL mysql.rds_show_configuration")
        retention=next(row[1] for row in c.fetchall() if row[0] == "binlog retention hours")
        require(int(retention) == cfg["binlog_retention_hours"], "retention_not_applied")
    return {"database":DATABASE,"replication_user":cfg["replication_username"],"source_host_scope":host,"retention_hours":retention,"initial_rows":10}

def scope_and_verify(cfg, mode):
    api=SqlApi(cfg["gcp_project_id"])
    source=api("GET","instances/"+cfg["source_name"])
    replica=api("GET","instances/"+cfg["replica_name"])
    validate_pair(cfg,source,replica)
    current=source["onPremisesConfiguration"].get("selectedObjects",[])
    if mode == "scope" and current != [{"database":DATABASE}]:
        databases=api("GET",f"instances/{cfg['replica_name']}/databases").get("items",[])
        require(not {x["name"] for x in databases} - SYSTEM_DATABASES, "cannot_change_scope_of_nonempty_target")
        api.wait(api("PATCH","instances/"+cfg["source_name"],{"onPremisesConfiguration":{"selectedObjects":[{"database":DATABASE}]}}))
        current=api("GET","instances/"+cfg["source_name"])["onPremisesConfiguration"].get("selectedObjects",[])
    require_scope(current)
    if mode == "scope": return {"scope":current,"verified":True}
    if mode == "start": return api.wait(start_verified(api,cfg["replica_name"]))
    result=api("POST",f"instances/{cfg['replica_name']}/verifyExternalSyncSettings",{"syncMode":"ONLINE","selectedObjects":[{"database":DATABASE}]})
    require(not result.get("errors"),"external_sync_verification_failed:"+json.dumps(result.get("errors",[])))
    return result

def measure(cfg,passwords):
    api=SqlApi(cfg["gcp_project_id"])
    source_info=api("GET","instances/"+cfg["source_name"])
    replica=api("GET","instances/"+cfg["replica_name"])
    validate_pair(cfg,source_info,replica)
    require_scope(source_info["onPremisesConfiguration"].get("selectedObjects",[]))
    require(replica.get("settings",{}).get("ipConfiguration",{}).get("serverCaMode") == "GOOGLE_MANAGED_INTERNAL_CA", "per_instance_ca_required")
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    # A per-instance CA pins this peer to the API-verified replica despite IAP localhost forwarding.
    context.check_hostname=False
    context.load_verify_locations(cadata=replica["serverCaCert"]["cert"])
    target=tls_connection(host="127.0.0.1",port=cfg["replica_tunnel_port"],user="root",password=passwords["observer_password"],ssl=context,autocommit=True,connect_timeout=15,read_timeout=10)
    results=[]
    with source_connection(cfg) as source, target, source.cursor() as writer, target.cursor() as reader:
        reader.execute("SELECT @@read_only, @@server_uuid")
        read_only, target_uuid=reader.fetchone()
        require(bool(read_only),"target_must_remain_read_only")
        reader.execute(f"SELECT COUNT(*) FROM {DATABASE}.markers WHERE id LIKE 'initial-%'")
        require(reader.fetchone()[0] == 10,"initial_copy_incomplete")
        for _ in range(10):
            marker=uuid.uuid4().hex
            for phase,op in enumerate(["insert","update","delete"]):
                digest=hashlib.sha256(f"{marker}:{phase}".encode()).hexdigest()
                if op == "insert": writer.execute(f"INSERT INTO {DATABASE}.markers VALUES (%s,%s,%s)",(marker,phase,digest))
                elif op == "update": writer.execute(f"UPDATE {DATABASE}.markers SET phase=%s,payload=%s WHERE id=%s",(phase,digest,marker))
                else: writer.execute(f"DELETE FROM {DATABASE}.markers WHERE id=%s",(marker,))
                started=time.monotonic()
                while True:
                    reader.execute(f"SELECT phase,payload FROM {DATABASE}.markers WHERE id=%s",(marker,))
                    row=reader.fetchone()
                    if (op == "delete" and row is None) or (op != "delete" and row == (phase,digest)): break
                    require(time.monotonic()-started < 60,"replication_visibility_timeout:"+op)
                    time.sleep(0.1)
                results.append({"operation":op,"observed_seconds":round(time.monotonic()-started,4)})
        writer.execute(f"SELECT id,phase,payload FROM {DATABASE}.markers ORDER BY id")
        expected=writer.fetchall()
        reader.execute(f"SELECT id,phase,payload FROM {DATABASE}.markers ORDER BY id")
        require(reader.fetchall() == expected,"final_checksum_mismatch")
    times=sorted(x["observed_seconds"] for x in results)
    return {"source":cfg["rds_instance"],"source_uuid":cfg["source_uuid"],"replica":cfg["replica_name"],"replica_uuid":target_uuid,"database":DATABASE,"tls_identity":"api_verified_per_instance_ca","samples":results,"count":len(results),"initial_copy_rows":10,"final_rows":len(expected),"p50_seconds":times[math.ceil(len(times)*.5)-1],"p95_seconds":times[math.ceil(len(times)*.95)-1],"percentile_method":"nearest_rank","max_seconds":max(times),"poll_seconds":.1,"clock":"single_client_monotonic_after_commit_ack","checksums_match":True}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["prepare","scope","verify","start","measure"])
    parser.add_argument("--config",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    cfg=json.loads(args.config.read_text(encoding="utf-8-sig"))
    for field in ["source_name","replica_name"]:
        require(bool(re.fullmatch(r"[a-z][a-z0-9-]{0,61}[a-z0-9]",cfg[field])),"instance_name_format")
    passwords=json.loads(Path(cfg["password_file"]).read_text(encoding="utf-8"))
    result=prepare_source(cfg,passwords) if args.mode == "prepare" else measure(cfg,passwords) if args.mode == "measure" else scope_and_verify(cfg,args.mode)
    args.output.write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result))

if __name__ == "__main__": main()
