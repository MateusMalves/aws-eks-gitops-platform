output "cluster_name" {
  value = aws_eks_cluster.this.name
}

output "cluster_endpoint" {
  value = aws_eks_cluster.this.endpoint
}

output "cluster_security_group_id" {
  value = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
}

output "app_role_arn" {
  description = "Annotate the app ServiceAccount with this ARN (eks.amazonaws.com/role-arn)"
  value       = aws_iam_role.app.arn
}

output "oidc_issuer" {
  value = aws_eks_cluster.this.identity[0].oidc[0].issuer
}

output "external_secrets_role_arn" {
  description = "Annotate the External Secrets Operator ServiceAccount with this ARN"
  value       = aws_iam_role.external_secrets.arn
}
