# Configuration Templates - Nitro ↔ VCA Integration

Quick copy-paste configuration templates for setting up the integration.

---

## Table of Contents

1. [Nitro Configuration](#nitro-configuration)
2. [VCA Configuration](#vca-configuration)
3. [Kubernetes Resources](#kubernetes-resources)
4. [Environment Variables](#environment-variables)
5. [Database Migrations](#database-migrations)

---

## Nitro Configuration

### 1. Gemfile Dependencies

```ruby
# Add to Gemfile
gem 'httparty', '~> 0.21.0'  # HTTP client for VCA API
```

### 2. Routes

```ruby
# config/routes.rb
Rails.application.routes.draw do
  # SMS webhooks (from Twilio/etc)
  namespace :sms do
    post 'inbound', to: 'inbound#create'
  end
  
  # VCA webhooks
  namespace :vca do
    post 'webhook', to: 'webhook#create'
  end
end
```

### 3. Environment Variables Template

```bash
# config/application.yml or .env
VCA_BASE_URL=http://vca-langgraph-service.vca-namespace.svc.cluster.local
VCA_API_KEY=your-secure-api-key-here
VCA_WEBHOOK_SECRET=your-shared-webhook-secret
NITRO_PUBLIC_URL=https://nitro.yourdomain.com

# SMS Provider (Twilio example)
TWILIO_ACCOUNT_SID=ACxxxxx
TWILIO_AUTH_TOKEN=your-auth-token
TWILIO_PHONE_NUMBER=+15555551234
```

### 4. Initializer

```ruby
# config/initializers/vca.rb
module VCA
  class Configuration
    attr_accessor :base_url, :api_key, :webhook_secret, :timeout
    
    def initialize
      @base_url = ENV.fetch('VCA_BASE_URL')
      @api_key = ENV.fetch('VCA_API_KEY')
      @webhook_secret = ENV.fetch('VCA_WEBHOOK_SECRET')
      @timeout = ENV.fetch('VCA_TIMEOUT', 30).to_i
    end
  end
  
  def self.config
    @config ||= Configuration.new
  end
end
```

---

## VCA Configuration

### 1. langgraph.json

```json
{
  "dependencies": [
    ".",
    "langgraph>=0.2.0",
    "langchain>=0.3.0",
    "langchain-openai>=0.2.0",
    "langchain-core>=0.3.0",
    "psycopg2-binary>=2.9.9"
  ],
  "graphs": {
    "vca": "./vca/agent.py:graph"
  },
  "env": ".env",
  "dockerfile_lines": [
    "RUN apt-get update && apt-get install -y libpq-dev gcc",
    "RUN pip install --no-cache-dir psycopg2-binary"
  ]
}
```

### 2. requirements.txt

```txt
langgraph>=0.2.0
langchain>=0.3.0
langchain-openai>=0.2.0
langchain-core>=0.3.0
psycopg2-binary>=2.9.9
pydantic>=2.0.0
httpx>=0.27.0
```

### 3. .env Template

```bash
# OpenAI API Key
OPENAI_API_KEY=sk-proj-xxxxx

# Database Connection
POSTGRES_URI=postgresql://vca:password@postgres-service.vca-namespace.svc.cluster.local:5432/vca

# Redis (optional)
REDIS_URI=redis://:password@redis-service.vca-namespace.svc.cluster.local:6379/0

# Webhook Configuration
NITRO_WEBHOOK_URL=https://nitro.yourdomain.com/vca/webhook
NITRO_WEBHOOK_SECRET=your-shared-webhook-secret

# LangSmith (optional - for observability)
LANGSMITH_API_KEY=lsv2_xxx
LANGSMITH_PROJECT=vca-production
LANGSMITH_TRACING=true
```

### 4. pyproject.toml (if using Poetry)

```toml
[tool.poetry]
name = "vca-agent"
version = "1.0.0"
description = "VCA Appointment Confirmation Agent"
authors = ["Your Team"]

[tool.poetry.dependencies]
python = "^3.11"
langgraph = "^0.2.0"
langchain = "^0.3.0"
langchain-openai = "^0.2.0"
langchain-core = "^0.3.0"
psycopg2-binary = "^2.9.9"
pydantic = "^2.0.0"

[tool.poetry.dev-dependencies]
pytest = "^8.0.0"
black = "^24.0.0"
ruff = "^0.3.0"

[build-system]
requires = ["poetry-core"]
build-backend = "poetry.core.masonry.api"
```

---

## Kubernetes Resources

### 1. Namespace

```yaml
# k8s/namespace.yaml
apiVersion: v1
kind: Namespace
metadata:
  name: vca-namespace
  labels:
    name: vca-namespace
    team: platform
    app: vca
```

### 2. Secrets

```yaml
# k8s/secrets.yaml
apiVersion: v1
kind: Secret
metadata:
  name: vca-secrets
  namespace: vca-namespace
type: Opaque
stringData:
  openai-api-key: "sk-proj-xxxxx"
  postgres-uri: "postgresql://vca:CHANGE_ME@postgres-service:5432/vca"
  redis-uri: "redis://:CHANGE_ME@redis-service:6379/0"
  webhook-secret: "CHANGE_ME_SHARED_SECRET"
  vca-api-key: "CHANGE_ME_API_KEY"
---
apiVersion: v1
kind: Secret
metadata:
  name: postgres-secret
  namespace: vca-namespace
type: Opaque
stringData:
  password: "CHANGE_ME_POSTGRES_PASSWORD"
  postgres-password: "CHANGE_ME_POSTGRES_PASSWORD"
---
apiVersion: v1
kind: Secret
metadata:
  name: redis-secret
  namespace: vca-namespace
type: Opaque
stringData:
  password: "CHANGE_ME_REDIS_PASSWORD"
  redis-password: "CHANGE_ME_REDIS_PASSWORD"
```

### 3. ConfigMap

```yaml
# k8s/configmap.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: vca-config
  namespace: vca-namespace
data:
  LANGSMITH_PROJECT: "vca-production"
  LANGSMITH_TRACING: "true"
  LOG_LEVEL: "INFO"
  NITRO_WEBHOOK_URL: "https://nitro.yourdomain.com/vca/webhook"
```

### 4. PostgreSQL Deployment

```yaml
# k8s/postgres.yaml
apiVersion: v1
kind: Service
metadata:
  name: postgres-service
  namespace: vca-namespace
spec:
  selector:
    app: postgres
  ports:
  - port: 5432
    targetPort: 5432
  type: ClusterIP
---
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: postgres
  namespace: vca-namespace
spec:
  serviceName: postgres-service
  replicas: 1
  selector:
    matchLabels:
      app: postgres
  template:
    metadata:
      labels:
        app: postgres
    spec:
      containers:
      - name: postgres
        image: postgres:15-alpine
        ports:
        - containerPort: 5432
        env:
        - name: POSTGRES_DB
          value: vca
        - name: POSTGRES_USER
          value: vca
        - name: POSTGRES_PASSWORD
          valueFrom:
            secretKeyRef:
              name: postgres-secret
              key: password
        volumeMounts:
        - name: postgres-storage
          mountPath: /var/lib/postgresql/data
        resources:
          requests:
            cpu: 500m
            memory: 1Gi
          limits:
            cpu: 2000m
            memory: 4Gi
  volumeClaimTemplates:
  - metadata:
      name: postgres-storage
    spec:
      accessModes: ["ReadWriteOnce"]
      resources:
        requests:
          storage: 20Gi
```

### 5. Redis Deployment

```yaml
# k8s/redis.yaml
apiVersion: v1
kind: Service
metadata:
  name: redis-service
  namespace: vca-namespace
spec:
  selector:
    app: redis
  ports:
  - port: 6379
    targetPort: 6379
  type: ClusterIP
---
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: redis
  namespace: vca-namespace
spec:
  serviceName: redis-service
  replicas: 1
  selector:
    matchLabels:
      app: redis
  template:
    metadata:
      labels:
        app: redis
    spec:
      containers:
      - name: redis
        image: redis:7-alpine
        ports:
        - containerPort: 6379
        command:
        - redis-server
        - --requirepass
        - $(REDIS_PASSWORD)
        env:
        - name: REDIS_PASSWORD
          valueFrom:
            secretKeyRef:
              name: redis-secret
              key: password
        volumeMounts:
        - name: redis-storage
          mountPath: /data
        resources:
          requests:
            cpu: 250m
            memory: 512Mi
          limits:
            cpu: 1000m
            memory: 2Gi
  volumeClaimTemplates:
  - metadata:
      name: redis-storage
    spec:
      accessModes: ["ReadWriteOnce"]
      resources:
        requests:
          storage: 10Gi
```

### 6. VCA Deployment

```yaml
# k8s/vca-deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: vca-langgraph
  namespace: vca-namespace
  labels:
    app: vca-langgraph
    version: v1.0.0
spec:
  replicas: 3
  selector:
    matchLabels:
      app: vca-langgraph
  template:
    metadata:
      labels:
        app: vca-langgraph
        version: v1.0.0
    spec:
      containers:
      - name: langgraph
        image: your-registry.com/vca:v1.0.0
        imagePullPolicy: Always
        ports:
        - containerPort: 8000
          name: http
          protocol: TCP
        env:
        - name: OPENAI_API_KEY
          valueFrom:
            secretKeyRef:
              name: vca-secrets
              key: openai-api-key
        - name: POSTGRES_URI
          valueFrom:
            secretKeyRef:
              name: vca-secrets
              key: postgres-uri
        - name: REDIS_URI
          valueFrom:
            secretKeyRef:
              name: vca-secrets
              key: redis-uri
        - name: NITRO_WEBHOOK_SECRET
          valueFrom:
            secretKeyRef:
              name: vca-secrets
              key: webhook-secret
        - name: NITRO_WEBHOOK_URL
          valueFrom:
            configMapKeyRef:
              name: vca-config
              key: NITRO_WEBHOOK_URL
        - name: LANGSMITH_PROJECT
          valueFrom:
            configMapKeyRef:
              name: vca-config
              key: LANGSMITH_PROJECT
        - name: LANGSMITH_TRACING
          valueFrom:
            configMapKeyRef:
              name: vca-config
              key: LANGSMITH_TRACING
        resources:
          requests:
            cpu: 1000m
            memory: 2Gi
          limits:
            cpu: 4000m
            memory: 8Gi
        livenessProbe:
          httpGet:
            path: /health
            port: 8000
          initialDelaySeconds: 30
          periodSeconds: 10
          timeoutSeconds: 5
          failureThreshold: 3
        readinessProbe:
          httpGet:
            path: /health
            port: 8000
          initialDelaySeconds: 10
          periodSeconds: 5
          timeoutSeconds: 3
          failureThreshold: 3
      imagePullSecrets:
      - name: registry-credentials
---
apiVersion: v1
kind: Service
metadata:
  name: vca-langgraph-service
  namespace: vca-namespace
spec:
  selector:
    app: vca-langgraph
  ports:
  - name: http
    port: 80
    targetPort: 8000
    protocol: TCP
  type: ClusterIP
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: vca-ingress
  namespace: vca-namespace
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod
    nginx.ingress.kubernetes.io/ssl-redirect: "true"
    nginx.ingress.kubernetes.io/proxy-body-size: "10m"
spec:
  ingressClassName: nginx
  tls:
  - hosts:
    - vca-api.yourdomain.com
    secretName: vca-tls
  rules:
  - host: vca-api.yourdomain.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: vca-langgraph-service
            port:
              number: 80
```

### 7. Horizontal Pod Autoscaler

```yaml
# k8s/hpa.yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: vca-langgraph-hpa
  namespace: vca-namespace
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: vca-langgraph
  minReplicas: 3
  maxReplicas: 10
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 70
  - type: Resource
    resource:
      name: memory
      target:
        type: Utilization
        averageUtilization: 80
  behavior:
    scaleDown:
      stabilizationWindowSeconds: 300
      policies:
      - type: Percent
        value: 50
        periodSeconds: 60
    scaleUp:
      stabilizationWindowSeconds: 0
      policies:
      - type: Percent
        value: 100
        periodSeconds: 30
      - type: Pods
        value: 2
        periodSeconds: 30
      selectPolicy: Max
```

### 8. Network Policy

```yaml
# k8s/network-policy.yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: vca-network-policy
  namespace: vca-namespace
spec:
  podSelector:
    matchLabels:
      app: vca-langgraph
  policyTypes:
  - Ingress
  - Egress
  ingress:
  - from:
    - namespaceSelector:
        matchLabels:
          name: nitro-namespace
    - namespaceSelector:
        matchLabels:
          name: ingress-nginx
    ports:
    - protocol: TCP
      port: 8000
  egress:
  # Allow DNS
  - to:
    - namespaceSelector:
        matchLabels:
          name: kube-system
    ports:
    - protocol: UDP
      port: 53
  # Allow PostgreSQL
  - to:
    - podSelector:
        matchLabels:
          app: postgres
    ports:
    - protocol: TCP
      port: 5432
  # Allow Redis
  - to:
    - podSelector:
        matchLabels:
          app: redis
    ports:
    - protocol: TCP
      port: 6379
  # Allow OpenAI API (HTTPS)
  - to:
    - namespaceSelector: {}
    ports:
    - protocol: TCP
      port: 443
```

### 9. Service Monitor (for Prometheus)

```yaml
# k8s/service-monitor.yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: vca-langgraph
  namespace: vca-namespace
  labels:
    app: vca-langgraph
spec:
  selector:
    matchLabels:
      app: vca-langgraph
  endpoints:
  - port: http
    path: /metrics
    interval: 30s
    scrapeTimeout: 10s
```

---

## Database Migrations

### Nitro Migrations

```ruby
# db/migrate/20240115000001_add_uuid_to_conversations.rb
class AddUuidToConversations < ActiveRecord::Migration[7.0]
  def change
    add_column :contact_center_conversations, :uuid, :uuid, 
               default: -> { 'gen_random_uuid()' }, null: false
    add_index :contact_center_conversations, :uuid, unique: true
    
    add_column :contact_center_conversations, :status, :string, default: 'active'
    add_column :contact_center_conversations, :resolved_at, :datetime
    add_column :contact_center_conversations, :metadata, :jsonb, default: {}
    
    add_index :contact_center_conversations, :status
    add_index :contact_center_conversations, :metadata, using: :gin
  end
end
```

```ruby
# db/migrate/20240115000002_enhance_messages.rb
class EnhanceMessages < ActiveRecord::Migration[7.0]
  def change
    add_column :contact_center_messages, :direction, :string
    add_column :contact_center_messages, :external_id, :string
    add_column :contact_center_messages, :sent_at, :datetime
    add_column :contact_center_messages, :metadata, :jsonb, default: {}
    
    add_index :contact_center_messages, :direction
    add_index :contact_center_messages, :external_id
    add_index :contact_center_messages, [:external_id, :conversation_id], 
              unique: true, name: 'index_messages_on_external_id_and_conversation'
    add_index :contact_center_messages, :metadata, using: :gin
  end
end
```

```ruby
# db/migrate/20240115000003_add_appointment_reference.rb
class AddAppointmentReference < ActiveRecord::Migration[7.0]
  def change
    add_reference :contact_center_conversations, :appointment, 
                  foreign_key: true, index: true
    add_column :contact_center_conversations, :customer_name, :string
    add_index :contact_center_conversations, :customer_phone
  end
end
```

---

## Environment Variables Reference

### Complete List

#### Nitro (Rails)

```bash
# VCA Integration
VCA_BASE_URL=http://vca-langgraph-service.vca-namespace.svc.cluster.local
VCA_API_KEY=your-secure-api-key-here
VCA_WEBHOOK_SECRET=your-shared-webhook-secret
VCA_TIMEOUT=30
NITRO_PUBLIC_URL=https://nitro.yourdomain.com

# SMS Provider
TWILIO_ACCOUNT_SID=ACxxxxx
TWILIO_AUTH_TOKEN=your-auth-token
TWILIO_PHONE_NUMBER=+15555551234

# Redis (for Sidekiq)
REDIS_URL=redis://redis-service.nitro-namespace:6379/0

# Database
DATABASE_URL=postgresql://nitro:password@postgres-service.nitro-namespace:5432/nitro_production
```

#### VCA (Python/LangGraph)

```bash
# AI Provider
OPENAI_API_KEY=sk-proj-xxxxx

# Database
POSTGRES_URI=postgresql://vca:password@postgres-service.vca-namespace.svc.cluster.local:5432/vca

# Redis (optional)
REDIS_URI=redis://:password@redis-service.vca-namespace.svc.cluster.local:6379/0

# Webhook
NITRO_WEBHOOK_URL=https://nitro.yourdomain.com/vca/webhook
NITRO_WEBHOOK_SECRET=your-shared-webhook-secret

# Observability (optional)
LANGSMITH_API_KEY=lsv2_xxx
LANGSMITH_PROJECT=vca-production
LANGSMITH_TRACING=true

# Logging
LOG_LEVEL=INFO
```

---

## Deployment Commands

### Quick Deploy Script

```bash
#!/bin/bash
# deploy-vca.sh

set -e

NAMESPACE="vca-namespace"
REGISTRY="your-registry.com"
VERSION="v1.0.0"

echo "🚀 Deploying VCA to Kubernetes..."

# Create namespace
echo "Creating namespace..."
kubectl create namespace $NAMESPACE --dry-run=client -o yaml | kubectl apply -f -

# Apply secrets (ensure secrets.yaml is configured)
echo "Applying secrets..."
kubectl apply -f k8s/secrets.yaml

# Apply ConfigMap
echo "Applying ConfigMap..."
kubectl apply -f k8s/configmap.yaml

# Deploy PostgreSQL
echo "Deploying PostgreSQL..."
kubectl apply -f k8s/postgres.yaml
kubectl wait --for=condition=ready pod -l app=postgres -n $NAMESPACE --timeout=300s

# Deploy Redis
echo "Deploying Redis..."
kubectl apply -f k8s/redis.yaml
kubectl wait --for=condition=ready pod -l app=redis -n $NAMESPACE --timeout=300s

# Deploy VCA
echo "Deploying VCA LangGraph..."
kubectl apply -f k8s/vca-deployment.yaml
kubectl wait --for=condition=ready pod -l app=vca-langgraph -n $NAMESPACE --timeout=300s

# Apply HPA
echo "Applying HPA..."
kubectl apply -f k8s/hpa.yaml

# Apply Network Policy
echo "Applying Network Policy..."
kubectl apply -f k8s/network-policy.yaml

echo "✅ VCA deployment complete!"
echo ""
echo "Check status:"
echo "  kubectl get pods -n $NAMESPACE"
echo ""
echo "View logs:"
echo "  kubectl logs -n $NAMESPACE deployment/vca-langgraph -f"
echo ""
echo "Access API:"
echo "  kubectl port-forward -n $NAMESPACE svc/vca-langgraph-service 8000:80"
```

### Verification Script

```bash
#!/bin/bash
# verify-deployment.sh

NAMESPACE="vca-namespace"

echo "🔍 Verifying VCA deployment..."

# Check pods
echo ""
echo "Pods status:"
kubectl get pods -n $NAMESPACE

# Check services
echo ""
echo "Services:"
kubectl get svc -n $NAMESPACE

# Check ingress
echo ""
echo "Ingress:"
kubectl get ingress -n $NAMESPACE

# Check HPA
echo ""
echo "HPA status:"
kubectl get hpa -n $NAMESPACE

# Test health endpoint
echo ""
echo "Testing health endpoint..."
POD=$(kubectl get pod -n $NAMESPACE -l app=vca-langgraph -o jsonpath="{.items[0].metadata.name}")
kubectl exec -n $NAMESPACE $POD -- curl -s http://localhost:8000/health

echo ""
echo "✅ Verification complete!"
```

---

## Testing Configuration

### Test Environment Variables

```bash
# .env.test
OPENAI_API_KEY=sk-test-xxxxx
POSTGRES_URI=postgresql://vca:test@localhost:5432/vca_test
REDIS_URI=redis://localhost:6379/1
NITRO_WEBHOOK_URL=http://localhost:3000/vca/webhook
NITRO_WEBHOOK_SECRET=test-secret
LANGSMITH_TRACING=false
```

### Docker Compose (for local testing)

```yaml
# docker-compose.yml
version: '3.8'

services:
  postgres:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: vca
      POSTGRES_PASSWORD: password
      POSTGRES_DB: vca
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
  
  redis:
    image: redis:7-alpine
    command: redis-server --requirepass password
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data
  
  vca:
    build: .
    ports:
      - "8000:8000"
    environment:
      - OPENAI_API_KEY=${OPENAI_API_KEY}
      - POSTGRES_URI=postgresql://vca:password@postgres:5432/vca
      - REDIS_URI=redis://:password@redis:6379/0
      - NITRO_WEBHOOK_URL=http://host.docker.internal:3000/vca/webhook
    depends_on:
      - postgres
      - redis

volumes:
  postgres_data:
  redis_data:
```

---

**Last Updated**: January 2024  
**Version**: 1.0.0

For questions or issues with these templates, contact the Platform Team.
