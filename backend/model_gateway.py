"""Compatibility model gateway. Policy and context are application-owned."""
import hashlib
import json
import os
from dataclasses import dataclass
from typing import Any, Literal

from openai import APIError, DefaultHttpxClient, OpenAI
from .privacy import data_policy, PrivacyBlock

MODEL = os.getenv('OPENAI_MODEL', 'gpt-4o')
PROVIDER = 'openai'
PROTOCOL = 'openai-chat-completions'
POLICY_VERSION = 'compatibility-v1'
DEFAULT_ENDPOINT = 'https://api.openai.com/v1'


class GatewayError(RuntimeError):
    """A safe, actionable gateway failure without upstream request contents."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ModelContext:
    operation: str
    department: str | None
    candidate_id: int | None
    assessment_id: int | None
    profile_version: int | None
    assignment_id: int | None
    mode: str


@dataclass(frozen=True)
class ModelRoute:
    provider: str
    model: str
    protocol: str
    policy_version: str
    endpoint_fingerprint: str


@dataclass(frozen=True)
class ModelTool:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolChoice:
    mode: Literal['required', 'forced']
    name: str | None = None


@dataclass(frozen=True)
class ModelRequest:
    context: ModelContext
    route: ModelRoute
    messages: list[dict[str, Any]]
    tools: list[ModelTool]
    tool_choice: ToolChoice
    max_completion_tokens: int | None = None


@dataclass(frozen=True)
class ModelToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ModelResponse:
    message: dict[str, Any]
    call: ModelToolCall
    total_tokens: int | None
    input_tokens: int | None = None
    cached_input_tokens: int | None = None
    output_tokens: int | None = None


def adapter_mode() -> str:
    value = os.getenv('MODEL_GATEWAY_ADAPTER', 'gateway')
    if value not in ('gateway', 'compatibility'):
        raise GatewayError('configuration', 'MODEL_GATEWAY_ADAPTER must be gateway or compatibility.')
    return value


def cloud_access() -> str:
    value = os.getenv('MODEL_GATEWAY_CLOUD_ACCESS', 'allowed')
    if value not in ('allowed', 'blocked'):
        raise GatewayError('configuration', 'MODEL_GATEWAY_CLOUD_ACCESS must be allowed or blocked.')
    return value


def endpoint_fingerprint(client: Any = None) -> str:
    # Store only a digest: endpoint URLs may themselves contain credentials.
    if isinstance(client, OpenAI):
        fields = [str(client.base_url).rstrip('/'), client.organization or '', client.project or '']
    else:
        fields = [(os.getenv('OPENAI_BASE_URL') or DEFAULT_ENDPOINT).rstrip('/'),
                  os.getenv('OPENAI_ORG_ID') or '', os.getenv('OPENAI_PROJECT_ID') or '']
    return hashlib.sha256(json.dumps(fields, separators=(',', ':')).encode()).hexdigest()


def compatibility_route(client: Any = None) -> ModelRoute:
    return ModelRoute(PROVIDER, MODEL, PROTOCOL, POLICY_VERSION, endpoint_fingerprint(client))


def check_route(route: ModelRoute, client: Any = None) -> None:
    adapter_mode()
    try:
        policy = data_policy()
    except PrivacyBlock as exc:
        raise GatewayError('configuration', str(exc)) from exc
    if policy == 'local_only':
        raise GatewayError('privacy_blocked', 'Local-only policy does not permit an OpenAI model call.')
    if cloud_access() != 'allowed':
        raise GatewayError('privacy_blocked', 'Cloud model access is blocked by MODEL_GATEWAY_CLOUD_ACCESS; review the setting before retrying.')
    if route != compatibility_route(client):
        raise GatewayError('route_changed', 'The pinned model route is unavailable or changed; restore its configuration before retrying. No transcript was sent.')


def readiness(mode: str) -> str:
    try:
        adapter_mode()
        policy = cloud_access()
    except GatewayError:
        return 'configuration_error'
    if mode == 'demo':
        return 'demo'
    if policy != 'allowed':
        return 'blocked'
    return 'ready' if os.getenv('OPENAI_API_KEY') else 'missing_credentials'


class OpenAIAdapter:
    """Maps the small gateway contract onto the existing OpenAI protocol."""

    def __init__(self, client: Any = None, timeout: int = 45):
        self.client = client
        self.timeout = timeout
        self.owned = client is None

    def __enter__(self):
        if self.owned:
            if not os.getenv('OPENAI_API_KEY'):
                raise GatewayError('missing_credentials', 'Live mode requires OPENAI_API_KEY in backend/.env')
            self.client = OpenAI(timeout=self.timeout, max_retries=1,
                                 http_client=DefaultHttpxClient(follow_redirects=False))
        if isinstance(self.client, OpenAI) and getattr(self.client._client, 'follow_redirects', None) is not False:
            raise GatewayError('unsupported', 'Injected OpenAI clients must disable HTTP redirects.')
        return self

    def __exit__(self, *_args):
        if self.owned and self.client is not None:
            self.client.close()

    def complete(self, request: ModelRequest) -> ModelResponse:
        check_route(request.route, None if self.owned else self.client)
        names = [tool.name for tool in request.tools]
        if not names or len(set(names)) != len(names) or any(not name for name in names):
            raise GatewayError('unsupported', 'The model request must contain distinct named tools.')
        if request.tool_choice.mode == 'required' and request.tool_choice.name is None:
            choice: Any = 'required'
        elif request.tool_choice.mode == 'forced' and request.tool_choice.name in names:
            choice = {'type': 'function', 'function': {'name': request.tool_choice.name}}
        else:
            raise GatewayError('unsupported', 'The requested tool choice is not available in this operation.')
        if request.max_completion_tokens is not None and request.max_completion_tokens < 1:
            raise GatewayError('unsupported', 'The model request uses an unsupported token limit.')
        definitions = [{'type': 'function', 'function': {
            'name': tool.name, 'description': tool.description, 'parameters': tool.parameters,
        }} for tool in request.tools]
        arguments: dict[str, Any] = {
            'model': request.route.model, 'temperature': 0.2, 'messages': request.messages,
            'tools': definitions, 'tool_choice': choice, 'parallel_tool_calls': False,
        }
        if request.max_completion_tokens is not None:
            arguments['max_completion_tokens'] = request.max_completion_tokens
        try:
            response = self.client.chat.completions.create(**arguments)
        except APIError as exc:
            raise GatewayError('transport', 'Model provider request failed; check connectivity, credentials and provider status before retrying.') from exc
        try:
            message = response.choices[0].message.model_dump(exclude_none=True)
            calls = message.get('tool_calls')
            if (message.get('role') != 'assistant' or not isinstance(calls, list) or len(calls) != 1
                    or not isinstance(calls[0].get('id'), str) or not calls[0]['id']
                    or calls[0].get('type') != 'function'
                    or not isinstance(calls[0].get('function', {}).get('name'), str)
                    or not calls[0]['function']['name']
                    or not isinstance(calls[0].get('function', {}).get('arguments'), str)):
                raise ValueError('invalid call')
            total = response.usage.total_tokens if response.usage else None
            if total is not None and (not isinstance(total, int) or total < 0):
                raise ValueError('invalid usage')
            input_tokens = getattr(response.usage, 'prompt_tokens', None) if response.usage else None
            cached_input_tokens = None
            details = getattr(response.usage, 'prompt_tokens_details', None) if response.usage else None
            if details is not None:
                cached_input_tokens = getattr(details, 'cached_tokens', None)
            output_tokens = getattr(response.usage, 'completion_tokens', None) if response.usage else None
            if input_tokens is not None and (not isinstance(input_tokens, int) or input_tokens < 0):
                raise ValueError('invalid usage')
            if cached_input_tokens is not None and (not isinstance(cached_input_tokens, int) or cached_input_tokens < 0):
                raise ValueError('invalid usage')
            if output_tokens is not None and (not isinstance(output_tokens, int) or output_tokens < 0):
                raise ValueError('invalid usage')
            call = ModelToolCall(calls[0]['id'], calls[0]['function']['name'],
                                 calls[0]['function']['arguments'])
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
            raise GatewayError('malformed_response', 'Model provider returned an invalid single tool-call response.') from exc
        return ModelResponse(message=message, call=call, total_tokens=total,
                             input_tokens=input_tokens,
                             cached_input_tokens=cached_input_tokens,
                             output_tokens=output_tokens)


class CompatibilityAdapter(OpenAIAdapter):
    """Rollback selection retaining the original OpenAI request protocol."""


def open_adapter(client: Any = None, timeout: int = 45) -> OpenAIAdapter:
    return (CompatibilityAdapter if adapter_mode() == 'compatibility' else OpenAIAdapter)(client, timeout)
