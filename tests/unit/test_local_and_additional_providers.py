import uuid
import pytest
from app.core.security_crypto import encrypt_credential
from app.models.project import Project
from app.providers.ollama_provider import OllamaProvider
from app.providers.vllm_provider import VLLMProvider
from app.providers.anthropic_provider import AnthropicProvider
from app.providers.deepseek_provider import DeepSeekProvider
from app.providers.factory import get_provider, get_provider_for_project


def test_ollama_provider_defaults_and_custom():
    # Default local
    ollama = OllamaProvider()
    assert ollama.base_url == "http://localhost:11434/v1"
    assert ollama.model == "qwen2.5:7b"
    assert ollama.api_key == "ollama"

    llm = ollama.create_llm()
    assert llm is not None

    # Custom
    custom_ollama = OllamaProvider(model="llama3.1:8b", base_url="http://192.168.1.50:11434/v1")
    assert custom_ollama.base_url == "http://192.168.1.50:11434/v1"
    assert custom_ollama.model == "llama3.1:8b"


def test_vllm_provider_defaults_and_custom():
    vllm = VLLMProvider()
    assert vllm.base_url == "http://localhost:8000/v1"
    assert "Qwen" in vllm.model

    llm = vllm.create_llm()
    assert llm is not None

    custom_vllm = VLLMProvider(api_key="secret-vllm-token", model="custom-moe-model")
    assert custom_vllm.api_key == "secret-vllm-token"
    assert custom_vllm.model == "custom-moe-model"


def test_anthropic_provider_requires_key():
    anthropic = AnthropicProvider(api_key=None)
    with pytest.raises(ValueError, match="Anthropic API Key is not configured"):
        anthropic.create_llm()

    valid = AnthropicProvider(api_key="sk-ant-test-key-1234", model="claude-3-5-haiku-20241022")
    assert valid.api_key == "sk-ant-test-key-1234"
    assert valid.model == "claude-3-5-haiku-20241022"
    llm = valid.create_llm()
    assert llm is not None


def test_deepseek_provider_requires_key():
    deepseek = DeepSeekProvider(api_key=None)
    with pytest.raises(ValueError, match="DeepSeek API Key is not configured"):
        deepseek.create_llm()

    valid = DeepSeekProvider(api_key="sk-deepseek-test-key", model="deepseek-coder")
    assert valid.api_key == "sk-deepseek-test-key"
    assert valid.model == "deepseek-coder"
    assert valid.base_url == "https://api.deepseek.com/v1"
    llm = valid.create_llm()
    assert llm is not None


def test_factory_resolves_all_new_providers_for_project():
    # 1. Ollama Project
    proj_ollama = Project(
        id=uuid.uuid4(),
        name="Local Offline Project",
        source_language="English",
        target_language="Indonesian",
        llm_provider="ollama",
        llm_model="qwen2.5:14b",
    )
    p1 = get_provider_for_project(proj_ollama)
    assert isinstance(p1, OllamaProvider)
    assert p1.model == "qwen2.5:14b"

    # 2. vLLM Project
    proj_vllm = Project(
        id=uuid.uuid4(),
        name="High Speed GPU Project",
        source_language="English",
        target_language="Indonesian",
        llm_provider="vllm",
        api_base_url="http://gpu-cluster:8000/v1",
    )
    p2 = get_provider_for_project(proj_vllm)
    assert isinstance(p2, VLLMProvider)
    assert p2.base_url == "http://gpu-cluster:8000/v1"

    # 3. Anthropic BYOK Project
    raw_claude_key = "sk-ant-api03-secret-token"
    proj_anthropic = Project(
        id=uuid.uuid4(),
        name="Claude Project",
        source_language="English",
        target_language="Indonesian",
        llm_provider="anthropic",
        llm_model="claude-3-5-sonnet-20241022",
        encrypted_api_key=encrypt_credential(raw_claude_key),
    )
    p3 = get_provider_for_project(proj_anthropic)
    assert isinstance(p3, AnthropicProvider)
    assert p3.api_key == raw_claude_key
    assert p3.model == "claude-3-5-sonnet-20241022"

    # 4. DeepSeek BYOK Project
    raw_ds_key = "sk-deepseek-live-secret"
    proj_deepseek = Project(
        id=uuid.uuid4(),
        name="DeepSeek Project",
        source_language="English",
        target_language="Indonesian",
        llm_provider="deepseek",
        llm_model="deepseek-chat",
        encrypted_api_key=encrypt_credential(raw_ds_key),
    )
    p4 = get_provider_for_project(proj_deepseek)
    assert isinstance(p4, DeepSeekProvider)
    assert p4.api_key == raw_ds_key
    assert p4.model == "deepseek-chat"
