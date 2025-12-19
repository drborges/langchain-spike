# Nitro ↔ VCA Integration Architecture

## Executive Summary

This document outlines the integration architecture between **Nitro** (Rails SMS system) and **VCA** (Agent Confirmation Agent - LangChain) for processing customer appointment confirmation/cancellation requests via SMS.

**Core Mapping**: `ContactCenter::Conversation` (Nitro) ↔ `Thread` (LangGraph)

---

## Table of Contents

1. [System Overview](#system-overview)
2. [Architecture Design](#architecture-design)
3. [Component Specifications](#component-specifications)
4. [Implementation Guide](#implementation-guide)
5. [Deployment Configuration](#deployment-configuration)
6. [Error Handling & Resilience](#error-handling--resilience)
7. [Monitoring & Observability](#monitoring--observability)

---

## System Overview

### Systems Involved

| System | Technology | Role | Source of Truth |
|--------|-----------|------|----------------|
| **Nitro** | Rails | SMS gateway, conversation management | Customer data, appointments, SMS logs |
| **VCA** | LangChain/LangGraph | AI agent for intent detection & processing | Agent state, decision logic |
| **LangGraph Server** | LangGraph Platform | Agent runtime & API | Thread state, checkpoints |

### Message Flow

```
Customer → SMS Gateway → Nitro → VCA (LangGraph) → Nitro → SMS Gateway → Customer
```

---

## Architecture Design

### High-Level Architecture

```mermaid
graph TB
    subgraph "External"
        Customer[Customer Phone]
        SMS_Provider[SMS Provider<br/>Twilio/etc]
    end
    
    subgraph "Kubernetes Cluster"
        subgraph "Nitro Rails App"
            SMS_Controller[SMS Webhook Controller]
            Conversation_Model[ContactCenter::Conversation]
            VCA_Client[VCA HTTP Client]
            Webhook_Handler[VCA Webhook Handler]
            SMS_Sender[SMS Sender Service]
        end
        
        subgraph "LangGraph Server (VCA)"
            API[LangGraph API Server]
            Agent[VCA Agent]
            Checkpointer[(PostgreSQL<br/>Checkpointer)]
            Tools[Agent Tools]
        end
        
        subgraph "Shared Services"
            Nitro_DB[(Nitro PostgreSQL)]
            VCA_DB[(VCA PostgreSQL)]
            Redis[(Redis Cache)]
        end
    end
    
    Customer -->|1. SMS| SMS_Provider
    SMS_Provider -->|2. Webhook| SMS_Controller
    SMS_Controller -->|3. Save| Conversation_Model
    Conversation_Model --> Nitro_DB
    
    SMS_Controller -->|4. HTTP POST| API
    API -->|5. Execute| Agent
    Agent -->|6. Use| Tools
    Agent -->|7. Save State| Checkpointer
    Checkpointer --> VCA_DB
    
    API -.->|8. Webhook Callback| Webhook_Handler
    Webhook_Handler -->|9. Update| Conversation_Model
    Webhook_Handler -->|10. Send| SMS_Sender
    SMS_Sender -->|11. SMS| SMS_Provider
    SMS_Provider -->|12. Deliver| Customer
    
    style Agent fill:#90EE90
    style Conversation_Model fill:#87CEEB
```

### Sequence Diagram

```mermaid
sequenceDiagram
    participant C as Customer
    participant SMS as SMS Provider
    participant N as Nitro Rails
    participant V as VCA LangGraph
    participant DB as Databases
    
    C->>SMS: Send SMS<br/>"Yes, confirm appointment"
    SMS->>N: POST /sms/inbound
    
    Note over N: 1. Receive SMS
    N->>DB: Find/Create Conversation
    N->>DB: Create Message record
    
    Note over N: 2. Prepare VCA Request
    N->>V: POST /threads/{conversation_id}/runs/stream
    Note over N,V: thread_id = conversation.uuid<br/>webhook = nitro.app/vca/webhook
    
    Note over V: 3. Process with Agent
    V->>DB: Load thread state (if exists)
    V->>V: Execute agent graph
    V->>V: Determine intent<br/>(confirm/cancel/clarify)
    V->>DB: Save checkpoint
    
    V-->>N: Stream events (optional)
    
    Note over V: 4. Complete & Callback
    V->>N: POST /vca/webhook
    Note over V,N: {status, output, thread_id}
    
    Note over N: 5. Process Response
    N->>DB: Update Conversation
    N->>DB: Create outbound Message
    N->>SMS: Send SMS response
    SMS->>C: Deliver SMS
```

---

## Component Specifications

### 1. Nitro Rails Components

#### 1.1 VCA HTTP Client Service

```ruby
# app/services/vca/client.rb
module VCA
  class Client
    include HTTParty
    base_uri ENV.fetch('VCA_BASE_URL', 'http://vca-langgraph-service.vca-namespace.svc.cluster.local')
    
    def initialize
      @headers = {
        'Content-Type' => 'application/json',
        'Authorization' => "Bearer #{ENV['VCA_API_KEY']}"
      }
    end
    
    # Send message to VCA and get response
    def process_message(conversation:, message:)
      thread_id = conversation.uuid
      
      payload = {
        input: {
          messages: [
            {
              role: 'user',
              content: message.body,
              additional_kwargs: {
                conversation_id: conversation.id,
                customer_phone: conversation.customer_phone,
                message_id: message.id,
                timestamp: message.created_at.iso8601
              }
            }
          ],
          metadata: conversation_metadata(conversation)
        },
        config: {
          configurable: {
            thread_id: thread_id
          }
        },
        webhook: webhook_url,
        stream_mode: ['values']
      }
      
      response = self.class.post(
        "/threads/#{thread_id}/runs/stream",
        headers: @headers,
        body: payload.to_json,
        timeout: 30
      )
      
      handle_response(response)
    end
    
    # Create or update thread with conversation history
    def sync_conversation_history(conversation)
      thread_id = conversation.uuid
      
      messages = conversation.messages.order(:created_at).map do |msg|
        {
          role: msg.sender == 'customer' ? 'user' : 'assistant',
          content: msg.body,
          additional_kwargs: {
            message_id: msg.id,
            timestamp: msg.created_at.iso8601
          }
        }
      end
      
      payload = {
        values: {
          messages: messages
        },
        metadata: conversation_metadata(conversation)
      }
      
      self.class.post(
        "/threads/#{thread_id}/state",
        headers: @headers,
        body: payload.to_json
      )
    end
    
    # Get current thread state from VCA
    def get_thread_state(conversation)
      thread_id = conversation.uuid
      
      response = self.class.get(
        "/threads/#{thread_id}/state",
        headers: @headers
      )
      
      handle_response(response)
    end
    
    private
    
    def conversation_metadata(conversation)
      {
        conversation_id: conversation.id,
        customer_phone: conversation.customer_phone,
        customer_name: conversation.customer_name,
        appointment_id: conversation.appointment_id,
        appointment_date: conversation.appointment&.scheduled_at&.iso8601,
        service_type: conversation.appointment&.service_type,
        created_at: conversation.created_at.iso8601
      }
    end
    
    def webhook_url
      Rails.application.routes.url_helpers.vca_webhook_url(
        host: ENV['NITRO_PUBLIC_URL'],
        protocol: 'https'
      )
    end
    
    def handle_response(response)
      case response.code
      when 200..299
        JSON.parse(response.body)
      when 400..499
        Rails.logger.error("VCA Client Error: #{response.code} - #{response.body}")
        raise ClientError, "VCA returned #{response.code}: #{response.body}"
      when 500..599
        Rails.logger.error("VCA Server Error: #{response.code} - #{response.body}")
        raise ServerError, "VCA server error: #{response.code}"
      else
        raise UnknownError, "Unexpected response: #{response.code}"
      end
    end
  end
  
  class ClientError < StandardError; end
  class ServerError < StandardError; end
  class UnknownError < StandardError; end
end
```

#### 1.2 SMS Inbound Controller

```ruby
# app/controllers/sms/inbound_controller.rb
module SMS
  class InboundController < ApplicationController
    skip_before_action :verify_authenticity_token
    
    def create
      # Verify Twilio signature (or your SMS provider)
      return head :forbidden unless valid_signature?
      
      # Parse SMS data
      phone_number = normalize_phone(params[:From])
      message_body = params[:Body]
      
      # Find or create conversation
      conversation = find_or_create_conversation(phone_number)
      
      # Save inbound message
      message = conversation.messages.create!(
        direction: 'inbound',
        sender: 'customer',
        body: message_body,
        external_id: params[:MessageSid],
        metadata: {
          from: params[:From],
          to: params[:To],
          sms_status: params[:SmsStatus]
        }
      )
      
      # Process with VCA asynchronously
      VCA::ProcessMessageJob.perform_later(conversation.id, message.id)
      
      # Return 200 to SMS provider immediately
      head :ok
    rescue => e
      Rails.logger.error("SMS Inbound Error: #{e.message}\n#{e.backtrace.join("\n")}")
      
      # Still return 200 to avoid SMS provider retries
      head :ok
    end
    
    private
    
    def find_or_create_conversation(phone_number)
      # Find active conversation or create new one
      conversation = ContactCenter::Conversation.active
        .find_by(customer_phone: phone_number)
      
      return conversation if conversation
      
      # Create new conversation with UUID for LangGraph thread_id
      ContactCenter::Conversation.create!(
        uuid: SecureRandom.uuid,
        customer_phone: phone_number,
        status: 'active',
        channel: 'sms',
        metadata: {
          initiated_at: Time.current
        }
      )
    end
    
    def normalize_phone(phone)
      # Remove +1, spaces, dashes, etc.
      phone.gsub(/[^\d]/, '')[-10..-1]
    end
    
    def valid_signature?
      # Implement your SMS provider's signature validation
      # For Twilio: https://www.twilio.com/docs/usage/security
      true # Placeholder
    end
  end
end
```

#### 1.3 VCA Webhook Handler

```ruby
# app/controllers/vca/webhook_controller.rb
module VCA
  class WebhookController < ApplicationController
    skip_before_action :verify_authenticity_token
    before_action :verify_vca_signature
    
    def create
      payload = JSON.parse(request.body.read)
      
      thread_id = payload['thread_id']
      run_id = payload['run_id']
      status = payload['status']
      output = payload['output']
      error = payload['error']
      
      # Find conversation by thread_id (UUID)
      conversation = ContactCenter::Conversation.find_by!(uuid: thread_id)
      
      case status
      when 'success'
        handle_success(conversation, output)
      when 'error'
        handle_error(conversation, error)
      when 'interrupted'
        handle_interrupt(conversation, output)
      else
        Rails.logger.warn("Unknown VCA status: #{status}")
      end
      
      render json: { received: true }, status: :ok
    rescue ActiveRecord::RecordNotFound => e
      Rails.logger.error("Conversation not found for thread_id: #{thread_id}")
      render json: { error: 'Conversation not found' }, status: :not_found
    rescue => e
      Rails.logger.error("VCA Webhook Error: #{e.message}\n#{e.backtrace.join("\n")}")
      render json: { error: 'Internal error' }, status: :internal_server_error
    end
    
    private
    
    def handle_success(conversation, output)
      messages = output['messages'] || []
      last_message = messages.last
      
      return unless last_message
      
      # Extract agent response
      response_text = last_message['content']
      intent = output.dig('metadata', 'intent') || 'unknown'
      confidence = output.dig('metadata', 'confidence')
      action = output.dig('metadata', 'action')
      
      # Save agent response
      conversation.messages.create!(
        direction: 'outbound',
        sender: 'system',
        body: response_text,
        metadata: {
          intent: intent,
          confidence: confidence,
          action: action,
          vca_response: output
        }
      )
      
      # Perform business logic based on intent
      case intent
      when 'confirm_appointment'
        conversation.appointment&.confirm!
        conversation.update!(status: 'resolved', resolved_at: Time.current)
      when 'cancel_appointment'
        conversation.appointment&.cancel!
        conversation.update!(status: 'resolved', resolved_at: Time.current)
      when 'reschedule_request'
        conversation.update!(status: 'pending_reschedule')
        # Notify scheduling team
        NotifySchedulingTeamJob.perform_later(conversation.id)
      when 'unclear', 'needs_clarification'
        conversation.update!(status: 'needs_clarification')
      end
      
      # Send SMS response to customer
      SMS::SendMessageJob.perform_later(
        conversation.id,
        response_text
      )
    end
    
    def handle_error(conversation, error)
      Rails.logger.error("VCA Agent Error for conversation #{conversation.id}: #{error}")
      
      # Log error in conversation
      conversation.messages.create!(
        direction: 'internal',
        sender: 'system',
        body: '[Error processing message]',
        metadata: {
          error: error,
          error_type: 'vca_agent_error'
        }
      )
      
      # Flag for human review
      conversation.update!(
        status: 'needs_human_review',
        metadata: conversation.metadata.merge(
          last_error: error,
          error_at: Time.current
        )
      )
      
      # Send fallback response
      fallback_message = "We're having trouble processing your message. A team member will reach out shortly."
      SMS::SendMessageJob.perform_later(conversation.id, fallback_message)
    end
    
    def handle_interrupt(conversation, output)
      # Agent needs human input (e.g., approval, clarification)
      interrupt_reason = output.dig('metadata', 'interrupt_reason')
      
      conversation.update!(
        status: 'interrupted',
        metadata: conversation.metadata.merge(
          interrupt_reason: interrupt_reason,
          interrupted_at: Time.current
        )
      )
      
      # Notify human agents
      NotifyHumanAgentsJob.perform_later(conversation.id)
    end
    
    def verify_vca_signature
      # Implement signature verification
      # Use shared secret or JWT
      signature = request.headers['X-VCA-Signature']
      expected = OpenSSL::HMAC.hexdigest(
        'SHA256',
        ENV['VCA_WEBHOOK_SECRET'],
        request.body.read
      )
      
      unless ActiveSupport::SecurityUtils.secure_compare(signature, expected)
        render json: { error: 'Invalid signature' }, status: :unauthorized
      end
    end
  end
end
```

#### 1.4 Background Jobs

```ruby
# app/jobs/vca/process_message_job.rb
module VCA
  class ProcessMessageJob < ApplicationJob
    queue_as :vca
    
    retry_on VCA::ServerError, wait: :exponentially_longer, attempts: 5
    discard_on VCA::ClientError
    
    def perform(conversation_id, message_id)
      conversation = ContactCenter::Conversation.find(conversation_id)
      message = conversation.messages.find(message_id)
      
      client = VCA::Client.new
      
      # On first message, sync conversation history if needed
      if conversation.messages.count == 1 && conversation.appointment.present?
        sync_appointment_context(client, conversation)
      end
      
      # Process message
      response = client.process_message(
        conversation: conversation,
        message: message
      )
      
      # Response will come via webhook
      Rails.logger.info("VCA processing initiated for conversation #{conversation.id}")
    rescue => e
      Rails.logger.error("VCA Process Job Error: #{e.message}")
      
      # Flag conversation for manual review
      conversation.update!(status: 'processing_error')
      raise
    end
    
    private
    
    def sync_appointment_context(client, conversation)
      # Add appointment context to thread metadata
      return unless conversation.appointment
      
      context_message = build_appointment_context(conversation.appointment)
      
      # Update thread state with context
      client.class.post(
        "/threads/#{conversation.uuid}/state",
        headers: client.send(:headers),
        body: {
          values: {
            messages: [
              {
                role: 'system',
                content: context_message
              }
            ]
          }
        }.to_json
      )
    end
    
    def build_appointment_context(appointment)
      <<~CONTEXT
        Appointment Details:
        - ID: #{appointment.id}
        - Customer: #{appointment.customer_name}
        - Date: #{appointment.scheduled_at.strftime('%A, %B %d, %Y at %I:%M %p')}
        - Service: #{appointment.service_type}
        - Location: #{appointment.location}
        - Technician: #{appointment.technician_name}
        - Status: #{appointment.status}
      CONTEXT
    end
  end
end

# app/jobs/sms/send_message_job.rb
module SMS
  class SendMessageJob < ApplicationJob
    queue_as :sms
    
    retry_on StandardError, wait: :exponentially_longer, attempts: 3
    
    def perform(conversation_id, message_body)
      conversation = ContactCenter::Conversation.find(conversation_id)
      
      # Send via SMS provider (Twilio, etc.)
      response = TwilioClient.send_sms(
        to: conversation.customer_phone,
        body: message_body
      )
      
      # Log sent message
      conversation.messages.create!(
        direction: 'outbound',
        sender: 'system',
        body: message_body,
        external_id: response.sid,
        sent_at: Time.current,
        metadata: {
          sms_sid: response.sid,
          status: response.status
        }
      )
    end
  end
end
```

#### 1.5 Database Schema Updates

```ruby
# db/migrate/20240115_add_uuid_to_conversations.rb
class AddUuidToConversations < ActiveRecord::Migration[7.0]
  def change
    add_column :contact_center_conversations, :uuid, :uuid, default: 'gen_random_uuid()', null: false
    add_index :contact_center_conversations, :uuid, unique: true
    
    add_column :contact_center_conversations, :status, :string, default: 'active'
    add_column :contact_center_conversations, :resolved_at, :datetime
    add_column :contact_center_conversations, :metadata, :jsonb, default: {}
    
    add_index :contact_center_conversations, :status
    add_index :contact_center_conversations, :metadata, using: :gin
  end
end

# db/migrate/20240115_enhance_messages.rb
class EnhanceMessages < ActiveRecord::Migration[7.0]
  def change
    add_column :contact_center_messages, :direction, :string # inbound, outbound, internal
    add_column :contact_center_messages, :external_id, :string # SMS provider ID
    add_column :contact_center_messages, :sent_at, :datetime
    add_column :contact_center_messages, :metadata, :jsonb, default: {}
    
    add_index :contact_center_messages, :direction
    add_index :contact_center_messages, :external_id
    add_index :contact_center_messages, :metadata, using: :gin
  end
end
```

#### 1.6 Routes

```ruby
# config/routes.rb
Rails.application.routes.draw do
  namespace :sms do
    post 'inbound', to: 'inbound#create'
  end
  
  namespace :vca do
    post 'webhook', to: 'webhook#create'
  end
end
```

---

### 2. VCA LangGraph Components

#### 2.1 Agent Graph Definition

```python
# vca/agent.py
from typing import Annotated, Literal, TypedDict
from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.prebuilt import ToolNode
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langchain_core.tools import tool
import os

# State schema
class VCAState(MessagesState):
    """State for VCA agent"""
    intent: str = None
    confidence: float = None
    appointment_id: str = None
    customer_phone: str = None
    action_taken: str = None
    metadata: dict = {}

# Tools
@tool
def confirm_appointment(appointment_id: str, customer_phone: str) -> dict:
    """
    Confirm an appointment for a customer.
    
    Args:
        appointment_id: The ID of the appointment to confirm
        customer_phone: Customer's phone number
    
    Returns:
        Confirmation status and details
    """
    # In production, this would call Nitro's API
    # For now, return success
    return {
        "success": True,
        "appointment_id": appointment_id,
        "status": "confirmed",
        "message": "Appointment confirmed successfully"
    }

@tool
def cancel_appointment(appointment_id: str, customer_phone: str, reason: str = None) -> dict:
    """
    Cancel an appointment for a customer.
    
    Args:
        appointment_id: The ID of the appointment to cancel
        customer_phone: Customer's phone number
        reason: Optional cancellation reason
    
    Returns:
        Cancellation status and details
    """
    return {
        "success": True,
        "appointment_id": appointment_id,
        "status": "cancelled",
        "reason": reason,
        "message": "Appointment cancelled successfully"
    }

@tool
def get_appointment_details(appointment_id: str) -> dict:
    """
    Get details about an appointment.
    
    Args:
        appointment_id: The appointment ID
    
    Returns:
        Appointment details
    """
    # Would call Nitro API in production
    return {
        "appointment_id": appointment_id,
        "date": "2024-01-20",
        "time": "10:00 AM",
        "service": "HVAC Maintenance",
        "technician": "John Smith",
        "status": "scheduled"
    }

tools = [confirm_appointment, cancel_appointment, get_appointment_details]

# LLM
llm = ChatOpenAI(model="gpt-4o", temperature=0)
llm_with_tools = llm.bind_tools(tools)

# System prompt
SYSTEM_PROMPT = """You are a helpful appointment confirmation assistant for a service company.

Your role is to:
1. Understand customer intent from SMS messages (confirm, cancel, reschedule, or unclear)
2. Extract relevant information (appointment ID, customer details)
3. Take appropriate action using available tools
4. Respond with clear, concise, friendly messages suitable for SMS (keep under 160 chars when possible)

Guidelines:
- Be polite and professional
- Confirm understanding before taking action
- If unclear, ask for clarification
- Always provide confirmation after actions
- Use tools to perform actions (confirm, cancel, get details)

Intent categories:
- "confirm": Customer wants to confirm appointment
- "cancel": Customer wants to cancel appointment  
- "reschedule": Customer wants to change date/time
- "inquiry": Customer asking questions
- "unclear": Cannot determine intent

When you determine intent with high confidence, use the appropriate tool to take action.
"""

# Agent nodes
def classify_intent(state: VCAState) -> VCAState:
    """Classify the customer's intent from their message"""
    messages = state["messages"]
    metadata = state.get("metadata", {})
    
    # Get the last user message
    user_messages = [m for m in messages if isinstance(m, HumanMessage)]
    if not user_messages:
        return {
            "intent": "unclear",
            "confidence": 0.0
        }
    
    last_message = user_messages[-1].content.lower()
    
    # Simple keyword-based classification (in production, use LLM)
    confidence = 0.0
    intent = "unclear"
    
    confirm_keywords = ["yes", "confirm", "ok", "correct", "sounds good", "perfect"]
    cancel_keywords = ["no", "cancel", "can't make it", "need to cancel"]
    reschedule_keywords = ["reschedule", "different time", "change date", "move appointment"]
    
    if any(kw in last_message for kw in confirm_keywords):
        intent = "confirm"
        confidence = 0.9
    elif any(kw in last_message for kw in cancel_keywords):
        intent = "cancel"
        confidence = 0.85
    elif any(kw in last_message for kw in reschedule_keywords):
        intent = "reschedule"
        confidence = 0.8
    
    return {
        "intent": intent,
        "confidence": confidence
    }

def agent_node(state: VCAState):
    """Main agent reasoning node"""
    messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
    
    # Add context from metadata
    metadata = state.get("metadata", {})
    if metadata.get("appointment_id"):
        context = f"\nCurrent conversation context:\n"
        context += f"- Appointment ID: {metadata.get('appointment_id')}\n"
        context += f"- Customer: {metadata.get('customer_name')}\n"
        context += f"- Scheduled: {metadata.get('appointment_date')}\n"
        context += f"- Service: {metadata.get('service_type')}\n"
        messages.insert(1, SystemMessage(content=context))
    
    response = llm_with_tools.invoke(messages)
    
    return {
        "messages": [response],
        "metadata": {
            **state.get("metadata", {}),
            "model": response.response_metadata.get("model_name"),
            "tokens": response.response_metadata.get("token_usage")
        }
    }

def should_continue(state: VCAState) -> Literal["tools", "end"]:
    """Determine if we should use tools or end"""
    messages = state["messages"]
    last_message = messages[-1]
    
    # If there are tool calls, route to tools
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    
    # Otherwise end
    return "end"

# Build the graph
workflow = StateGraph(VCAState)

# Add nodes
workflow.add_node("classify", classify_intent)
workflow.add_node("agent", agent_node)
workflow.add_node("tools", ToolNode(tools))

# Add edges
workflow.add_edge(START, "classify")
workflow.add_edge("classify", "agent")
workflow.add_conditional_edges(
    "agent",
    should_continue,
    {
        "tools": "tools",
        "end": END
    }
)
workflow.add_edge("tools", "agent")

# Compile with checkpointer
checkpointer = PostgresSaver.from_conn_string(
    os.environ["POSTGRES_URI"]
)

graph = workflow.compile(
    checkpointer=checkpointer,
    interrupt_before=[]  # Add nodes here if you want human-in-the-loop
)
```

#### 2.2 LangGraph Configuration

```json
{
  "dependencies": [
    ".",
    "langgraph",
    "langchain",
    "langchain-openai",
    "langchain-core",
    "psycopg2-binary"
  ],
  "graphs": {
    "vca": "./vca/agent.py:graph"
  },
  "env": ".env",
  "dockerfile_lines": [
    "RUN apt-get update && apt-get install -y libpq-dev",
    "RUN pip install --no-cache-dir psycopg2-binary"
  ]
}
```

#### 2.3 Environment Variables

```bash
# .env
OPENAI_API_KEY=sk-...
POSTGRES_URI=postgresql://vca:password@postgres-service.vca-namespace.svc.cluster.local:5432/vca
REDIS_URI=redis://:password@redis-service.vca-namespace.svc.cluster.local:6379/0

# Webhook configuration
NITRO_WEBHOOK_URL=https://nitro.yourdomain.com/vca/webhook
NITRO_WEBHOOK_SECRET=your-shared-secret-here

# API Authentication
VCA_API_KEY=your-api-key-for-nitro
```

---

## Deployment Configuration

### Kubernetes Resources

#### VCA LangGraph Deployment

```yaml
# k8s/vca-deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: vca-langgraph
  namespace: vca-namespace
spec:
  replicas: 3
  selector:
    matchLabels:
      app: vca-langgraph
  template:
    metadata:
      labels:
        app: vca-langgraph
    spec:
      containers:
      - name: langgraph
        image: your-registry.com/vca:v1.0.0
        ports:
        - containerPort: 8000
          name: http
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
        resources:
          requests:
            cpu: 500m
            memory: 1Gi
          limits:
            cpu: 2000m
            memory: 4Gi
        livenessProbe:
          httpGet:
            path: /health
            port: 8000
          initialDelaySeconds: 30
          periodSeconds: 10
        readinessProbe:
          httpGet:
            path: /health
            port: 8000
          initialDelaySeconds: 5
          periodSeconds: 5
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
  - port: 80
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

#### Secrets Configuration

```yaml
# k8s/secrets.yaml
apiVersion: v1
kind: Secret
metadata:
  name: vca-secrets
  namespace: vca-namespace
type: Opaque
stringData:
  openai-api-key: "sk-..."
  postgres-uri: "postgresql://vca:password@postgres:5432/vca"
  redis-uri: "redis://:password@redis:6379/0"
  webhook-secret: "your-shared-secret-here"
  vca-api-key: "your-api-key-for-nitro"
```

#### Horizontal Pod Autoscaler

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
```

---

## Error Handling & Resilience

### Strategy Overview

| Scenario | Handling Strategy |
|----------|------------------|
| VCA timeout | Exponential backoff retry (5 attempts) |
| VCA 5xx errors | Retry with backoff |
| VCA 4xx errors | Log and flag for review, no retry |
| Network failure | Retry, fallback to human agent |
| Webhook failure | Retry delivery, DLQ after 10 attempts |
| Message duplication | Idempotency via message_id tracking |

### Implementation

#### Nitro Side

```ruby
# app/services/vca/circuit_breaker.rb
module VCA
  class CircuitBreaker
    FAILURE_THRESHOLD = 5
    TIMEOUT_DURATION = 60 # seconds
    
    def initialize
      @failures = 0
      @last_failure_time = nil
      @state = :closed # :closed, :open, :half_open
    end
    
    def call(&block)
      if open?
        if should_attempt_reset?
          @state = :half_open
        else
          raise CircuitOpenError, "VCA service unavailable"
        end
      end
      
      result = block.call
      on_success
      result
    rescue => e
      on_failure
      raise
    end
    
    private
    
    def open?
      @state == :open
    end
    
    def should_attempt_reset?
      Time.current - @last_failure_time > TIMEOUT_DURATION
    end
    
    def on_success
      @failures = 0
      @state = :closed
    end
    
    def on_failure
      @failures += 1
      @last_failure_time = Time.current
      
      if @failures >= FAILURE_THRESHOLD
        @state = :open
      end
    end
  end
  
  class CircuitOpenError < StandardError; end
end
```

#### Idempotency

```ruby
# app/models/contact_center/message.rb
class ContactCenter::Message < ApplicationRecord
  before_create :check_duplicate
  
  private
  
  def check_duplicate
    if external_id.present? && 
       self.class.exists?(external_id: external_id, conversation_id: conversation_id)
      raise ActiveRecord::RecordNotUnique, "Duplicate message: #{external_id}"
    end
  end
end
```

### Dead Letter Queue

```ruby
# app/jobs/vca/dead_letter_handler_job.rb
module VCA
  class DeadLetterHandlerJob < ApplicationJob
    queue_as :dead_letter
    
    def perform(conversation_id, message_id, error_details)
      conversation = ContactCenter::Conversation.find(conversation_id)
      
      # Flag for manual intervention
      conversation.update!(
        status: 'failed_processing',
        metadata: conversation.metadata.merge(
          dead_letter: {
            message_id: message_id,
            error: error_details,
            failed_at: Time.current
          }
        )
      )
      
      # Notify ops team
      SlackNotifier.notify(
        channel: '#vca-alerts',
        text: "VCA processing failed after all retries",
        details: {
          conversation_id: conversation_id,
          customer: conversation.customer_phone,
          error: error_details
        }
      )
    end
  end
end
```

---

## Monitoring & Observability

### Metrics to Track

#### Application Metrics

```ruby
# config/initializers/prometheus.rb
require 'prometheus_exporter/middleware'

# Custom metrics
VCA_REQUEST_DURATION = PrometheusExporter::Metric::Histogram.new(
  "vca_request_duration_seconds",
  "VCA request duration"
)

VCA_REQUEST_TOTAL = PrometheusExporter::Metric::Counter.new(
  "vca_requests_total",
  "Total VCA requests"
)

VCA_REQUEST_ERRORS = PrometheusExporter::Metric::Counter.new(
  "vca_request_errors_total",
  "VCA request errors"
)

WEBHOOK_RECEIVED = PrometheusExporter::Metric::Counter.new(
  "vca_webhooks_received_total",
  "VCA webhooks received"
)
```

#### Instrumentation

```ruby
# app/services/vca/instrumented_client.rb
module VCA
  class InstrumentedClient < Client
    def process_message(conversation:, message:)
      start_time = Time.current
      VCA_REQUEST_TOTAL.increment
      
      begin
        result = super
        VCA_REQUEST_DURATION.observe(Time.current - start_time)
        result
      rescue => e
        VCA_REQUEST_ERRORS.increment(labels: { error_type: e.class.name })
        raise
      end
    end
  end
end
```

### Logging Strategy

```ruby
# config/initializers/lograge.rb
Rails.application.configure do
  config.lograge.enabled = true
  config.lograge.custom_options = lambda do |event|
    {
      timestamp: Time.current.iso8601,
      pid: Process.pid,
      request_id: event.payload[:request_id],
      user_agent: event.payload[:user_agent],
      conversation_id: event.payload[:conversation_id],
      vca_thread_id: event.payload[:vca_thread_id]
    }
  end
end
```

### Grafana Dashboard Queries

```promql
# Request rate
rate(vca_requests_total[5m])

# Error rate
rate(vca_request_errors_total[5m]) / rate(vca_requests_total[5m])

# P95 latency
histogram_quantile(0.95, rate(vca_request_duration_seconds_bucket[5m]))

# Webhook success rate
rate(vca_webhooks_received_total{status="success"}[5m])
```

---

## Data Flow Examples

### Example 1: Simple Confirmation

```
1. Customer SMS → Nitro
   "Yes, confirm my appointment"

2. Nitro → VCA
   POST /threads/550e8400-e29b-41d4-a716-446655440000/runs/stream
   {
     "input": {
       "messages": [{
         "role": "user",
         "content": "Yes, confirm my appointment"
       }]
     },
     "webhook": "https://nitro.app/vca/webhook"
   }

3. VCA Processing
   - Classify intent: "confirm" (confidence: 0.95)
   - Agent calls confirm_appointment tool
   - Generate response: "Great! Your appointment for Jan 20 at 10 AM is confirmed."

4. VCA → Nitro Webhook
   POST https://nitro.app/vca/webhook
   {
     "thread_id": "550e8400-e29b-41d4-a716-446655440000",
     "status": "success",
     "output": {
       "messages": [...],
       "metadata": {
         "intent": "confirm",
         "action": "confirmed",
         "confidence": 0.95
       }
     }
   }

5. Nitro → Customer SMS
   "Great! Your appointment for Jan 20 at 10 AM is confirmed."
```

### Example 2: Clarification Needed

```
1. Customer SMS: "Maybe"

2. Nitro → VCA (same as above)

3. VCA Processing
   - Classify intent: "unclear" (confidence: 0.3)
   - Agent generates clarification request

4. VCA → Nitro: "I want to make sure I understand. Are you confirming or canceling your appointment on Jan 20?"

5. Customer SMS: "Confirming"

6. Repeat cycle with new message
```

---

## Testing Strategy

### Unit Tests (Nitro)

```ruby
# spec/services/vca/client_spec.rb
RSpec.describe VCA::Client do
  let(:client) { described_class.new }
  let(:conversation) { create(:conversation) }
  let(:message) { create(:message, conversation: conversation) }
  
  describe '#process_message' do
    it 'sends message to VCA and returns response' do
      stub_request(:post, /threads/)
        .to_return(status: 200, body: {}.to_json)
      
      expect {
        client.process_message(conversation: conversation, message: message)
      }.not_to raise_error
    end
    
    it 'handles VCA errors gracefully' do
      stub_request(:post, /threads/)
        .to_return(status: 500)
      
      expect {
        client.process_message(conversation: conversation, message: message)
      }.to raise_error(VCA::ServerError)
    end
  end
end
```

### Integration Tests (VCA)

```python
# tests/test_vca_agent.py
import pytest
from langgraph_sdk import get_client

@pytest.fixture
def client():
    return get_client(url="http://localhost:2024")

async def test_confirm_intent(client):
    """Test confirmation intent detection"""
    thread = await client.threads.create()
    
    response = await client.runs.create(
        thread_id=thread["thread_id"],
        assistant_id="vca",
        input={
            "messages": [{
                "role": "user",
                "content": "Yes, confirm my appointment"
            }]
        }
    )
    
    # Wait for completion
    await client.runs.join(thread["thread_id"], response["run_id"])
    
    # Check state
    state = await client.threads.get_state(thread["thread_id"])
    assert state["values"]["intent"] == "confirm"
    assert state["values"]["confidence"] > 0.8
```

### End-to-End Tests

```ruby
# spec/integration/sms_to_vca_flow_spec.rb
RSpec.describe 'SMS to VCA Flow', type: :integration do
  it 'processes confirmation message end-to-end' do
    # Simulate SMS webhook
    post '/sms/inbound', params: {
      From: '+15555551234',
      Body: 'Yes, confirm',
      MessageSid: 'SM123'
    }
    
    expect(response).to have_http_status(:ok)
    
    # Check conversation created
    conversation = ContactCenter::Conversation.last
    expect(conversation.messages.count).to eq(1)
    
    # Wait for background job
    perform_enqueued_jobs
    
    # Check VCA was called
    expect(WebMock).to have_requested(:post, /threads/)
    
    # Simulate webhook callback
    post '/vca/webhook', params: {
      thread_id: conversation.uuid,
      status: 'success',
      output: {
        messages: [
          { content: 'Confirmed!' }
        ],
        metadata: { intent: 'confirm' }
      }
    }
    
    # Verify response sent
    conversation.reload
    expect(conversation.messages.outbound.count).to eq(1)
    expect(conversation.status).to eq('resolved')
  end
end
```

---

## Migration Plan

### Phase 1: Infrastructure Setup (Week 1)

- [ ] Deploy PostgreSQL for VCA
- [ ] Deploy Redis for VCA
- [ ] Set up Kubernetes namespaces
- [ ] Configure secrets and environment variables

### Phase 2: VCA Development (Week 2-3)

- [ ] Implement VCA agent graph
- [ ] Create tools for appointment operations
- [ ] Build LangGraph configuration
- [ ] Deploy VCA to staging
- [ ] Test agent logic independently

### Phase 3: Nitro Integration (Week 3-4)

- [ ] Add UUID to Conversations model
- [ ] Implement VCA client service
- [ ] Create webhook handler
- [ ] Build background jobs
- [ ] Add error handling and retries

### Phase 4: Testing (Week 4-5)

- [ ] Unit tests for all components
- [ ] Integration tests
- [ ] End-to-end tests
- [ ] Load testing
- [ ] Security testing

### Phase 5: Pilot Launch (Week 5-6)

- [ ] Deploy to production
- [ ] Enable for 10% of traffic
- [ ] Monitor metrics closely
- [ ] Collect feedback
- [ ] Fix issues

### Phase 6: Full Rollout (Week 6+)

- [ ] Gradually increase to 100%
- [ ] Monitor and optimize
- [ ] Add advanced features (interrupts, etc.)
- [ ] Document learnings

---

## Success Metrics

### KPIs to Track

| Metric | Target | Measurement |
|--------|--------|-------------|
| Response Time (p95) | < 3 seconds | From SMS receipt to VCA response |
| Intent Accuracy | > 90% | Correctly classified intents |
| Error Rate | < 1% | Failed VCA requests |
| Customer Satisfaction | > 4.5/5 | Post-interaction survey |
| Human Escalation Rate | < 5% | Conversations needing human intervention |
| Webhook Delivery Success | > 99% | Successfully delivered webhooks |

---

## Troubleshooting Guide

### Common Issues

#### Issue: VCA Not Responding

**Symptoms**: Timeouts, 5xx errors

**Debug Steps**:
```bash
# Check VCA pods
kubectl get pods -n vca-namespace

# Check logs
kubectl logs -n vca-namespace deployment/vca-langgraph --tail=100

# Check database connectivity
kubectl exec -it -n vca-namespace <pod-name> -- \
  psql $POSTGRES_URI -c "SELECT 1"
```

#### Issue: Duplicate Messages

**Symptoms**: Customer receives same response multiple times

**Debug Steps**:
```ruby
# Check for duplicate external_ids
ContactCenter::Message.group(:external_id).having('COUNT(*) > 1').count

# Add unique constraint if missing
# See migration in 1.5 Database Schema Updates
```

#### Issue: Webhook Not Received

**Symptoms**: No response sent to customer

**Debug Steps**:
```bash
# Check Nitro logs
tail -f log/production.log | grep webhook

# Test webhook endpoint
curl -X POST https://nitro.app/vca/webhook \
  -H "Content-Type: application/json" \
  -H "X-VCA-Signature: test" \
  -d '{"thread_id": "test", "status": "success"}'
```

---

## Security Considerations

### Authentication

- **Nitro → VCA**: Bearer token authentication
- **VCA → Nitro**: HMAC signature verification
- **Rotate secrets** every 90 days

### Data Protection

- **Encryption in transit**: TLS 1.3 for all HTTP traffic
- **Encryption at rest**: Enable for PostgreSQL and Redis
- **PII handling**: Minimize storage, comply with regulations

### Network Security

```yaml
# Network Policy example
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
    ports:
    - protocol: TCP
      port: 8000
  egress:
  - to:
    - namespaceSelector:
        matchLabels:
          name: vca-namespace
    ports:
    - protocol: TCP
      port: 5432  # PostgreSQL
    - protocol: TCP
      port: 6379  # Redis
  - to:
    - namespaceSelector: {}
    ports:
    - protocol: TCP
      port: 443  # OpenAI API
```

---

## Conclusion

This architecture leverages LangGraph Platform's built-in capabilities to create a robust, scalable integration between Nitro and VCA. Key benefits:

✅ **Minimal Infrastructure Code**: LangGraph Server handles API, persistence, and streaming
✅ **State Management**: Thread-based conversation tracking with automatic checkpointing
✅ **Scalability**: Kubernetes-native with horizontal scaling
✅ **Reliability**: Built-in retries, webhooks, and error handling
✅ **Observability**: Integration with monitoring tools
✅ **Flexibility**: Easy to extend with new intents and tools

The mapping of `ContactCenter::Conversation` to `Thread` provides clean separation of concerns while maintaining data consistency across both systems.

---

## Next Steps

1. Review and approve architecture
2. Set up infrastructure (Phase 1)
3. Begin VCA development (Phase 2)
4. Schedule integration kickoff meeting
5. Define detailed API contracts
6. Create runbook for operations team

For questions or clarifications, contact the platform team.
