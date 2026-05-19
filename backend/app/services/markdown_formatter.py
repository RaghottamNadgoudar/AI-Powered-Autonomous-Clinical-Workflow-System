"""
Markdown Formatting Service

Uses Gemini Flash to convert plain text responses into beautiful, well-formatted markdown.
This service enhances the presentation of all assistant responses without changing their content.
"""

import logging
from typing import Optional
import openai
import httpx
from app.config import settings

logger = logging.getLogger(__name__)


class MarkdownFormatterService:
    """Service to format responses as beautiful markdown using Gemini Flash."""
    
    def __init__(self):
        self.client = None
        self._initialize_client()
    
    def _initialize_client(self):
        """Initialize Groq client for fast markdown formatting, with OpenRouter fallback."""
        try:
            http_client = httpx.Client(timeout=8.0)
            self.client = openai.OpenAI(
                api_key=settings.groq_api_key,
                base_url=settings.groq_base_url,
                http_client=http_client,
            )
        except Exception as e:
            logger.warning(f"[MarkdownFormatter] Failed to initialize Groq client: {e}")
            self.client = None

    def _get_fallback_client(self):
        """Return an OpenRouter client for use when Groq is rate-limited."""
        try:
            http_client = httpx.Client(timeout=15.0)
            return openai.OpenAI(
                api_key=settings.active_low_reasoning_api_key,
                base_url=settings.active_low_reasoning_base_url,
                http_client=http_client,
            ), settings.active_low_reasoning_model
        except Exception as e:
            logger.warning(f"[MarkdownFormatter] Failed to initialize fallback client: {e}")
            return None, None

    def format_as_markdown(
        self,
        content: str,
        query: Optional[str] = None,
        preserve_structure: bool = True
    ) -> str:
        """
        Convert plain text response to beautiful markdown.
        Tries Groq first; on 429 rate-limit, falls back to OpenRouter.

        Args:
            content: The response content to format
            query: Optional user query for context
            preserve_structure: If True, preserve structured data format (for DB results)

        Returns:
            Beautifully formatted markdown string
        """
        if not self.client:
            return content

        if self._is_already_formatted(content):
            return content

        if preserve_structure and content.startswith("Found ") and "[1]" in content:
            return self._enhance_structured_format(content)

        if len(content.strip()) < 20:
            return content

        prompt = self._build_formatting_prompt(content, query)

        # Try Groq first
        try:
            response = self.client.chat.completions.create(
                model=settings.groq_sql_model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=800,
                temperature=0.3,
            )
            formatted = response.choices[0].message.content.strip()
            if self._is_valid_markdown(formatted, content):
                return formatted
            return content
        except Exception as e:
            err_str = str(e)
            # On rate limit — try OpenRouter fallback instead of giving up
            if "429" in err_str or "rate_limit" in err_str.lower():
                logger.warning("[MarkdownFormatter] Groq rate-limited — falling back to OpenRouter")
                try:
                    fb_client, fb_model = self._get_fallback_client()
                    if fb_client and fb_model:
                        response = fb_client.chat.completions.create(
                            model=fb_model,
                            messages=[{"role": "user", "content": prompt}],
                            max_tokens=800,
                            temperature=0.3,
                        )
                        formatted = response.choices[0].message.content.strip()
                        if self._is_valid_markdown(formatted, content):
                            return formatted
                except Exception as fb_e:
                    logger.warning(f"[MarkdownFormatter] Fallback also failed: {fb_e}")
            else:
                logger.warning(f"[MarkdownFormatter] Formatting failed: {e}")
            return content
    
    def _build_formatting_prompt(self, content: str, query: Optional[str]) -> str:
        """Build the prompt for markdown formatting."""
        context = f'User asked: "{query}"\n\n' if query else ""
        
        return f"""{context}Convert the following response into beautiful, well-formatted markdown.

RULES:
1. Preserve ALL factual information exactly as given - do not add, remove, or modify any data
2. Use markdown formatting: headers (##, ###), **bold**, *italic*, `code`, lists, tables
3. Structure the content logically with clear sections
4. Use tables for structured data when appropriate
5. Add emoji sparingly for visual appeal (✅, 📊, 🏥, etc.)
6. Keep medical/technical terms exactly as written
7. If the content contains key-value pairs, format them as a clean table or list
8. Do not add explanations or commentary - only format what's given
9. Return ONLY the formatted markdown, no preamble or explanation

CONTENT TO FORMAT:
{content}

FORMATTED MARKDOWN:"""
    
    def _enhance_structured_format(self, content: str) -> str:
        """
        Enhance structured database results with better markdown formatting.
        Converts the [1] key: value format into a more readable markdown table.
        """
        try:
            lines = content.split("\n")
            if not lines:
                return content
            
            # Extract header
            header = lines[0]  # "Found N result(s):"
            
            # Parse records
            records = []
            current_record = {}
            
            for line in lines[1:]:
                line = line.strip()
                if not line:
                    continue
                
                # New record marker [N]
                if line.startswith("[") and line.endswith("]"):
                    if current_record:
                        records.append(current_record)
                    current_record = {}
                    continue
                
                # Key-value pair
                if ":" in line:
                    key, value = line.split(":", 1)
                    key = key.strip().replace("_", " ").title()
                    value = value.strip()
                    current_record[key] = value
            
            # Add last record
            if current_record:
                records.append(current_record)
            
            # If we couldn't parse records, return original
            if not records:
                return content
            
            # Build markdown table
            result = [f"### {header}\n"]
            
            # Get all unique keys
            all_keys = []
            for record in records:
                for key in record.keys():
                    if key not in all_keys:
                        all_keys.append(key)
            
            # Build table header
            result.append("| " + " | ".join(all_keys) + " |")
            result.append("| " + " | ".join(["---"] * len(all_keys)) + " |")
            
            # Build table rows
            for record in records:
                row = []
                for key in all_keys:
                    value = record.get(key, "—")
                    # Escape pipe characters in values
                    value = str(value).replace("|", "\\|")
                    row.append(value)
                result.append("| " + " | ".join(row) + " |")
            
            return "\n".join(result)
            
        except Exception as e:
            logger.warning(f"[MarkdownFormatter] Failed to enhance structured format: {e}")
            return content
    
    def _is_already_formatted(self, content: str) -> bool:
        """Check if content already has markdown formatting."""
        markdown_indicators = [
            content.count("##") >= 1,  # Headers
            content.count("**") >= 2,  # Bold
            content.count("- ") >= 2,  # Lists
            content.count("| ") >= 3,  # Tables
            content.count("\n\n") >= 2,  # Paragraphs
        ]
        return sum(markdown_indicators) >= 2
    
    def _is_valid_markdown(self, formatted: str, original: str) -> bool:
        """
        Validate that formatted markdown preserves original content.
        Basic check to prevent hallucinations.
        """
        # Allow up to 5x length — markdown tables/headers add significant text
        if len(formatted) > len(original) * 5:
            return False
        
        # Check that key terms from original appear in formatted
        # Extract words longer than 3 chars from original
        original_words = set(
            word.lower().strip(".,!?;:")
            for word in original.split()
            if len(word) > 3
        )
        
        formatted_lower = formatted.lower()
        
        # At least 70% of original words should appear in formatted
        if original_words:
            matches = sum(1 for word in original_words if word in formatted_lower)
            match_ratio = matches / len(original_words)
            if match_ratio < 0.7:
                return False
        
        return True


# Singleton instance
_formatter_service: Optional[MarkdownFormatterService] = None


def get_markdown_formatter() -> MarkdownFormatterService:
    """Get or create the singleton markdown formatter service."""
    global _formatter_service
    if _formatter_service is None:
        _formatter_service = MarkdownFormatterService()
    return _formatter_service
