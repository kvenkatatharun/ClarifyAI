from flask import Flask, jsonify
from flask_cors import CORS

from config import Config
from routes.ai_analysis import ai_bp
from routes.auth import auth_bp
from routes.dashboard import dashboard_bp
from routes.developers import developers_bp
from routes.email_settings import email_settings_bp
from routes.projects import projects_bp
from routes.workspace import workspace_bp


def create_app() -> Flask:
    app = Flask(__name__)

    allowed_origins = Config.allowed_cors_origins()
    CORS(
        app,
        resources={r"/api/*": {"origins": allowed_origins}},
        supports_credentials=False,
        allow_headers=["Content-Type", "Authorization"],
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    )

    app.register_blueprint(auth_bp)
    app.register_blueprint(email_settings_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(developers_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(workspace_bp)
    app.register_blueprint(ai_bp)

    @app.after_request
    def add_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health():
        missing = Config.missing_keys()
        return (
            jsonify(
                {
                    "status": "ok" if not missing else "misconfigured",
                    "missing_config": missing,
                    "timezone": Config.TIMEZONE,
                    "frontend_origin": Config.FRONTEND_URL,
                }
            ),
            200 if not missing else 503,
        )

    return app


app = create_app()

if __name__ == "__main__":
    try:
        from ai_service import recover_stale_ai_runs
        from supabase_client import create_admin_client

        recover_stale_ai_runs(create_admin_client(), mark_interrupted=True)
    except Exception:
        pass
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)
