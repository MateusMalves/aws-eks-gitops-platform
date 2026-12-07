"""App/infrastructure compatibility checks.

Catches silent drift between the three places that must agree:
- the image the prod overlay deploys vs the ECR repository Terraform
  creates and the immutable-tag convention CI publishes;
- ServiceAccount name/namespace vs the IRSA trust policy variables in the
  EKS Terraform module;
- duplicated configuration (namespace, service account, region) that
  exists in both Terraform and Kubernetes manifests.
"""

from __future__ import annotations

import ipaddress
import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _read(path: str) -> str:
    return (ROOT / path).read_text()


def _yaml(path: str) -> dict:
    return yaml.safe_load(_read(path))


def check() -> list[str]:
    errors: list[str] = []

    overlay = _yaml("k8s/overlays/prod/kustomization.yaml")
    image = overlay["images"][0]
    deployment = _yaml("k8s/base/deployment.yaml")
    container_image = deployment["spec"]["template"]["spec"]["containers"][0]["image"]
    if image["name"] != container_image.split(":")[0]:
        errors.append("overlay image name does not match the Deployment image")
    if not re.search(r"\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/", image["newName"]):
        errors.append("overlay newName is not an ECR repository URL")
    tag = str(image["newTag"])
    if tag in {"latest", ""}:
        errors.append("overlay must pin an immutable tag, not latest")

    env_main = _read("terraform/envs/prod/main.tf")
    ecr_name = re.search(r'module "ecr" \{[^}]*name\s*=\s*"([^"]+)"', env_main, re.S)
    if not ecr_name or not image["newName"].endswith("/" + ecr_name.group(1)):
        errors.append("overlay image repository does not match the Terraform ECR module name")

    sa = _yaml("k8s/base/serviceaccount.yaml")
    eks_vars = _read("terraform/modules/eks/variables.tf")
    ns_default = re.search(
        r'variable "app_namespace" \{[^}]*default\s*=\s*"([^"]+)"', eks_vars, re.S
    )
    sa_default = re.search(
        r'variable "app_service_account" \{[^}]*default\s*=\s*"([^"]+)"', eks_vars, re.S
    )
    if not ns_default or ns_default.group(1) != sa["metadata"]["namespace"]:
        errors.append("IRSA app_namespace default != ServiceAccount namespace")
    if not sa_default or sa_default.group(1) != sa["metadata"]["name"]:
        errors.append("IRSA app_service_account default != ServiceAccount name")
    if deployment["spec"]["template"]["spec"]["serviceAccountName"] != sa["metadata"]["name"]:
        errors.append("Deployment serviceAccountName != ServiceAccount name")

    annotation = sa["metadata"]["annotations"]["eks.amazonaws.com/role-arn"]
    if not re.match(r"arn:aws:iam::\d{12}:role/.+", annotation):
        errors.append("ServiceAccount IRSA annotation is not a role ARN")
    patch = overlay["patches"][0]["patch"]
    if annotation not in patch:
        errors.append("overlay IRSA patch value diverges from base ServiceAccount annotation")

    # Region appears in both Terraform defaults and the ECR URL: keep equal.
    region = re.search(
        r'variable "region" \{[^}]*default\s*=\s*"([^"]+)"',
        _read("terraform/envs/prod/variables.tf"),
        re.S,
    )
    if not region or f".{region.group(1)}." not in image["newName"]:
        errors.append("ECR region in overlay != Terraform region default")

    # Kubernetes version: Terraform default and CI schema version agree.
    k8s_version = re.search(
        r'variable "kubernetes_version" \{[^}]*default\s*=\s*"([^"]+)"', eks_vars, re.S
    )
    ci = _read(".github/workflows/ci.yml")
    ci_version = re.search(r"KUBERNETES_VERSION:\s*([0-9.]+)", ci)
    if (
        not k8s_version
        or not ci_version
        or not ci_version.group(1).startswith(k8s_version.group(1))
    ):
        errors.append("CI KUBERNETES_VERSION does not match Terraform kubernetes_version")

    # NetworkPolicy ALB ingress CIDRs must equal the VPC module's public
    # subnets: cidrsubnet(vpc_cidr, 8, i) for each AZ. The ALB lives in
    # those subnets; drifting CIDRs would silently block or widen it.
    vpc_vars = _read("terraform/modules/vpc/variables.tf")
    vpc_cidr = re.search(r'variable "cidr_block" \{[^}]*default\s*=\s*"([^"]+)"', vpc_vars, re.S)
    az_count = len(
        re.search(
            r'variable "availability_zones" \{[^}]*default\s*=\s*\[([^\]]+)\]',
            _read("terraform/envs/prod/variables.tf"),
            re.S,
        )
        .group(1)
        .split(",")
    )
    network = ipaddress.ip_network(vpc_cidr.group(1))
    expected = {
        str(list(network.subnets(new_prefix=network.prefixlen + 8))[i]) for i in range(az_count)
    }
    policy = _yaml("k8s/base/networkpolicy.yaml")
    actual = {
        peer["ipBlock"]["cidr"]
        for rule in policy["spec"]["ingress"]
        for peer in rule["from"]
        if "ipBlock" in peer
    }
    if actual != expected:
        errors.append(
            f"NetworkPolicy ingress CIDRs {sorted(actual)} != VPC public subnets {sorted(expected)}"
        )
    if any(
        "namespaceSelector" in peer for rule in policy["spec"]["ingress"] for peer in rule["from"]
    ):
        errors.append("ALB ingress must not be modeled as a namespaceSelector")

    return errors


def main() -> int:
    errors = check()
    for error in errors:
        print(f"ERROR: {error}")
    if errors:
        return 1
    print("OK: app/infrastructure compatibility checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
