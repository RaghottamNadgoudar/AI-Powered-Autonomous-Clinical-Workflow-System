"""
Configuration management for the Clinical Workflow System.
Loads environment variables and provides typed settings across the application.
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from typing import Optional


# Load .env from project root
env_path = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(dotenv_path=env_path)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Application
    app_name: str = "Clinical Workflow System"
    app_version: str = "0.1.0"
    app_env: str = "development"
    app_debug: bool = True

    # OpenRouter API Keys
    high_reasoning_api_key: str = ""
    low_reasoning_api_key: str = ""
    config_api_key: str = ""           # Dedicated key for Config Agent (DeepSeek-R1)

    # OpenRouter Model Configuration
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    high_reasoning_model: str = "deepseek/deepseek-r1"
    config_model: str = "deepseek/deepseek-r1"  # Model for Config Agent (same tier, isolated key)
    low_reasoning_model: str = "google/gemini-2.0-flash-lite-001"

    # Supabase
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_project_id: str = ""
    supabase_service_role_key: str = ""  # Used by Supabase MCP server
    # Personal Access Token for Supabase MCP server (different from service_role key)
    # Get from: https://supabase.com/dashboard/account/tokens
    supabase_access_token: str = ""
    # Direct DB connection string — used by MCP server's execute_sql tool
    # Format: postgresql://postgres:[password]@db.[project-ref].supabase.co:5432/postgres
    supabase_db_url: str = ""

    # JWT Authentication
    jwt_secret_key: str = "change-this-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60

    # LLM Settings
    max_tokens_routing: int = 200
    max_tokens_reasoning: int = 4096
    max_tokens_simple: int = 1024
    # DeepSeek-R1 regularly takes 35–45 s on complex clinical queries.
    # Set well above that to avoid premature httpx cancellations.
    # Frontend axios timeout (api-client.ts) should be set higher still (90 s).
    llm_timeout_seconds: int = 75
    complexity_threshold: float = 0.6

    class Config:
        env_file = ".env"
        case_sensitive = False


# Singleton settings instance
settings = Settings()
