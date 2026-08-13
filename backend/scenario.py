import json
import random
from pathlib import Path


def load_random_scenario() -> dict:
    """
    Loads a random patient scenario from the PatientAgentBench dataset.
    Returns the full scenario dictionary.
    """
    # Assuming PatientAgentBench is in the root directory relative to the backend
    current_dir = Path(__file__).parent.absolute()
    project_root = current_dir.parent
    data_path = project_root / "PatientAgentBench" / "data" / "sample_benchmark.json"

    if not data_path.exists():
        raise FileNotFoundError(f"Could not find benchmark data at {data_path}")

    with open(data_path, 'r', encoding='utf-8') as f:
        scenarios = json.load(f)

    if not scenarios:
        raise ValueError("No scenarios found in the dataset.")

    return random.choice(scenarios)

def get_patient_profile_string(scenario: dict) -> str:
    """
    Extracts the patient profile and formats it as a JSON string for the agent's system prompt.
    """
    profile = scenario.get("patient_profile", {})
    return json.dumps(profile, indent=2)
