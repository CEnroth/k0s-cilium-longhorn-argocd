import contextlib
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml


APPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APPS / "scripts"))
import render

configure = runpy.run_path(str(APPS / "scripts" / "configure-netbird.py"))
apply_plan = configure["apply_plan"]
secret_data = runpy.run_path(str(APPS / "scripts" / "create-secret.py"))["secret_data"]


def config(**overrides):
    return render.read_env(APPS / "config.env.example") | {
        "ACME_EMAIL": "admin@example.com",
        "TRUSTED_PROXY_CIDRS": "192.0.2.10/32",
        "GIT_REVISION": "v1.0.0",
    } | overrides


def peer_config(**overrides):
    return config(PROFILE="site-a", APPS="netbird-routing-peer",
                  TARGET_CIDRS="10.20.0.0/16,192.168.10.0/24,203.0.113.0/24",
                  ACCESS_GROUP_IDS="allowed-clients") | overrides


class RenderingTests(unittest.TestCase):
    def test_git_revision_must_be_a_pinned_commit_or_release_tag(self):
        for revision in ("", "main", "develop", "latest", "v1.0", "A" * 40, "a" * 39):
            with self.subTest(revision=revision), self.assertRaisesRegex(ValueError, "GIT_REVISION"):
                render.render(config(GIT_REVISION=revision))

        for revision in ("v1.2.3", "a" * 40):
            with self.subTest(revision=revision):
                app = yaml.safe_load(
                    render.render(config(
                        APPS="kyverno", GIT_REVISION=revision,
                    ))["applications/kyverno.yaml"]
                )
                self.assertEqual(app["spec"]["sources"][1]["targetRevision"], revision)

    def test_only_selected_app_and_values_reference(self):
        files = render.render(peer_config())
        self.assertEqual([name for name in files if name.startswith("applications/")],
                         ["applications/netbird-routing-peer.yaml"])
        deployment = next(yaml.safe_load_all(files["netbird-routing-peer/deployment.yaml"]))
        spec = deployment["spec"]
        self.assertEqual(spec["strategy"]["type"], "Recreate")
        self.assertFalse(spec["template"]["spec"]["hostNetwork"])
        self.assertNotIn("NB_SETUP_KEY:", "\n".join(files.values()))
        app = yaml.safe_load(files["applications/netbird-routing-peer.yaml"])
        self.assertEqual(app["spec"]["source"]["path"], "apps/clusters/site-a/netbird-routing-peer")
        self.assertNotIn("network-plan.json",
                         files["netbird-routing-peer/kustomization.yaml"])

    def test_server_routes_and_oauth_callbacks(self):
        files = render.render(config())
        app = yaml.safe_load(files["applications/netbird-server.yaml"])
        self.assertEqual(app["spec"]["sources"][0]["helm"]["valueFiles"],
                         ["$values/apps/clusters/server/netbird-server/values.yaml"])
        values = yaml.safe_load(files["netbird-server/values.yaml"])
        management = values["backend"]["split"]["management"]
        self.assertEqual(management["config"]["embeddedIdp"]["dashboardRedirectURIs"],
                         ["https://vpn.example.com/nb-auth", "https://vpn.example.com/nb-silent-auth"])
        routes = yaml.safe_load(files["netbird-server/resources/routes.yaml"])["spec"]["rules"]
        backends = {rule["backendRefs"][0]["name"] for rule in routes}
        self.assertEqual(backends, {"netbird-dashboard", "netbird-management-http",
                                   "netbird-management-grpc", "netbird-signal-http",
                                   "netbird-signal-grpc", "netbird-relay"})
        for rule in routes[:-1]:
            self.assertEqual(rule["timeouts"], {"request": "0s", "backendRequest": "0s"})
        render.render(config(TRUSTED_PROXY_CIDRS="169.254.169.1/32"))
        with self.assertRaises(ValueError):
            render.render(config(TRUSTED_PROXY_CIDRS="0.0.0.0/0"))

    def test_certificate_modes_and_separate_cert_manager(self):
        for mode in ("cloudflare", "rfc2136", "existing-issuer", "existing-secret"):
            with self.subTest(mode=mode):
                files = render.render(config(CERT_MODE=mode, RFC2136_NAMESERVER="192.0.2.53:53",
                                             RFC2136_TSIG_KEY_NAME="acme."))
                for text in files.values():
                    list(yaml.safe_load_all(text))
                self.assertEqual("netbird-server/resources/certificate.yaml" in files,
                                 mode != "existing-secret")
                issuer_path = "cert-manager/resources/issuer.yaml"
                self.assertEqual(issuer_path in files, mode in ("cloudflare", "rfc2136"))
                if issuer_path in files:
                    issuer = yaml.safe_load(files[issuer_path])
                    self.assertIn(mode, issuer["spec"]["acme"]["solvers"][0]["dns01"])
        self.assertNotIn("applications/cert-manager.yaml",
                         render.render(config(APPS="netbird-server", CERT_MODE="existing-issuer")))

    def test_selectable_security_apps_and_dependency(self):
        selected = "kyverno,kyverno-policies,sealed-secrets,trivy-operator"
        files = render.render(config(PROFILE="security", APPS=selected))
        applications = {
            path.rsplit("/", 1)[-1].removesuffix(".yaml")
            for path in files if path.startswith("applications/")
        }
        self.assertEqual(applications, set(selected.split(",")))
        self.assertEqual(
            yaml.safe_load(files["applications/kyverno.yaml"])["spec"]["sources"][0]["targetRevision"],
            "3.10.0",
        )
        self.assertEqual(
            yaml.safe_load(files["applications/sealed-secrets.yaml"])["spec"]["sources"][0]["targetRevision"],
            "2.22.0",
        )
        self.assertEqual(
            yaml.safe_load(files["applications/trivy-operator.yaml"])["spec"]["sources"][0]["targetRevision"],
            "0.39.0",
        )
        with self.assertRaisesRegex(ValueError, "requires kyverno"):
            render.render(config(PROFILE="security", APPS="kyverno-policies"))

    def test_selectable_observability_apps_and_dependencies(self):
        selected = "kube-prometheus-stack,loki,alloy"
        files = render.render(config(PROFILE="observability", APPS=selected))
        applications = {
            path.rsplit("/", 1)[-1].removesuffix(".yaml")
            for path in files if path.startswith("applications/")
        }
        self.assertEqual(applications, set(selected.split(",")))
        self.assertEqual(
            yaml.safe_load(files["applications/kube-prometheus-stack.yaml"])["spec"]["destination"]["namespace"],
            "monitoring",
        )
        self.assertEqual(
            yaml.safe_load(files["applications/loki.yaml"])["spec"]["sources"][0]["targetRevision"],
            "7.7.0",
        )
        self.assertEqual(
            yaml.safe_load(files["applications/alloy.yaml"])["spec"]["sources"][0]["targetRevision"],
            "1.17.0",
        )
        self.assertEqual(
            yaml.safe_load(files["applications/kube-prometheus-stack.yaml"])["spec"]["sources"][0]["targetRevision"],
            "96.9.4",
        )
        stack_values = yaml.safe_load(files["kube-prometheus-stack/values.yaml"])
        self.assertEqual(
            stack_values["grafana"]["additionalDataSources"][0]["url"],
            "http://loki-gateway.loki.svc.cluster.local",
        )
        self.assertEqual(
            yaml.safe_load(render.render(config(
                PROFILE="metrics", APPS="kube-prometheus-stack",
            ))["kube-prometheus-stack/values.yaml"])["grafana"]["additionalDataSources"],
            [],
        )
        with self.assertRaisesRegex(ValueError, "alloy requires loki"):
            render.render(config(PROFILE="observability", APPS="alloy"))

    def test_kyverno_policies_are_audit_only_and_skip_system_namespaces(self):
        files = render.render(config(PROFILE="security", APPS="kyverno,kyverno-policies"))
        policies = list(yaml.safe_load_all(files["kyverno-policies/policies.yaml"]))
        self.assertEqual(len(policies), 2)
        for policy in policies:
            self.assertTrue(policy["spec"]["background"])
            rule = policy["spec"]["rules"][0]
            self.assertEqual(rule["validate"]["failureAction"], "Audit")
            excluded = rule["exclude"]["any"][0]["resources"]["namespaces"]
            self.assertIn("kyverno", excluded)
            self.assertIn("longhorn-system", excluded)
            self.assertIn("netbird-routing-peer", excluded)
        app = yaml.safe_load(files["applications/kyverno-policies.yaml"])
        self.assertEqual(app["spec"]["source"]["path"],
                         "apps/clusters/security/kyverno-policies")

    def test_invalid_networks_and_required_fields_fail(self):
        invalid = [
            {"TARGET_CIDRS": "10.244.0.0/16"},
            {"TARGET_CIDRS": "10.0.0.0/8"},
            {"TARGET_CIDRS": "192.168.10.1/24"},
            {"TARGET_CIDRS": "100.64.1.0/24"},
            {"TARGET_CIDRS": "0.0.0.0/0"},
            {"TARGET_CIDRS": ""},
            {"INTERNAL_DNS_SERVERS": "10.96.0.10", "DNS_SUFFIXES": "corp.example.com"},
            {"INTERNAL_DNS_SERVERS": "192.168.10.53"},
            {"DNS_SUFFIXES": "corp.example.com"},
            {"NETBIRD_MANAGEMENT_URL": "http://vpn.example.com"},
            {"NETBIRD_MANAGEMENT_URL": "https://user:token@vpn.example.com"},
            {"PROFILE": "../outside"},
            {"APPS": "netbird-server,netbird-routing-peer"},
            {"ACCESS_PORTS": "0"},
        ]
        for override in invalid:
            with self.subTest(override=override), self.assertRaises(ValueError):
                render.render(peer_config(**override))
        with self.assertRaises(ValueError):
            render.render(config(TRUSTED_PROXY_CIDRS=""))

    def test_dns_gets_exact_host_resource_and_remains_scoped(self):
        plan = render.network_plan(peer_config(INTERNAL_DNS_SERVERS="192.168.10.53",
                                               DNS_SUFFIXES="corp.example.com"))
        self.assertIn("192.168.10.53/32", plan["cidrs"])
        self.assertNotIn("192.168.10.53/32", plan["target_cidrs"])
        self.assertEqual(plan["dns_suffixes"], ["corp.example.com"])

    def test_environment_is_data_and_overrides_are_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.env"
            path.write_text('PROFILE="site-a"\nTARGET_CIDRS="$(touch nope)"\n', encoding="utf-8")
            with patch.dict(os.environ, {"PROFILE": "site-b"}, clear=True):
                loaded = render.load_config(path)
            self.assertEqual(loaded["PROFILE"], "site-b")
            self.assertEqual(loaded["TARGET_CIDRS"], "$(touch nope)")
            path.write_text("TYPO=value\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                render.load_config(path)

    def test_rerender_and_stale_file_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            files = render.render(peer_config())
            render.write_files(path, files)
            render.write_files(path, files)
            (path / "old.yaml").write_text("old", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "obsolete"):
                render.write_files(path, files)

    def test_server_secret_generation_is_valid_and_not_reused(self):
        first = secret_data("server")[2]
        second = secret_data("server")[2]
        import base64
        self.assertEqual(len(base64.b64decode(first["datastore-encryption-key"])), 32)
        self.assertEqual(len(bytes.fromhex(first["idp-session-cookie-encryption-key"])), 16)
        self.assertNotEqual(first, second)


class FakeAPI:
    def __init__(self):
        self.tables = {
            "groups": [{"id": "allowed-clients", "name": "Engineers"}, {"id": "all", "name": "All"}],
            "peers": [{"id": "router-a"}],
            "networks": [], "policies": [], "dns/nameservers": [],
        }
        self.writes = []

    def request(self, method, path, data=None):
        if method == "GET":
            result = deepcopy(self.tables.setdefault(path, []))
            if path == "policies":
                for policy in result:
                    for index, rule in enumerate(policy["rules"]):
                        rule["id"] = f"rule-{index}"
                        rule["sources"] = [{"id": group, "name": "Engineers"} for group in rule["sources"]]
            return result
        self.writes.append((method, path, deepcopy(data)))
        if method == "POST":
            result = deepcopy(data) | {"id": f"id-{len(self.writes)}"}
            table = self.tables.setdefault(path, [])
        else:
            parent, _, identifier = path.rpartition("/")
            table = self.tables[parent]
            old = next(item for item in table if item["id"] == identifier)
            table.remove(old)
            result = deepcopy(data) | {"id": identifier}
        if "/resources" in path:
            result["type"] = "host" if result["address"].endswith("/32") else "subnet"
        table.append(result)
        return deepcopy(result)


class APITests(unittest.TestCase):
    def setUp(self):
        self.api = FakeAPI()
        self.plan = render.network_plan(peer_config(INTERNAL_DNS_SERVERS="192.168.10.53",
                                                    DNS_SUFFIXES="corp.example.com"))
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()

    def tearDown(self):
        self.output.__exit__(None, None, None)

    def test_apply_twice_has_no_duplicates_and_dns_policies_only_target_dns_host(self):
        apply_plan(self.api, self.plan, "router-a")
        counts = {path: len(values) for path, values in self.api.tables.items()}
        writes = len(self.api.writes)
        apply_plan(self.api, self.plan, "router-a")
        self.assertEqual(counts, {path: len(values) for path, values in self.api.tables.items()})
        self.assertEqual(len(self.api.writes), writes)
        network = self.api.tables["networks"][0]
        resources = self.api.tables[f"networks/{network['id']}/resources"]
        dns_resource = next(resource for resource in resources if resource["address"] == "192.168.10.53/32")
        dns_policies = [policy for policy in self.api.tables["policies"]
                        if policy["name"].endswith(("-dns-tcp", "-dns-udp"))]
        self.assertEqual(len(dns_policies), 2)
        for policy in dns_policies:
            self.assertEqual(len(policy["rules"]), 1)
            self.assertEqual(policy["rules"][0]["destinationResource"]["id"], dns_resource["id"])
            self.assertEqual(policy["rules"][0]["sources"], ["allowed-clients"])
            self.assertEqual(policy["rules"][0]["ports"], ["53"])
        self.assertFalse(self.api.tables["dns/nameservers"][0]["primary"])

    def test_invalid_source_groups_or_peer_never_write(self):
        for source in ([], ["all"], ["missing"]):
            with self.subTest(source=source), self.assertRaises(ValueError):
                apply_plan(self.api, self.plan | {"source_groups": source}, "router-a")
        with self.assertRaises(ValueError):
            apply_plan(self.api, self.plan, "missing")
        self.assertEqual(self.api.writes, [])

    def test_foreign_network_is_not_overwritten(self):
        self.api.tables["networks"] = [{"id": "foreign", "name": self.plan["name"], "description": "manual"}]
        with self.assertRaisesRegex(ValueError, "another owner"):
            apply_plan(self.api, self.plan, "router-a")
        self.assertEqual(self.api.writes, [])

    def test_removing_resource_requires_explicit_cleanup(self):
        apply_plan(self.api, self.plan, "router-a")
        with self.assertRaisesRegex(ValueError, "obsolete resources"):
            apply_plan(self.api, self.plan | {"cidrs": self.plan["cidrs"][1:]}, "router-a")

    def test_http_errors_do_not_echo_server_bodies_or_tokens(self):
        import urllib.error
        api = configure["API"]("https://vpn.example.com", "test-token")
        with patch.object(api.opener, "open", side_effect=urllib.error.HTTPError(
                "https://vpn.example.com/api/groups", 401, "contains-secret", {}, None)):
            with self.assertRaisesRegex(ValueError, "^NetBird API GET groups: HTTP 401$"):
                api.request("GET", "groups")


@unittest.skipUnless(os.environ.get("APPS_HELM_TESTS") == "1", "Set APPS_HELM_TESTS=1 for Helm integration")
class HelmTests(unittest.TestCase):
    def test_kustomize_builds_only_kubernetes_resources(self):
        command = ["kubectl"] if shutil.which("kubectl") else ["k0s", "kubectl"]
        cases = [
            (config(), "cert-manager/resources", {"ClusterIssuer"}),
            (config(CERT_MODE="existing-issuer"), "cert-manager/resources", set()),
            (config(), "netbird-server/resources", {"Gateway", "HTTPRoute", "Certificate"}),
            (peer_config(), "netbird-routing-peer", {"Deployment", "PersistentVolumeClaim"}),
            (config(PROFILE="security", APPS="kyverno,kyverno-policies"),
             "kyverno-policies", {"ClusterPolicy"}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for index, (settings, path, expected) in enumerate(cases):
                destination = Path(directory) / str(index)
                render.write_files(destination, render.render(settings))
                output = subprocess.run(
                    command + ["kustomize", str(destination / path)],
                    check=True, capture_output=True, text=True,
                ).stdout
                manifests = [item for item in yaml.safe_load_all(output) if item]
                self.assertEqual({item["kind"] for item in manifests}, expected)

    def test_charts_render_and_gateway_backends_match_services(self):
        self.assertIsNotNone(shutil.which("helm"), "Helm is required")
        files = render.render(config(
            APPS=(
                "cert-manager,netbird-server,kyverno,sealed-secrets,trivy-operator,"
                "kube-prometheus-stack,loki,alloy"
            ),
        ))
        with tempfile.TemporaryDirectory() as directory:
            render.write_files(Path(directory), files)
            manifests = {}
            for app, chart, version in (
                ("netbird-server", "oci://ghcr.io/netbirdio/helm-charts/netbird", "2.0.1"),
                ("cert-manager", "oci://quay.io/jetstack/charts/cert-manager", "v1.22.0"),
                ("kyverno", "kyverno/kyverno", "3.10.0"),
                ("sealed-secrets", "bitnami-sealed-secrets/sealed-secrets", "2.22.0"),
                ("trivy-operator", "aqua/trivy-operator", "0.39.0"),
                ("kube-prometheus-stack", "prometheus-community/kube-prometheus-stack", "96.9.4"),
                ("loki", "grafana/loki", "7.7.0"),
                ("alloy", "grafana/alloy", "1.17.0"),
            ):
                command = [
                    "helm", "template", app, chart, "--version", version,
                    "--namespace", "monitoring" if app == "kube-prometheus-stack" else app,
                    "--kube-version", "1.36.0",
                ]
                if app != "kube-prometheus-stack":
                    command.append("--include-crds")
                command.extend([
                    "-f", str(Path(directory) / app / "values.yaml"),
                ])
                output = subprocess.run(
                    command,
                    check=True, capture_output=True, text=True,
                ).stdout
                manifests[app] = [item for item in yaml.safe_load_all(output) if item]
        resources = manifests["netbird-server"]
        services = {item["metadata"]["name"]: item for item in resources if item["kind"] == "Service"}
        routes = yaml.safe_load(files["netbird-server/resources/routes.yaml"])["spec"]["rules"]
        for rule in routes:
            backend = rule["backendRefs"][0]
            self.assertIn(backend["name"], services)
            ports = services[backend["name"]]["spec"]["ports"]
            self.assertIn(backend["port"], [port["port"] for port in ports])
            if backend["name"].endswith("-grpc"):
                self.assertEqual(ports[0]["appProtocol"], "kubernetes.io/h2c")
        stun = services["netbird-relay-stun"]["spec"]
        self.assertEqual(stun["type"], "NodePort")
        self.assertEqual(stun["ports"][0]["nodePort"], 30478)
        self.assertEqual(stun["ports"][0]["protocol"], "UDP")
        claims = [item for item in resources if item["kind"] == "PersistentVolumeClaim"]
        self.assertEqual(claims[0]["spec"]["storageClassName"], "longhorn")
        deployments = [item for item in resources if item["kind"] == "Deployment"]
        self.assertEqual(len(deployments), 4)
        for deployment in deployments:
            self.assertEqual(deployment["spec"]["replicas"], 1)
            for container in deployment["spec"]["template"]["spec"]["containers"]:
                self.assertNotIn(":latest", container["image"])
        self.assertTrue(any(item["kind"] == "CustomResourceDefinition"
                            for item in manifests["cert-manager"]))
        self.assertTrue(any(item["kind"] == "CustomResourceDefinition"
                            and item["metadata"]["name"] == "clusterpolicies.kyverno.io"
                            for item in manifests["kyverno"]))
        kyverno_deployments = [item for item in manifests["kyverno"] if item["kind"] == "Deployment"]
        self.assertTrue(kyverno_deployments)
        self.assertTrue(all(item["spec"]["replicas"] == 1 for item in kyverno_deployments))
        sealed_deployment = next(
            item for item in manifests["sealed-secrets"]
            if item["kind"] == "Deployment" and item["metadata"]["name"] == "sealed-secrets"
        )
        self.assertEqual(sealed_deployment["spec"]["replicas"], 1)
        self.assertEqual(
            sealed_deployment["spec"]["template"]["spec"]["containers"][0]["image"],
            "docker.io/bitnami/sealed-secrets-controller:0.41.2",
        )
        trivy_deployments = [item for item in manifests["trivy-operator"] if item["kind"] == "Deployment"]
        self.assertTrue(trivy_deployments)
        self.assertTrue(all(item["spec"]["replicas"] == 1 for item in trivy_deployments))
        loki_statefulset = next(
            item for item in manifests["loki"]
            if item["kind"] == "StatefulSet" and item["metadata"]["name"] == "loki"
        )
        self.assertEqual(loki_statefulset["spec"]["replicas"], 1)
        self.assertEqual(
            loki_statefulset["spec"]["volumeClaimTemplates"][0]["spec"]["storageClassName"],
            "longhorn",
        )
        self.assertTrue(any(
            item["kind"] == "Service" and item["metadata"]["name"] == "loki-gateway"
            for item in manifests["loki"]
        ))
        alloy_deployment = next(
            item for item in manifests["alloy"]
            if item["kind"] == "Deployment" and item["metadata"]["name"] == "alloy"
        )
        self.assertEqual(alloy_deployment["spec"]["replicas"], 1)
        alloy_config = next(
            item["data"]["config.alloy"] for item in manifests["alloy"]
            if item["kind"] == "ConfigMap" and "config.alloy" in item.get("data", {})
        )
        self.assertIn("loki.source.kubernetes", alloy_config)
        self.assertIn("http://loki-gateway.loki.svc.cluster.local/loki/api/v1/push", alloy_config)
        prometheus = next(
            item for item in manifests["kube-prometheus-stack"]
            if item["kind"] == "Prometheus"
        )
        self.assertEqual(prometheus["spec"]["replicas"], 1)
        self.assertEqual(prometheus["spec"]["retention"], "7d")
        self.assertEqual(
            prometheus["spec"]["storage"]["volumeClaimTemplate"]["spec"]["storageClassName"],
            "longhorn",
        )
        grafana_service = next(
            item for item in manifests["kube-prometheus-stack"]
            if item["kind"] == "Service"
            and item["metadata"]["name"] == "kube-prometheus-stack-grafana"
        )
        self.assertEqual(grafana_service["spec"]["type"], "ClusterIP")


if __name__ == "__main__":
    unittest.main()
