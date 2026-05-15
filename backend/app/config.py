"""
Configuration management for the Clinical Workflow System.
Loads environment variables and provides typed settings across the application.

Supports both local models (LM Studio) and cloud models (OpenRouter) with automatic fallback.
Priority: Local models are used if configured, otherwise falls back to cloud.
"""

import os
import logging
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from typing import Optional, Literal

logger = logging.getLogger(__name__)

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

    # ============================================
    # LOCAL MODELS (LM Studio)
    # ============================================
    # High Reasoning (complex tasks, planning)
    local_high_reasoning_api_key: str = ""
    local_high_reasoning_base_url: str = "http://localhost:1234/v1"
    local_high_reasoning_model: str = "qwen2.5-14b-instruct"
    
    # Low Reasoning (fast routing, SQL generation)
    local_low_reasoning_api_key: str = ""
    local_low_reasoning_base_url: str = "http://localhost:1234/v1"
    local_low_reasoning_model: str = "qwen2.5-7b-instruct"
    
    # Config Model (configuration wizard)
    local_config_api_key: str = ""
    local_config_base_url: str = "http://localhost:1234/v1"
    local_config_model: str = "qwen2.5-14b-instruct"

    # ============================================
    # CLOUD MODELS (OpenRouter)
    # ============================================
    # OpenRouter API Keys
    high_reasoning_api_key: str = ""
    low_reasoning_api_key: str = ""
    config_api_key: str = ""
    
    # OpenRouter Configuration
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_high_reasoning_model: str = "deepseek/deepseek-r1"
    openrouter_low_reasoning_model: str = "google/gemini-2.0-flash-lite-001"
    openrouter_config_model: str = "deepseek/deepseek-r1"

    # ============================================
    # GROQ (Dedicated fast-path for SQL generation)
    # ============================================
    # llama-3.3-70b-versatile: ~1-3s SQL generation vs 15-40s for DeepSeek R1
    # Groq's LPU delivers ~300 tokens/sec — ideal for the query agent hot path.
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_sql_model: str = "llama-3.3-70b-versatile"

    # Groq Config (Setup Wizard tool-calling — isolated budget from SQL path)
    groq_config_api_key: str = ""
    groq_config_model: str = "llama-3.3-70b-versatile"
    groq_config_base_url: str = "https://api.groq.com/openai/v1"

    # ============================================
    # ACTIVE MODEL CONFIGURATION (Auto-selected)
    # ============================================
    # These are computed properties that return the active model config
    
    @property
    def use_groq_for_sql(self) -> bool:
        """Use Groq for SQL generation when a key is configured (fast path)."""
        return bool(self.groq_api_key)

    @property
    def use_local_high_reasoning(self) -> bool:
        """Check if local high reasoning model is configured."""
        return bool(self.local_high_reasoning_api_key)
    
    @property
    def use_local_low_reasoning(self) -> bool:
        """Check if local low reasoning model is configured."""
        return bool(self.local_low_reasoning_api_key)
    
    @property
    def use_local_config(self) -> bool:
        """Check if local config model is configured."""
        return bool(self.local_config_api_key)
    
    @property
    def active_high_reasoning_api_key(self) -> str:
        """Get active high reasoning API key (local or cloud)."""
        if self.use_local_high_reasoning:
            logger.info("Using LOCAL high reasoning model: %s", self.local_high_reasoning_model)
            return self.local_high_reasoning_api_key
        logger.info("Using CLOUD high reasoning model: %s", self.openrouter_high_reasoning_model)
        return self.high_reasoning_api_key
    
    @property
    def active_high_reasoning_base_url(self) -> str:
        """Get active high reasoning base URL (local or cloud)."""
        return self.local_high_reasoning_base_url if self.use_local_high_reasoning else self.openrouter_base_url
    
    @property
    def active_high_reasoning_model(self) -> str:
        """Get active high reasoning model name (local or cloud)."""
        return self.local_high_reasoning_model if self.use_local_high_reasoning else self.openrouter_high_reasoning_model
    
    @property
    def active_low_reasoning_api_key(self) -> str:
        """Get active low reasoning API key (local or cloud)."""
        if self.use_local_low_reasoning:
            logger.info("Using LOCAL low reasoning model: %s", self.local_low_reasoning_model)
            return self.local_low_reasoning_api_key
        logger.info("Using CLOUD low reasoning model: %s", self.openrouter_low_reasoning_model)
        return self.low_reasoning_api_key
    
    @property
    def active_low_reasoning_base_url(self) -> str:
        """Get active low reasoning base URL (local or cloud)."""
        return self.local_low_reasoning_base_url if self.use_local_low_reasoning else self.openrouter_base_url
    
    @property
    def active_low_reasoning_model(self) -> str:
        """Get active low reasoning model name (local or cloud)."""
        return self.local_low_reasoning_model if self.use_local_low_reasoning else self.openrouter_low_reasoning_model
    
    @property
    def active_config_api_key(self) -> str:
        """Get active config API key (local or cloud)."""
        if self.use_local_config:
            logger.info("Using LOCAL config model: %s", self.local_config_model)
            return self.local_config_api_key
        logger.info("Using CLOUD config model: %s", self.openrouter_config_model)
        return self.config_api_key
    
    @property
    def active_config_base_url(self) -> str:
        """Get active config base URL (local or cloud)."""
        return self.local_config_base_url if self.use_local_config else self.openrouter_base_url
    
    @property
    def active_config_model(self) -> str:
        """Get active config model name (local or cloud)."""
        return self.local_config_model if self.use_local_config else self.openrouter_config_model

    # ============================================
    # WIZARD MODEL (Groq tool-calling — Setup Wizard)
    # ============================================
    @property
    def use_groq_for_wizard(self) -> bool:
        """Use Groq for setup wizard when a dedicated key is configured."""
        return bool(self.groq_config_api_key)

    @property
    def active_wizard_api_key(self) -> str:
        """Groq key for wizard tool-calling. Falls back to OpenRouter config key."""
        if self.groq_config_api_key:
            logger.info("Using GROQ wizard model: %s", self.groq_config_model)
            return self.groq_config_api_key
        logger.info("Using CLOUD wizard model (fallback): %s", self.openrouter_config_model)
        return self.config_api_key

    @property
    def active_wizard_base_url(self) -> str:
        """Base URL for wizard LLM."""
        return self.groq_config_base_url if self.groq_config_api_key else self.openrouter_base_url

    @property
    def active_wizard_model(self) -> str:
        """Model name for wizard LLM."""
        return self.groq_config_model if self.groq_config_api_key else self.openrouter_config_model

    # Supabase
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_project_id: str = ""
    supabase_service_role_key: str = ""
    supabase_access_token: str = ""
    supabase_db_url: str = ""

    # MCP HTTP transport (Supabase Edge Function)
    # The Edge Function URL and shared secret for the clinical MCP server.
    # The secret is validated inside the Edge Function before executing any SQL.
    mcp_edge_function_url: str = ""
    mcp_secret: str = ""

    # Email Service (Gmail SMTP)
    gmail_address: str = ""           # e.g. hospital.system@gmail.com
    gmail_app_password: str = ""      # Gmail App Password (not regular password)
    frontend_url: str = "http://localhost:3000"

    # JWT Authentication
    jwt_secret_key: str = "change-this-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 480  # 8 hours — prevents mid-session 401s during development
    
    # Email Service (Gmail SMTP)
    gmail_address: str = ""
    gmail_app_password: str = ""
    frontend_url: str = "http://localhost:3000"
    backend_url: str = "http://localhost:8000"

    # LLM Settings
    max_tokens_routing: int = 150    # routing JSON only needs ~80 tokens
    max_tokens_reasoning: int = 400  # orchestration planning JSON needs ~200-300 tokens
    max_tokens_simple: int = 1024
    llm_timeout_seconds: int = 20  # 20s per call; 2 parallel + tiebreaker = 60s max → under 120s frontend limit
    complexity_threshold: float = 0.6

    class Config:
        env_file = ".env"
        case_sensitive = False


# Singleton settings instance
settings = Settings()


# Log active model configuration on startup
def log_model_configuration():
    """Log which models are being used (local vs cloud)."""
    logger.info("=" * 60)
    logger.info("MODEL CONFIGURATION")
    logger.info("=" * 60)
    logger.info("High Reasoning: %s (%s)", 
                settings.active_high_reasoning_model,
                "LOCAL" if settings.use_local_high_reasoning else "CLOUD")
    logger.info("  Base URL: %s", settings.active_high_reasoning_base_url)
    
    logger.info("Low Reasoning:  %s (%s)", 
                settings.active_low_reasoning_model,
                "LOCAL" if settings.use_local_low_reasoning else "CLOUD")
    logger.info("  Base URL: %s", settings.active_low_reasoning_base_url)
    
    logger.info("Config Model:   %s (%s)", 
                settings.active_config_model,
                "LOCAL" if settings.use_local_config else "CLOUD")
    logger.info("  Base URL: %s", settings.active_config_base_url)

    if settings.use_groq_for_sql:
        logger.info("SQL Generation: %s (GROQ — fast path ~1-3s)", settings.groq_sql_model)
        logger.info("  Base URL: %s", settings.groq_base_url)
    else:
        logger.info("SQL Generation: %s (OpenRouter — fallback)", settings.active_high_reasoning_model)
    logger.info("=" * 60)

