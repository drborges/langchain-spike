# Nitro ↔ VCA Integration Project

> **Integrating SMS appointment confirmations between Nitro (Rails) and VCA (LangChain Agent) using LangGraph Platform**

## 📚 Documentation Overview

This repository contains comprehensive documentation and implementation guides for integrating Nitro's SMS system with the VCA (Agent Confirmation Agent) using LangGraph Platform.

### Core Documents

| Document | Purpose | Audience |
|----------|---------|----------|
| [**NITRO_VCA_INTEGRATION_ARCHITECTURE.md**](./NITRO_VCA_INTEGRATION_ARCHITECTURE.md) | Complete integration architecture with full implementation details | Architects, Senior Engineers |
| [**NITRO_VCA_QUICK_REFERENCE.md**](./NITRO_VCA_QUICK_REFERENCE.md) | Quick reference guide for day-to-day operations | All Engineers, DevOps |
| [**LANGGRAPH_AGENT_SERVER_GUIDE.md**](./LANGGRAPH_AGENT_SERVER_GUIDE.md) | Deep dive into LangGraph Platform concepts and entities | Engineers learning LangGraph |
| [**vca_minimal_example.py**](./vca_minimal_example.py) | Working code example of VCA agent | Developers, for testing |

---

## 🎯 Problem Statement

**Current State:**
- Nitro receives SMS messages from customers about appointments (confirm/cancel)
- Manual processing or basic automation in place
- Need intelligent agent to handle various message formats and intents

**Goal:**
- Automatically process SMS messages using AI agent
- Maintain conversation state across multiple messages
- Integrate seamlessly with existing Nitro Rails infrastructure
- Deploy on self-hosted Kubernetes

---

## 💡 Solution Overview

### Architecture at a Glance

```
┌─────────────┐                    ┌──────────────────┐                    ┌─────────────┐
│             │   1. SMS In        │                  │  2. HTTP POST      │             │
│  Customer   │ ──────────────────>│  Nitro (Rails)   │ ─────────────────> │ VCA Agent   │
│             │                    │                  │                    │ (LangGraph) │
│             │   6. SMS Out       │                  │  5. Webhook        │             │
│             │ <──────────────────│                  │ <───────────────── │             │
└─────────────┘                    └──────────────────┘                    └─────────────┘
                                           │                                      │
                                           │ 3. Save                              │ 4. Save
                                           ↓                                      ↓
                                    ┌────────────┐                         ┌────────────┐
                                    │  Postgres  │                         │  Postgres  │
                                    │  (Nitro)   │                         │   (VCA)    │
                                    └────────────┘                         └────────────┘
```

### Key Innovation: Thread Mapping

**`ContactCenter::Conversation.uuid` = `LangGraph Thread ID`**

This 1:1 mapping enables:
- ✅ Seamless state synchronization between systems
- ✅ Conversation history tracking
- ✅ Proper context maintenance across messages
- ✅ Easy debugging and traceability

---

## 🚀 Quick Start

### Prerequisites

```bash
# Tools required
- Docker & Kubernetes
- Helm 3.x
- Python 3.11+
- Ruby 3.x (for Nitro)
- kubectl configured
```

### 1. Test VCA Agent Locally

```bash
# Install LangGraph CLI
pip install -U "langgraph-cli[inmem]"

# Run the example agent
cd langchain-spike
python vca_minimal_example.py

# Or start as API server
langgraph dev

# Access:
# - API: http://localhost:2024
# - Studio: http://localhost:2024/studio
# - Docs: http://localhost:2024/docs
```

### 2. Deploy VCA to Kubernetes

```bash
# Build Docker image
cd vca-agent
langgraph dockerfile -c langgraph.json Dockerfile
docker build -t your-registry.com/vca:v1.0.0 .
docker push your-registry.com/vca:v1.0.0

# Deploy
kubectl create namespace vca-namespace
kubectl apply -f k8s/secrets.yaml
kubectl apply -f k8s/vca-deployment.yaml

# Verify
kubectl get pods -n vca-namespace
kubectl logs -n vca-namespace deployment/vca-langgraph
```

### 3. Configure Nitro Integration

```bash
# Set environment variables in Nitro
VCA_BASE_URL=http://vca-langgraph-service.vca-namespace.svc.cluster.local
VCA_API_KEY=your-api-key
VCA_WEBHOOK_SECRET=shared-secret

# Run database migrations
rails db:migrate

# Restart Nitro
kubectl rollout restart deployment/nitro -n nitro-namespace
```

### 4. Test End-to-End

```ruby
# In Nitro Rails console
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

# Process
VCA::ProcessMessageJob.perform_now(conversation.id, message.id)

# Check result
conversation.reload
conversation.messages.outbound.last.body
# => "Your appointment is confirmed!"
```

---

## 🏗️ Implementation Components

### Nitro (Rails) Side

```ruby
# Key Components:
app/services/vca/client.rb           # HTTP client for VCA API
app/controllers/sms/inbound_controller.rb   # Receive SMS webhooks
app/controllers/vca/webhook_controller.rb   # Receive VCA callbacks
app/jobs/vca/process_message_job.rb         # Async processing
app/jobs/sms/send_message_job.rb            # Send SMS responses
```

### VCA (LangGraph) Side

```python
# Key Components:
vca/agent.py                # Main agent graph definition
langgraph.json              # LangGraph configuration
.env                        # Environment variables
Dockerfile                  # Generated by LangGraph CLI
```

---

## 📊 Data Flow

### Message Processing Flow

```
1. SMS arrives at Nitro
   └─> SMS::InboundController receives webhook
       └─> Find/Create ContactCenter::Conversation (with UUID)
           └─> Create Message record
               └─> Queue VCA::ProcessMessageJob

2. Background job processes message
   └─> VCA::Client sends to LangGraph API
       └─> POST /threads/{conversation.uuid}/runs/stream
           └─> Include webhook URL for callback

3. VCA Agent processes
   └─> Classify intent (confirm/cancel/unclear)
       └─> Use tools (confirm_appointment, cancel_appointment)
           └─> Generate SMS-friendly response
               └─> Save state to checkpointer

4. VCA sends webhook callback to Nitro
   └─> POST to VCA::WebhookController
       └─> Extract intent, action, response
           └─> Update Conversation status
               └─> Queue SMS::SendMessageJob

5. Nitro sends SMS response
   └─> SMS::SendMessageJob calls Twilio
       └─> Create outbound Message record
           └─> Customer receives SMS
```

---

## 🔑 Key Design Decisions

### 1. Why LangGraph Platform?

**✅ Benefits:**
- Built-in state persistence (no custom database code)
- Automatic checkpoint management
- 30+ pre-built API endpoints
- Streaming support
- Horizontal scaling
- Human-in-the-loop capabilities
- Production-ready infrastructure

**❌ Without LangGraph:**
- Build custom Flask/FastAPI app
- Implement state persistence
- Handle queue management
- Build streaming infrastructure
- Weeks/months of development time

### 2. Why Thread Mapping?

Mapping `Conversation.uuid` → `Thread ID` provides:
- Single source of truth (conversation ID)
- Easy debugging (same ID in both systems)
- Automatic state management
- Clean separation of concerns

### 3. Why Webhooks?

Asynchronous webhooks instead of synchronous responses:
- Don't block SMS provider webhook (must respond < 5 seconds)
- Allow longer agent processing time
- Enable retry logic
- Better error handling
- Support for streaming

---

## 🔍 Monitoring & Observability

### Key Metrics

```promql
# Request rate to VCA
rate(vca_requests_total[5m])

# Error rate
rate(vca_request_errors_total[5m]) / rate(vca_requests_total[5m])

# P95 latency
histogram_quantile(0.95, rate(vca_request_duration_seconds_bucket[5m]))

# Webhook delivery success
rate(vca_webhooks_received_total{status="success"}[5m])
```

### Grafana Dashboards

- VCA Request Metrics
- Conversation Resolution Rates
- Intent Classification Accuracy
- Error Tracking
- Webhook Delivery Status

---

## 🐛 Troubleshooting

### Common Issues

#### VCA Not Responding

```bash
# Check pods
kubectl get pods -n vca-namespace

# Check logs
kubectl logs -n vca-namespace deployment/vca-langgraph --tail=100 -f

# Test connectivity
kubectl exec -it -n nitro-namespace <nitro-pod> -- \
  curl http://vca-langgraph-service.vca-namespace.svc.cluster.local/health
```

#### Webhook Not Received

```bash
# Check Nitro logs
kubectl logs -n nitro-namespace deployment/nitro | grep webhook

# Test endpoint
curl -X POST https://nitro.app/vca/webhook \
  -H "Content-Type: application/json" \
  -d '{"thread_id": "test", "status": "success"}'
```

#### Duplicate Messages

```ruby
# Check for duplicates
ContactCenter::Message.group(:external_id).having('COUNT(*) > 1').count

# Fix: Add unique constraint on external_id
```

See [Quick Reference](./NITRO_VCA_QUICK_REFERENCE.md#troubleshooting) for more details.

---

## 📈 Success Metrics

| Metric | Target | Status |
|--------|--------|--------|
| Response Time (p95) | < 3 seconds | ⏳ TBD |
| Intent Accuracy | > 90% | ⏳ TBD |
| Error Rate | < 1% | ⏳ TBD |
| Webhook Delivery | > 99% | ⏳ TBD |
| Customer Satisfaction | > 4.5/5 | ⏳ TBD |

---

## 🔐 Security

### Checklist

- [x] Bearer token authentication (Nitro → VCA)
- [x] HMAC signature verification (VCA → Nitro)
- [x] TLS for all HTTP traffic
- [x] Secrets stored in Kubernetes secrets
- [x] Network policies restricting pod communication
- [x] Database encryption at rest
- [ ] Regular security audits
- [ ] PII data compliance review

---

## 📅 Implementation Roadmap

### Phase 1: Infrastructure (Week 1)
- [ ] Deploy PostgreSQL and Redis
- [ ] Set up Kubernetes namespaces
- [ ] Configure secrets and environment variables

### Phase 2: VCA Development (Week 2-3)
- [ ] Implement agent graph
- [ ] Create appointment tools
- [ ] Deploy to staging
- [ ] Test independently

### Phase 3: Nitro Integration (Week 3-4)
- [ ] Add Conversation UUID
- [ ] Implement VCA client
- [ ] Create webhook handler
- [ ] Build background jobs

### Phase 4: Testing (Week 4-5)
- [ ] Unit tests
- [ ] Integration tests
- [ ] End-to-end tests
- [ ] Load testing

### Phase 5: Pilot Launch (Week 5-6)
- [ ] Deploy to production
- [ ] Enable for 10% traffic
- [ ] Monitor and iterate

### Phase 6: Full Rollout (Week 6+)
- [ ] Gradual increase to 100%
- [ ] Monitor and optimize
- [ ] Add advanced features

---

## 🧪 Testing

### Unit Tests

```bash
# Nitro (Rails)
bundle exec rspec spec/services/vca/
bundle exec rspec spec/controllers/vca/

# VCA (Python)
pytest tests/
```

### Integration Tests

```bash
# End-to-end flow
bundle exec rspec spec/integration/sms_to_vca_flow_spec.rb
```

### Load Tests

```bash
# Use k6 or similar
k6 run load-tests/vca-load-test.js
```

---

## 📖 Additional Resources

### Documentation
- [LangGraph Documentation](https://docs.langchain.com/langgraph-platform)
- [LangGraph GitHub](https://github.com/langchain-ai/langgraph)
- [LangChain Documentation](https://docs.langchain.com)

### Community
- [LangChain Discord](https://discord.gg/langchain)
- [GitHub Discussions](https://github.com/langchain-ai/langgraph/discussions)

### Tools
- [LangGraph Studio](https://docs.langchain.com/langgraph-platform/studio) - Visual debugger
- [LangSmith](https://docs.langchain.com/langsmith) - Observability platform

---

## 🤝 Contributing

### Team Contacts

| Area | Team | Contact |
|------|------|---------|
| VCA Infrastructure | Platform Team | #vca-support |
| Nitro Integration | Backend Team | #nitro-dev |
| SMS System | Operations | #ops-alerts |
| Urgent Issues | On-Call | PagerDuty |

### Development Workflow

1. Create feature branch
2. Implement changes
3. Write tests
4. Update documentation
5. Submit PR
6. Code review
7. Deploy to staging
8. Test thoroughly
9. Deploy to production

---

## 📝 License

Internal project - proprietary code.

---

## 🎓 Learning Path

**New to LangGraph?**
1. Start with [LANGGRAPH_AGENT_SERVER_GUIDE.md](./LANGGRAPH_AGENT_SERVER_GUIDE.md)
2. Run [vca_minimal_example.py](./vca_minimal_example.py) locally
3. Read [NITRO_VCA_QUICK_REFERENCE.md](./NITRO_VCA_QUICK_REFERENCE.md)
4. Review [NITRO_VCA_INTEGRATION_ARCHITECTURE.md](./NITRO_VCA_INTEGRATION_ARCHITECTURE.md)

**Ready to implement?**
1. Follow the [Quick Start](#quick-start) above
2. Use the [Quick Reference](./NITRO_VCA_QUICK_REFERENCE.md) for day-to-day work
3. Refer to the [Architecture Doc](./NITRO_VCA_INTEGRATION_ARCHITECTURE.md) for details

---

## ✅ Next Steps

1. **Review Documentation**: Read through all documents to understand the full picture
2. **Test Locally**: Run `vca_minimal_example.py` to see the agent in action
3. **Plan Infrastructure**: Prepare Kubernetes clusters and databases
4. **Schedule Kickoff**: Gather team for implementation planning
5. **Start Phase 1**: Begin infrastructure setup

---

**Last Updated**: January 2024  
**Status**: 📋 Design Complete - Ready for Implementation  
**Version**: 1.0.0

---

## 📞 Questions?

Reach out to the Platform Team in #vca-support or check the [troubleshooting guide](./NITRO_VCA_QUICK_REFERENCE.md#troubleshooting).
