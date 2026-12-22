from app.extensions import db


class OrderCancellationRequest(db.Model):
    __tablename__ = "order_cancellation_requests"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    order_id = db.Column(
        db.String(50),
        db.ForeignKey("orders.id"),
        nullable=False,
        index=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    reason_category = db.Column(
        db.String(100),
        nullable=False
    )

    reason_detail = db.Column(
        db.String(500),
        nullable=True
    )

    previous_order_status = db.Column(
        db.String(30),
        nullable=False
    )

    # Nilai: 'Menunggu Persetujuan', 'Disetujui', 'Ditolak', 'Dibatalkan Otomatis'
    status = db.Column(
        db.String(30),
        nullable=False,
        default="Menunggu Persetujuan",
        index=True
    )

    stock_restored = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.false()
    )

    admin_decision_note = db.Column(
        db.String(500),
        nullable=True
    )

    reviewed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=True
    )

    reviewed_at = db.Column(
        db.DateTime,
        nullable=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.now()
    )

    order = db.relationship(
        "Order",
        backref=db.backref("cancellation_requests", lazy=True)
    )

    user = db.relationship(
        "User",
        foreign_keys=[user_id],
        backref="cancellation_requests"
    )

    reviewer = db.relationship(
        "User",
        foreign_keys=[reviewed_by]
    )

    __table_args__ = (
        db.Index(
            "uq_order_cancellation_pending_order_id",
            "order_id",
            unique=True,
            postgresql_where=db.text("status = 'Menunggu Persetujuan'"),
            sqlite_where=db.text("status = 'Menunggu Persetujuan'"),
        ),
    )
