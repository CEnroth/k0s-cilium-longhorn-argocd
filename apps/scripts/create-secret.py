#!/usr/bin/env python3
"""Create a prerequisite Secret without writing credentials to disk or replacing keys."""

import argparse
import base64
import getpass
import json
from pathlib import Path
import secrets
import shutil
import subprocess


def secret_data(kind: str) -> tuple[str, str, dict[str, str]]:
    if kind == "server":
        return "netbird-server", "netbird-external-credentials", {
            "datastore-encryption-key": base64.b64encode(secrets.token_bytes(32)).decode(),
            "idp-session-cookie-encryption-key": secrets.token_hex(16),
            "relay-auth-secret": secrets.token_urlsafe(32),
        }
    namespace, name, key = {
        "peer": ("netbird-routing-peer", "netbird-setup-key", "NB_SETUP_KEY"),
        "cloudflare": ("cert-manager", "netbird-dns-credentials", "api-token"),
        "rfc2136": ("cert-manager", "netbird-dns-credentials", "tsig-secret"),
    }[kind]
    value = getpass.getpass(f"{kind} credential (not saved): ")
    if not value:
        raise ValueError("Credential must not be empty")
    return namespace, name, {key: value}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("server", "peer", "cloudflare", "rfc2136"))
    parser.add_argument("--kubeconfig", type=Path, required=True,
                        help="Explicit kubeconfig of the destination cluster")
    args = parser.parse_args()
    if not args.kubeconfig.is_file():
        parser.error("Kubeconfig file does not exist")
    command = ["kubectl"] if shutil.which("kubectl") else ["k0s", "kubectl"]
    command += ["--kubeconfig", str(args.kubeconfig)]

    def kubectl(*arguments: str) -> str:
        return subprocess.run(command + list(arguments), check=True, capture_output=True, text=True).stdout.strip()

    try:
        namespace, name = {
            "server": ("netbird-server", "netbird-external-credentials"),
            "peer": ("netbird-routing-peer", "netbird-setup-key"),
            "cloudflare": ("cert-manager", "netbird-dns-credentials"),
            "rfc2136": ("cert-manager", "netbird-dns-credentials"),
        }[args.kind]
        server = kubectl("config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}")
        print(f"Destination: {server}, namespace: {namespace}, Secret: {name}")
        if kubectl("-n", namespace, "get", "secret", name, "--ignore-not-found", "-o", "name"):
            raise ValueError("Secret already exists. Refusing to replace credentials.")
        if not kubectl("get", "namespace", namespace, "--ignore-not-found", "-o", "name"):
            kubectl("create", "namespace", namespace)
        namespace, name, data = secret_data(args.kind)
        manifest = {"apiVersion": "v1", "kind": "Secret",
                    "metadata": {"name": name, "namespace": namespace}, "stringData": data}
        subprocess.run(command + ["create", "-f", "-"], input=json.dumps(manifest),
                       text=True, check=True, capture_output=True)
    except subprocess.CalledProcessError as error:
        # Never include stdin or the full command output for a Secret operation.
        parser.exit(1, f"ERROR: kubectl failed (exit {error.returncode}). Check cluster access and permissions.\n")
    except (ValueError, OSError) as error:
        parser.exit(1, f"ERROR: {error}\n")
    print("Secret created. Credentials have not been printed or saved locally.")


if __name__ == "__main__":
    main()
