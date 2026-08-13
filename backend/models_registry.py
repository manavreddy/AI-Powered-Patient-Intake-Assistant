"""
Model Registry for Patient Intake Assessment

This registry contains models that have been verified to successfully 
respond via the Ollama/OpenAI API endpoint without 403 Forbidden errors.
"""

MODEL_REGISTRY = {
    "gpt-120b": "gpt-oss:120b",
    "gpt-20b": "gpt-oss:20b",
    "nemotron-ultra": "nemotron-3-ultra",
    "nemotron-nano": "nemotron-3-nano:30b",
    "minimax": "minimax-m3",
    "gemma": "gemma4:31b"
}

def get_model_name(key: str) -> str:
    """Retrieve the exact API model name from the registry key."""
    return MODEL_REGISTRY.get(key, "gpt-oss:120b")  # default fallback
