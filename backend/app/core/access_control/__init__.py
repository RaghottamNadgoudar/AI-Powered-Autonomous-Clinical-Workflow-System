"""
Access Control Module

This module provides role-based access control (RBAC) functionality for the
Clinical Workflow System. It includes:

- AccessControlEngine: Main engine for evaluating access permissions
- AccessDecision: Result of access check with granted status and reason
- AccessRules: Complete access rule definition for a role
- AccessLevel: Enum for access levels (none, read, write, admin)
"""

from .engine import (
    AccessControlEngine,
    AccessDecision,
    AccessRules,
    AccessLevel,
)

__all__ = [
    "AccessControlEngine",
    "AccessDecision",
    "AccessRules",
    "AccessLevel",
]
