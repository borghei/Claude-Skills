#!/usr/bin/env python3
"""
Tool Schema Generator - Generate structured tool schemas for AI agents

Given a description of desired tools (name, purpose, inputs, outputs), generates
structured tool schemas compatible with OpenAI function calling format and 
Anthropic tool use format. Includes: input validation rules, error response 
formats, example calls, rate limit suggestions.

Input: tool descriptions JSON
Output: tool schemas (OpenAI + Anthropic format) + validation rules + example usage
"""

import json
from datetime import datetime, timezone
import argparse
import sys
import re
from typing import Dict, List, Any, Optional, Union, Tuple
from dataclasses import dataclass, asdict
from enum import Enum


class ParameterType(Enum):
    """Parameter types for tool schemas"""
    STRING = "string"
    INTEGER = "integer"
    NUMBER = "number"
    BOOLEAN = "boolean"
    ARRAY = "array"
    OBJECT = "object"
    NULL = "null"


class ValidationRule(Enum):
    """Validation rule types"""
    REQUIRED = "required"
    MIN_LENGTH = "min_length"
    MAX_LENGTH = "max_length"
    PATTERN = "pattern"
    ENUM = "enum"
    MINIMUM = "minimum"
    MAXIMUM = "maximum"
    MIN_ITEMS = "min_items"
    MAX_ITEMS = "max_items"
    UNIQUE_ITEMS = "unique_items"
    FORMAT = "format"


@dataclass
class ParameterSpec:
    """Parameter specification for tool inputs/outputs"""
    name: str
    type: ParameterType
    description: str
    required: bool = False
    default: Any = None
    validation_rules: Dict[str, Any] = None
    examples: List[Any] = None
    deprecated: bool = False


@dataclass
class ErrorSpec:
    """Error specification for tool responses"""
    error_code: str
    error_message: str
    http_status: int
    retry_after: Optional[int] = None
    details: Dict[str, Any] = None


@dataclass
class RateLimitSpec:
    """Rate limiting specification"""
    requests_per_minute: int
    requests_per_hour: int
    requests_per_day: int
    burst_limit: int
    cooldown_period: int
    rate_limit_key: str = "user_id"


@dataclass
class ToolDescription:
    """Input tool description"""
    name: str
    purpose: str
    category: str
    inputs: List[Dict[str, Any]]
    outputs: List[Dict[str, Any]]
    error_conditions: List[str]
    side_effects: List[str]
    idempotent: bool
    rate_limits: Dict[str, Any]
    dependencies: List[str]
    examples: List[Dict[str, Any]]
    security_requirements: List[str]


@dataclass
class ToolSchema:
    """Complete tool schema with validation and examples"""
    name: str
    description: str
    openai_schema: Dict[str, Any]
    anthropic_schema: Dict[str, Any]
    validation_rules: List[Dict[str, Any]]
    error_responses: List[ErrorSpec]
    rate_limits: RateLimitSpec
    examples: List[Dict[str, Any]]
    metadata: Dict[str, Any]


class ToolSchemaGenerator:
    """Generate structured tool schemas from descriptions"""
    
    def __init__(self):
        self.common_patterns = self._define_common_patterns()
        self.format_validators = self._define_format_validators()
        self.security_templates = self._define_security_templates()
    
    def _define_common_patterns(self) -> Dict[str, str]:
        """Define common regex patterns for validation"""
        return {
            "email": r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$",
            "url": r"^https?:\/\/(www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b([-a-zA-Z0-9()@:%_\+.~#?&//=]*)$",
            "uuid": r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
            "phone": r"^\+?1?[0-9]{10,15}$",
            "ip_address": r"^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$",
            "date": r"^\d{4}-\d{2}-\d{2}$",
            "datetime": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z?$",
            "slug": r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
            "semantic_version": r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)(?:-(?P<prerelease>(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?(?:\+(?P<buildmetadata>[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
        }
    
    def _define_format_validators(self) -> Dict[str, Dict[str, Any]]:
        """Define format validators for common data types"""
        return {
            "email": {
                "type": "string",
                "format": "email",
                "pattern": self.common_patterns["email"],
                "min_length": 5,
                "max_length": 254
            },
            "url": {
                "type": "string",
                "format": "uri",
                "pattern": self.common_patterns["url"],
                "min_length": 7,
                "max_length": 2048
            },
            "uuid": {
                "type": "string",
                "format": "uuid",
                "pattern": self.common_patterns["uuid"],
                "min_length": 36,
                "max_length": 36
            },
            "date": {
                "type": "string",
                "format": "date",
                "pattern": self.common_patterns["date"],
                "min_length": 10,
                "max_length": 10
            },
            "datetime": {
                "type": "string",
                "format": "date-time",
                "pattern": self.common_patterns["datetime"],
                "min_length": 19,
                "max_length": 30
            },
            "password": {
                "type": "string",
                "min_length": 8,
                "max_length": 128,
                "pattern": r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&])[A-Za-z\d@$!%*?&]"
            }
        }
    
    def _define_security_templates(self) -> Dict[str, Dict[str, Any]]:
        """Define security requirement templates"""
        return {
            "authentication_required": {
                "requires_auth": True,
                "auth_methods": ["bearer_token", "api_key"],
                "scope_required": ["read", "write"]
            },
            "rate_limited": {
                "rate_limits": {
                    "requests_per_minute": 60,
                    "requests_per_hour": 1000,
                    "burst_limit": 10
                }
            },
            "input_sanitization": {
                "sanitize_html": True,
                "validate_sql_injection": True,
                "escape_special_chars": True
            },
            "output_validation": {
                "validate_response_schema": True,
                "filter_sensitive_data": True,
                "content_type_validation": True
            }
        }
    
    def parse_tool_description(self, description: ToolDescription) -> ParameterSpec:
        """Parse tool description into structured parameters"""
        input_params = []
        output_params = []
        
        # Parse input parameters
        for input_spec in description.inputs:
            param = self._parse_parameter_spec(input_spec)
            input_params.append(param)
        
        # Parse output parameters
        for output_spec in description.outputs:
            param = self._parse_parameter_spec(output_spec)
            output_params.append(param)
        
        return input_params, output_params
    
    def _parse_parameter_spec(self, param_spec: Dict[str, Any]) -> ParameterSpec:
        """Parse individual parameter specification"""
        name = param_spec.get("name", "")
        type_str = param_spec.get("type", "string")
        description = param_spec.get("description", "")
        required = param_spec.get("required", False)
        default = param_spec.get("default")
        examples = param_spec.get("examples", [])
        
        # Parse parameter type
        param_type = self._parse_parameter_type(type_str)
        
        # Generate validation rules
        validation_rules = self._generate_validation_rules(param_spec, param_type)
        
        return ParameterSpec(
            name=name,
            type=param_type,
            description=description,
            required=required,
            default=default,
            validation_rules=validation_rules,
            examples=examples
        )
    
    def _parse_parameter_type(self, type_str: str) -> ParameterType:
        """Parse parameter type from string"""
        type_mapping = {
            "str": ParameterType.STRING,
            "string": ParameterType.STRING,
            "text": ParameterType.STRING,
            "int": ParameterType.INTEGER,
            "integer": ParameterType.INTEGER,
            "float": ParameterType.NUMBER,
            "number": ParameterType.NUMBER,
            "bool": ParameterType.BOOLEAN,
            "boolean": ParameterType.BOOLEAN,
            "list": ParameterType.ARRAY,
            "array": ParameterType.ARRAY,
            "dict": ParameterType.OBJECT,
            "object": ParameterType.OBJECT,
            "null": ParameterType.NULL,
            "none": ParameterType.NULL
        }
        
        return type_mapping.get(type_str.lower(), ParameterType.STRING)
    
    def _generate_validation_rules(self, param_spec: Dict[str, Any], param_type: ParameterType) -> Dict[str, Any]:
        """Generate validation rules for a parameter"""
        rules = {}
        
        # Type-specific validation
        if param_type == ParameterType.STRING:
            rules.update(self._generate_string_validation(param_spec))
        elif param_type == ParameterType.INTEGER:
            rules.update(self._generate_integer_validation(param_spec))
        elif param_type == ParameterType.NUMBER:
            rules.update(self._generate_number_validation(param_spec))
        elif param_type == ParameterType.ARRAY:
            rules.update(self._generate_array_validation(param_spec))
        elif param_type == ParameterType.OBJECT:
            rules.update(self._generate_object_validation(param_spec))
        
        # Common validation rules
        if param_spec.get("required", False):
            rules["required"] = True
        
        if "enum" in param_spec:
            rules["enum"] = param_spec["enum"]
        
        if "pattern" in param_spec:
            rules["pattern"] = param_spec["pattern"]
        elif self._detect_format(param_spec.get("name", ""), param_spec.get("description", "")):
            format_name = self._detect_format(param_spec.get("name", ""), param_spec.get("description", ""))
            if format_name in self.format_validators:
                rules.update(self.format_validators[format_name])
        
        return rules
    
    def _generate_string_validation(self, param_spec: Dict[str, Any]) -> Dict[str, Any]:
        """Generate string-specific validation rules"""
        rules = {}
        
        if "min_length" in param_spec:
            rules["minLength"] = param_spec["min_length"]
        elif "min_len" in param_spec:
            rules["minLength"] = param_spec["min_len"]
        else:
            # Infer from description
            desc = param_spec.get("description", "").lower()
            if "password" in desc:
                rules["minLength"] = 8
            elif "email" in desc:
                rules["minLength"] = 5
            elif "name" in desc:
                rules["minLength"] = 1
        
        if "max_length" in param_spec:
            rules["maxLength"] = param_spec["max_length"]
        elif "max_len" in param_spec:
            rules["maxLength"] = param_spec["max_len"]
        else:
            # Reasonable defaults
            desc = param_spec.get("description", "").lower()
            if "password" in desc:
                rules["maxLength"] = 128
            elif "email" in desc:
                rules["maxLength"] = 254
            elif "description" in desc or "content" in desc:
                rules["maxLength"] = 10000
            elif "name" in desc or "title" in desc:
                rules["maxLength"] = 255
            else:
                rules["maxLength"] = 1000
        
        return rules
    
    def _generate_integer_validation(self, param_spec: Dict[str, Any]) -> Dict[str, Any]:
        """Generate integer-specific validation rules"""
        rules = {}
        
        if "minimum" in param_spec:
            rules["minimum"] = param_spec["minimum"]
        elif "min" in param_spec:
            rules["minimum"] = param_spec["min"]
        else:
            # Infer from context
            name = param_spec.get("name", "").lower()
            desc = param_spec.get("description", "").lower()
            if any(word in name + desc for word in ["count", "quantity", "amount", "size", "limit"]):
                rules["minimum"] = 0
            elif "page" in name + desc:
                rules["minimum"] = 1
            elif "port" in name + desc:
                rules["minimum"] = 1
                rules["maximum"] = 65535
        
        if "maximum" in param_spec:
            rules["maximum"] = param_spec["maximum"]
        elif "max" in param_spec:
            rules["maximum"] = param_spec["max"]
        
        return rules
    
    def _generate_number_validation(self, param_spec: Dict[str, Any]) -> Dict[str, Any]:
        """Generate number-specific validation rules"""
        rules = {}
        
        if "minimum" in param_spec:
            rules["minimum"] = param_spec["minimum"]
        if "maximum" in param_spec:
            rules["maximum"] = param_spec["maximum"]
        if "exclusive_minimum" in param_spec:
            rules["exclusiveMinimum"] = param_spec["exclusive_minimum"]
        if "exclusive_maximum" in param_spec:
            rules["exclusiveMaximum"] = param_spec["exclusive_maximum"]
        if "multiple_of" in param_spec:
            rules["multipleOf"] = param_spec["multiple_of"]
        
        return rules
    
    def _generate_array_validation(self, param_spec: Dict[str, Any]) -> Dict[str, Any]:
        """Generate array-specific validation rules"""
        rules = {}
        
        if "min_items" in param_spec:
            rules["minItems"] = param_spec["min_items"]
        elif "min_length" in param_spec:
            rules["minItems"] = param_spec["min_length"]
        else:
            rules["minItems"] = 0
        
        if "max_items" in param_spec:
            rules["maxItems"] = param_spec["max_items"]
        elif "max_length" in param_spec:
            rules["maxItems"] = param_spec["max_length"]
        else:
            rules["maxItems"] = 1000  # Reasonable default
        
        if param_spec.get("unique_items", False):
            rules["uniqueItems"] = True
        
        if "item_type" in param_spec:
            rules["items"] = {"type": param_spec["item_type"]}
        
        return rules
    
    def _generate_object_validation(self, param_spec: Dict[str, Any]) -> Dict[str, Any]:
        """Generate object-specific validation rules"""
        rules = {}
        
        if "properties" in param_spec:
            rules["properties"] = param_spec["properties"]
        
        if "required_properties" in param_spec:
            rules["required"] = param_spec["required_properties"]
        
        if "additional_properties" in param_spec:
            rules["additionalProperties"] = param_spec["additional_properties"]
        else:
            rules["additionalProperties"] = False
        
        if "min_properties" in param_spec:
            rules["minProperties"] = param_spec["min_properties"]
        
        if "max_properties" in param_spec:
            rules["maxProperties"] = param_spec["max_properties"]
        
        return rules
    
    def _detect_format(self, name: str, description: str) -> Optional[str]:
        """Detect parameter format from name and description"""
        combined = (name + " " + description).lower()
        
        format_indicators = {
            "email": ["email", "e-mail", "email_address"],
            "url": ["url", "uri", "link", "website", "endpoint"],
            "uuid": ["uuid", "guid", "identifier", "id"],
            "date": ["date", "birthday", "created_date", "modified_date"],
            "datetime": ["datetime", "timestamp", "created_at", "updated_at"],
            "password": ["password", "secret", "token", "api_key"]
        }
        
        for format_name, indicators in format_indicators.items():
            if any(indicator in combined for indicator in indicators):
                return format_name
        
        return None
    
    def generate_openai_schema(self, description: ToolDescription, input_params: List[ParameterSpec]) -> Dict[str, Any]:
        """Generate OpenAI function calling schema"""
        properties = {}
        required = []
        
        for param in input_params:
            prop_def = {
                "type": param.type.value,
                "description": param.description
            }
            
            # Add validation rules
            if param.validation_rules:
                prop_def.update(param.validation_rules)
            
            # Add examples
            if param.examples:
                prop_def["examples"] = param.examples
            
            # Add default value
            if param.default is not None:
                prop_def["default"] = param.default
            
            properties[param.name] = prop_def
            
            if param.required:
                required.append(param.name)
        
        schema = {
            "name": description.name,
            "description": description.purpose,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False
            }
        }
        
        return schema
    
    def generate_anthropic_schema(self, description: ToolDescription, input_params: List[ParameterSpec]) -> Dict[str, Any]:
        """Generate Anthropic tool use schema"""
        input_schema = {
            "type": "object",
            "properties": {},
            "required": []
        }
        
        for param in input_params:
            prop_def = {
                "type": param.type.value,
                "description": param.description
            }
            
            # Add validation rules (Anthropic uses subset of JSON Schema)
            if param.validation_rules:
                # Filter to supported validation rules
                supported_rules = ["minLength", "maxLength", "minimum", "maximum", "pattern", "enum", "items"]
                for rule, value in param.validation_rules.items():
                    if rule in supported_rules:
                        prop_def[rule] = value
            
            input_schema["properties"][param.name] = prop_def
            
            if param.required:
                input_schema["required"].append(param.name)
        
        schema = {
            "name": description.name,
            "description": description.purpose,
            "input_schema": input_schema
        }
        
        return schema
    
    def generate_error_responses(self, description: ToolDescription) -> List[ErrorSpec]:
        """Generate error response specifications"""
        error_specs = []
        
        # Common errors
        common_errors = [
            {
                "error_code": "invalid_input",
                "error_message": "Invalid input parameters provided",
                "http_status": 400,
                "details": {"validation_errors": []}
            },
            {
                "error_code": "authentication_required",
                "error_message": "Authentication required to access this tool",
                "http_status": 401
            },
            {
                "error_code": "insufficient_permissions",
                "error_message": "Insufficient permissions to perform this operation",
                "http_status": 403
            },
            {
                "error_code": "rate_limit_exceeded",
                "error_message": "Rate limit exceeded. Please try again later",
                "http_status": 429,
                "retry_after": 60
            },
            {
                "error_code": "internal_error",
                "error_message": "Internal server error occurred",
                "http_status": 500
            },
            {
                "error_code": "service_unavailable",
                "error_message": "Service temporarily unavailable",
                "http_status": 503,
                "retry_after": 300
            }
        ]
        
        # Add common errors
        for error in common_errors:
            error_specs.append(ErrorSpec(**error))
        
        # Add tool-specific errors based on error conditions
        for condition in description.error_conditions:
            if "not found" in condition.lower():
                error_specs.append(ErrorSpec(
                    error_code="resource_not_found",
                    error_message=f"Requested resource not found: {condition}",
                    http_status=404
                ))
            elif "timeout" in condition.lower():
                error_specs.append(ErrorSpec(
                    error_code="operation_timeout",
                    error_message=f"Operation timed out: {condition}",
                    http_status=408,
                    retry_after=30
                ))
            elif "quota" in condition.lower() or "limit" in condition.lower():
                error_specs.append(ErrorSpec(
                    error_code="quota_exceeded",
                    error_message=f"Quota or limit exceeded: {condition}",
                    http_status=429,
                    retry_after=3600
                ))
            elif "dependency" in condition.lower():
                error_specs.append(ErrorSpec(
                    error_code="dependency_failure",
                    error_message=f"Dependency service failure: {condition}",
                    http_status=502
                ))
        
        return error_specs
    
    def generate_rate_limits(self, description: ToolDescription) -> RateLimitSpec:
        """Generate rate limiting specification"""
        rate_limits = description.rate_limits
        
        # Default rate limits based on tool category
        defaults = {
            "search": {"rpm": 60, "rph": 1000, "rpd": 10000, "burst": 10},
            "data": {"rpm": 30, "rph": 500, "rpd": 5000, "burst": 5},
            "api": {"rpm": 100, "rph": 2000, "rpd": 20000, "burst": 20},
            "file": {"rpm": 120, "rph": 3000, "rpd": 30000, "burst": 30},
            "compute": {"rpm": 10, "rph": 100, "rpd": 1000, "burst": 3},
            "communication": {"rpm": 30, "rph": 300, "rpd": 3000, "burst": 5}
        }
        
        category_defaults = defaults.get(description.category.lower(), defaults["api"])
        
        return RateLimitSpec(
            requests_per_minute=rate_limits.get("requests_per_minute", category_defaults["rpm"]),
            requests_per_hour=rate_limits.get("requests_per_hour", category_defaults["rph"]),
            requests_per_day=rate_limits.get("requests_per_day", category_defaults["rpd"]),
            burst_limit=rate_limits.get("burst_limit", category_defaults["burst"]),
            cooldown_period=rate_limits.get("cooldown_period", 60),
            rate_limit_key=rate_limits.get("rate_limit_key", "user_id")
        )
    
    def generate_examples(self, description: ToolDescription, input_params: List[ParameterSpec]) -> List[Dict[str, Any]]:
        """Generate usage examples"""
        examples = []
        
        # Use provided examples if available
        if description.examples:
            for example in description.examples:
                examples.append(example)
        
        # Generate synthetic examples
        if len(examples) == 0:
            synthetic_example = self._generate_synthetic_example(description, input_params)
            if synthetic_example:
                examples.append(synthetic_example)
        
        # Ensure we have multiple examples showing different scenarios
        if len(examples) == 1 and len(input_params) > 1:
            # Generate minimal example
            minimal_example = self._generate_minimal_example(description, input_params)
            if minimal_example and minimal_example != examples[0]:
                examples.append(minimal_example)
        
        return examples
    
    def _generate_synthetic_example(self, description: ToolDescription, input_params: List[ParameterSpec]) -> Dict[str, Any]:
        """Generate a synthetic example based on parameter specifications"""
        example_input = {}
        
        for param in input_params:
            if param.examples:
                example_input[param.name] = param.examples[0]
            elif param.default is not None:
                example_input[param.name] = param.default
            else:
                example_input[param.name] = self._generate_example_value(param)
        
        # Generate expected output based on tool purpose
        expected_output = self._generate_example_output(description)
        
        return {
            "description": f"Example usage of {description.name}",
            "input": example_input,
            "expected_output": expected_output
        }
    
    def _generate_minimal_example(self, description: ToolDescription, input_params: List[ParameterSpec]) -> Dict[str, Any]:
        """Generate minimal example with only required parameters"""
        example_input = {}
        
        for param in input_params:
            if param.required:
                if param.examples:
                    example_input[param.name] = param.examples[0]
                else:
                    example_input[param.name] = self._generate_example_value(param)
        
        if not example_input:
            return None
        
        expected_output = self._generate_example_output(description)
        
        return {
            "description": f"Minimal example of {description.name} with required parameters only",
            "input": example_input,
            "expected_output": expected_output
        }
    
    def _generate_example_value(self, param: ParameterSpec) -> Any:
        """Generate example value for a parameter"""
        if param.type == ParameterType.STRING:
            format_examples = {
                "email": "user@example.com",
                "url": "https://example.com",
                "uuid": "123e4567-e89b-12d3-a456-426614174000",
                "date": "2024-01-15",
                "datetime": "2024-01-15T10:30:00Z"
            }
            
            # Check for format in validation rules
            if param.validation_rules and "format" in param.validation_rules:
                format_type = param.validation_rules["format"]
                if format_type in format_examples:
                    return format_examples[format_type]
            
            # Check for patterns or enum
            if param.validation_rules:
                if "enum" in param.validation_rules:
                    return param.validation_rules["enum"][0]
            
            # Generate based on name/description
            name_lower = param.name.lower()
            if "name" in name_lower:
                return "example_name"
            elif "query" in name_lower or "search" in name_lower:
                return "search query"
            elif "path" in name_lower:
                return "/path/to/resource"
            elif "message" in name_lower:
                return "Example message"
            else:
                return "example_value"
        
        elif param.type == ParameterType.INTEGER:
            if param.validation_rules:
                min_val = param.validation_rules.get("minimum", 0)
                max_val = param.validation_rules.get("maximum", 100)
                return min(max(42, min_val), max_val)
            return 42
        
        elif param.type == ParameterType.NUMBER:
            if param.validation_rules:
                min_val = param.validation_rules.get("minimum", 0.0)
                max_val = param.validation_rules.get("maximum", 100.0)
                return min(max(42.5, min_val), max_val)
            return 42.5
        
        elif param.type == ParameterType.BOOLEAN:
            return True
        
        elif param.type == ParameterType.ARRAY:
            return ["item1", "item2"]
        
        elif param.type == ParameterType.OBJECT:
            return {"key": "value"}
        
        else:
            return None
    
    def _generate_example_output(self, description: ToolDescription) -> Dict[str, Any]:
        """Generate example output based on tool description"""
        category = description.category.lower()
        
        if category == "search":
            return {
                "results": [
                    {"title": "Example Result 1", "url": "https://example.com/1", "snippet": "Example snippet..."},
                    {"title": "Example Result 2", "url": "https://example.com/2", "snippet": "Another snippet..."}
                ],
                "total_count": 2
            }
        elif category == "data":
            return {
                "data": [{"id": 1, "value": "example"}, {"id": 2, "value": "another"}],
                "metadata": {"count": 2, "processed_at": "2024-01-15T10:30:00Z"}
            }
        elif category == "file":
            return {
                "success": True,
                "file_path": "/path/to/file.txt",
                "size": 1024,
                "modified_at": "2024-01-15T10:30:00Z"
            }
        elif category == "api":
            return {
                "status": "success",
                "data": {"result": "operation completed successfully"},
                "timestamp": "2024-01-15T10:30:00Z"
            }
        else:
            return {
                "success": True,
                "message": f"{description.name} executed successfully",
                "result": "example result"
            }
    
    def generate_tool_schema(self, description: ToolDescription) -> ToolSchema:
        """Generate complete tool schema"""
        # Parse parameters
        input_params, output_params = self.parse_tool_description(description)
        
        # Generate schemas
        openai_schema = self.generate_openai_schema(description, input_params)
        anthropic_schema = self.generate_anthropic_schema(description, input_params)
        
        # Generate validation rules
        validation_rules = []
        for param in input_params:
            if param.validation_rules:
                validation_rules.append({
                    "parameter": param.name,
                    "rules": param.validation_rules
                })
        
        # Generate error responses
        error_responses = self.generate_error_responses(description)
        
        # Generate rate limits
        rate_limits = self.generate_rate_limits(description)
        
        # Generate examples
        examples = self.generate_examples(description, input_params)
        
        # Generate metadata
        metadata = {
            "category": description.category,
            "idempotent": description.idempotent,
            "side_effects": description.side_effects,
            "dependencies": description.dependencies,
            "security_requirements": description.security_requirements,
            "schema_version": "1.0",
            "rate_limits_source": "provided" if description.rate_limits else "category template default (heuristic, set rate_limits to override)",
            "input_parameters": len(input_params),
            "output_parameters": len(output_params),
            "required_parameters": sum(1 for p in input_params if p.required),
            "optional_parameters": sum(1 for p in input_params if not p.required)
        }
        
        return ToolSchema(
            name=description.name,
            description=description.purpose,
            openai_schema=openai_schema,
            anthropic_schema=anthropic_schema,
            validation_rules=validation_rules,
            error_responses=error_responses,
            rate_limits=rate_limits,
            examples=examples,
            metadata=metadata
        )


def _load_json(path):
    """Load a JSON object from path; exit 2 with one line on any input error."""
    try:
        with open(path, 'r') as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        print(f"Error: cannot read {path}: {e}", file=sys.stderr)
        sys.exit(2)
    if not isinstance(data, dict):
        print(f"Error: {path} must contain a JSON object", file=sys.stderr)
        sys.exit(2)
    return data


VALID_TYPES = {"str", "string", "text", "int", "integer", "float", "number", "bool", "boolean",
               "list", "array", "dict", "object", "null", "none"}
VAGUE = ("does stuff", "handles data", "do things", "various things", "misc", "helper")
OPTIONAL_TOOL_DEFAULTS = {"category": "api", "outputs": [], "error_conditions": [], "side_effects": [],
                          "dependencies": [], "examples": [], "security_requirements": [], "rate_limits": {}}


def _fail(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def _build_tool(raw, idx):
    """Validate one tool entry and return (ToolDescription, notes). Exit 2 when unusable."""
    if not isinstance(raw, dict):
        _fail(f"tools[{idx}] must be an object")
    for k in ("name", "purpose", "inputs"):
        if k not in raw:
            _fail(f"tools[{idx}] ({raw.get('name', 'unnamed')}) is missing required field '{k}'")
    if not isinstance(raw["name"], str) or not raw["name"].strip():
        _fail(f"tools[{idx}].name must be a non-empty string")
    if not isinstance(raw["purpose"], str):
        _fail(f"tools[{idx}].purpose must be a string")
    if not isinstance(raw["inputs"], list) or not all(isinstance(i, dict) for i in raw["inputs"]):
        _fail(f"tools[{idx}].inputs must be a list of objects")
    known = set(ToolDescription.__dataclass_fields__)
    kwargs = {k: v for k, v in raw.items() if k in known}
    kwargs.setdefault("idempotent", False)
    for k, d in OPTIONAL_TOOL_DEFAULTS.items():
        kwargs.setdefault(k, d)
    return ToolDescription(**kwargs)


def _tool_findings(raw):
    """Quality checks on the tool description itself. Heuristics, each with a fix."""
    name = raw["name"]
    out = []

    def add(rule, quote, problem, fix):
        out.append({"tool": name, "rule": rule, "input": quote, "problem": problem, "fix": fix})

    purpose = raw["purpose"].strip()
    if len(purpose) < 20 or any(v in purpose.lower() for v in VAGUE):
        add("purpose-specific (heuristic: >= 20 chars, no vague phrases)", f'purpose="{purpose}"',
            "the model chooses tools from this sentence alone",
            "state what the tool does, on what input, and when not to call it")
    if not raw["inputs"]:
        add("has-inputs", "inputs=[]", "a tool with no parameters gets no properties in its schema",
            "list each parameter with name, type and description")
    for p in raw["inputs"]:
        pn = p.get("name")
        if not pn:
            add("param-named", str(p)[:60], "parameter has no name", "add a 'name'")
            continue
        t = str(p.get("type", "")).lower()
        if t not in VALID_TYPES:
            add("param-type-known", f'{pn}: type="{p.get("type")}"',
                "missing or unknown type is silently emitted as string",
                "use one of string, integer, number, boolean, array, object")
        if not str(p.get("description", "")).strip():
            add("param-described", f"{pn}: no description", "the model cannot tell when or how to fill it",
                f'add "description" for {pn} with units, format and limits')
        if t in ("string", "str", "text") and not any(k in p for k in ("max_length", "enum", "pattern", "format")):
            add("string-bounded (heuristic)", f"{pn}: type=string, no max_length/enum/pattern",
                "unbounded free text invites oversized or malformed calls",
                f'add "max_length" (or "enum"/"pattern") to {pn}')
    if raw.get("side_effects") and "idempotent" not in raw:
        add("idempotency-stated", f'side_effects={raw["side_effects"]}', "tool changes state but idempotency is not declared",
            'add "idempotent": true or false so callers know whether retry is safe')
    if not raw.get("error_conditions"):
        add("errors-listed", "error_conditions missing", "callers cannot tell failures from empty results",
            'add "error_conditions" such as "rate limit exceeded", "invalid input"')
    return out


def main():
    parser = argparse.ArgumentParser(description="Tool Schema Generator for AI Agents. Reads tool descriptions and "
                                     "emits OpenAI and Anthropic schemas, plus quality findings on the descriptions.")
    parser.add_argument("input_file", help='JSON file: {"tools": [{"name", "purpose", "inputs": [...]}]}')
    parser.add_argument("-o", "--output", help="Also write PREFIX.json (plus _openai/_anthropic/_validation/_examples with --format both)")
    parser.add_argument("--format", choices=["text", "json", "both"], default="text",
                        help="text (default) or json on stdout; 'both' also writes the extra files with -o")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    data = _load_json(args.input_file)
    raw_tools = data.get("tools")
    if not isinstance(raw_tools, list) or not raw_tools:
        _fail(f'{args.input_file} must contain a non-empty "tools" list')

    descriptions = [_build_tool(t, i) for i, t in enumerate(raw_tools)]
    findings = []
    for t in raw_tools:
        findings.extend(_tool_findings(t))
    try:
        generator = ToolSchemaGenerator()
        schemas = [generator.generate_tool_schema(d) for d in descriptions]
    except Exception as e:
        _fail(f"could not generate schemas: {e}")

    verdict = ("FIX %d issue%s" % (len(findings), "" if len(findings) == 1 else "s")) if findings else "PASS"
    output_data = {
        "verdict": verdict,
        "findings": findings,
        "tool_schemas": [asdict(schema) for schema in schemas],
        "metadata": {"generated_by": "tool_schema_generator.py", "input_file": args.input_file,
                     "tool_count": len(schemas),
                     "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "schema_version": "1.0"},
        "validation_summary": {
            "total_tools": len(schemas),
            "total_parameters": sum(s.metadata["input_parameters"] for s in schemas),
            "total_validation_rules": sum(len(s.validation_rules) for s in schemas),
            "total_examples": sum(len(s.examples) for s in schemas)},
    }

    prefix = args.output
    if prefix:
        with open(f"{prefix}.json", 'w') as f:
            json.dump(output_data, f, indent=2, default=str)
        if fmt == "both":
            with open(f"{prefix}_openai.json", 'w') as f:
                json.dump({"functions": [s.openai_schema for s in schemas]}, f, indent=2)
            with open(f"{prefix}_anthropic.json", 'w') as f:
                json.dump({"tools": [s.anthropic_schema for s in schemas]}, f, indent=2)
            with open(f"{prefix}_validation.json", 'w') as f:
                json.dump({"validation_rules": {s.name: s.validation_rules for s in schemas}}, f, indent=2)
            with open(f"{prefix}_examples.json", 'w') as f:
                json.dump({"examples": {s.name: s.examples for s in schemas}}, f, indent=2)

    if fmt == "json":
        print(json.dumps(output_data, indent=2, default=str))
    else:
        vs = output_data["validation_summary"]
        print(f"Read {vs['total_tools']} tools, {vs['total_parameters']} parameters from {args.input_file}")
        for s in schemas:
            print(f"  {s.name}: {s.metadata['input_parameters']} params "
                  f"({s.metadata['required_parameters']} required), {len(s.validation_rules)} validated, "
                  f"rate limits: {'provided' if s.metadata['rate_limits_source'] == 'provided' else 'template default'}")
        for i, f in enumerate(findings, 1):
            print(f"\n[{i}] {f['tool']} / {f['rule']}: {f['input']}\n    {f['problem']}\n    fix: {f['fix']}")
        print("\n" + verdict)
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
