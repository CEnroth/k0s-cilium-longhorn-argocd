#!/usr/bin/env python3
"""Render selected Argo CD applications without accessing a cluster."""

import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import sys
from string import Template
from urllib.parse import urlsplit


APPS_DIR = Path(__file__).resolve().parents[1]
APP_NAMES = {
    "alloy",
    "cert-manager",
    "kyverno",
    "kyverno-policies",
    "kube-prometheus-stack",
    "loki",
    "netbird-server",
    "netbird-routing-peer",
    "sealed-secrets",
    "trivy-operator",
}


def read_env(path: Path) -> dict[str, str]:
    result = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, raw = line.partition("=")
        if not separator or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            raise ValueError(f"{path}:{number}: expected NAME=value")
        words = shlex.split(raw, comments=True)
        if len(words) > 1 or key in result:
            raise ValueError(f"{path}:{number}: duplicate key or unquoted spaces")
        result[key] = words[0] if words else ""
    return result


def load_config(path: Path) -> dict[str, str]:
    defaults = read_env(APPS_DIR / "config.env.example")
    supplied = read_env(path)
    unknown = supplied.keys() - defaults.keys()
    if unknown:
        raise ValueError(f"Unknown configuration keys: {', '.join(sorted(unknown))}")
    return defaults | supplied | {key: os.environ[key] for key in defaults if key in os.environ}


def required(config: dict[str, str], key: str) -> str:
    value = config[key]
    if not value or any(char in value for char in "\r\n\0"):
        raise ValueError(f"{key} must have a nonempty, single-line value")
    return value


def csv(value: str) -> list[str]:
    if not value.strip():
        return []
    values = [item.strip() for item in value.split(",")]
    if not all(values) or len(values) != len(set(values)):
        raise ValueError("Comma-separated lists must not contain empty or duplicate items")
    return values


def hostname(value: str) -> str:
    if len(value) > 253 or "." not in value or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in value.split(".")
    ):
        raise ValueError(f"Invalid lowercase DNS name: {value}")
    return value


def https_url(value: str) -> str:
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.query or url.fragment or url.path not in ("", "/")):
        raise ValueError("NETBIRD_MANAGEMENT_URL must be an HTTPS origin without credentials")
    hostname(url.hostname)
    if url.port not in (None, 443):
        raise ValueError("This configuration expects NetBird on public HTTPS port 443")
    return value.rstrip("/")


def cidr(value: str) -> ipaddress.IPv4Network:
    network = ipaddress.IPv4Network(value, strict=True)
    if network.prefixlen == 0 or network.is_multicast or network.is_loopback or network.is_link_local:
        raise ValueError(f"Not a supported routed network: {value}")
    return network


def peer_networks(config: dict[str, str]) -> list[str]:
    protected = [cidr(required(config, key)) for key in
                 ("POD_CIDR", "SERVICE_CIDR", "NETBIRD_OVERLAY_CIDR")]
    if any(left.overlaps(right) for index, left in enumerate(protected)
           for right in protected[index + 1:]):
        raise ValueError("Pod, Service and NetBird overlay CIDRs must not overlap")
    targets = [cidr(value) for value in csv(required(config, "TARGET_CIDRS"))]
    dns = [ipaddress.IPv4Address(value) for value in csv(config["INTERNAL_DNS_SERVERS"])]
    suffixes = csv(config["DNS_SUFFIXES"])
    if bool(dns) != bool(suffixes) or len(dns) > 3:
        raise ValueError("Specify 1-3 DNS servers together with DNS_SUFFIXES, or leave both empty")
    for suffix in suffixes:
        hostname(suffix)
    for address in dns:
        if cidr(f"{address}/32") not in targets:
            targets.append(cidr(f"{address}/32"))
    for target in targets:
        if any(target.overlaps(network) for network in protected):
            raise ValueError(f"Target {target} overlaps Pod, Service or NetBird overlay CIDR")
    return [str(network) for network in targets]


def validate(config: dict[str, str]) -> list[str]:
    profile = required(config, "PROFILE")
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?", profile):
        raise ValueError("PROFILE must be 1-40 lowercase letters, digits or hyphens")
    apps = csv(required(config, "APPS"))
    if not set(apps) <= APP_NAMES:
        raise ValueError(f"APPS must be chosen from {', '.join(sorted(APP_NAMES))}")
    if {"netbird-server", "netbird-routing-peer"} <= set(apps):
        raise ValueError("Use separate profiles/clusters for server and routing peer")
    if "kyverno-policies" in apps and "kyverno" not in apps:
        raise ValueError("kyverno-policies requires kyverno in the same profile")
    if "alloy" in apps and "loki" not in apps:
        raise ValueError("alloy requires loki in the same profile")
    repo = urlsplit(required(config, "GIT_REPO_URL"))
    if repo.scheme != "https" or not repo.hostname or repo.username or repo.password or repo.query or repo.fragment:
        raise ValueError("GIT_REPO_URL must be HTTPS without credentials, query or fragment")
    revision = required(config, "GIT_REVISION")
    if not re.fullmatch(r"(?:[0-9a-f]{40}|v\d+\.\d+\.\d+)", revision):
        raise ValueError("GIT_REVISION must be a full lowercase commit SHA or a vMAJOR.MINOR.PATCH release tag")
    for key in (
        "CERT_MANAGER_VERSION",
        "NETBIRD_CHART_VERSION",
        "NETBIRD_CLIENT_VERSION",
        "KYVERNO_CHART_VERSION",
        "SEALED_SECRETS_CHART_VERSION",
        "TRIVY_OPERATOR_CHART_VERSION",
        "LOKI_CHART_VERSION",
        "ALLOY_CHART_VERSION",
        "KUBE_PROMETHEUS_STACK_CHART_VERSION",
    ):
        if not re.fullmatch(r"v?\d+\.\d+\.\d+", config[key]):
            raise ValueError(f"{key} must be an exact release version")
    mode = config["CERT_MODE"]
    if mode not in ("cloudflare", "rfc2136", "existing-issuer", "existing-secret"):
        raise ValueError("Unsupported CERT_MODE")
    if "netbird-server" in apps or "cert-manager" in apps:
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,62}", required(config, "CLUSTER_ISSUER")):
            raise ValueError("Invalid CLUSTER_ISSUER name")
    if "cert-manager" in apps and mode in ("cloudflare", "rfc2136"):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", required(config, "ACME_EMAIL")):
            raise ValueError("ACME_EMAIL must be an email address")
        if not config["ACME_SERVER"].startswith("https://"):
            raise ValueError("ACME_SERVER must use HTTPS")
        hostname(required(config, "DNS_ZONE"))
        if mode == "rfc2136":
            required(config, "RFC2136_NAMESERVER")
            required(config, "RFC2136_TSIG_KEY_NAME")
            if config["RFC2136_TSIG_ALGORITHM"] not in ("HMACSHA256", "HMACSHA384", "HMACSHA512"):
                raise ValueError("Use a supported RFC2136 TSIG algorithm")
    if "netbird-server" in apps:
        domain = hostname(required(config, "NETBIRD_DOMAIN"))
        if mode in ("cloudflare", "rfc2136"):
            zone = hostname(required(config, "DNS_ZONE"))
            if domain != zone and not domain.endswith("." + zone):
                raise ValueError("NETBIRD_DOMAIN must be within DNS_ZONE")
        proxies = [ipaddress.IPv4Network(value, strict=True)
                   for value in csv(required(config, "TRUSTED_PROXY_CIDRS"))]
        if not proxies or any(network.prefixlen == 0 for network in proxies):
            raise ValueError("TRUSTED_PROXY_CIDRS must explicitly identify the proxies, not /0")
        if not 30000 <= int(config["STUN_NODE_PORT"]) <= 32767:
            raise ValueError("STUN_NODE_PORT must be within the standard NodePort range")
        required(config, "GATEWAY_CLASS")
    if "netbird-routing-peer" in apps:
        https_url(required(config, "NETBIRD_MANAGEMENT_URL"))
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", required(config, "ROUTING_PEER_NAME")):
            raise ValueError("Invalid ROUTING_PEER_NAME")
        peer_networks(config)
        if len(required(config, "NETWORK_NAME")) > 30:
            raise ValueError("NETWORK_NAME must be at most 30 characters")
        protocol = config["ACCESS_PROTOCOL"]
        ports = csv(config["ACCESS_PORTS"])
        if protocol not in ("tcp", "udp", "icmp", "all"):
            raise ValueError("ACCESS_PROTOCOL must be tcp, udp, icmp or all")
        if (protocol in ("tcp", "udp")) != bool(ports):
            raise ValueError("TCP/UDP needs ACCESS_PORTS; icmp/all requires empty ACCESS_PORTS")
        if any(not port.isdigit() or not 1 <= int(port) <= 65535 for port in ports):
            raise ValueError("ACCESS_PORTS must contain individual ports from 1 to 65535")
    for key in ("MANAGEMENT_VOLUME_SIZE", "PEER_VOLUME_SIZE"):
        if not re.fullmatch(r"[1-9]\d*(Mi|Gi|Ti)", config[key]):
            raise ValueError(f"Invalid {key}")
    required(config, "STORAGE_CLASS")
    return apps


def template(path: str, values: dict[str, str]) -> str:
    return Template((APPS_DIR / path).read_text(encoding="utf-8")).substitute(values)


def network_plan(config: dict[str, str]) -> dict:
    return {
        "management_url": https_url(config["NETBIRD_MANAGEMENT_URL"]),
        "name": config["NETWORK_NAME"],
        "owner": f"k0s-platform/apps/{config['PROFILE']}",
        "cidrs": peer_networks(config),
        "target_cidrs": csv(config["TARGET_CIDRS"]),
        "dns_servers": csv(config["INTERNAL_DNS_SERVERS"]),
        "dns_suffixes": csv(config["DNS_SUFFIXES"]),
        "source_groups": csv(config["ACCESS_GROUP_IDS"]),
        "protocol": config["ACCESS_PROTOCOL"],
        "ports": csv(config["ACCESS_PORTS"]),
    }


def render(config: dict[str, str]) -> dict[str, str]:
    apps = validate(config)
    values = {key: json.dumps(value) for key, value in config.items()}
    files = {}
    base = f"apps/clusters/{config['PROFILE']}"
    for app in apps:
        if app == "netbird-routing-peer":
            files[f"{app}/deployment.yaml"] = template(
                f"{app}/deployment.yaml.tmpl",
                values | {"PEER_IMAGE": json.dumps(f"netbirdio/netbird:{config['NETBIRD_CLIENT_VERSION']}")},
            )
            files[f"{app}/network-plan.json"] = json.dumps(network_plan(config), indent=2) + "\n"
            files[f"applications/{app}.yaml"] = template(
                "templates/peer-application.yaml",
                values | {"RESOURCES_PATH": json.dumps(f"{base}/{app}")},
            )
            continue
        if app == "kyverno-policies":
            files[f"{app}/policies.yaml"] = (APPS_DIR / app / "policies.yaml").read_text(encoding="utf-8")
            files[f"{app}/kustomization.yaml"] = (
                "apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\n"
                "resources: [policies.yaml]\n"
            )
            files[f"applications/{app}.yaml"] = template(
                "templates/kustomize-application.yaml",
                values | {
                    "APP_NAME": app,
                    "NAMESPACE": "default",
                    "RESOURCES_PATH": json.dumps(f"{base}/{app}"),
                },
            )
            continue
        resources = []
        if app == "cert-manager":
            files[f"{app}/values.yaml"] = (APPS_DIR / app / "values.yaml").read_text(encoding="utf-8")
            if config["CERT_MODE"] in ("cloudflare", "rfc2136"):
                if config["CERT_MODE"] == "cloudflare":
                    solver = (
                        "          cloudflare:\n"
                        "            apiTokenSecretRef:\n"
                        "              name: netbird-dns-credentials\n"
                        "              key: api-token"
                    )
                else:
                    solver = (
                        "          rfc2136:\n"
                        f"            nameserver: {values['RFC2136_NAMESERVER']}\n"
                        f"            tsigKeyName: {values['RFC2136_TSIG_KEY_NAME']}\n"
                        f"            tsigAlgorithm: {values['RFC2136_TSIG_ALGORITHM']}\n"
                        "            tsigSecretSecretRef:\n"
                        "              name: netbird-dns-credentials\n"
                        "              key: tsig-secret"
                    )
                files[f"{app}/resources/issuer.yaml"] = template(
                    f"{app}/issuer.yaml.tmpl",
                    values | {"DNS_SOLVER": solver, "ACME_ACCOUNT_SECRET": json.dumps(config["CLUSTER_ISSUER"] + "-account")},
                )
                resources.append("issuer.yaml")
            chart_repo, chart, version = "quay.io/jetstack/charts", "cert-manager", config["CERT_MANAGER_VERSION"]
        elif app == "netbird-server":
            domain = config["NETBIRD_DOMAIN"]
            public_url = f"https://{domain}"
            extra = {
                "PUBLIC_URL": public_url, "IDP_URL": f"{public_url}/oauth2",
                "STUN_URI": f"stun:{domain}:3478", "RELAY_URI": f"rels://{domain}:443",
                "SIGNAL_URI": f"{domain}:443", "AUTH_REDIRECT": f"{public_url}/nb-auth",
                "SILENT_REDIRECT": f"{public_url}/nb-silent-auth", "LOGOUT_REDIRECT": f"{public_url}/",
            }
            files[f"{app}/values.yaml"] = template(
                f"{app}/values.yaml.tmpl",
                values | {key: json.dumps(value) for key, value in extra.items()}
                | {"TRUSTED_PROXIES": json.dumps(csv(config["TRUSTED_PROXY_CIDRS"])),
                   "STUN_NODE_PORT": str(int(config["STUN_NODE_PORT"]))},
            )
            resources = ["gateway.yaml", "routes.yaml"]
            if config["CERT_MODE"] != "existing-secret":
                resources.append("certificate.yaml")
            for name in resources:
                files[f"{app}/resources/{name}"] = template(f"{app}/{name}.tmpl", values)
            chart_repo, chart, version = "ghcr.io/netbirdio/helm-charts", "netbird", config["NETBIRD_CHART_VERSION"]
        else:
            chart_details = {
                "alloy": ("https://grafana.github.io/helm-charts", "alloy", "ALLOY_CHART_VERSION"),
                "kyverno": ("https://kyverno.github.io/kyverno", "kyverno", "KYVERNO_CHART_VERSION"),
                "kube-prometheus-stack": (
                    "https://prometheus-community.github.io/helm-charts",
                    "kube-prometheus-stack",
                    "KUBE_PROMETHEUS_STACK_CHART_VERSION",
                ),
                "loki": ("https://grafana.github.io/helm-charts", "loki", "LOKI_CHART_VERSION"),
                "sealed-secrets": (
                    "https://bitnami.github.io/sealed-secrets",
                    "sealed-secrets",
                    "SEALED_SECRETS_CHART_VERSION",
                ),
                "trivy-operator": (
                    "https://aquasecurity.github.io/helm-charts/",
                    "trivy-operator",
                    "TRIVY_OPERATOR_CHART_VERSION",
                ),
            }
            chart_repo, chart, version_key = chart_details[app]
            if app == "kube-prometheus-stack":
                loki_datasources = (
                    "\n    - name: Loki\n"
                    "      type: loki\n"
                    "      access: proxy\n"
                    "      url: http://loki-gateway.loki.svc.cluster.local\n"
                    "      isDefault: false\n"
                    "      editable: false"
                    if "loki" in apps else " []"
                )
                files[f"{app}/values.yaml"] = template(
                    f"{app}/values.yaml.tmpl",
                    values | {"LOKI_DATASOURCES": loki_datasources},
                )
            else:
                files[f"{app}/values.yaml"] = (APPS_DIR / app / "values.yaml").read_text(encoding="utf-8")
            files[f"applications/{app}.yaml"] = template(
                "templates/helm-only-application.yaml",
                values | {
                    "APP_NAME": app,
                    "NAMESPACE": "monitoring" if app == "kube-prometheus-stack" else app,
                    "CHART_REPO": chart_repo,
                    "CHART": chart,
                    "VERSION": json.dumps(config[version_key]),
                    "VALUES_REF": json.dumps(f"$values/{base}/{app}/values.yaml"),
                },
            )
            continue
        files[f"{app}/resources/kustomization.yaml"] = (
            "apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\n"
            f"resources: {json.dumps(resources)}\n"
        )
        files[f"applications/{app}.yaml"] = template("templates/helm-application.yaml", values | {
            "APP_NAME": app, "NAMESPACE": app, "CHART_REPO": chart_repo, "CHART": chart,
            "VERSION": json.dumps(version),
            "VALUES_REF": json.dumps(f"$values/{base}/{app}/values.yaml"),
            "RESOURCES_PATH": json.dumps(f"{base}/{app}/resources"),
        })
    # A directory source must never interpret the API plan as a Kubernetes object.
    if "netbird-routing-peer" in apps:
        files["netbird-routing-peer/kustomization.yaml"] = (
            "apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\n"
            "resources: [deployment.yaml]\n"
        )
    return files


def write_files(destination: Path, files: dict[str, str]) -> None:
    if destination.exists():
        if destination.is_symlink() or any(path.is_symlink() for path in destination.rglob("*")):
            raise ValueError("Refusing to write through symlinks in the generated profile")
        stale = {path.relative_to(destination).as_posix() for path in destination.rglob("*")
                 if path.is_file()} - files.keys()
        if stale:
            raise ValueError(f"Remove obsolete generated files explicitly first: {', '.join(sorted(stale))}")
    for name, text in files.items():
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        files = render(config)
        destination = APPS_DIR / "clusters" / config["PROFILE"]
        if not destination.resolve().is_relative_to(APPS_DIR.resolve()):
            raise ValueError("Generated profiles must stay inside apps, including symlink targets")
        write_files(destination, files)
    except (ValueError, OSError) as error:
        parser.exit(1, f"ERROR: {error}\n")
    print(f"Prepared {len(files)} files in {destination}. Review and commit before syncing.")
    print("No Kubernetes resources or NetBird API objects have been changed.")


if __name__ == "__main__":
    main()
