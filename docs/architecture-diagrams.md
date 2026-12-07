# Architecture diagrams

## Request flow

```mermaid
sequenceDiagram
    participant C as Client
    participant ALB as ALB (public subnets)
    participant ING as Ingress (alb class)
    participant SVC as Service (ClusterIP)
    participant POD as Pod / FastAPI
    participant R as Redis (ElastiCache)
    participant PG as PostgreSQL (RDS)

    C->>ALB: HTTPS request
    ALB->>ING: target-type ip, healthcheck /healthz
    ING->>SVC: route / -> api:http
    SVC->>POD: only pods passing /readyz (PG reachable)
    POD->>POD: request-id, metrics, JSON log
    alt GET /items/{id} cache hit
        POD->>R: GET item:{id}
        R-->>POD: JSON payload
        POD-->>C: 200 (no DB query)
    else cache miss or corrupted entry
        POD->>R: GET item:{id}
        R-->>POD: nil / invalid JSON (key invalidated)
        POD->>PG: SELECT item
        PG-->>POD: row
        POD->>R: SETEX item:{id} (best-effort)
        POD-->>C: 200
    else Redis unavailable
        POD->>R: GET (connection error, logged)
        POD->>PG: SELECT item (fallback)
        PG-->>POD: row
        POD-->>C: 200 degraded, pod stays in endpoints
    end
```

## Identity and permissions

```mermaid
flowchart TB
    subgraph aws[AWS account]
        eksrole[EKS cluster IAM role<br/>AmazonEKSClusterPolicy]
        noderole[Node IAM role<br/>WorkerNode + CNI + ECR read-only]
        oidc[OIDC provider<br/>cluster issuer]
        approle[App IAM role (IRSA)<br/>ssm:GetParameter on own path only]
        ssm[SSM parameters<br/>/eks-gitops/*]
        rds[(RDS PostgreSQL<br/>SG: from EKS cluster SG only)]
        redis[(ElastiCache Redis<br/>SG: from EKS cluster SG only, TLS+AUTH)]
        ecr[ECR repository<br/>immutable tags]
    end
    subgraph cluster[EKS cluster 1.36, private subnets]
        sa[ServiceAccount app/api<br/>eks.amazonaws.com/role-arn annotation]
        pod[API pod]
    end
    eksrole -->|assumed by| eks[EKS control plane]
    noderole -->|assumed by| nodes[Worker nodes]
    nodes -->|pull image| ecr
    pod -->|runs as| sa
    sa -->|AssumeRoleWithWebIdentity<br/>sub=system:serviceaccount:app:api| oidc
    oidc --> approle
    approle -->|read own params| ssm
    pod -->|5432, password from Secret| rds
    pod -->|6379, AUTH token from Secret| redis
```

Key points: the pod never uses node credentials; the IRSA trust policy is
pinned to one namespace/ServiceAccount pair; RDS/Redis accept traffic
only from the cluster security group; database/cache credentials arrive
via the Kubernetes Secret (External Secrets in a real deployment), not
via IAM.
