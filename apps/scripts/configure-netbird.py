#!/usr/bin/env python3
"""Apply a generated network plan to NetBird after owner and peer onboarding."""

import argparse
import getpass
import json
from pathlib import Path
import urllib.error
import urllib.request

from render import https_url


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("NetBird API redirected; use the final HTTPS origin")


class API:
    def __init__(self, origin: str, token: str):
        self.origin = https_url(origin)
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, method: str, path: str, data: dict | None = None):
        body = json.dumps(data).encode() if data is not None else None
        request = urllib.request.Request(
            self.origin + "/api/" + path, data=body, method=method,
            headers={"Authorization": f"Token {self.token}", "Content-Type": "application/json"},
        )
        try:
            with self.opener.open(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            # Do not echo server bodies: these may contain credentials or peer data.
            error.close()
            raise ValueError(f"NetBird API {method} {path}: HTTP {error.code}") from error
        except urllib.error.URLError as error:
            raise ValueError(f"NetBird API connection failed: {error.reason}") from error


def named(items: list[dict], name: str) -> dict | None:
    matches = [item for item in items if item["name"] == name]
    if len(matches) > 1:
        raise ValueError(f"Multiple NetBird objects named {name}; resolve ambiguity first")
    return matches[0] if matches else None


def matches_request(current, desired) -> bool:
    if isinstance(desired, dict):
        return isinstance(current, dict) and all(
            key in current and matches_request(current[key], value) for key, value in desired.items()
        )
    if isinstance(desired, list):
        return isinstance(current, list) and len(current) == len(desired) and all(
            matches_request(left, right) for left, right in zip(current, desired)
        )
    if isinstance(desired, str) and isinstance(current, dict):
        return current.get("id") == desired
    return current == desired


def upsert(api: API, path: str, current: dict | None, desired: dict) -> dict:
    if current is None:
        print(f"Creating {path}")
        return api.request("POST", path, desired)
    if matches_request(current, desired):
        print(f"Unchanged {path}")
        return current
    print(f"Updating {path}/{current['id']}")
    return api.request("PUT", f"{path}/{current['id']}", desired)


def apply_plan(api: API, plan: dict, peer_id: str) -> None:
    groups = api.request("GET", "groups")
    available = {group["id"]: group for group in groups}
    sources = plan["source_groups"]
    if not sources or any(group not in available for group in sources):
        raise ValueError("Set ACCESS_GROUP_IDS to existing NetBird source group IDs and render again")
    if any(available[group]["name"] == "All" for group in sources):
        raise ValueError("Refusing to grant routed access to the built-in All group")
    peers = api.request("GET", "peers")
    if peer_id not in {peer["id"] for peer in peers}:
        raise ValueError("Peer ID not found in this NetBird server")
    owner = plan["owner"]
    name = plan["name"]
    network = named(api.request("GET", "networks"), name)
    if network and network.get("description") != owner:
        raise ValueError("Network name is already in use by another owner")
    if network is None:
        network = upsert(api, "networks", None, {"name": name, "description": owner})
    base = f"networks/{network['id']}"
    resources = api.request("GET", f"{base}/resources")
    desired_addresses = set(plan["cidrs"])
    obsolete = [resource["address"] for resource in resources
                if resource["address"] not in desired_addresses]
    if obsolete:
        raise ValueError(f"Remove obsolete resources in NetBird explicitly first: {', '.join(obsolete)}")
    policies = api.request("GET", "policies")
    policy_names = {f"{name}:{address.replace('.', '-').replace('/', '-')}"
                    for address in plan["target_cidrs"]}
    if plan["dns_servers"]:
        policy_names |= {f"{name}-dns-udp", f"{name}-dns-tcp"}
    obsolete_policies = [policy["name"] for policy in policies
                         if policy.get("description") == owner and policy["name"] not in policy_names]
    if obsolete_policies:
        raise ValueError(f"Remove obsolete policies explicitly first: {', '.join(obsolete_policies)}")

    # Direct resource policies avoid modifying shared group memberships.
    for address in plan["cidrs"]:
        resource_name = address.replace(".", "-").replace("/", "-")
        current = named(resources, resource_name)
        if current and current.get("description") != owner:
            raise ValueError(f"Resource {resource_name} belongs to another owner")
        desired = {"name": resource_name, "description": owner, "address": address,
                   "enabled": True, "groups": []}
        if current:
            current = dict(current, groups=[group["id"] for group in current["groups"]])
        resource = upsert(api, f"{base}/resources", current, desired)
        if address not in plan["target_cidrs"]:
            continue
        policy_name = f"{name}:{resource_name}"
        policy = named(policies, policy_name)
        if policy and policy.get("description") != owner:
            raise ValueError(f"Policy {policy_name} belongs to another owner")
        rule = {
            "name": policy_name, "enabled": True, "action": "accept",
            "bidirectional": plan["protocol"] in ("all", "icmp"),
            "protocol": plan["protocol"], "sources": sources,
            "destinationResource": {"id": resource["id"], "type": resource["type"]},
        }
        if plan["ports"]:
            rule["ports"] = plan["ports"]
        upsert(api, "policies", policy, {
            "name": policy_name, "description": owner, "enabled": True, "rules": [rule],
        })

    routers = api.request("GET", f"{base}/routers")
    matching = [router for router in routers if router.get("peer") == peer_id]
    if len(routers) != len(matching) or len(matching) > 1:
        raise ValueError("Unexpected routers in managed Network; review in NetBird first")
    upsert(api, f"{base}/routers", matching[0] if matching else None, {
        "peer": peer_id, "metric": 100, "masquerade": True, "enabled": True,
    })
    dns_name = f"{name}-dns"
    dns = named(api.request("GET", "dns/nameservers"), dns_name)
    if dns and dns.get("description") != owner:
        raise ValueError("DNS group name is already in use by another owner")
    if dns and not plan["dns_servers"]:
        raise ValueError("Remove the old DNS group in NetBird explicitly before disabling DNS")
    if plan["dns_servers"]:
        # DNS destinations require both UDP and TCP 53, independent of app ports.
        for protocol in ("udp", "tcp"):
            policy_name = f"{name}-dns-{protocol}"
            policy = named(api.request("GET", "policies"), policy_name)
            if policy and policy.get("description") != owner:
                raise ValueError("DNS policy name is already in use by another owner")
            rules = []
            for resource in api.request("GET", f"{base}/resources"):
                if resource["address"] not in {f"{ip}/32" for ip in plan["dns_servers"]}:
                    continue
                rules.append({
                    "name": resource["name"], "enabled": True, "action": "accept",
                    "bidirectional": False, "protocol": protocol, "ports": ["53"],
                    "sources": sources,
                    "destinationResource": {"id": resource["id"], "type": resource["type"]},
                })
            upsert(api, "policies", policy, {
                "name": policy_name, "description": owner, "enabled": True, "rules": rules,
            })
        if dns:
            dns = dict(dns, groups=[group["id"] if isinstance(group, dict) else group for group in dns["groups"]])
        upsert(api, "dns/nameservers", dns, {
            "name": dns_name, "description": owner,
            "nameservers": [{"ip": ip, "ns_type": "udp", "port": 53} for ip in plan["dns_servers"]],
            "enabled": True, "groups": sources, "primary": False,
            "domains": plan["dns_suffixes"], "search_domains_enabled": True,
        })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--peer-id", required=True, help="Registered Routing Peer ID from NetBird")
    parser.add_argument("--apply", action="store_true", help="Allow API writes; otherwise only print plan")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        https_url(plan["management_url"])
        if not args.apply:
            print(json.dumps(plan, indent=2))
            print("No changes. Review source groups and ports; rerun with --apply to configure NetBird.")
            return
        token = getpass.getpass("NetBird personal access token (not saved): ")
        if not token:
            raise ValueError("An API token is required")
        apply_plan(API(plan["management_url"], token), plan, args.peer_id)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"ERROR: {error}\n")
    print("NetBird configuration applied. Verify access from an allowed and a denied client.")


if __name__ == "__main__":
    main()
