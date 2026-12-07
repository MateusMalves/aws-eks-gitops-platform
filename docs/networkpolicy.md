# NetworkPolicy: what it does and where it is approximate

`k8s/base/networkpolicy.yaml` is default-deny for the app pods with three
explicit allowances: ingress on 8000, DNS egress, and egress to
PostgreSQL (5432) / Redis (6379). Two approximations are deliberate and
documented here rather than hidden:

1. **ALB ingress is modeled as the `kube-system` namespace.** With
   `target-type: ip` the ALB sends traffic directly to pod IPs from its
   own ENIs in the public subnets; there is no source pod/namespace to
   select. The namespaceSelector is a placeholder that keeps the manifest
   valid and restrictive-ish, not an accurate model of ALB traffic.
2. **Egress allows the whole VPC CIDR (`10.0.0.0/16`) on 5432/6379.**
   RDS and ElastiCache endpoints are DNS names whose IPs change on
   failover, and vanilla NetworkPolicy cannot select by DNS or by AWS
   security group. The real restriction today is on the other side: the
   RDS/Redis security groups only accept traffic from the EKS cluster
   security group (see Terraform modules).

## Production-grade alternative

- **Security Groups for Pods** (Amazon VPC CNI): attach a dedicated
  security group to the app pods via `SecurityGroupPolicy`, then allow
  RDS/Redis ingress *from that security group* and ALB egress *to* it.
  This replaces CIDR/namespace approximations with identity-based rules
  enforced by the VPC, at the cost of CNI-specific configuration and pod
  ENI considerations (branch ENIs, instance-type limits).
- **Cilium** (if the CNI is swapped): `CiliumNetworkPolicy` supports
  DNS-based egress (`toFQDNs`) for the RDS/Redis endpoints and L7 rules,
  but adds a second policy engine to operate.
- Either way, keep the default-deny posture and treat this file's
  approximations as the floor, not the target.
