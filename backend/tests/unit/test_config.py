"""Configuration behaviour that other modules rely on."""

from __future__ import annotations

from mediaflow.core.config import ModelRole, Settings


def test_every_model_role_resolves(settings: Settings) -> None:
    for role in ModelRole:
        assert settings.model_for_role(role)


def test_model_roles_are_configurable_without_touching_agents() -> None:
    settings = Settings(model_role_quality="some-other-model")
    assert settings.model_for_role(ModelRole.QUALITY) == "some-other-model"
    assert settings.model_for_role(ModelRole.FAST) != "some-other-model"


def test_relative_sqlite_path_is_anchored_to_the_repository() -> None:
    settings = Settings(database_url="sqlite+aiosqlite:///./data/mediaflow.db")
    # Otherwise the API and the worker could open different databases.
    assert "/data/mediaflow.db" in settings.database_url
    assert "./data" not in settings.database_url


def test_redacted_config_never_leaks_a_secret() -> None:
    settings = Settings(gemini_api_key="super-secret-value", news_api_key="")
    redacted = settings.redacted()
    assert redacted["gemini_api_key"] == "***set***"
    assert redacted["news_api_key"] is None
    assert "super-secret-value" not in str(redacted)


def test_the_news_key_is_accepted_under_either_name() -> None:
    """NEWSAPI_KEY was the Phase 2 name; renaming it must not break an .env."""
    assert Settings(NEWS_API_KEY="a").news_api_key.get_secret_value() == "a"
    assert Settings(NEWSAPI_KEY="b").news_api_key.get_secret_value() == "b"


def test_cors_origins_parse_into_a_list(settings: Settings) -> None:
    assert "http://127.0.0.1:3000" in settings.cors_origin_list
