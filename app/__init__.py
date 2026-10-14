"""Transaction categorizer server."""

from app.config import load_environment


# Load project-local settings before any service constructs an OpenAI client.
# Existing process environment variables retain precedence over .env values.
load_environment()
