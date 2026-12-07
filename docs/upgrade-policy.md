# Version and upgrade policy

- **EKS Kubernetes version:** default `1.36`. As of 2026-12, EKS standard
  support covers 1.35-1.37; 1.34 entered extended support (extra cost) on
  2026-12-02 and 1.30 (the previous default) left extended support in
  2026-07. Staying one minor behind the newest release balances ecosystem
  maturity against support runway: 1.36 standard support runs to 2027-08.
  A Terraform validation block rejects versions below 1.34 so the default
  cannot silently rot again.
- **Cadence:** review the EKS version calendar quarterly; upgrade one
  minor at a time (control plane, then node group, then add-ons), never
  skipping minors, and always before standard support ends — extended
  support is a cost bug, not a strategy.
- **Component compatibility:** before bumping the cluster version, check
  the pinned platform charts (`platform/README.md`: ALB controller, Argo
  CD, External Secrets) and the kubeconform schema version in CI
  (`KUBERNETES_VERSION`) against the target minor, and bump them in the
  same change.
- **Providers/modules:** AWS provider pinned `~> 5.0` in every module and
  the env root, exact resolved version recorded in
  `terraform/envs/prod/.terraform.lock.hcl` (committed). Terraform itself
  `>= 1.9, < 2.0`; CI pins 1.9.8. Provider major bumps are deliberate PRs
  reviewed against the provider upgrade guide, never floating.
- **App dependencies:** Python packages use compatible-release floors in
  `requirements.txt`; pip-audit in CI flags known vulnerabilities.
