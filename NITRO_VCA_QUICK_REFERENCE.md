# Nitro ↔ VCA Integration - Quick Reference

## 🎯 Core Concept

**`ContactCenter::Conversation` (Nitro) = `Thread` (LangGraph)**

Each conversation gets a UUID that serves as the LangGraph thread_id, maintaining state across both systems.

---

## 📊 Architecture at a Glance

```
SMS → Nitro → VCA (LangGraph) → Nitro → SMS
```

**Flow**:
1. Customer sends SMS to Nitro
2. Nitro saves to `ContactCenter::Conversation`
3. Nitro POSTs to VCA LangGraph API with `thread_id = conversation.uuid`
4. VCA processes with agent, saves state to checkpointer
5. VCA sends webhook callback to Nitro
6. Nitro updates conversation and sends SMS response

---

## 🔑 Key Integration Points

### Nitro → VCA (HTTP API Call)

```ruby
# POST to VCA
POST /threads/{conversation.uuid}/runs/stream
{
  "input": {
    "messages": [{"role": "user", "content": "Yes, confirm"}]
  },
  "webhook": "https://nitro.app/vca/webhook",
  "config": {"configurable": {"thread_id": conversation.uuid}}
}
```

### VCA → Nitro (Webhook Callback)

```json
POST https://nitro.app/vca/webhook
{
  "thread_id": "550e8400-e29b-41d4-a716-446655440000",
  "run_id": "run-abc123",
  "status": "success",
  "output": {
    "messages": [{
      "role": "assistant",
      "content": "Your appointment is confirmed!"
    }],
    "metadata": {
      "intent": "confirm",
      "confidence": 0.95,
      "action": "confirmed"
    }
  }
}
```

---

## 🏗️ Components Required

### Nitro Side

| Component | Purpose | Location |
|-----------|---------|----------|
| `VCA::Client` | HTTP client for VCA API | `app/services/vca/client.rb` |
| `SMS::InboundController` | Receive SMS webhooks | `app/controllers/sms/inbound_controller.rb` |
| `VCA::WebhookController` | Receive VCA callbacks | `app/controllers/vca/webhook_controller.rb` |
| `VCA::ProcessMessageJob` | Async VCA processing | `app/jobs/vca/process_message_job.rb` |
| `SMS::SendMessageJob` | Send SMS responses | `app/jobs/sms/send_message_job.rb` |

### VCA Side

| Component | Purpose | Location |
|-----------|---------|----------|
| Agent Graph | LangGraph workflow | `vca/agent.py` |
| Tools | Appointment operations | `vca/agent.py` |
| Checkpointer | State persistence | PostgreSQL |
| LangGraph Server | API runtime | Docker container |

---

## 🗄️ Database Schema Changes

### Nitro PostgreSQL

```sql
-- Add to contact_center_conversations
ALTER TABLE contact_center_conversations 
  ADD COLUMN uuid UUID DEFAULT gen_random_uuid() NOT NULL,
  ADD COLUMN status VARCHAR DEFAULT 'active',
  ADD COLUMN resolved_at TIMESTAMP,
  ADD COLUMN metadata JSONB DEFAULT '{}';

CREATE UNIQUE INDEX idx_conversations_uuid ON contact_center_conversations(uuid);

-- Add to contact_center_messages
ALTER TABLE contact_center_messages
  ADD COLUMN direction VARCHAR, -- 'inbound', 'outbound', 'internal'
  ADD COLUMN external_id VARCHAR, -- SMS provider message ID
  ADD COLUMN sent_at TIMESTAMP,
  ADD COLUMN metadata JSONB DEFAULT '{}';

CREATE UNIQUE INDEX idx_messages_external_id ON contact_center_messages(external_id, conversation_id);
```

### VCA PostgreSQL

LangGraph automatically creates checkpoint tables:
- `checkpoints` - State snapshots
- `checkpoint_writes` - Intermediate writes

---

## 🚀 Deployment Steps

### 1. Build VCA Docker Image

```bash
cd vca-agent
langgraph dockerfile -c langgraph.json Dockerfile
docker build -t your-registry.com/vca:v1.0.0 .
docker push your-registry.com/vca:v1.0.0
```

### 2. Deploy to Kubernetes

```bash
# Create namespace
kubectl create namespace vca-namespace

# Deploy secrets
kubectl apply -f k8s/secrets.yaml

# Deploy VCA
kubectl apply -f k8s/vca-deployment.yaml

# Verify
kubectl get pods -n vca-namespace
kubectl logs -n vca-namespace deployment/vca-langgraph
```

### 3. Configure Nitro

```bash
# Set environment variables
VCA_BASE_URL=http://vca-langgraph-service.vca-namespace.svc.cluster.local
VCA_API_KEY=your-api-key
VCA_WEBHOOK_SECRET=shared-secret

# Run migrations
rails db:migrate

# Restart Nitro
kubectl rollout restart deployment/nitro -n nitro-namespace
```

---

## 🔍 Testing

### Test VCA Locally

```bash
cd vca-agent
pip install -U "langgraph-cli[inmem]"
langgraph dev

# Access at http://localhost:2024
# Studio: http://localhost:2024/studio
```

### Test End-to-End

```ruby
# In Rails console
conversation = ContactCenter::Conversation.create!(
  uuid: SecureRandom.uuid,
  customer_phone: '5555551234',
  status: 'active'
)

message = conversation.messages.create!(
  direction: 'inbound',
  sender: 'customer',
  body: 'Yes, confirm my appointment'
)

# Trigger processing
VCA::ProcessMessageJob.perform_now(conversation.id, message.id)

# Check webhook received
conversation.reload
conversation.messages.outbound.last.body
# => "Your appointment is confirmed!"
```

---

## 📈 Monitoring

### Key Metrics

```ruby
# Prometheus metrics to track
vca_requests_total              # Total requests to VCA
vca_request_duration_seconds    # Request latency
vca_request_errors_total        # Error count
vca_webhooks_received_total     # Webhook delivery
conversation_resolution_rate    # % resolved successfully
```

### Grafana Queries

```promql
# Error rate
rate(vca_request_errors_total[5m]) / rate(vca_requests_total[5m])

# P95 latency
histogram_quantile(0.95, rate(vca_request_duration_seconds_bucket[5m]))

# Success rate
rate(vca_webhooks_received_total{status="success"}[5m])
```

---

## 🐛 Troubleshooting

### Issue: VCA Timeout

```bash
# Check VCA pods
kubectl get pods -n vca-namespace
kubectl describe pod -n vca-namespace <pod-name>

# Check logs
kubectl logs -n vca-namespace deployment/vca-langgraph --tail=100 -f

# Test connectivity from Nitro
kubectl exec -it -n nitro-namespace <nitro-pod> -- \
  curl http://vca-langgraph-service.vca-namespace.svc.cluster.local/health
```

### Issue: Webhook Not Received

```bash
# Check Nitro logs
kubectl logs -n nitro-namespace deployment/nitro | grep webhook

# Test webhook endpoint
curl -X POST https://nitro.app/vca/webhook \
  -H "Content-Type: application/json" \
  -H "X-VCA-Signature: $(echo -n '{}' | openssl dgst -sha256 -hmac 'secret')" \
  -d '{"thread_id": "test", "status": "success", "output": {}}'
```

### Issue: Duplicate Messages

```ruby
# Check for duplicates
ContactCenter::Message
  .group(:external_id)
  .having('COUNT(*) > 1')
  .count

# Fix: Ensure unique constraint on external_id
```

---

## 🔐 Security Checklist

- [ ] VCA API key rotated every 90 days
- [ ] Webhook signature validation enabled
- [ ] TLS certificates up to date
- [ ] Network policies restricting pod communication
- [ ] Secrets stored in Kubernetes secrets (not env vars in manifests)
- [ ] Database connections encrypted
- [ ] PII data minimized and compliant with regulations

---

## 📝 Configuration Reference

### Environment Variables (Nitro)

```bash
VCA_BASE_URL=http://vca-langgraph-service.vca-namespace.svc.cluster.local
VCA_API_KEY=your-api-key-here
VCA_WEBHOOK_SECRET=shared-secret-for-hmac
NITRO_PUBLIC_URL=https://nitro.yourdomain.com
```

### Environment Variables (VCA)

```bash
OPENAI_API_KEY=sk-...
POSTGRES_URI=postgresql://vca:password@postgres:5432/vca
REDIS_URI=redis://:password@redis:6379/0
NITRO_WEBHOOK_URL=https://nitro.yourdomain.com/vca/webhook
NITRO_WEBHOOK_SECRET=shared-secret-for-hmac
```

### langgraph.json

```json
{
  "dependencies": [
    ".",
    "langgraph",
    "langchain-openai"
  ],
  "graphs": {
    "vca": "./vca/agent.py:graph"
  },
  "env": ".env"
}
```

---

## 🎨 Message Flow Examples

### Example 1: Confirm Appointment

```
Customer: "Yes, confirm"
→ Nitro receives SMS
→ VCA classifies: intent=confirm, confidence=0.95
→ VCA calls confirm_appointment tool
→ VCA responds: "Your appointment for Jan 20 at 10 AM is confirmed!"
→ Nitro sends SMS
→ Customer receives confirmation
```

### Example 2: Unclear Intent

```
Customer: "Maybe"
→ Nitro receives SMS
→ VCA classifies: intent=unclear, confidence=0.3
→ VCA responds: "I want to make sure I understand. Are you confirming or canceling?"
→ Customer: "Confirming"
→ VCA classifies: intent=confirm, confidence=0.9
→ VCA confirms appointment
```

### Example 3: Cancel Request

```
Customer: "Need to cancel"
→ Nitro receives SMS
→ VCA classifies: intent=cancel, confidence=0.85
→ VCA calls cancel_appointment tool
→ VCA responds: "Your appointment has been cancelled. Would you like to reschedule?"
→ Conversation continues...
```

---

## 🔄 State Synchronization

### How State is Shared

| Data | Source of Truth | Sync Method |
|------|----------------|-------------|
| Conversation ID | Nitro | Nitro generates UUID, used as thread_id |
| Messages | Both | Nitro→VCA via API, VCA→Nitro via webhook |
| Appointment Data | Nitro | Sent as metadata in API calls |
| Agent State | VCA | Stored in checkpointer (PostgreSQL) |
| Intent/Confidence | VCA | Returned in webhook, stored in Nitro |

### Data Flow

```
Nitro DB ←→ Nitro App ←→ VCA API ←→ VCA Agent ←→ VCA DB
    ↓                      ↓            ↓           ↓
Messages              HTTP POST    LangGraph   Checkpoints
Conversations         Webhooks     Execution    State
Appointments          Streaming    Tools        History
```

---

## 📚 API Reference

### VCA Endpoints (via LangGraph Server)

```
POST   /threads/{thread_id}/runs/stream    # Create run with streaming
GET    /threads/{thread_id}/state          # Get current state
POST   /threads/{thread_id}/state          # Update state
GET    /threads/{thread_id}/history        # Get history
DELETE /threads/{thread_id}                # Delete thread
GET    /health                             # Health check
```

### Nitro Endpoints

```
POST   /sms/inbound                        # Receive SMS (from Twilio)
POST   /vca/webhook                        # Receive VCA callbacks
```

---

## 🚦 Status Codes & Handling

### VCA Response Codes

| Code | Meaning | Nitro Action |
|------|---------|--------------|
| 200 | Success | Process webhook callback |
| 400 | Bad request | Log error, flag for review, don't retry |
| 401 | Unauthorized | Check API key, alert team |
| 429 | Rate limited | Exponential backoff retry |
| 500 | Server error | Retry with backoff (max 5 attempts) |
| 503 | Service unavailable | Retry, activate circuit breaker |

### Webhook Status Values

| Status | Meaning | Nitro Action |
|--------|---------|--------------|
| `success` | Agent completed successfully | Update conversation, send SMS |
| `error` | Agent encountered error | Flag for review, send fallback SMS |
| `interrupted` | Needs human input | Notify human agents, pause automation |

---

## 🎓 Best Practices

### ✅ Do's

- ✅ Use conversation UUID as thread_id for traceability
- ✅ Include appointment context in first message
- ✅ Implement exponential backoff for retries
- ✅ Verify webhook signatures for security
- ✅ Log all VCA interactions for debugging
- ✅ Monitor error rates and set up alerts
- ✅ Use background jobs for VCA calls (don't block SMS response)
- ✅ Implement circuit breaker for VCA failures

### ❌ Don'ts

- ❌ Don't retry 4xx errors (client errors)
- ❌ Don't send customer PII in logs
- ❌ Don't block SMS webhook response waiting for VCA
- ❌ Don't skip idempotency checks
- ❌ Don't deploy without testing webhook delivery
- ❌ Don't ignore webhook delivery failures
- ❌ Don't store raw API keys in code
- ❌ Don't skip conversation status updates

---

## 📞 Support Contacts

| Issue | Contact | Channel |
|-------|---------|---------|
| VCA Infrastructure | Platform Team | #vca-support |
| Nitro Integration | Backend Team | #nitro-dev |
| SMS Issues | Operations Team | #ops-alerts |
| Urgent Production Issues | On-Call Engineer | PagerDuty |

---

## 🔗 Related Documentation

- [Full Architecture Document](./NITRO_VCA_INTEGRATION_ARCHITECTURE.md)
- [LangGraph Platform Guide](./LANGGRAPH_AGENT_SERVER_GUIDE.md)
- [VCA Agent Logic](../vca-agent/README.md)
- [Nitro API Documentation](https://nitro.internal/api-docs)

---

## 📋 Deployment Checklist

### Pre-Deployment

- [ ] VCA Docker image built and pushed
- [ ] Kubernetes secrets configured
- [ ] Database migrations run
- [ ] Environment variables set
- [ ] Network policies applied
- [ ] TLS certificates valid
- [ ] Monitoring dashboards created
- [ ] Alerts configured

### Deployment

- [ ] Deploy VCA to staging
- [ ] Test with sample conversations
- [ ] Deploy Nitro changes to staging
- [ ] Run end-to-end tests
- [ ] Load test VCA endpoints
- [ ] Review logs and metrics
- [ ] Deploy to production (canary 10%)
- [ ] Monitor for 24 hours
- [ ] Increase to 100% traffic

### Post-Deployment

- [ ] Verify all metrics within targets
- [ ] Check webhook delivery success rate
- [ ] Review error logs
- [ ] Update runbooks
- [ ] Train support team
- [ ] Document lessons learned

---

**Last Updated**: 2024-01-15
**Version**: 1.0.0
**Status**: ✅ Ready for Implementation
