"""Essai du modèle sans base de données: python -m scripts.try_llm "message" """
import sys
from datetime import date
from pathlib import Path

from app.agent.groq_llm import GroqLLM


def key_from_env_file() -> str | None:
    env = Path(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("GROQ_API_KEY="):
                return line.split("=", 1)[1].strip().strip("\"'") or None
    return None


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('Usage: python -m scripts.try_llm "message du client"')
    ex = GroqLLM(api_key=key_from_env_file()).extract(sys.argv[1], date.today())
    print(f"intent     : {ex.intent.value}\nlangue     : {ex.language}\n"
          f"confiance  : {ex.confidence}\nmontant    : {ex.amount}\ndate       : {ex.promised_date}")
