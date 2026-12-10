"""Tests for the secure credential storage."""
import pytest

from aura.core import secrets
from aura.core.secrets import SecretStore, migrate_config_to_keyring


def _secure_backend_available() -> bool:
    """Whether a usable (working) OS keyring backend is present."""
    if not secrets.KEYRING_AVAILABLE:
        return False
    store = SecretStore()
    if not store.is_secure:
        return False
    try:
        stored = store.set("aura_test_probe", "probe")
        if stored:
            store.delete("aura_test_probe")
        return bool(stored)
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _secure_backend_available(),
    reason="no secure keyring backend available",
)


def test_secret_store_roundtrip(tmp_path):
    """Test storing and retrieving a credential."""
    store = SecretStore()

    # Store a credential
    success = store.set("test_provider", "test_key_12345")
    assert success is True

    # Retrieve the credential
    key = store.get("test_provider")
    assert key == "test_key_12345"

    # Delete the credential
    success = store.delete("test_provider")
    assert success is True

    # Verify it's gone
    key = store.get("test_provider")
    assert key is None


def test_secret_store_nonexistent():
    """Test retrieving a credential that doesn't exist."""
    store = SecretStore()

    key = store.get("nonexistent_provider")
    assert key is None


def test_migrate_config_to_keyring():
    """Test migrating API keys from config to keyring."""
    store = SecretStore()

    config_dict = {
        "ai": {
            "provider": "openai",
            "api_key": "sk-test-key-12345",
        },
        "providers": {
            "anthropic": {
                "api_key": "sk-ant-test-key-67890",
            }
        },
    }

    # Migrate
    migrated = migrate_config_to_keyring(config_dict, store)

    # Verify keys were moved to keyring
    assert store.get("openai") == "sk-test-key-12345"
    assert store.get("anthropic") == "sk-ant-test-key-67890"

    # Verify keys were removed from config
    assert migrated["ai"]["api_key"] == ""
    assert migrated["providers"]["anthropic"]["api_key"] == ""

    # Clean up
    store.delete("openai")
    store.delete("anthropic")


def test_secret_store_is_secure():
    """Test that is_secure reflects keyring availability."""
    store = SecretStore()
    # Just check the property exists and returns a bool
    assert isinstance(store.is_secure, bool)


def test_secret_store_list_providers():
    """Test listing providers with stored credentials."""
    store = SecretStore()

    # Initially empty
    providers = store.list_providers()
    assert isinstance(providers, list)

    # Add some credentials
    store.set("openai", "key1")
    store.set("anthropic", "key2")

    # List should include them
    providers = store.list_providers()
    assert "openai" in providers
    assert "anthropic" in providers

    # Clean up
    store.delete("openai")
    store.delete("anthropic")
