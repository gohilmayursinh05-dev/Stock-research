from stock_research.config import Settings


def test_settings_defaults() -> None:
    settings = Settings(
        finnhub_api_key="test-key",
        database_url="postgresql://user:pass@localhost/db",
    )
    assert settings.finnhub_base_url == "https://finnhub.io/api/v1"
