# System Architecture Diagram

```mermaid
graph LR
    subgraph 1. Frontend
        UI[React UI]
    end

    subgraph 2. API & Routing
        Router[API Router]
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
    UI -->|1. Patient Input| Router
    Router --> Orch
    Orch -->|2. Validate| Emerg
    
    Emerg -->|3a. Safe| Agent
    
    %% Internal AI Loops (Simplified to single arrows for clean layout)
    Agent -->|Reads/Writes| Memory
    Agent -->|Calls| Tools
    Agent -->|Updates| State
    
    %% External Infrastructure Calls
    Tools -->|4. Queries| DB
    State -->|5. Persists| DB
    Agent -->|6. Prompts| LLM
    
    %% Return Flow
    LLM -->|7. Streams Tokens| Agent
    Emerg -->|3b. Critical Override| SSE
    Agent -->|8. Yields Chunks| Orch
    Orch --> SSE
    SSE -->|9. Live Update| UI
```
