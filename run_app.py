"""Compatibility entrypoint: creates and runs the Flask app via main.factory_app()."""
from main import create_app, init_db

app = create_app()
init_db(app)

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)