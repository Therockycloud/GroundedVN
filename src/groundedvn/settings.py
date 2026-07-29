"""Typed environment and config loading."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ChunkerSettings(BaseModel):
    version: str = "groundedvn-chunker-v1"
    words: int = 500
    overlap_words: int = 75


class LexicalSettings(BaseModel):
    analyzer_id: str = "groundedvn-bm25-v1"
    k1: float = 1.2
    b: float = 0.75
    stopwords: list[str] = Field(default_factory=list)
    tokenizer: str = "unicode_word_lower"


class EvaluationSettings(BaseModel):
    suite_id: str = "groundedvn-bilingual-v1-pilot"
    split: str = "dev"
    top_k: int = 10
    deny_test_split: bool = True
    score_only_approved: bool = True


class WorkspaceSettings(BaseModel):
    workspace_id: str = "wsp_01JGVN0BASE000000000000001"


class PathSettings(BaseModel):
    data_dir: Path = Path("data/local")
    sqlite_path: Path = Path("data/local/metadata.sqlite3")
    source_root: Path = Path("data/local/sources")
    index_root: Path = Path("data/local/indexes")


class BaselineConfig(BaseModel):
    pipeline_id: str = "R0"
    pipeline_version: str = "groundedvn-lexical-r0-v1"
    description: str = ""
    chunker: ChunkerSettings = Field(default_factory=ChunkerSettings)
    lexical: LexicalSettings = Field(default_factory=LexicalSettings)
    evaluation: EvaluationSettings = Field(default_factory=EvaluationSettings)
    workspace: WorkspaceSettings = Field(default_factory=WorkspaceSettings)
    paths: PathSettings = Field(default_factory=PathSettings)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GROUNDEDVN_", extra="ignore")

    config_path: Path = Path("configs/baseline.yaml")
    created_by: str = "local-operator"

    def load_baseline(self) -> BaselineConfig:
        if self.config_path.exists():
            raw: dict[str, Any] = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
            return BaselineConfig.model_validate(raw)
        return BaselineConfig()


def load_config(path: Path | str) -> BaselineConfig:
    settings = Settings(config_path=Path(path))
    return settings.load_baseline()
