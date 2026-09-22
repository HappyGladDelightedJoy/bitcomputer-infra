import copy


HANDOFF = {
    "schema_version": 1,
    "project_id": "emr-dr-example",
    "region": "asia-northeast3",
    "cluster_name": "emr-platform-dr",
    "network": "projects/emr-dr-example/global/networks/emr-platform-dr-vpc",
    "subnetwork": "projects/emr-dr-example/regions/asia-northeast3/subnetworks/emr-platform-dr-app",
    "pod_range_name": "pods",
    "service_range_name": "services",
    "master_ipv4_cidr_block": "172.20.0.0/28",
    "node_service_account": "emr-platform-dr-node@emr-dr-example.iam.gserviceaccount.com",
    "node_network_tag": "emr-platform-dr-node",
    "bastion": {"name": "emr-platform-dr-bastion", "zone": "asia-northeast3-a", "private_ip": "10.80.0.2"},
    "artifact_registry": {
        "images": "asia-northeast3-docker.pkg.dev/emr-dr-example/emr-images",
        "mirror": "asia-northeast3-docker.pkg.dev/emr-dr-example/emr-mirror",
        "charts": "asia-northeast3-docker.pkg.dev/emr-dr-example/emr-charts",
    },
    "sql": {"instance_name": "emr-platform-dr-mysql", "connection_name": "emr-dr-example:asia-northeast3:emr-platform-dr-mysql", "private_ip": "10.90.0.2", "database_name": "emr", "role": "primary"},
    "redis": {"host": "10.90.1.2", "port": 6379},
    "filestore": {"ip_address": "10.90.2.2", "file_share": "emr"},
    "app_bucket": "emr-dr-example-emr-platform-dr-files",
    "secrets": {"app_secret_id": "emr-platform-dr-app", "eso_service_account": "emr-platform-dr-eso@emr-dr-example.iam.gserviceaccount.com"},
}

DEPLOYMENT = {
    "schema_version": 1,
    "project_id": "emr-dr-example",
    "region": "asia-northeast3",
    "cluster": {
        "name": "emr-platform-dr",
        "node_pool": "default-pool",
        "node_locations": ["asia-northeast3-a", "asia-northeast3-c"],
        "release_channel": "regular",
        "machine_type": "e2-standard-4",
        "disk_size_gb": 50,
        "max_pods_per_node": 32,
        "initial_nodes_per_zone": 1,
        "active_nodes_per_zone": 1,
        "autoscaling": {"enabled": False, "min_nodes_per_zone": 1, "max_nodes_per_zone": 3},
    },
    "kubernetes": {"namespace": "bitcomputer", "required_deployments": ["frontend", "spring-boot"], "required_claims": []},
}


def config():
    return {"schema_version": 1, "infrastructure": copy.deepcopy(HANDOFF), "cluster": copy.deepcopy(DEPLOYMENT["cluster"]), "kubernetes": copy.deepcopy(DEPLOYMENT["kubernetes"])}


def live_cluster():
    return {
        "name": "emr-platform-dr", "location": "asia-northeast3", "status": "RUNNING",
        "network": "emr-platform-dr-vpc", "subnetwork": "emr-platform-dr-app",
        "locations": ["asia-northeast3-a", "asia-northeast3-c"],
        "privateClusterConfig": {"enablePrivateNodes": True, "enablePrivateEndpoint": True, "masterIpv4CidrBlock": "172.20.0.0/28"},
        "ipAllocationPolicy": {"useIpAliases": True, "clusterSecondaryRangeName": "pods", "servicesSecondaryRangeName": "services"},
        "workloadIdentityConfig": {"workloadPool": "emr-dr-example.svc.id.goog"},
        "controlPlaneEndpointsConfig": {"dnsEndpointConfig": {"allowExternalTraffic": False}, "ipEndpointsConfig": {"enablePublicEndpoint": False}},
        "masterAuthorizedNetworksConfig": {"enabled": True, "privateEndpointEnforcementEnabled": True, "cidrBlocks": [{"cidrBlock": "10.80.0.2/32"}]},
        "nodePools": [{"name": "default-pool", "status": "RUNNING", "config": {"serviceAccount": "emr-platform-dr-node@emr-dr-example.iam.gserviceaccount.com", "machineType": "e2-standard-4", "tags": ["emr-platform-dr-node"], "workloadMetadataConfig": {"mode": "GKE_METADATA"}}}],
    }
