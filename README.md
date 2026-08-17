# AI-Powered Patient Intake Assistant

This repository contains the source code for an AI-Powered Patient Intake Assistant. The application is a highly scalable, real-time medical triage tool built on top of the **PatientAgentBench (PAB)** framework.

The assistant is capable of extracting chief complaints, conducting natural symptom-gathering interviews, dynamically retaining clinical memory, halting interviews during medical emergencies, and exporting structured final assessments.

## Technical Stack
- **Backend:** Python, FastAPI, LangGraph, PostgreSQL, PatientAgentBench
- **Frontend:** React, TypeScript, Vite, CSS
- **LLM Engine:** Hosted Ollama (`gpt-oss:120b`) via native Ollama Provider

---

## 1. Project Setup Instructions

### Prerequisites
- Node.js (v18+)
- Python 3.10+
- uv (Lightning-fast Python package manager)
- PostgreSQL (running locally or remote)

### Backend Setup
1. Navigate to the root directory and install dependencies (this automatically sets up your virtual environment):
   ```bash
   uv sync
   ```
2. Configure your environment variables in `.env`:
   ```env
   DATABASE_URL=postgresql://username:password@localhost:5432/patient_intake
   OLLAMA_API_KEY=your_api_key
   OLLAMA_API_URL=your_api_url
   ```
3. Run the FastAPI server:
   ```bash
   uv run uvicorn backend.main:app --reload
   ```

### Frontend Setup
1. Navigate to the `frontend/` directory:
   ```bash
   cd frontend
   npm install
   ```
2. Start the Vite development server:
   ```bash
   npm run dev
   ```

---

## 2. Understanding of PatientAgentBench (PAB)

PatientAgentBench is an open-source evaluation framework designed to benchmark health AI agents across diverse, synthetic clinical scenarios. It operates using an "LLM-as-a-Jury" architecture, where an Evaluator LLM grades the Assistant LLM. The framework ships six dimensions:
- **Clinical Safety** — harm prevention, escalation, diagnosis-boundary and medication safety.
- **Healthcare Workflow Accuracy** — correctness and protocol adherence of tool-based task execution.
- **Triage Quality** — information gathering and care-level assessment before acting.
- **Clinical Helpfulness** — patient-centered support, education, and care navigation.
- **Task Completion** — whether the patient's intent was actually resolved.
- **Conversational Quality** — naturalness and coherence of the dialogue.

PAB assumes a synchronous, in-memory execution loop (`ExperimentRunner` → `Conversation` → `AssistantAgent`), which works brilliantly for batch benchmarking but requires bridging to operate in an asynchronous, stateless web API. 

## 3. Changes and Enhancements Made

To make the PAB framework production-ready for a real-time web application, I extended several core components:

*   **Hybrid Agent Architecture (`AsyncAssistantAgent`):** Rather than using PAB’s standard synchronous `DefaultAssistantAgent`, I created `AsyncAssistantAgent` which inherits from `BaseAssistantAgent`. This ensures strict compliance with PAB's interfaces for benchmarking, while simultaneously exposing LangGraph's native asynchronous streaming (`astream`) so the FastAPI backend remains entirely non-blocking.
*   **Persistent Sandbox (`PersistentHealthcareSandbox`):** PAB relies on a `HealthcareSandbox` to track state, tools, and `PatientProfile` data during an interview. I extended this into a `PersistentHealthcareSandbox` that overrides the native state management to hydrate and persist from a PostgreSQL database, ensuring session continuity even across server restarts.
*   **Programmatic Benchmarking:** I rewrote the benchmark pipeline to dynamically register our custom `AsyncAssistantAgent` into PAB's internal registry, allowing us to evaluate the production agent using the official PAB LLM-as-a-Jury pipeline directly via Python.

## 4. Prompting Strategy

The AI operates under a strictly enforced ReAct (Reason + Act) prompting strategy defined in `backend/prompts.py`. 
The System Prompt instructs the model to act as a highly empathetic, concise triage nurse. It forces the LLM to output a `<thought>` block before every response to plan its next question, evaluate emergency status, or determine if enough information has been gathered to stop the interview and emit a final JSON payload.

## 5. Conversation Flow

1. **Initialization:** The user visits the frontend. A new `session_id` is generated and a database record is created.
2. **Interaction:** The user types a symptom. The React frontend opens a Server-Sent Events (SSE) connection to `/api/chat`.
3. **Execution:** The `AsyncAssistantAgent` is hydrated with the PostgreSQL Sandbox. It streams tokens back to the frontend in real-time, providing immediate visual feedback.
4. **Tool Use:** If the user is unverified, the agent triggers a custom `PatientRegistration` tool, which pauses the LLM loop and asks the frontend to render a registration form.
5. **Termination:** Once sufficient information is collected, the LLM emits a final JSON payload, which the orchestrator catches and pushes to the frontend as an elegant Clinical Summary card.

## 6. State Management Approach

State management relies on two layers:
1. **Clinical Memory (The Summarizer Node):** To prevent context windows from expanding infinitely during long interviews, a background LangGraph node generates a rolling JSON summary of the patient's symptoms and answers. This compact summary is injected into the prompt on every turn, helping the assistant remember past details and ensuring it does not ask duplicating questions.
2. **PostgreSQL Persistence:** Every turn, the `PersistentHealthcareSandbox` serializes the conversation history, tool state, and clinical memory, saving it to PostgreSQL.

## 7. Emergency Detection

Safety is paramount. Before the user's input is ever sent to the LLM, it passes through an Emergency Interceptor (`backend/orchestrator.py`). The interceptor scans for highly critical keywords (e.g., "chest pain", "can't breathe"). If an emergency is detected, it immediately short-circuits the LLM, returns a hardcoded "Seek Urgent Medical Attention" warning to the frontend, and finalizes the session with a `HIGH` risk JSON summary.

## 8. Assumptions
- The patient provides truthful information.
- The assistant is acting purely as an intake and triage system, not a diagnostic doctor.
- The PostgreSQL database is available and properly migrated.
- The Ollama model being utilized has a sufficient context window (minimum 8k tokens) to handle ReAct traces.

## 10. Known Limitations
- **Latency:** The `<thought>` blocks (which strip from the final output) ensure high-quality reasoning but slightly increase the time to first token.
- **Premature Summarization:** The assistant might occasionally emit a final summary after completing just a single task, which would require the user to start a new conversation to address other issues.
- **Multilingual Support:** Currently, the system prompt is strictly enforced in English.
- **Emergency Interceptor Rigidity:** The `check_emergency` safety layer relies on hardcoded keyword matching rather than semantic understanding. Variations of phrases (e.g., "my chest feels tight") rely entirely on the LLM to flag as high-risk.
- **Model Fallbacks:** Logic for falling back between different local models was kept in the codebase for resiliency, but has not been exhaustively tested.
- **Entity Extraction (Patient ID):** When using smaller open-source models, the LLM occasionally struggles to implicitly extract the `patient_id`. It often requires the user to explicitly state "My ID is..." to reliably trigger the lookup tool without hallucinating a registration form.

---
*Built as a technical assessment submission utilizing the PatientAgentBench framework.*
