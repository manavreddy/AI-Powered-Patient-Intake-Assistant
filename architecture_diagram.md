# System Architecture Diagram

```mermaid
graph LR
    subgraph 1. Frontend
        UI[React UI]
    end

    subgraph 2. API & Services
        Router[API Router]
        Services[Service Layer]
        Orch[Orchestrator]
        Emerg{Emergency Interceptor}
        SSE[SSE Streamer]
    end

    subgraph 3. Core AI Engine
        Agent[AsyncAssistantAgent]
        Memory[LangGraph Summarizer]
        State[Persistent Sandbox]
        Tools[Action Tools]
    end

    subgraph 4. Infrastructure
        DB[(PostgreSQL)]
        LLM((Ollama LLM))
    end

    %% Main Request Flow
    UI -->|1. HTTP / SSE| Router
    Router -->|2a. Business Logic| Services
    Router -->|2b. Chat Stream| Orch
    
    Services -->|Queries| DB
    
    Orch -->|3. Validate| Emerg
    Emerg -->|4a. Safe| Agent
    
    %% Internal AI Loops (Simplified to single arrows for clean layout)
    Agent -->|Reads/Writes| Memory
    Agent -->|Calls| Tools
    Agent -->|Updates| State
    
    %% External Infrastructure Calls
    Tools -->|5. Queries| DB
    State -->|6. Persists| DB
    Agent -->|7. Prompts| LLM
    
    %% Return Flow
    LLM -->|8. Streams Tokens| Agent
    Emerg -->|4b. Critical Override| SSE
    Agent -->|9. Yields Chunks| Orch
    Orch --> SSE
    SSE -->|10. Live Update| UI
```
