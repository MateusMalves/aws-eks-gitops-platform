# NetworkPolicy: traffic model, limits, and the SGP end state

`k8s/base/networkpolicy.yaml` is default-deny for the app pods with
three explicit allowances: ingress on 8000 from the ALB, DNS egress,
and egress to PostgreSQL (5432) / Redis (6379).

## How ALB traffic actually flows

With `target-type: ip` (see `k8s/base/ingress.yaml`) the AWS Load
Balancer Controller registers **pod IPs** as ALB targets. The ALB
itself is an AWS-managed appliance whose ENIs sit in the VPC **public
subnets**; it is not a pod, has no namespace, and its health checks
originate from those same ENIs. An earlier revision modeled ALB
ingress as `namespaceSelector: kube-system`, which does not describe
any real packet and would have blocked the ALB while allowing
unrelated kube-system pods. That model is gone.

Current model: ingress on 8000 only from the two public-subnet CIDRs
(`10.0.0.0/24`, `10.0.1.0/24` = `cidrsubnet(10.0.0.0/16, 8, 0|1)` in
the VPC module, one per AZ). Those subnets contain only the ALB and
the NAT gateway. `scripts/check_compatibility.py` pins these CIDRs to
the Terraform VPC/AZ defaults so the two cannot drift silently.

## Residual limitations (stated, not hidden)

1. **Subnet granularity, not identity.** Anything that ever gets an IP
   in the public subnets could reach pod port 8000. Today that set is
   ALB + NAT by construction; it must stay that way, or the model
   breaks.
2. **Enforcement is CNI-dependent.** Vanilla NetworkPolicy needs a CNI
   that enforces it. On EKS that means the Amazon VPC CNI network
   policy feature explicitly enabled; without it this manifest is
   documentation, not a control.
3. **Egress is VPC-wide on two ports.** RDS/ElastiCache endpoints are
   DNS names whose IPs change on failover; NetworkPolicy cannot select
   by DNS or by AWS security group. The binding restriction is
   server-side: the RDS/Redis security groups accept traffic only from
   the EKS cluster security group (Terraform modules).

## End state: Security Groups for Pods

With Amazon VPC CNI Security Groups for Pods (`ENABLE_POD_ENI`,
branch ENIs), the api pods get a dedicated security group via a
`SecurityGroupPolicy` CRD (example in
`platform/security-groups-for-pods/`, not applied). Terraform then
allows RDS/Redis ingress **from the app pod SG** and ALB egress **to
the app pod SG** — identity-based rules enforced by the VPC, replacing
both CIDR approximations. Costs: CNI feature enablement, instance
types with branch-ENI support, and per-pod ENI/IP planning. Cilium
(`toFQDNs` egress) is the alternative if the CNI is ever swapped, at
the cost of operating a second policy engine.

Either way: default-deny stays, and the policy is never "opened up"
to make the ALB work.
