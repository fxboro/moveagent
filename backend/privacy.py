"""Outbound data policy for MoveAgent model and tool operations."""
import json
import os
from typing import Any, Literal


DataPolicy = Literal['local_only', 'cloud_authorized', 'hybrid']


class PrivacyBlock(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def data_policy() -> DataPolicy:
    value = os.getenv('MOVEAGENT_DATA_POLICY', 'cloud_authorized')
    if value not in ('local_only', 'cloud_authorized', 'hybrid'):
        raise PrivacyBlock('configuration', 'MOVEAGENT_DATA_POLICY must be local_only, cloud_authorized or hybrid.')
    return value


FORBIDDEN_CLOUD_KEYS = {
    'raw_cv_text', 'cv', 'cv_text', 'private_note', 'private_notes',
    'document_text', 'prior_local_transcript', 'local_transcript', 'transcript',
}


def project_hybrid_payload(value: Any) -> Any:
    """Replace private local fields with field names and remove values."""
    if isinstance(value, dict):
        projected = {}
        for key, item in value.items():
            if key.lower() in FORBIDDEN_CLOUD_KEYS:
                projected[key] = '[redacted: local-only field]'
            else:
                projected[key] = project_hybrid_payload(item)
        return projected
    if isinstance(value, list):
        return [project_hybrid_payload(item) for item in value]
    return value


def project_messages_for_hybrid(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    projected: list[dict[str, Any]] = []
    for message in messages:
        item = dict(message)
        content = item.get('content')
        if isinstance(content, str):
            try:
                parsed = json.loads(content)
            except (json.JSONDecodeError, TypeError):
                if item.get('role') == 'tool':
                    item['content'] = '[redacted: tool output text]'
                else:
                    item['content'] = content
            else:
                item['content'] = json.dumps(project_hybrid_payload(parsed), ensure_ascii=False)
        elif isinstance(content, dict):
            item['content'] = project_hybrid_payload(content)
        elif isinstance(content, list):
            item['content'] = project_hybrid_payload(content)
        if item.get('role') == 'tool':
            name = item.get('name') or ''
            if name not in ('request_human_review',):
                item['content'] = '[redacted: tool result text]'
        projected.append(item)
    return projected


def authorize_model_call(operation: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    policy = data_policy()
    if policy == 'local_only':
        raise PrivacyBlock(
            'local_only_blocked',
            'This operation is unavailable under local-only policy. The local extractor can be used; switch to cloud-authorized or hybrid policy only after director review.',
        )
    if policy == 'hybrid':
        return project_messages_for_hybrid(messages)
    return messages


def authorize_tool(operation: str, tool_name: str) -> None:
    policy = data_policy()
    if policy == 'local_only':
        raise PrivacyBlock(
            'local_only_blocked',
            f'External tool {tool_name} is unavailable under local-only policy. No cloud relay or external action was attempted.',
        )
    if policy == 'hybrid' and tool_name not in ('request_human_review', 'finish_stage'):
        raise PrivacyBlock(
            'hybrid_tool_blocked',
            f'Tool {tool_name} is disabled under hybrid policy. Hybrid cloud stages must use explicitly authorized fields without external tools.',
        )
