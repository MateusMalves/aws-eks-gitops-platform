# Platform components (prepared, not installed)

The app manifests assume four cluster add-ons. They are **not installed
anywhere** — this directory pins chart versions and values so installation
is a reviewed, reproducible step when a real cluster exists, instead of
"latest at the time".

| Component | Chart | Pinned chart version | App version | Values |
|---|---|---|---|---|
| AWS Load Balancer Controller | `eks/aws-load-balancer-controller` | 3.7.1 | v3.7.1 | `aws-load-balancer-controller/values.yaml` |
| Argo CD | `argo/argo-cd` | 10.20.4 | v3.6.4 | `argocd/values.yaml` |
| External Secrets Operator | `external-secrets/external-secrets` | 2.15.0 | v2.15.0 | `external-secrets/values.yaml` |
| Metrics Server | `metrics-server/metrics-server` | 3.14.0 | v0.9.0 | `metrics-server/values.yaml` |

Versions were read from the upstream Helm indexes when pinned; bump them
deliberately in a PR that also checks the component release notes against
the EKS Kubernetes version (currently 1.36).

Install sketch (real cluster only, never run from this repo's CI):

```bash
helm repo add eks https://aws.github.io/eks-charts
helm repo add argo https://argoproj.github.io/argo-helm
helm repo add external-secrets https://charts.external-secrets.io
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/

helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  --version 3.7.1 -n kube-system -f platform/aws-load-balancer-controller/values.yaml
helm upgrade --install argocd argo/argo-cd \
  --version 10.20.4 -n argocd --create-namespace -f platform/argocd/values.yaml
helm upgrade --install external-secrets external-secrets/external-secrets \
  --version 2.15.0 -n external-secrets --create-namespace \
  -f platform/external-secrets/values.yaml
# Metrics Server: prefer the EKS managed add-on when available; the
# pinned chart is the fallback. Without it the HPA has no metrics
# source and autoscaling is inert (not validated in a real cluster).
helm upgrade --install metrics-server metrics-server/metrics-server \
  --version 3.14.0 -n kube-system \
  -f platform/metrics-server/values.yaml

# After ESO is installed, apply its store + sync definitions:
kubectl apply -f platform/external-secrets/cluster-secret-store.yaml
kubectl apply -f platform/external-secrets/external-secret.yaml
```

Each component runs under its own IRSA role (annotated ServiceAccount);
the role ARNs in the values files are placeholders with account
`000000000000`, replaced by Terraform outputs at install time. The ALB
controller additionally needs its IAM policy attached to that role.
External Secrets' role is defined in Terraform
(`terraform/modules/eks`, output `external_secrets_role_arn`) and can
read only this app's secret (`eks-gitops/api-*` in Secrets Manager);
its `ClusterSecretStore`/`ExternalSecret` definitions live beside the
values and are applied only after the operator exists. Until then the
credential flow does not exist and the Deployment's non-optional
`api-secrets` reference fails pods visibly, by design. The store and
ExternalSecret carry sync-wave 0 (after namespace/SA/ConfigMap at
-10/-5, before the migration Job at 5, Deployment at 10) for when
they are applied via Argo CD; a wave orders applying the
ExternalSecret, it does not wait for ESO's asynchronous Secret sync,
so a first install may need one sync retry.

`security-groups-for-pods/` holds an example `SecurityGroupPolicy`
(the identity-based end state for NetworkPolicy ingress, see
`docs/networkpolicy.md`); it is not applied and needs the VPC CNI
pod-ENI feature enabled.
