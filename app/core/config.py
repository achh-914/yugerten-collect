from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Connexion de l'application (role app_user, soumis à RLS)
    database_url: str
    # Connexion admin (migrations uniquement)
    database_admin_url: str

    # Clé de signature des cookies de session (>= 32 caractères aléatoires).
    # Générer: python -c "import secrets; print(secrets.token_urlsafe(48))"
    secret_key: str | None = None
    # Cookie réservé à HTTPS. Mettre COOKIE_SECURE=false SEULEMENT en local (http).
    cookie_secure: bool = True
    session_hours: int = 12

    # LLM (API compatible OpenAI). Clé: JAMAIS dans Git, seulement dans .env
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str | None = None
    llm_model: str = "openai/gpt-oss-120b"
    llm_timeout: float = 20.0


settings = Settings()
