# Platform components (prepared, not installed)

The app manifests assume three cluster add-ons. They are **not installed
anywhere** — this directory pins chart versions and values so installation
is a reviewed, reproducible step when a real cluster exists, instead of
"latest at the time".

| Component | Chart | Pinned chart version | App version | Values |
|---|---|---|---|---|
| AWS Load Balancer Controller | `eks/aws-load-balancer-controller` | 3.7.1 | v3.7.1 | `aws-load-balancer-controller/values.yaml` |
| Argo CD | `argo/argo-cd` | 10.20.4 | v3.6.4 | `argocd/values.yaml` |
| External Secrets Operator | `external-secrets/external-secrets` | 2.15.0 | v2.15.0 | `external-secrets/values.yaml` |

Versions were read from the upstream Helm indexes when pinned; bump them
deliberately in a PR that also checks the component release notes against
the EKS Kubernetes version (currently 1.36).

Install sketch (real cluster only, never run from this repo's CI):

```bash
helm repo add eks https://aws.github.io/eks-charts
helm repo add argo https://argoproj.github.io/argo-helm
helm repo add external-secrets https://charts.external-secrets.io

helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  --version 3.7.1 -n kube-system -f platform/aws-load-balancer-controller/values.yaml
helm upgrade --install argocd argo/argo-cd \
  --version 10.20.4 -n argocd --create-namespace -f platform/argocd/values.yaml
helm upgrade --install external-secrets external-secrets/external-secrets \
  --version 2.15.0 -n external-secrets --create-namespace \
  -f platform/external-secrets/values.yaml
```

Each component runs under its own IRSA role (annotated ServiceAccount);
the role ARNs in the values files are placeholders with account
`000000000000`, replaced by Terraform outputs at install time. The ALB
controller additionally needs its IAM policy attached to that role;
External Secrets needs read access scoped to this app's Secrets Manager
entries only.
