from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    api_token: str
    anthropic_api_key: str | None = None
    finnhub_api_key: str | None = None
    edgar_user_agent: str = "Tartofu Research contact@example.com"

    # IBKR paper trading defaults (TWS=7497, IB Gateway=4002 for paper).
    ibkr_host: str = "127.0.0.1"
    ibkr_port: int = 7497
    ibkr_client_id: int = 17
    # Portfolio-gate limits.
    max_position_pct: float = 5.0
    max_new_trades_per_week: int = 3


settings = Settings()
