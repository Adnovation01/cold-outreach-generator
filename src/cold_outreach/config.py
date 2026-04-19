import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai

load_dotenv()

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise EnvironmentError(
        "GEMINI_API_KEY is not set. Copy .env.example to .env and add your key."
    )

MODEL_STRATEGY = "gemini-2.5-flash"
MODEL_COPYWRITING = "gemini-2.5-pro"
MODEL_COMPLIANCE = "gemini-2.5-flash"

OUTPUT_DIR = Path("output")


def make_client() -> genai.Client:
    return genai.Client(api_key=GEMINI_API_KEY)
