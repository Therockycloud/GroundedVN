"""Generation package exports."""

from groundedvn.generation.abstention import calibrate_threshold, decide_abstention
from groundedvn.generation.citations import materialize_draft
from groundedvn.generation.extractive import extractive_draft
from groundedvn.generation.fake import FakeGenerator
from groundedvn.generation.ollama import OllamaGenerator
from groundedvn.generation.prompts import PROMPT_VERSION

__all__ = [
    "PROMPT_VERSION",
    "FakeGenerator",
    "OllamaGenerator",
    "calibrate_threshold",
    "decide_abstention",
    "extractive_draft",
    "materialize_draft",
]
