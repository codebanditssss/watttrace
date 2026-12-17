"""Production entry point. Never serve this app without its access gate."""
from .hosting import create_deployment_app

app = create_deployment_app()
