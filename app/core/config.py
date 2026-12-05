from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Connexion de l'application (role app_user, soumis à RLS)
    database_url: str
    # Connexion admin (migrations uniquement)
    database_admin_url: str


settings = Settings()
