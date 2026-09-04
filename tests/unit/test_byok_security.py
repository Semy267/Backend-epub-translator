import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.core.security_crypto import encrypt_credential, decrypt_credential, mask_credential
from app.api.projects import format_project_response
from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.repositories.project_repository import ProjectRepository
from app.providers.factory import get_provider_for_project, OpenAIProvider, QwenNvidiaProvider, FallbackProvider


def test_crypto_encryption_and_decryption():
    raw_key = "sk-proj-123456789abcdefghijklmnopqrstuvwxyz"
    
    # Encrypt
    encrypted = encrypt_credential(raw_key)
    assert encrypted != ""
    assert encrypted != raw_key
    assert len(encrypted) > len(raw_key)

    # Decrypt
    decrypted = decrypt_credential(encrypted)
    assert decrypted == raw_key

    # None and empty
    assert encrypt_credential(None) == ""
    assert encrypt_credential("") == ""
    assert decrypt_credential(None) is None
    assert decrypt_credential("") is None
    assert decrypt_credential("invalid-tampered-token") is None


def test_crypto_masking():
    assert mask_credential(None) is None
    assert mask_credential("") is None
    assert mask_credential("short") is None
    
    raw_key = "sk-proj-abc1234567890xyz"
    masked = mask_credential(raw_key)
    assert masked is not None
    assert masked.startswith("sk-pro")
    assert masked.endswith("0xyz")
    assert "••••••••" in masked
    assert raw_key not in masked


@pytest.mark.anyio
async def test_project_repository_encrypts_api_key():
    mock_session = AsyncMock()
    repo = ProjectRepository(mock_session)

    create_data = ProjectCreate(
        name="Test BYOK Book",
        source_language="English",
        target_language="Indonesian",
        llm_provider="openai",
        llm_model="gpt-4o",
        api_key="sk-test-secret-key-9999",
        api_base_url="https://api.openai.com/v1"
    )

    created_project = await repo.create(create_data)
    
    # Must NOT have raw api_key field persisted
    assert not hasattr(created_project, "api_key")
    # Must store encrypted key
    assert created_project.encrypted_api_key is not None
    assert created_project.encrypted_api_key != "sk-test-secret-key-9999"
    # Decrypting should recover original secret
    assert decrypt_credential(created_project.encrypted_api_key) == "sk-test-secret-key-9999"
    assert created_project.llm_provider == "openai"
    assert created_project.llm_model == "gpt-4o"
    assert created_project.api_base_url == "https://api.openai.com/v1"


@pytest.mark.anyio
async def test_project_repository_updates_api_key():
    mock_session = AsyncMock()
    repo = ProjectRepository(mock_session)

    project = Project(
        id=uuid.uuid4(),
        name="Old Book",
        source_language="English",
        target_language="Indonesian",
        llm_provider="nvidia",
        encrypted_api_key=None
    )

    update_data = ProjectUpdate(
        llm_provider="openai",
        llm_model="gpt-4o-mini",
        api_key="sk-new-updated-key-1234"
    )

    updated_project = await repo.update(project, update_data)
    assert updated_project.llm_provider == "openai"
    assert updated_project.llm_model == "gpt-4o-mini"
    assert updated_project.encrypted_api_key is not None
    assert decrypt_credential(updated_project.encrypted_api_key) == "sk-new-updated-key-1234"


from datetime import datetime, timezone

def test_format_project_response_masks_credentials():
    raw_key = "sk-proj-999888777666555444333"
    now = datetime.now(timezone.utc)
    project = Project(
        id=uuid.uuid4(),
        name="Masking Test Book",
        source_language="English",
        target_language="Indonesian",
        status="DRAFT",
        submit_kind="REPLACE",
        llm_provider="openai",
        llm_model="gpt-4o",
        encrypted_api_key=encrypt_credential(raw_key),
        api_base_url="https://api.openai.com/v1",
        created_at=now,
        updated_at=now,
    )

    response = format_project_response(project)
    
    assert response.has_custom_api_key is True
    assert response.masked_api_key is not None
    assert raw_key not in response.masked_api_key
    assert response.masked_api_key.startswith("sk-pro")
    # Verify response schema dictionary has no plaintext or encrypted key field
    resp_dict = response.model_dump()
    assert "api_key" not in resp_dict
    assert "encrypted_api_key" not in resp_dict


def test_get_provider_for_project_openai():
    raw_key = "sk-custom-openai-token"
    project = Project(
        id=uuid.uuid4(),
        name="OpenAI Project",
        source_language="English",
        target_language="Indonesian",
        llm_provider="openai",
        llm_model="gpt-4o-mini",
        encrypted_api_key=encrypt_credential(raw_key),
        api_base_url="https://custom.openai.proxy/v1"
    )

    provider = get_provider_for_project(project)
    assert isinstance(provider, OpenAIProvider)
    assert provider.api_key == raw_key
    assert provider.model == "gpt-4o-mini"
    assert provider.base_url == "https://custom.openai.proxy/v1"


def test_get_provider_for_project_default_nvidia():
    project = Project(
        id=uuid.uuid4(),
        name="Nvidia Project",
        source_language="English",
        target_language="Indonesian",
        llm_provider="nvidia"
    )

    provider = get_provider_for_project(project)
    assert isinstance(provider, (QwenNvidiaProvider, FallbackProvider))
