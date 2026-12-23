
from app.extensions import db


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(
        db.String(50),
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    order_id = db.Column(
        db.String(50),
        db.ForeignKey("orders.id"),
        nullable=False,
        index=True
    )
 
    amount_num = db.Column(
        db.Numeric(15, 2),
        nullable=False
    )

    method = db.Column(
        db.String(50),
        nullable=False
    )

    payment_date = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.now()
    )

    status = db.Column(
        db.String(30),
        nullable=False,
        server_default="Menunggu Approval"
    )

    snap_token = db.Column(
        db.String(255),
        nullable=True
    )

    snap_redirect_url = db.Column(
        db.String(500),
        nullable=True
    )

    midtrans_transaction_id = db.Column(
        db.String(100),
        nullable=True,
        index=True
    )

    midtrans_transaction_status = db.Column(
        db.String(50),
        nullable=True
    )

    midtrans_payment_type = db.Column(
        db.String(50),
        nullable=True
    )

    midtrans_fraud_status = db.Column(
        db.String(30),
        nullable=True
    )

    midtrans_notified_at = db.Column(
        db.DateTime,
        nullable=True
    )

    stock_restored_by_gateway = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.false()
    )

    user = db.relationship(
        "User",
        backref="payments"
    )

    order = db.relationship(
        "Order",
        backref="payments"
    )

    __table_args__ = (
        db.CheckConstraint(
            "amount_num >= 0",
            name="payments_amount_num_check" 
        ),
        db.Index(
            "idx_payments_user_id",
            "user_id"
        ),
    )
