"""Compatibility entrypoint: creates and runs the Flask app via main.factory_app()."""
from main import create_app, init_db, run_server

app = create_app()
init_db(app)

if __name__ == "__main__":
    run_server(app)