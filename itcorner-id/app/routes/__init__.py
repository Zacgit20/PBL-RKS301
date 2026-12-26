from flask import session

from app.extensions import db
from app.models import User
from app.utils.profile_photo import get_user_initials

from .main import main_bp
from .auth import auth_bp
from .customer import customer_bp
from .admin import admin_bp


def register_blueprints(app):
    app.jinja_env.filters["initials"] = get_user_initials

    @app.context_processor
    def inject_current_user_avatar():
        user_id = session.get("user_id")
        if not user_id:
            return {"current_user_profile_photo": None}
        user = db.session.get(User, user_id)
        return {
            "current_user_profile_photo": user.profile_photo if user else None
        }

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(customer_bp)
    app.register_blueprint(admin_bp)