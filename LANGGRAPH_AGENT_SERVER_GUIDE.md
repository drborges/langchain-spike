# LangGraph Platform Agent Server - Comprehensive Guide

## Table of Contents

1. [Overview](#overview)
2. [Core Entities and Architecture](#core-entities-and-architecture)
3. [Entity Relationships](#entity-relationships)
4. [Webhooks Integration](#webhooks-integration)
5. [Architecture Diagrams](#architecture-diagrams)
6. [Self-Hosting on Kubernetes](#self-hosting-on-kubernetes)

---

## What is "Agent Server"?

**Important Terminology Clarification:**

"**Agent Server**" and "**LangGraph Server**" are the **same thing** - they refer to the core API server component that runs your agent applications. The terms are used interchangeably in the ecosystem.

### Key Points:

1. **LangGraph Server (Agent Server)** = The actual API server that executes your agents
2. **LangGraph Platform** = The complete infrastructure (Control Plane + Data Plane + LangGraph Servers)
3. **LangGraph** (OSS) = The framework/library for building agent workflows

### Does Agent Server Simplify Deployment?

**Yes, absolutely!** LangGraph Server (Agent Server) is specifically designed to simplify agent deployment and management:

#### ✅ **What It Handles For You:**

- **Persistence & State Management**: Built-in checkpointing, no custom database code needed
- **Task Queue**: Asynchronous execution with proper queuing and concurrency control
- **Memory Management**: Both short-term (per-thread) and long-term (cross-thread) memory
- **API Endpoints**: 30+ pre-built REST endpoints for all agent operations
- **Streaming**: Real-time streaming of agent responses and intermediate steps
- **Human-in-the-Loop**: Built-in interrupt and resume mechanisms
- **Cron Scheduling**: Native support for scheduled agent tasks
- **Horizontal Scaling**: Auto-scaling capabilities for production loads
- **Monitoring**: Integration with LangSmith for observability

#### 🚀 **Development Workflow:**

```bash
# 1. Local Development (no Docker, hot reload)
langgraph dev

# 2. Build for Production
langgraph dockerfile -c langgraph.json Dockerfile
docker build -t my-agent:v1 .

# 3. Deploy (choose your option)
# Option A: Cloud (fully managed)
# Option B: Hybrid (your data plane, managed control plane)
# Option C: Self-hosted (full control)
```

#### 💡 **Before vs After Agent Server:**

**Without Agent Server (DIY):**

```python
# You would need to build:
- Custom Flask/FastAPI app
- Database connection handling
- State persistence logic
- Queue management (Celery/RQ)
- Streaming implementation
- Thread/conversation management
- Error handling & retries
- Scaling infrastructure
- Monitoring & logging
= Weeks/months of infrastructure work
```

**With Agent Server:**

```python
# You only need to define your agent:
from langgraph.graph import StateGraph

graph = StateGraph(MyState)
graph.add_node("agent", my_agent_logic)
graph.compile(checkpointer=checkpointer)

# Deploy and get ALL the infrastructure for free!
```

#### 🎯 **Use Agent Server When:**

- ✅ Building production agents that need reliability
- ✅ Managing multiple agents/assistants
- ✅ Need persistent conversations across sessions
- ✅ Require human-in-the-loop workflows
- ✅ Want to scale from prototype to production quickly
- ✅ Need scheduled/recurring agent tasks
- ✅ Building multi-user agent applications

#### ⚠️ **Skip Agent Server When:**

- ❌ Building simple one-off scripts
- ❌ Running batch processing without state
- ❌ Already have custom infrastructure you're happy with
- ❌ Prototyping and don't need persistence yet

---

## Overview

LangGraph Platform (also known as Agent Server) is a production-ready infrastructure for deploying, managing, and scaling stateful, long-running AI agents. It provides durable execution, comprehensive memory management, human-in-the-loop capabilities, and enterprise-grade deployment options.

**LangGraph Platform** encompasses the entire deployment infrastructure, with **LangGraph Server** (Agent Server) as its execution runtime.

The platform is built around **LangGraph** (the OSS framework), a low-level orchestration framework for creating sophisticated agent workflows with features like:

- State persistence via checkpointers
- Dynamic breakpoints and interrupts
- Human approval workflows
- Scheduled tasks (cron jobs)
- Cross-thread memory (Store)
- Streaming responses

---

## Core Entities and Architecture

### 1. **Graph**

**Role**: The fundamental building block that defines your agent's logic and workflow.

**Description**: A Graph is a stateful, directed computation graph that orchestrates your agent's behavior. It defines:

- Nodes (individual processing steps)
- Edges (transitions between nodes)
- State schema (data structure maintained throughout execution)
- Tools (external capabilities the agent can use)

**Key Properties**:

```python
# Graph definition
from langgraph.graph import StateGraph

graph = StateGraph(state_schema)
graph.add_node("agent", agent_node)
graph.add_node("tools", tool_node)
graph.add_edge("agent", "tools")
graph.set_entry_point("agent")
compiled_graph = graph.compile(checkpointer=checkpointer)
```

---

### 2. **Assistant**

**Role**: A configured instance of a graph with specific runtime settings.

**Description**: Assistants represent deployable configurations of graphs. Multiple assistants can reference the same graph but with different configurations (e.g., different models, parameters, or behavior settings).

**Key Properties**:

- `assistant_id`: Unique identifier
- `graph_id`: Reference to the underlying graph
- `config`: Runtime configuration (model settings, parameters)
- `metadata`: Additional information about the assistant

**API Operations**:

```python
# Create an assistant
assistant = await client.assistants.create(
    graph_id="agent",
    config={"configurable": {"model_name": "openai"}}
)

# Search assistants
assistants = await client.assistants.search()
```

---

### 3. **Thread**

**Role**: Represents an isolated conversation or execution context.

**Description**: Threads provide isolation for individual user sessions, conversations, or task executions. Each thread maintains its own state and execution history, enabling multi-user support and conversation isolation.

**Key Properties**:

- `thread_id`: Unique identifier for the conversation/session
- State history (via checkpoints)
- Message history
- Metadata

**Usage**:

```python
# Create a thread
thread = await client.threads.create()

# Get thread state
state = await client.threads.get_state(thread_id=thread["thread_id"])

# Get thread history
history = await client.threads.get_history(thread_id=thread["thread_id"])
```

---

### 4. **Run**

**Role**: Represents a single execution of an assistant on a thread.

**Description**: A Run is an asynchronous background execution that processes input, updates state, and generates output. Runs can be streaming or non-streaming.

**Key Properties**:

- `run_id`: Unique identifier for the execution
- `thread_id`: Associated thread
- `assistant_id`: Assistant being executed
- `status`: Current execution state (pending, running, success, error, interrupted)
- Input/output data
- Metadata

**Execution Modes**:

```python
# Background run
run = await client.runs.create(
    assistant_id="asst_123",
    thread_id="thread_456",
    input={"messages": [{"role": "user", "content": "Hello"}]}
)

# Streaming run
async for event in client.runs.stream(
    thread_id=thread["thread_id"],
    assistant_id=assistant_id,
    input=input,
    stream_mode="updates"
):
    print(event)
```

---

### 5. **Checkpointer**

**Role**: Persists graph state at each execution step for durability and resumability.

**Description**: Checkpointers enable short-term memory within a thread by saving state snapshots. This allows agents to:

- Resume from interruptions
- Implement human-in-the-loop workflows
- Maintain conversation context
- Enable time-travel debugging

**Implementations**:

- `MemorySaver` / `InMemorySaver`: In-memory (development)
- `PostgresSaver`: PostgreSQL-backed (production)
- `RedisSaver`: Redis-backed (production)

**Interface Methods**:

- `.put()`: Store a checkpoint
- `.getTuple()`: Retrieve a checkpoint
- `.list()`: Enumerate checkpoints
- `.putWrites()`: Store intermediate writes

---

### 6. **Store**

**Role**: Cross-thread memory system for sharing information across different conversations.

**Description**: While checkpointers handle per-thread state, the Store interface enables sharing data across threads. This is essential for:

- User preferences across all conversations
- Global knowledge base
- Shared context between sessions

**Usage**:

```python
from langgraph.store import InMemoryStore

store = InMemoryStore()
graph = graph.compile(checkpointer=checkpointer, store=store)
```

---

### 7. **Cron Jobs**

**Role**: Scheduled, recurring task execution.

**Description**: Cron jobs allow agents to perform tasks on a schedule (e.g., daily reports, periodic checks, automated workflows).

**Key Properties**:

- `cron_id`: Unique identifier
- Schedule expression (cron format)
- Associated assistant and thread
- Payload for execution

**Management**:

```python
# Create cron job
cron = await client.crons.create(
    assistant_id="asst_123",
    thread_id="thread_456",
    schedule="0 9 * * *",  # Daily at 9 AM
    input={"task": "daily_report"}
)

# List cron jobs
crons = await client.crons.list()

# Delete cron job
await client.crons.delete(cron_id="cron_123")
```

---

### 8. **Interrupts (Human-in-the-Loop)**

**Role**: Enable human oversight and intervention in agent workflows.

**Description**: Interrupts pause execution to request human input, approval, or editing before proceeding. This is critical for:

- Sensitive operations requiring approval
- Tool call validation
- Data verification
- Editing agent-generated content

**Types**:

- **Static Interrupts**: Configured via `interrupt_before` / `interrupt_after` node settings
- **Dynamic Interrupts**: Triggered programmatically via `interrupt()` function

**Usage**:

```python
from langgraph.types import interrupt

# In a node function
def approval_node(state):
    value = interrupt("Please approve this action")
    # Execution pauses here until resumed
    return {"approved": value}

# Resume with Command
from langgraph.types import Command

result = agent.invoke(
    input,
    config={"configurable": {"resume": Command(resume="approved")}}
)
```

---

### 9. **LangGraph Server (Agent Server)**

**Role**: The actual API server that executes your agents and handles requests.

**Description**: LangGraph Server (also called Agent Server) is the runtime component that:

- Exposes your agents via REST APIs
- Manages the execution lifecycle
- Handles persistence and state
- Provides streaming capabilities
- Manages the task queue

**Key Features**:

- **30+ API Endpoints**: Threads, runs, assistants, cron jobs, store, etc.
- **Built-in Persistence**: Automatic state management with checkpointers
- **Task Queue**: Background job processing with concurrency control
- **Streaming Support**: Real-time updates via Server-Sent Events (SSE)
- **Memory Management**: Short-term (checkpointer) and long-term (store)
- **Authentication**: Pluggable auth handlers
- **Webhooks**: Event notifications for external systems

**Development vs Production**:

```bash
# Development (local, in-memory)
langgraph dev
# → Runs on http://localhost:2024
# → Hot reload enabled
# → In-memory persistence
# → LangGraph Studio available

# Production (containerized)
docker run -p 8000:8000 \
  -e POSTGRES_URI=postgresql://... \
  -e REDIS_URI=redis://... \
  my-agent:v1.0.0
# → Full persistence
# → Production-ready
# → Horizontally scalable
```

**API Examples**:

```python
from langgraph_sdk import get_client

client = get_client(url="http://localhost:2024")

# List all assistants
assistants = await client.assistants.search()

# Create a thread (conversation)
thread = await client.threads.create()

# Run the agent
async for chunk in client.runs.stream(
    thread_id=thread["thread_id"],
    assistant_id=assistant_id,
    input={"messages": [{"role": "user", "content": "Hello"}]}
):
    print(chunk)
```

---

### 10. **Control Plane**

**Role**: Management layer for creating and monitoring deployments.

**Description**: The Control Plane provides:

- Web UI for deployment management
- APIs for programmatic control
- Deployment lifecycle management
- Revision tracking
- Monitoring and observability

**Components**:

- Control Plane UI
- Control Plane APIs
- Deployment management
- Revision control

**Access**:

- Cloud US: `https://api.host.langchain.com`
- Cloud EU: `https://eu.api.host.langchain.com`
- Self-hosted: `http(s)://<host>/api-host`

---

### 11. **Data Plane**

**Role**: Runtime infrastructure for executing agents.

**Description**: The Data Plane consists of:

- **LangGraph Servers**: Actual server instances running agents
- **Listener Application**: Polls Control Plane for deployment updates
- **Infrastructure**: Databases (Postgres), caching (Redis), networking

**Key Responsibilities**:

- Execute agent runs
- Maintain state persistence
- Handle streaming responses
- Manage compute resources
- Reconcile with Control Plane state

---

### 12. **Deployment & Revision**

**Role**: Versioned releases of agent applications.

**Description**:

- **Deployment**: A named instance of your agent in a specific environment
- **Revision**: A specific version of a deployment with its own Docker image and configuration

**Workflow**:

1. Build Docker image using LangGraph CLI
2. Create deployment in Control Plane
3. Deploy revision to Data Plane
4. Listener reconciles and starts LangGraph Server

---

## Entity Relationships

### Hierarchical Structure

```
Control Plane (Management)
    │
    ├── Deployments
    │       └── Revisions (versioned)
    │
    └── Listeners (Data Plane connectors)
            │
            └── Data Plane (Runtime)
                    ├── LangGraph Servers (Agent Servers)
                    │       │
                    │       ├── API Layer (30+ endpoints)
                    │       ├── Task Queue (async execution)
                    │       │
                    │       ├── Graphs (agent logic)
                    │       │     └── Assistants (configured instances)
                    │       │           ├── Threads (conversations)
                    │       │           │     ├── Runs (executions)
                    │       │           │     │     └── Interrupts
                    │       │           │     └── Cron Jobs
                    │       │           └── Checkpointer (per-thread state)
                    │       │
                    │       └── Store (cross-thread memory)
                    │
                    └── Infrastructure
                            ├── Postgres (persistence)
                            └── Redis (caching)
```

### Relationships Description

1. **Graph → Assistant**: One-to-Many (one graph can have multiple assistants with different configs)
2. **Assistant → Thread**: One-to-Many (one assistant handles multiple conversations)
3. **Thread → Run**: One-to-Many (multiple executions per thread)
4. **Thread → Checkpoint**: One-to-Many (state saved at each step)
5. **Thread → Cron Job**: One-to-Many (scheduled tasks for a thread)
6. **Run → Interrupt**: One-to-Many (multiple interrupts possible in one run)
7. **Control Plane → Data Plane**: One-to-Many (one control plane manages multiple data planes)
8. **Deployment → Revision**: One-to-Many (versioned deployments)

---

## Webhooks Integration

### Overview

Webhooks allow external systems to receive notifications when agent runs complete or specific events occur. This enables asynchronous integration patterns where your system can react to agent execution results without continuous polling.

### How Webhooks Work

1. **Registration**: Include a webhook URL when creating/streaming a run
2. **Execution**: Agent processes the request
3. **Notification**: LangGraph Server sends HTTP POST to your webhook URL with results
4. **Processing**: Your external system receives and processes the event

### Simple Example

#### Step 1: Set Up Webhook Endpoint

Create an endpoint in your application to receive webhook notifications:

```python
from flask import Flask, request, jsonify

app = Flask(__name__)

@app.route('/webhook/agent-completion', methods=['POST'])
def handle_agent_completion():
    """Receives webhook notifications from LangGraph Server"""
    data = request.json

    # Extract key information
    thread_id = data.get('thread_id')
    run_id = data.get('run_id')
    status = data.get('status')
    output = data.get('output')

    print(f"Run {run_id} completed with status: {status}")
    print(f"Output: {output}")

    # Process the results in your system
    # - Update database records
    # - Trigger downstream workflows
    # - Send notifications to users
    # - Log to monitoring systems

    if status == "success":
        # Handle successful completion
        process_agent_results(thread_id, output)
    elif status == "error":
        # Handle errors
        handle_agent_error(thread_id, data.get('error'))

    return jsonify({"received": True}), 200

def process_agent_results(thread_id, output):
    """Process successful agent results"""
    # Your business logic here
    # e.g., update order status, send email, trigger next step
    pass

def handle_agent_error(thread_id, error):
    """Handle agent execution errors"""
    # Your error handling logic
    pass

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
```

#### Step 2: Trigger Agent Run with Webhook

```python
from langgraph_sdk import get_client

client = get_client(url="http://localhost:2024")

# Stream a run with webhook notification
input_data = {
    "messages": [
        {"role": "user", "content": "Process order #12345"}
    ]
}

# The webhook will be called when streaming completes
async for chunk in client.runs.stream(
    thread_id=thread_id,
    assistant_id=assistant_id,
    input=input_data,
    stream_mode="events",
    webhook="https://my-server.app/webhook/agent-completion"
):
    # Process streaming chunks in real-time
    pass

# After streaming completes, webhook receives final notification
```

#### Step 3: Webhook Payload Example

```json
{
  "run_id": "run-f5735b86-b80d-4c71-8dc3-4782b5a9c7c8",
  "thread_id": "thread-abc123",
  "assistant_id": "asst-def456",
  "status": "success",
  "created_at": "2024-01-15T10:30:00Z",
  "completed_at": "2024-01-15T10:30:45Z",
  "output": {
    "messages": [
      {
        "role": "assistant",
        "content": "Order #12345 has been processed successfully.",
        "type": "ai"
      }
    ]
  },
  "metadata": {
    "model_name": "gpt-4",
    "tokens_used": 150
  }
}
```

### Use Cases

1. **Asynchronous Workflows**: Trigger long-running agents and receive notifications when complete
2. **Integration Pipelines**: Chain agent execution with other systems (CRM, ERP, databases)
3. **Notification Systems**: Alert users when their request is processed
4. **Monitoring & Analytics**: Collect execution metrics and performance data
5. **Error Handling**: Implement retry logic or fallback mechanisms

### Best Practices

- **Idempotency**: Design webhook handlers to be idempotent (safe to retry)
- **Authentication**: Verify webhook requests (use shared secrets, signatures)
- **Async Processing**: Handle webhooks quickly; use background jobs for heavy processing
- **Error Handling**: Return appropriate HTTP status codes (200/201 for success)
- **Logging**: Log all webhook events for debugging and audit trails

---

## Architecture Diagrams

### System Architecture Overview

```mermaid
graph TB
    subgraph "Control Plane (Management)"
        UI[Control Plane UI]
        API[Control Plane APIs]
        DB_CP[(Control Plane DB)]

        UI --> API
        API --> DB_CP
    end

    subgraph "Data Plane (Runtime)"
        Listener[Listener Application]

        subgraph "LangGraph Server 1"
            Server1[API Server]
            Graph1[Graph Executor]
            CP1[Checkpointer]
            Store1[Store]
        end

        subgraph "LangGraph Server 2"
            Server2[API Server]
            Graph2[Graph Executor]
            CP2[Checkpointer]
            Store2[Store]
        end

        PG[(PostgreSQL)]
        Redis[(Redis Cache)]

        Listener -->|Poll for updates| API
        Listener -->|Deploy/Update| Server1
        Listener -->|Deploy/Update| Server2

        Server1 --> PG
        Server2 --> PG
        Server1 --> Redis
        Server2 --> Redis

        CP1 --> PG
        CP2 --> PG
    end

    Client[Client Application] -->|API Requests| Server1
    Client -->|API Requests| Server2

    External[External System] -->|Webhooks| Client
    Server1 -.->|Webhook Callback| External
    Server2 -.->|Webhook Callback| External
```

### Entity Relationship Diagram

```mermaid
erDiagram
    GRAPH ||--o{ ASSISTANT : "instantiates"
    ASSISTANT ||--o{ THREAD : "manages"
    ASSISTANT ||--o{ CRON_JOB : "schedules"
    THREAD ||--o{ RUN : "executes"
    THREAD ||--o{ CHECKPOINT : "persists"
    RUN ||--o{ INTERRUPT : "contains"
    THREAD }o--|| STORE : "accesses"

    DEPLOYMENT ||--o{ REVISION : "versions"
    REVISION ||--|| GRAPH : "deploys"
    CONTROL_PLANE ||--o{ DEPLOYMENT : "manages"
    CONTROL_PLANE ||--o{ LISTENER : "coordinates"
    LISTENER ||--o{ DATA_PLANE : "provisions"
    DATA_PLANE ||--o{ LANGGRAPH_SERVER : "runs"
    LANGGRAPH_SERVER ||--o{ GRAPH : "hosts"

    GRAPH {
        string graph_id PK
        string definition
        json state_schema
        json nodes
        json edges
    }

    ASSISTANT {
        string assistant_id PK
        string graph_id FK
        json config
        json metadata
        datetime created_at
    }

    THREAD {
        string thread_id PK
        json metadata
        datetime created_at
    }

    RUN {
        string run_id PK
        string thread_id FK
        string assistant_id FK
        string status
        json input
        json output
        datetime created_at
    }

    CHECKPOINT {
        string checkpoint_id PK
        string thread_id FK
        json state
        int step
        datetime created_at
    }

    INTERRUPT {
        string interrupt_id PK
        string run_id FK
        string node_name
        json payload
        string status
    }

    CRON_JOB {
        string cron_id PK
        string assistant_id FK
        string thread_id FK
        string schedule
        json input
    }

    STORE {
        string namespace
        string key
        json value
    }
```

### Agent Execution Flow

```mermaid
sequenceDiagram
    participant Client
    participant API as LangGraph Server API
    participant Executor as Graph Executor
    participant CP as Checkpointer
    participant Tools
    participant Webhook as External System

    Client->>API: POST /threads/{thread_id}/runs/stream
    Note over Client,API: Include webhook URL

    API->>Executor: Start Run
    Executor->>CP: Load State (Checkpoint)
    CP-->>Executor: Previous State

    loop Graph Execution
        Executor->>Executor: Execute Node
        Executor->>CP: Save Checkpoint
        Executor->>API: Stream Event
        API-->>Client: SSE Event

        alt Tool Call Required
            Executor->>Tools: Invoke Tool
            Tools-->>Executor: Tool Result
        end

        alt Interrupt Triggered
            Executor->>CP: Save Interrupt State
            Executor->>API: Interrupt Event
            API-->>Client: Interrupt Notification
            Note over Executor: Pause Execution
            Client->>API: Resume with Input
            API->>Executor: Continue
        end
    end

    Executor->>CP: Save Final State
    Executor->>API: Completion Event
    API-->>Client: Final SSE Event
    API->>Webhook: POST Completion Data
    Webhook-->>API: 200 OK
```

### Human-in-the-Loop Flow

```mermaid
stateDiagram-v2
    [*] --> Running: Start Run

    Running --> Executing: Process Node
    Executing --> CheckingInterrupt: After Node

    CheckingInterrupt --> ContinueExecution: No Interrupt
    CheckingInterrupt --> Interrupted: Interrupt Found

    Interrupted --> WaitingHuman: Request Input
    WaitingHuman --> Resumed: Human Provides Input

    Resumed --> Executing: Continue with Input

    ContinueExecution --> CheckComplete: Check Status
    CheckComplete --> Executing: More Nodes
    CheckComplete --> Completed: All Done

    Completed --> [*]

    note right of Interrupted
        Checkpoint saved
        State persisted
        Can resume later
    end note

    note right of WaitingHuman
        User reviews data
        Provides approval
        Or edits content
    end note
```

### Deployment Architecture (Kubernetes)

```mermaid
graph TB
    subgraph "Kubernetes Cluster"
        subgraph "Control Plane Namespace"
            CP_Deploy[Control Plane Deployment]
            CP_Service[Control Plane Service]
            CP_Ingress[Ingress]

            CP_Deploy --> CP_Service
            CP_Service --> CP_Ingress
        end

        subgraph "Data Plane Namespace 1"
            Listener1[Listener Deployment]
            Operator1[Operator Deployment]

            subgraph "LangGraph Server Pods"
                LG_Pod1[LangGraph Server Pod 1]
                LG_Pod2[LangGraph Server Pod 2]
                LG_Pod3[LangGraph Server Pod 3]
            end

            Redis_StatefulSet[Redis StatefulSet]

            Listener1 -->|Reconciles| LG_Pod1
            Listener1 -->|Reconciles| LG_Pod2
            Listener1 -->|Reconciles| LG_Pod3
            Operator1 -->|Manages| Redis_StatefulSet
        end

        subgraph "Data Plane Namespace 2"
            Listener2[Listener Deployment]
            Operator2[Operator Deployment]

            subgraph "LangGraph Server Pods 2"
                LG_Pod4[LangGraph Server Pod 4]
                LG_Pod5[LangGraph Server Pod 5]
            end

            Redis_StatefulSet2[Redis StatefulSet]
        end

        subgraph "Shared Services"
            Postgres_StatefulSet[(PostgreSQL StatefulSet)]
            PVC1[PVC - Control Plane]
            PVC2[PVC - Postgres Data]
            PVC3[PVC - Redis Data]
        end

        Listener1 -.->|Poll Updates| CP_Service
        Listener2 -.->|Poll Updates| CP_Service

        LG_Pod1 --> Postgres_StatefulSet
        LG_Pod2 --> Postgres_StatefulSet
        LG_Pod3 --> Postgres_StatefulSet
        LG_Pod4 --> Postgres_StatefulSet
        LG_Pod5 --> Postgres_StatefulSet

        LG_Pod1 --> Redis_StatefulSet
        LG_Pod2 --> Redis_StatefulSet
        LG_Pod3 --> Redis_StatefulSet

        CP_Deploy --> PVC1
        Postgres_StatefulSet --> PVC2
        Redis_StatefulSet --> PVC3
    end

    Internet((Internet)) --> CP_Ingress
    Internet --> LG_Pod1
    Internet --> LG_Pod2
```

---

## Self-Hosting on Kubernetes

### Deployment Options

LangGraph Platform offers three deployment models:

1. **Cloud (Managed)**: Fully managed by LangChain
2. **Hybrid**: Data plane in your cloud, control plane managed by LangChain
3. **Self-Hosted**: Full control of both control plane and data plane

### Self-Hosted Deployment Plan

#### Prerequisites

```bash
# Required tools
- Kubernetes cluster (1.19+)
- kubectl configured
- Helm 3.x
- Docker for building images
- LangGraph CLI

# Recommended cluster resources
- 3+ worker nodes
- 8 GB RAM per node minimum
- 50 GB storage
```

#### Step 1: Prepare Your Infrastructure

```bash
# 1. Create namespaces
kubectl create namespace langgraph-control-plane
kubectl create namespace langgraph-data-plane
kubectl create namespace langgraph-shared-services

# 2. Set up persistent storage
kubectl apply -f - <<EOF
apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: langgraph-storage
provisioner: kubernetes.io/aws-ebs  # Change based on your cloud
parameters:
  type: gp3
  fsType: ext4
reclaimPolicy: Retain
volumeBindingMode: WaitForFirstConsumer
EOF
```

#### Step 2: Deploy Shared Services (PostgreSQL & Redis)

```bash
# Add Bitnami Helm repo for databases
helm repo add bitnami https://charts.bitnami.com/bitnami
helm repo update

# Deploy PostgreSQL
helm install postgres bitnami/postgresql \
  --namespace langgraph-shared-services \
  --set auth.username=langgraph \
  --set auth.password=<STRONG_PASSWORD> \
  --set auth.database=langgraph \
  --set primary.persistence.size=50Gi \
  --set primary.persistence.storageClass=langgraph-storage

# Deploy Redis
helm install redis bitnami/redis \
  --namespace langgraph-shared-services \
  --set auth.password=<REDIS_PASSWORD> \
  --set master.persistence.size=10Gi \
  --set master.persistence.storageClass=langgraph-storage
```

#### Step 3: Install KEDA (Event-Driven Autoscaling)

```bash
# Add KEDA Helm repo
helm repo add kedacore https://kedacore.github.io/charts
helm repo update

# Install KEDA
helm install keda kedacore/keda \
  --namespace keda \
  --create-namespace
```

#### Step 4: Prepare Your Agent Application

##### Directory Structure

```
my-agent/
├── langgraph.json          # Configuration file
├── .env                    # Environment variables
├── requirements.txt        # Python dependencies
├── package.json           # Or for JS projects
├── src/
│   ├── agent.py           # Your agent graph
│   ├── tools.py           # Custom tools
│   └── prompts.py         # Prompt templates
└── Dockerfile             # Generated by CLI
```

##### langgraph.json Configuration

```json
{
  "dependencies": [".", "langchain_openai", "langchain_community"],
  "graphs": {
    "customer_support_agent": "./src/agent.py:graph",
    "data_analysis_agent": "./src/analysis.py:graph"
  },
  "env": ".env",
  "dockerfile_lines": [
    "RUN apt-get update && apt-get install -y libpq-dev",
    "RUN pip install psycopg2-binary"
  ]
}
```

##### Sample Agent Definition

```python
# src/agent.py
from langgraph.graph import StateGraph, MessagesState
from langgraph.checkpoint.postgres import PostgresSaver
from langchain_openai import ChatOpenAI
from langchain.tools import tool

@tool
def get_customer_info(customer_id: str) -> dict:
    """Retrieve customer information from database"""
    # Your tool implementation
    return {"name": "John Doe", "tier": "Premium"}

def agent_node(state: MessagesState):
    """Main agent logic"""
    llm = ChatOpenAI(model="gpt-4")
    response = llm.invoke(state["messages"])
    return {"messages": [response]}

# Build the graph
graph = StateGraph(MessagesState)
graph.add_node("agent", agent_node)
graph.set_entry_point("agent")
graph.set_finish_point("agent")

# Compile with checkpointer
from os import environ
checkpointer = PostgresSaver.from_conn_string(
    environ["POSTGRES_URI"]
)
graph = graph.compile(checkpointer=checkpointer)
```

#### Step 5: Build Docker Image

```bash
# Install LangGraph CLI
pip install langgraph-cli

# Generate Dockerfile
langgraph dockerfile -c langgraph.json Dockerfile

# Build image
docker build -t my-registry.com/my-agent:v1.0.0 .

# Push to registry
docker push my-registry.com/my-agent:v1.0.0
```

#### Step 6: Deploy Control Plane (Full Platform Only)

```bash
# Add LangChain Helm repo
helm repo add langchain https://langchain-ai.github.io/helm/
helm repo update

# Create control plane values file
cat > control-plane-values.yaml <<EOF
global:
  postgresqlHost: postgres-postgresql.langgraph-shared-services.svc.cluster.local
  postgresqlPort: 5432
  postgresqlUser: langgraph
  postgresqlPassword: <POSTGRES_PASSWORD>
  postgresqlDatabase: langgraph

ingress:
  enabled: true
  host: langgraph.yourdomain.com
  tls:
    enabled: true
    secretName: langgraph-tls

auth:
  enabled: true
  # Configure your auth provider

resources:
  requests:
    cpu: 500m
    memory: 1Gi
  limits:
    cpu: 2000m
    memory: 4Gi
EOF

# Install control plane
helm install langgraph-control-plane langchain/langgraph-control-plane \
  --namespace langgraph-control-plane \
  --values control-plane-values.yaml \
  --wait --debug
```

#### Step 7: Deploy Data Plane

```bash
# Create data plane values file
cat > data-plane-values.yaml <<EOF
listener:
  replicas: 2
  pollInterval: 30s

  controlPlane:
    url: http://langgraph-control-plane.langgraph-control-plane.svc.cluster.local
    # Or for standalone: not applicable

operator:
  enabled: true

redis:
  enabled: true
  host: redis-master.langgraph-shared-services.svc.cluster.local
  port: 6379
  password: <REDIS_PASSWORD>

postgresql:
  host: postgres-postgresql.langgraph-shared-services.svc.cluster.local
  port: 5432
  user: langgraph
  password: <POSTGRES_PASSWORD>
  database: langgraph

deployments:
  - name: customer-support
    image: my-registry.com/my-agent:v1.0.0
    replicas: 3
    resources:
      requests:
        cpu: 1000m
        memory: 2Gi
      limits:
        cpu: 4000m
        memory: 8Gi
    env:
      - name: OPENAI_API_KEY
        valueFrom:
          secretKeyRef:
            name: api-keys
            key: openai
      - name: POSTGRES_URI
        value: postgresql://langgraph:<PASSWORD>@postgres-postgresql.langgraph-shared-services.svc.cluster.local:5432/langgraph

    autoscaling:
      enabled: true
      minReplicas: 2
      maxReplicas: 10
      targetCPUUtilizationPercentage: 70

ingress:
  enabled: true
  host: agent.yourdomain.com
  tls:
    enabled: true
EOF

# Install data plane
helm install langgraph-data-plane langchain/langgraph-dataplane \
  --namespace langgraph-data-plane \
  --values data-plane-values.yaml \
  --wait --debug
```

#### Step 8: Configure Secrets

```bash
# Create API keys secret
kubectl create secret generic api-keys \
  --namespace langgraph-data-plane \
  --from-literal=openai=<YOUR_OPENAI_KEY> \
  --from-literal=anthropic=<YOUR_ANTHROPIC_KEY>

# Create TLS certificates (using cert-manager)
kubectl apply -f - <<EOF
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: langgraph-tls
  namespace: langgraph-data-plane
spec:
  secretName: langgraph-tls
  issuerRef:
    name: letsencrypt-prod
    kind: ClusterIssuer
  dnsNames:
    - agent.yourdomain.com
EOF
```

#### Step 9: Verify Deployment

```bash
# Check control plane
kubectl get pods -n langgraph-control-plane
kubectl logs -n langgraph-control-plane deployment/langgraph-control-plane

# Check data plane
kubectl get pods -n langgraph-data-plane
kubectl logs -n langgraph-data-plane deployment/langgraph-dataplane-listener

# Check services
kubectl get svc -n langgraph-data-plane

# Check ingress
kubectl get ingress -n langgraph-data-plane

# Test connectivity
curl https://agent.yourdomain.com/health
```

#### Step 10: Configure Monitoring (Optional but Recommended)

```bash
# Install Prometheus & Grafana
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install prometheus prometheus-community/kube-prometheus-stack \
  --namespace monitoring \
  --create-namespace

# Install LangSmith Observability (optional)
cat > observability-values.yaml <<EOF
prometheus:
  enabled: true

grafana:
  enabled: true
  dashboards:
    - langgraph-performance
    - agent-metrics

exporters:
  redis: true
  postgresql: true
  nginx: true
EOF

helm install langsmith-observability langchain/langsmith-observability \
  --namespace monitoring \
  --values observability-values.yaml
```

### Standalone Server Deployment (Simplified)

For a simpler deployment without control plane:

```bash
# Create deployment YAML
cat > langgraph-standalone.yaml <<EOF
apiVersion: apps/v1
kind: Deployment
metadata:
  name: langgraph-server
  namespace: langgraph-data-plane
spec:
  replicas: 3
  selector:
    matchLabels:
      app: langgraph-server
  template:
    metadata:
      labels:
        app: langgraph-server
    spec:
      containers:
      - name: langgraph
        image: my-registry.com/my-agent:v1.0.0
        ports:
        - containerPort: 8000
        env:
        - name: POSTGRES_URI
          value: postgresql://langgraph:<PASSWORD>@postgres:5432/langgraph
        - name: REDIS_URI
          value: redis://:<PASSWORD>@redis:6379
        - name: OPENAI_API_KEY
          valueFrom:
            secretKeyRef:
              name: api-keys
              key: openai
        resources:
          requests:
            cpu: 1000m
            memory: 2Gi
          limits:
            cpu: 4000m
            memory: 8Gi
---
apiVersion: v1
kind: Service
metadata:
  name: langgraph-service
  namespace: langgraph-data-plane
spec:
  selector:
    app: langgraph-server
  ports:
  - port: 80
    targetPort: 8000
  type: LoadBalancer
EOF

kubectl apply -f langgraph-standalone.yaml
```

### Production Best Practices

1. **High Availability**
   - Run multiple replicas (min 3)
   - Use anti-affinity rules to spread across nodes
   - Configure pod disruption budgets

2. **Security**
   - Use network policies to isolate namespaces
   - Enable RBAC with least-privilege access
   - Store secrets in external secret managers (Vault, AWS Secrets Manager)
   - Enable mTLS between services

3. **Scalability**
   - Configure HPA (Horizontal Pod Autoscaling)
   - Use KEDA for event-driven scaling
   - Set appropriate resource requests/limits
   - Use node affinity for GPU workloads

4. **Monitoring**
   - Enable Prometheus metrics
   - Set up Grafana dashboards
   - Configure alerting rules
   - Integrate with LangSmith for LLM observability

5. **Backup & DR**
   - Regular PostgreSQL backups
   - Replicate to multiple regions
   - Test disaster recovery procedures
   - Document rollback procedures

6. **Cost Optimization**
   - Use spot/preemptible instances for non-critical workloads
   - Configure resource quotas
   - Implement pod priority classes
   - Monitor and optimize resource usage

### Troubleshooting

```bash
# Check pod status
kubectl get pods -n langgraph-data-plane -o wide

# View logs
kubectl logs -n langgraph-data-plane deployment/langgraph-server --tail=100 -f

# Describe problematic pod
kubectl describe pod -n langgraph-data-plane <POD_NAME>

# Check events
kubectl get events -n langgraph-data-plane --sort-by='.lastTimestamp'

# Test database connectivity
kubectl run -it --rm debug --image=postgres:15 --restart=Never -- \
  psql -h postgres-postgresql.langgraph-shared-services.svc.cluster.local -U langgraph

# Check Redis connectivity
kubectl run -it --rm debug --image=redis:7 --restart=Never -- \
  redis-cli -h redis-master.langgraph-shared-services.svc.cluster.local -a <PASSWORD>

# Port-forward for local testing
kubectl port-forward -n langgraph-data-plane svc/langgraph-service 8000:80
```

---

---

## Quick Start Guide

### For Local Development with Agent Server:

```bash
# 1. Install CLI
pip install -U "langgraph-cli[inmem]"

# 2. Create langgraph.json
cat > langgraph.json <<EOF
{
  "dependencies": ["."],
  "graphs": {
    "my_agent": "./agent.py:graph"
  },
  "env": ".env"
}
EOF

# 3. Start local Agent Server
langgraph dev

# Access:
# - API: http://localhost:2024
# - Studio: http://localhost:2024/studio
# - API Docs: http://localhost:2024/docs
```

### For Production Deployment:

```bash
# 1. Build container
langgraph dockerfile -c langgraph.json Dockerfile
docker build -t my-agent:v1.0.0 .

# 2. Deploy to Kubernetes (see full guide above)
# Or use LangGraph Cloud for fully managed deployment
```

---

## Conclusion

**LangGraph Server (Agent Server)** dramatically simplifies agent deployment by providing production-ready infrastructure out of the box. Instead of building custom APIs, state management, and scaling infrastructure, you can focus entirely on your agent's logic and deploy to production in minutes.

LangGraph Platform provides a comprehensive, production-ready infrastructure for deploying AI agents with:

- **Stateful Execution**: Persistent state management across conversations
- **Human-in-the-Loop**: Built-in support for human oversight and intervention
- **Scalability**: Horizontal scaling with Kubernetes
- **Flexibility**: Multiple deployment options (Cloud, Hybrid, Self-Hosted)
- **Integration**: Webhooks, APIs, and streaming support
- **Observability**: Monitoring, logging, and tracing capabilities

This guide covers the core entities, their relationships, webhook integration patterns, and a complete plan for self-hosting on Kubernetes. Follow the deployment steps carefully, adjust configurations for your specific needs, and leverage the monitoring and troubleshooting tools to maintain a healthy production system.

For more information, visit:

- Documentation: https://docs.langchain.com/langgraph-platform
- GitHub: https://github.com/langchain-ai/langgraph
- Community: https://github.com/langchain-ai/langgraph/discussions
