
from flask import (
    Blueprint,
    abort,
    current_app,
    render_template,
    redirect,
    url_for,
    session,
    request,
    jsonify,
    flash,
    send_file
)

from pathlib import Path
from decimal import Decimal
from uuid import uuid4
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError

from app.extensions import db, limiter, csrf
from app.models import (
    Product, User, UserAddress, Order, OrderItem,
    OrderCancellationRequest, Payment, PaymentProof, ProductReview
)
from app.utils import format_rupiah, format_wib_datetime
from app.utils.cancellations import (
    CANCELLATION_REASON_CATEGORIES,
    MANUAL_EXPIRY_REASON_CATEGORY,
    apply_manual_order_expiry,
    evaluate_cancellation_eligibility,
    is_manual_payment_expired,
    restore_order_stock_once,
)
from app.utils.midtrans_service import (
    MIDTRANS_PAYMENT_METHOD,
    apply_midtrans_notification,
    execute_snap_token_singleflight,
    get_midtrans_signature_key,
    get_midtrans_snap_js_url,
    is_midtrans_available,
    poll_and_sync_midtrans_status,
)
from app.utils.notifications import (
    build_order_notification,
    get_customer_order_notifications,
)
from app.utils.shipping import build_shipping_summary
from app.utils.invoice_pdf import generate_order_invoice_pdf


customer_bp = Blueprint('customer', __name__)


def _sanitize_cart_items(raw_items):
    """Normalisasi list item keranjang agar hanya berisi product_id & quantity positif."""
    if not isinstance(raw_items, list):
        return []

    sanitized = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        try:
            product_id = int(item.get('product_id'))
            quantity = int(item.get('quantity'))
            if product_id <= 0 or quantity <= 0:
                continue
            sanitized.append({
                'product_id': product_id,
                'quantity': quantity
            })
        except (TypeError, ValueError):
            continue
    return sanitized


def _get_session_cart():
    """Ambil dan validasi struktur keranjang dari session."""
    raw_cart = session.get('cart', [])

    if not isinstance(raw_cart, list):
        session['cart'] = []
        return []

    valid_items = _sanitize_cart_items(raw_cart)

    if valid_items != raw_cart:
        session['cart'] = valid_items

    return valid_items


def merge_and_validate_cart(base_items, incoming_items=None):
    """Gabungkan item keranjang tanpa duplikasi serta validasi status dan stok di DB."""
    merged_quantities = {}
    ordered_ids = []

    for source in (base_items or []), (incoming_items or []):
        for item in _sanitize_cart_items(source):
            pid = item['product_id']
            if pid not in merged_quantities:
                merged_quantities[pid] = 0
                ordered_ids.append(pid)
            merged_quantities[pid] += item['quantity']

    if not ordered_ids:
        return [], []

    product_rows = Product.query.filter(Product.id.in_(ordered_ids)).all()
    products = {product.id: product for product in product_rows}

    validated = []
    warnings = []

    for pid in ordered_ids:
        product = products.get(pid)
        if not product or not product.is_active or product.stock <= 0:
            name = product.name if product else f"ID {pid}"
            warnings.append(
                f"Produk {name} tidak lagi tersedia dan dihapus dari keranjang."
            )
            continue

        qty = merged_quantities[pid]
        if qty > product.stock:
            qty = product.stock
            warnings.append(
                f"Jumlah {product.name} disesuaikan ke stok tersedia ({product.stock} unit)."
            )

        validated.append({
            'product_id': pid,
            'quantity': qty
        })

    return validated, warnings


def _add_product_to_cart(product_id, quantity):
    """Validasi produk dan stok sebelum menambah keranjang."""
    product = db.session.get(Product, product_id)

    if not product or not product.is_active:
        return False, "Produk tidak tersedia."

    if product.stock <= 0:
        return False, "Stok produk habis."

    cart_items = _get_session_cart()

    existing_item = next(
        (
            item for item in cart_items
            if item['product_id'] == product_id
        ),
        None
    )

    current_quantity = (
        existing_item['quantity'] if existing_item else 0
    )

    if current_quantity + quantity > product.stock:
        return False, (
            f"Stok tersedia hanya {product.stock} unit."
        )

    if existing_item:
        existing_item['quantity'] += quantity
    else:
        cart_items.append({
            'product_id': product_id,
            'quantity': quantity
        })

    session['cart'] = cart_items
    session.modified = True

    return True, "Produk berhasil ditambahkan."


# =========================
# DETAIL PRODUK
# =========================

@customer_bp.route('/detail/<int:product_id>')
def detail(product_id):
    product = db.session.get(Product, product_id)

    if not product or not product.is_active:
        return redirect(url_for('main.home'))

    # Pastikan gambar benar-benar berada di folder upload produk.
    image_url = None
    if product.image:
        upload_dir = (
            Path(current_app.static_folder) / 'uploads' / 'products'
        ).resolve()
        image_path = (
            Path(current_app.static_folder) / product.image
        ).resolve()

        if image_path.is_relative_to(upload_dir) and image_path.is_file():
            image_url = url_for('static', filename=product.image)

    product_data = {
        'id': product.id,
        'sku': product.sku,
        'name': product.name,
        'category': product.category,
        'brand': product.brand,
        'price_num': product.price_num,
        'price': format_rupiah(product.price_num),
        'stock': product.stock,
        'description': product.description,
        'is_promo': product.is_promo,
        'image': product.image,
        'image_url': image_url,
        'specs': product.specs
    }

    reviews = (
        ProductReview.query
        .join(OrderItem, ProductReview.order_item_id == OrderItem.id)
        .filter(OrderItem.product_id == product.id)
        .order_by(ProductReview.created_at.desc())
        .all()
    )

    review_user = None
    eligible_order_items = []

    if session.get('user_id'):
        review_user = db.session.get(User, session.get('user_id'))

    if (
        review_user
        and review_user.status == 'Aktif'
        and review_user.role == 'Pelanggan'
    ):
        reviewed_item_ids = {
            review.order_item_id for review in reviews
        }

        eligible_order_items = (
            db.session.query(OrderItem)
            .join(Order, Order.id == OrderItem.order_id)
            .join(Payment, Payment.order_id == Order.id)
            .filter(
                OrderItem.product_id == product.id,
                Order.user_id == review_user.id,
                Order.status != 'Dibatalkan',
                Payment.user_id == review_user.id,
                Payment.status == 'Disetujui'
            )
            .distinct()
            .all()
        )

        eligible_order_items = [
            item for item in eligible_order_items
            if item.id not in reviewed_item_ids
        ]

    average_rating = (
        sum(review.rating for review in reviews) / len(reviews)
        if reviews else 0
    )

    return render_template(
        'detail.html',
        product=product_data,
        product_specifications=product.specifications,
        reviews=reviews,
        average_rating=average_rating,
        eligible_order_items=eligible_order_items
    )




# =========================
# PRODUCT REVIEWS (FR-005)
# =========================

@customer_bp.route(
    '/detail/<int:product_id>/review/<int:order_item_id>',
    methods=['POST']
)
@limiter.limit("5 per minute", methods=["POST"])
def submit_product_review(product_id, order_item_id):
    user_id = session.get('user_id')

    if not user_id:
        flash("Silakan login untuk memberikan ulasan.", "warning")
        return redirect(url_for('auth.login'))

    user = db.session.get(User, user_id)

    if (
        user is None
        or user.status != 'Aktif'
        or user.role != 'Pelanggan'
    ):
        flash("Akun tidak memiliki izin untuk memberikan ulasan.", "danger")
        return redirect(url_for('customer.detail', product_id=product_id))

    product = db.session.get(Product, product_id)

    if product is None or not product.is_active:
        return redirect(url_for('main.home'))

    # Verifikasi item pembelian, pemilik pesanan, dan pembayaran.
    verified_item = (
        db.session.query(OrderItem)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Payment, Payment.order_id == Order.id)
        .filter(
            OrderItem.id == order_item_id,
            OrderItem.product_id == product_id,
            Order.user_id == user.id,
            Order.status != 'Dibatalkan',
            Payment.user_id == user.id,
            Payment.status == 'Disetujui'
        )
        .first()
    )

    if verified_item is None:
        flash(
            "Ulasan hanya dapat diberikan untuk pembelian milik Anda "
            "yang pembayarannya telah disetujui.",
            "danger"
        )
        return redirect(url_for('customer.detail', product_id=product_id))

    # Satu item pembelian hanya boleh memiliki satu ulasan.
    existing_review = ProductReview.query.filter_by(
        order_item_id=order_item_id
    ).first()

    if existing_review:
        flash("Item pembelian ini sudah memiliki ulasan.", "warning")
        return redirect(url_for('customer.detail', product_id=product_id))

    try:
        rating = int(request.form.get('rating', ''))
    except (TypeError, ValueError):
        rating = 0

    comment = (request.form.get('comment') or '').strip()

    if rating < 1 or rating > 5:
        flash("Rating harus bernilai 1 sampai 5.", "danger")
        return redirect(url_for('customer.detail', product_id=product_id))

    if not comment or len(comment) > 1000:
        flash("Komentar wajib diisi dan maksimal 1.000 karakter.", "danger")
        return redirect(url_for('customer.detail', product_id=product_id))

    review = ProductReview(
        order_item_id=verified_item.id,
        user_id=user.id,
        rating=rating,
        comment=comment
    )

    try:
        db.session.add(review)
        db.session.commit()
        flash("Ulasan berhasil dikirim.", "success")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Gagal menyimpan ulasan produk.")
        flash("Ulasan gagal disimpan. Silakan coba kembali.", "danger")

    return redirect(url_for('customer.detail', product_id=product_id))


@customer_bp.route(
    '/detail/<int:product_id>/review/<int:review_id>/edit',
    methods=['POST']
)
@limiter.limit("5 per minute", methods=["POST"])
def edit_product_review(product_id, review_id):
    user_id = session.get('user_id')

    if not user_id:
        flash("Silakan login untuk mengedit ulasan.", "warning")
        return redirect(url_for('auth.login'))

    user = db.session.get(User, user_id)

    if (
        user is None
        or user.status != 'Aktif'
        or user.role != 'Pelanggan'
    ):
        flash("Akun tidak memiliki izin untuk mengedit ulasan.", "danger")
        return redirect(url_for('customer.detail', product_id=product_id))

    product = db.session.get(Product, product_id)

    if product is None or not product.is_active:
        return redirect(url_for('main.home'))

    # Verifikasi kepemilikan ulasan, produk, pesanan, dan pembayaran.
    review = (
        db.session.query(ProductReview)
        .join(OrderItem, ProductReview.order_item_id == OrderItem.id)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Payment, Payment.order_id == Order.id)
        .filter(
            ProductReview.id == review_id,
            ProductReview.user_id == user.id,
            OrderItem.product_id == product_id,
            Order.user_id == user.id,
            Order.status != 'Dibatalkan',
            Payment.user_id == user.id,
            Payment.status == 'Disetujui'
        )
        .first()
    )

    if review is None:
        flash("Ulasan tidak ditemukan atau Anda tidak memiliki akses.", "danger")
        return redirect(url_for('customer.detail', product_id=product_id))

    try:
        rating = int(request.form.get('rating', ''))
    except (TypeError, ValueError):
        rating = 0

    comment = (request.form.get('comment') or '').strip()

    if rating < 1 or rating > 5:
        flash("Rating harus bernilai 1 sampai 5.", "danger")
        return redirect(url_for('customer.detail', product_id=product_id))

    if not comment or len(comment) > 1000:
        flash("Komentar wajib diisi dan maksimal 1.000 karakter.", "danger")
        return redirect(url_for('customer.detail', product_id=product_id))

    try:
        review.rating = rating
        review.comment = comment
        db.session.commit()
        flash("Ulasan berhasil diperbarui.", "success")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Gagal memperbarui ulasan produk.")
        flash("Ulasan gagal diperbarui. Silakan coba kembali.", "danger")

    return redirect(url_for('customer.detail', product_id=product_id))


# =========================
# KERANJANG
# =========================

@customer_bp.route('/cart', methods=['GET', 'POST'])
def cart():
    session.pop('_checkout_items', None)
    session.pop('_checkout_mode', None)

    if request.method == 'POST':
        try:
            product_id = int(request.form.get('product_id', ''))
            quantity = int(request.form.get('quantity', 1))

            if product_id <= 0 or quantity <= 0:
                raise ValueError

        except (TypeError, ValueError):
            flash("Data produk atau jumlah tidak valid.", "error")
            return redirect(url_for('customer.cart'))

        success, message = _add_product_to_cart(
            product_id,
            quantity
        )

        flash(message, "success" if success else "error")

        return redirect(url_for('customer.cart'))

    raw_cart = _get_session_cart()
    cart_items, cart_warnings = merge_and_validate_cart(raw_cart)
    if cart_items != raw_cart:
        session['cart'] = cart_items
        session.modified = True
    for warning_msg in cart_warnings:
        flash(warning_msg, "warning")

    product_ids = [
        item['product_id'] for item in cart_items
    ]

    products = {}

    if product_ids:
        product_rows = Product.query.filter(
            Product.id.in_(product_ids),
            Product.is_active.is_(True)
        ).all()

        products = {
            product.id: product
            for product in product_rows
        }

    displayed_items = []
    total_price = 0

    for item in cart_items:
        product = products.get(item['product_id'])

        if not product:
            continue

        quantity = item['quantity']
        item_total = product.price_num * quantity
        total_price += item_total

        product_data = {
            'id': product.id,
            'sku': product.sku,
            'name': product.name,
            'category': product.category,
            'brand': product.brand,
            'price_num': product.price_num,
            'price': format_rupiah(product.price_num),
            'stock': product.stock,
            'description': product.description,
            'image': product.image
        }

        displayed_items.append({
            'product': product_data,
            'quantity': quantity,
            'subtotal': format_rupiah(item_total)
        })

    cart_count = sum(
        item['quantity'] for item in displayed_items
    )

    # Rekomendasi produk aktif yang belum ada di keranjang
    recommendation_query = Product.query.filter(
        Product.is_active.is_(True),
        Product.stock > 0
    )

    if product_ids:
        recommendation_query = recommendation_query.filter(
            ~Product.id.in_(product_ids)
        )

    recommendations = (
        recommendation_query
        .order_by(Product.updated_at.desc())
        .limit(3)
        .all()
    )

    return render_template(
        'cart.html',
        items=displayed_items,
        total=format_rupiah(total_price),
        cart_count=cart_count,
        recommendations=recommendations
    )


# =========================
# JUMLAH KERANJANG TERBARU
# =========================

@customer_bp.route('/cart-count', methods=['GET'])
def get_cart_count():
    raw_cart = _get_session_cart()
    cart_items, cart_warnings = merge_and_validate_cart(raw_cart)
    if cart_items != raw_cart:
        session['cart'] = cart_items
        session.modified = True
    for warning_msg in cart_warnings:
        flash(warning_msg, "warning")

    response = jsonify({
        'cart_count': sum(
            item['quantity'] for item in cart_items
        )
    })
    response.headers['Cache-Control'] = 'no-store'

    return response


# =========================
# TAMBAH KE KERANJANG
# =========================

@customer_bp.route('/add-to-cart', methods=['POST'])
def add_to_cart():
    try:
        product_id = int(request.form.get('product_id', ''))
        quantity = int(request.form.get('quantity', 1))

        if product_id <= 0 or quantity <= 0:
            raise ValueError

    except (TypeError, ValueError):
        return jsonify({
            'error': 'Input produk atau jumlah tidak valid.'
        }), 400

    success, message = _add_product_to_cart(
        product_id,
        quantity
    )

    if not success:
        return jsonify({
            'error': message
        }), 400

    cart_items = _get_session_cart()

    return jsonify({
        'status': 'success',
        'message': message,
        'cart_count': sum(
            item['quantity'] for item in cart_items
        )
    })


# =========================
# UBAH KUANTITAS KERANJANG
# =========================

@customer_bp.route('/update-cart', methods=['POST'])
def update_cart():
    try:
        product_id = int(request.form.get('product_id', ''))
        action = request.form.get('action')

        if product_id <= 0 or action not in (
            'increase', 'decrease'
        ):
            raise ValueError

    except (TypeError, ValueError):
        return jsonify({
            'error': 'Input tidak valid.'
        }), 400

    cart_items = _get_session_cart()

    item = next(
        (
            item for item in cart_items
            if item['product_id'] == product_id
        ),
        None
    )

    if not item:
        return jsonify({
            'error': 'Produk tidak ditemukan di keranjang.'
        }), 404

    product = db.session.get(Product, product_id)

    if not product or not product.is_active:
        return jsonify({
            'error': 'Produk tidak tersedia.'
        }), 404

    if action == 'increase':
        if item['quantity'] >= product.stock:
            return jsonify({
                'error': f"Stok maksimal {product.stock} unit."
            }), 400

        item['quantity'] += 1

    elif action == 'decrease':
        if item['quantity'] > 1:
            item['quantity'] -= 1

    session['cart'] = cart_items
    session.modified = True

    return jsonify({
        'status': 'success',
        'cart_count': sum(
            entry['quantity'] for entry in cart_items
        )
    })


# =========================
# HAPUS PRODUK DARI KERANJANG
# =========================

@customer_bp.route('/remove-from-cart', methods=['POST'])
def remove_from_cart():
    try:
        product_id = int(request.form.get('product_id', ''))

        if product_id <= 0:
            raise ValueError

    except (TypeError, ValueError):
        return jsonify({
            'error': 'ID produk tidak valid.'
        }), 400

    cart_items = _get_session_cart()

    session['cart'] = [
        item for item in cart_items
        if item['product_id'] != product_id
    ]

    session.modified = True

    return jsonify({
        'status': 'success',
        'cart_count': sum(
            item['quantity'] for item in session['cart']
        )
    })



# =========================
# CHECKOUT
# =========================

SHIPPING_FEE = Decimal("35000")


@customer_bp.route('/buy-now', methods=['POST'])
def buy_now():
    if 'user_id' not in session:
        flash("Silakan login terlebih dahulu.", "warning")
        return redirect(url_for('auth.login'))

    try:
        product_id = int(request.form.get('product_id', ''))
        quantity = int(request.form.get('quantity', 1))

        if product_id <= 0 or quantity <= 0:
            raise ValueError

    except (TypeError, ValueError):
        flash("Data pembelian tidak valid.", "danger")
        return redirect(url_for('main.home'))

    product = db.session.get(Product, product_id)

    if not product or not product.is_active:
        flash("Produk tidak tersedia.", "warning")
        return redirect(url_for('main.home'))

    if quantity > product.stock:
        flash(
            f"Stok tersedia hanya {product.stock} unit.",
            "warning"
        )
        return redirect(
            url_for('customer.detail', product_id=product_id)
        )

    session['_checkout_items'] = [{
        'product_id': product_id,
        'quantity': quantity
    }]
    session['_checkout_mode'] = 'direct'
    session.modified = True

    return redirect(url_for('customer.checkout'))


@customer_bp.route('/checkout', methods=['GET', 'POST'])
@limiter.limit("5 per minute", methods=["POST"])
def checkout():
    if 'user_id' not in session:
        flash("Silakan login terlebih dahulu.", "warning")
        return redirect(url_for('auth.login'))

    # Checkout biasa menggunakan keranjang utama.
    if request.method == 'GET' and session.get('_checkout_mode') != 'direct':
        session.pop('_checkout_items', None)
        session['_checkout_mode'] = 'cart'

    # Pilih sumber barang sesuai mode checkout.
    if session.get('_checkout_mode') == 'direct':
        cart_items = session.get('_checkout_items', [])
    else:
        raw_cart = _get_session_cart()
        cart_items, cart_warnings = merge_and_validate_cart(raw_cart)
        if cart_items != raw_cart:
            session['cart'] = cart_items
            session.modified = True
        for warning_msg in cart_warnings:
            flash(warning_msg, "warning")

    if not cart_items:
        flash("Tidak ada produk untuk checkout.", "warning")
        return redirect(url_for('customer.cart'))

    if request.method == 'GET':
        product_ids = [item['product_id'] for item in cart_items]

        products = Product.query.filter(
            Product.id.in_(product_ids),
            Product.is_active.is_(True)
        ).all()

        product_map = {product.id: product for product in products}
        items = []
        subtotal = Decimal("0")

        for cart_item in cart_items:
            product = product_map.get(cart_item['product_id'])

            if product is None:
                flash("Ada produk yang sudah tidak tersedia.", "warning")
                return redirect(url_for('customer.cart'))

            quantity = cart_item['quantity']

            if quantity > product.stock:
                flash(
                    f"Stok {product.name} tidak mencukupi. "
                    f"Stok tersedia: {product.stock}.",
                    "warning"
                )
                return redirect(url_for('customer.cart'))

            item_subtotal = product.price_num * quantity
            subtotal += item_subtotal

            items.append({
                'product': product,
                'quantity': quantity,
                'subtotal': item_subtotal
            })

        total = subtotal + SHIPPING_FEE
        saved_addresses = UserAddress.query.filter_by(
            user_id=session['user_id']
        ).order_by(
            UserAddress.is_default.desc(),
            UserAddress.created_at.desc()
        ).all()

        return render_template(
            'checkout.html',
            items=items,
            subtotal=subtotal,
            shipping_fee=SHIPPING_FEE,
            total=total,
            current_user=db.session.get(User, session['user_id']),
            saved_addresses=saved_addresses,
            midtrans_enabled=is_midtrans_available()
        )

    # Pastikan akun masih aktif
    user = db.session.get(User, session.get('user_id'))

    if user is None or user.status != 'Aktif':
        session.clear()
        flash("Sesi tidak valid. Silakan login kembali.", "warning")
        return redirect(url_for('auth.login'))

    # Ambil dan validasi catatan opsional untuk penjual.
    customer_note = request.form.get("catatan", "").strip()

    if len(customer_note) > 500:
        flash("Catatan untuk penjual maksimal 500 karakter.", "danger")
        return redirect(url_for("customer.checkout"))

    customer_note = customer_note or None

    # Ambil alamat tersimpan atau alamat baru.
    address_id = request.form.get("address_id", "").strip()
    save_as_default = False

    if address_id:
        try:
            address_id = int(address_id)
        except (TypeError, ValueError):
            flash("Pilihan alamat tidak valid.", "danger")
            return redirect(url_for("customer.checkout"))

        # Cegah IDOR: alamat wajib milik pengguna yang login.
        selected_address = UserAddress.query.filter_by(
            id=address_id,
            user_id=user.id
        ).first()

        if selected_address is None:
            flash("Alamat tidak ditemukan atau bukan milik akun Anda.", "danger")
            return redirect(url_for("customer.checkout"))

        recipient_name = selected_address.recipient_name
        recipient_phone = selected_address.recipient_phone
        shipping_address = selected_address.address
        province = selected_address.province
        city = selected_address.city
        district = selected_address.district
        postal_code = selected_address.postal_code

    else:
        recipient_name = request.form.get("nama_penerima", "").strip()
        recipient_phone = request.form.get("telepon", "").strip()
        shipping_address = request.form.get("alamat_lengkap", "").strip()
        province = request.form.get("provinsi", "").strip()
        city = request.form.get("kota", "").strip()
        district = request.form.get("kecamatan", "").strip()
        postal_code = request.form.get("kode_pos", "").strip()

        save_as_default = (
            request.form.get("simpan_utama") in ("on", "1", "true")
        )

    phone_digits = (
        recipient_phone[1:]
        if recipient_phone.startswith("+")
        else recipient_phone
    )

    if not phone_digits.isdigit() or not 8 <= len(phone_digits) <= 13:
        flash(
            "Nomor telepon harus terdiri dari 8–13 digit, boleh diawali tanda +.",
            "danger"
        )
        return redirect(url_for("customer.checkout"))

    payment_method = request.form.get("metode_pembayaran", "").strip()

    required_fields = [
        recipient_name,
        recipient_phone,
        shipping_address,
        province,
        city,
        district,
        postal_code,
        payment_method
    ]

    if not all(required_fields):
        flash("Semua data pengiriman dan pembayaran wajib diisi.", "danger")
        return redirect(url_for("customer.checkout"))

    if (
        len(recipient_name) > 100
        or len(recipient_phone) > 20
        or len(shipping_address) > 500
        or len(province) > 100
        or len(city) > 100
        or len(district) > 100
        or len(postal_code) != 5
        or not postal_code.isdigit()
    ):
        flash("Data pengiriman tidak valid. Periksa kembali formulir.", "danger")
        return redirect(url_for("customer.checkout"))

    allowed_payment_methods = {
        "Transfer BCA",
        "Transfer Mandiri",
        "Transfer BRI"
    }
    if is_midtrans_available():
        allowed_payment_methods.add(MIDTRANS_PAYMENT_METHOD)

    if payment_method not in allowed_payment_methods:
        flash("Metode pembayaran tidak valid.", "danger")
        return redirect(url_for("customer.checkout"))

    # Gabungkan produk yang sama agar quantity tidak bisa terhitung terpisah
    quantities = {}

    for item in cart_items:
        product_id = item['product_id']
        quantities[product_id] = quantities.get(product_id, 0) + item['quantity']

    order_id = None

    try:
        # Kunci baris produk selama transaksi untuk mencegah overselling
        products = Product.query.filter(
            Product.id.in_(list(quantities.keys())),
            Product.is_active.is_(True)
        ).with_for_update().all()

        product_map = {product.id: product for product in products}

        if len(product_map) != len(quantities):
            flash("Ada produk yang tidak tersedia. Periksa keranjang.", "warning")
            return redirect(url_for('customer.cart'))

        subtotal = Decimal("0")
        order_items = []

        for product_id, quantity in quantities.items():
            product = product_map[product_id]

            if quantity > product.stock:
                db.session.rollback()
                flash(
                    f"Stok {product.name} tidak mencukupi. "
                    f"Stok tersedia: {product.stock}.",
                    "warning"
                )
                return redirect(url_for('customer.cart'))

            item_price = product.price_num
            subtotal += item_price * quantity

            order_items.append(
                OrderItem(
                    product_id=product.id,
                    quantity=quantity,
                    price_at_purchase=item_price
                )
            )

        total_amount = subtotal + SHIPPING_FEE
        order_id = f"ORD-{uuid4().hex[:12].upper()}"
        payment_id = f"PAY-{uuid4().hex[:12].upper()}"

        order = Order(
            id=order_id,
            user_id=user.id,
            total_amount=total_amount,
            shipping_fee=SHIPPING_FEE,
            status="Menunggu Pembayaran",
            recipient_name=recipient_name,
            recipient_phone=recipient_phone,
            shipping_address=shipping_address,
            province=province,
            city=city,
            district=district,
            postal_code=postal_code,
            customer_note=customer_note
        )

        for item in order_items:
            item.order_id = order_id
            db.session.add(item)

        payment = Payment(
            id=payment_id,
            user_id=user.id,
            order_id=order_id,
            amount_num=total_amount,
            method=payment_method,
            status="Menunggu Pembayaran"
        )

        db.session.add(order)
        db.session.add(payment)

        # Simpan alamat baru sebagai alamat utama hanya jika dicentang.
        if not address_id and save_as_default:
            UserAddress.query.filter_by(
                user_id=user.id,
                is_default=True
            ).update(
                {UserAddress.is_default: False},
                synchronize_session=False
            )

            db.session.add(UserAddress(
                user_id=user.id,
                label="Checkout",
                recipient_name=recipient_name,
                recipient_phone=recipient_phone,
                address=shipping_address,
                province=province,
                city=city,
                district=district,
                postal_code=postal_code,
                is_default=True
            ))

        # Kurangi stok dalam transaksi yang sama
        for product_id, quantity in quantities.items():
            product_map[product_id].stock -= quantity

        db.session.commit()

        current_app.logger.info(
            "CHECKOUT SUCCESS: User ID %s membuat pesanan %s dari IP %s",
            user.id,
            order_id,
            request.remote_addr
        )

    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "CHECKOUT FAILED: User ID %s, order %s, IP %s",
            user.id,
            order_id or "-",
            request.remote_addr
        )
        flash("Checkout gagal diproses.", "danger")
        return redirect(url_for('customer.checkout'))

    # Bersihkan hanya sumber checkout yang berhasil diproses.
    if session.get('_checkout_mode') == 'direct':
        session.pop('_checkout_items', None)
        session.pop('_checkout_mode', None)
    else:
        session['cart'] = []
        session.pop('_checkout_items', None)
        session.pop('_checkout_mode', None)

    session.modified = True

    if payment_method == MIDTRANS_PAYMENT_METHOD:
        finish_url = url_for(
            "customer.order_detail",
            order_id=order_id,
            _external=True
        )
        outcome, _, outcome_msg, _, _ = execute_snap_token_singleflight(
            order_id=order_id,
            user_id=user.id,
            finish_url=finish_url,
            server_key=current_app.config.get("MIDTRANS_SERVER_KEY", ""),
            is_production=bool(
                current_app.config.get("MIDTRANS_IS_PRODUCTION")
            ),
        )
        if outcome in ("saved", "reused"):
            flash(
                "Pesanan dibuat. Lanjutkan pembayaran di Midtrans Snap.",
                "success"
            )
            return redirect(
                url_for("customer.order_detail", order_id=order_id, pay=1)
            )
        if outcome == "conflict":
            flash(
                outcome_msg or "Status pesanan telah diperbarui sebelum sesi pembayaran disimpan.",
                "warning"
            )
            return redirect(url_for("customer.order_detail", order_id=order_id))

        flash(
            "Pesanan berhasil dibuat, tetapi sesi Midtrans Snap belum dapat dimuat. "
            "Silakan klik tombol bayar pada halaman Detail Pesanan.",
            "warning"
        )
        return redirect(url_for("customer.order_detail", order_id=order_id))

    flash("Pesanan dibuat. Silakan lanjutkan pembayaran.", "success")
    return redirect(url_for('customer.orders'))

@customer_bp.route(
    '/orders/<string:order_id>/payment-proof',
    methods=['POST']
)
@limiter.limit("5 per minute", methods=["POST"])
def upload_payment_proof(order_id):
    """Unggah bukti pembayaran hanya untuk pesanan milik customer."""

    user_id = session.get('user_id')
    if not user_id:
        flash("Silakan login terlebih dahulu.", "warning")
        return redirect(url_for('auth.login'))

    user = db.session.get(User, user_id)
    if user is None or user.status != 'Aktif':
        session.clear()
        flash("Akun tidak valid atau tidak aktif.", "warning")
        return redirect(url_for('auth.login'))

    # Kunci berurutan: Order -> Payment -> OrderCancellationRequest
    order = (
        Order.query
        .filter_by(id=order_id, user_id=user.id)
        .with_for_update()
        .first_or_404()
    )

    if order.status != 'Menunggu Pembayaran':
        db.session.rollback()
        flash(
            "Bukti pembayaran hanya dapat diunggah untuk pesanan berstatus Menunggu Pembayaran.",
            "warning"
        )
        return redirect(url_for('customer.order_detail', order_id=order.id))

    payment = (
        Payment.query
        .filter_by(order_id=order.id, user_id=user.id)
        .with_for_update()
        .first()
    )

    if payment is None:
        db.session.rollback()
        flash("Data pembayaran tidak ditemukan.", "danger")
        return redirect(url_for('customer.order_detail', order_id=order.id))

    if payment.method == MIDTRANS_PAYMENT_METHOD:
        db.session.rollback()
        flash(
            "Pesanan dengan metode Midtrans Snap tidak menggunakan unggah bukti transfer manual.",
            "warning"
        )
        return redirect(url_for('customer.order_detail', order_id=order.id))

    pending_cancel = (
        OrderCancellationRequest.query
        .filter_by(order_id=order.id, status='Menunggu Persetujuan')
        .with_for_update()
        .first()
    )
    if pending_cancel is not None:
        db.session.rollback()
        flash(
            "Bukti pembayaran tidak dapat diunggah karena pesanan memiliki "
            "permintaan pembatalan yang menunggu persetujuan Admin.",
            "warning"
        )
        return redirect(url_for('customer.order_detail', order_id=order.id))

    if payment.status not in ('Menunggu Pembayaran', 'Ditolak'):
        db.session.rollback()
        flash(
            "Bukti pembayaran tidak dapat diganti pada status saat ini.",
            "warning"
        )
        return redirect(url_for('customer.order_detail', order_id=order.id))

    if is_manual_payment_expired(order, payment=payment, pending_cancel=pending_cancel):
        pending_proof = (
            PaymentProof.query
            .filter_by(payment_id=payment.id, review_status="Menunggu")
            .with_for_update()
            .first()
        )
        if pending_proof is not None:
            db.session.rollback()
            flash(
                "Bukti pembayaran tidak dapat diganti pada status saat ini.",
                "warning"
            )
            return redirect(url_for('customer.order_detail', order_id=order.id))

        try:
            _, stock_restored = apply_manual_order_expiry(order, payment)
            db.session.commit()
            current_app.logger.info(
                "MANUAL PAYMENT EXPIRED ON UPLOAD: order_id=%s, method=%s, reason=%s, stock_restored=%s",
                order.id,
                payment.method,
                MANUAL_EXPIRY_REASON_CATEGORY,
                stock_restored,
            )
            flash(
                "Pembayaran untuk pesanan ini telah kedaluwarsa dan dibatalkan otomatis "
                "sehingga tidak dapat dibayar lagi. Silakan buat pesanan baru jika masih ingin membeli.",
                "warning"
            )
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "MANUAL PAYMENT EXPIRY ON UPLOAD FAILED: order_id=%s",
                order.id,
            )
            flash("Bukti transfer gagal disimpan.", "danger")
        return redirect(url_for('customer.order_detail', order_id=order.id))

    uploaded_file = request.files.get('payment_proof')
    if uploaded_file is None or not uploaded_file.filename:
        db.session.rollback()
        flash("Pilih gambar bukti transfer terlebih dahulu.", "warning")
        return redirect(url_for('customer.order_detail', order_id=order.id))

    saved_path = None

    try:
        image_data = uploaded_file.read()

        if not image_data:
            raise ValueError("File gambar kosong.")

        if len(image_data) > 2 * 1024 * 1024:
            raise ValueError("Ukuran gambar maksimal 2 MB.")

        # Verifikasi isi file, bukan hanya ekstensi atau MIME dari browser.
        image = Image.open(BytesIO(image_data), formats=("JPEG", "PNG", "WEBP"))

        # Batasi jumlah piksel untuk mencegah penggunaan memori berlebihan.
        if image.width * image.height > 16_000_000:
            raise ValueError("Jumlah piksel gambar maksimal 16 juta.")

        if image.width > 4000 or image.height > 4000:
            raise ValueError("Dimensi gambar maksimal 4000 x 4000 piksel.")

        if image.format not in ('JPEG', 'PNG', 'WEBP'):
            raise ValueError("Format harus JPG, JPEG, PNG, atau WEBP.")

        image.verify()

        # Buka ulang setelah verify untuk pemrosesan.
        image = Image.open(BytesIO(image_data), formats=("JPEG", "PNG", "WEBP"))

        image = ImageOps.exif_transpose(image)
        image = image.convert("RGB")

        filename = f"{uuid4().hex}.jpg"
        upload_folder = current_app.config["PAYMENT_PROOF_UPLOAD_FOLDER"]
        saved_path = Path(upload_folder) / filename

        image.save(
            saved_path,
            format="JPEG",
            quality=85,
            optimize=True
        )

        proof = PaymentProof(
            payment_id=payment.id,
            filename=filename,
            review_status="Menunggu"
        )

        payment.status = "Menunggu Approval"
        db.session.add(proof)
        db.session.commit()

        current_app.logger.info(
            "PAYMENT PROOF UPLOADED: User ID %s mengunggah bukti untuk order %s dari IP %s",
            user.id,
            order.id,
            request.remote_addr
        )

        flash("Bukti transfer diunggah dan menunggu verifikasi admin.", "success")

    except (UnidentifiedImageError, OSError, ValueError) as error:
        db.session.rollback()

        if saved_path and saved_path.exists():
            saved_path.unlink()

        current_app.logger.warning(
            "PAYMENT PROOF REJECTED: User ID %s, order %s, IP %s (%s)",
            user.id,
            order.id,
            request.remote_addr,
            type(error).__name__
        )
        flash(f"Bukti transfer tidak valid: {error}", "danger")

    except Exception:
        db.session.rollback()

        if saved_path and saved_path.exists():
            saved_path.unlink()

        current_app.logger.exception(
            "PAYMENT PROOF UPLOAD FAILED: User ID %s, order %s, IP %s",
            user.id,
            order.id,
            request.remote_addr
        )
        flash("Bukti transfer gagal disimpan.", "danger")

    return redirect(url_for('customer.order_detail', order_id=order.id))


# =========================
# ORDER HISTORY
# =========================

@customer_bp.route('/orders')
def orders():
    if 'user_id' not in session:
        flash("Silakan login terlebih dahulu.", "warning")
        return redirect(url_for('auth.login'))

    user = db.session.get(User, session['user_id'])

    if user is None or user.status != 'Aktif':
        session.clear()
        flash("Akun tidak valid atau tidak aktif.", "warning")
        return redirect(url_for('auth.login'))

    user_orders = (
        Order.query
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .all()
    )

    order_ids = [order.id for order in user_orders]

    payment_map = {}
    cancel_map = {}
    if order_ids:
        user_payments = Payment.query.filter(
            Payment.user_id == user.id,
            Payment.order_id.in_(order_ids)
        ).all()
        payment_map = {payment.order_id: payment for payment in user_payments}

        user_cancels = (
            OrderCancellationRequest.query
            .filter(
                OrderCancellationRequest.user_id == user.id,
                OrderCancellationRequest.order_id.in_(order_ids)
            )
            .order_by(
                OrderCancellationRequest.created_at.desc(),
                OrderCancellationRequest.id.desc()
            )
            .all()
        )
        for cancel_req in user_cancels:
            if cancel_req.order_id not in cancel_map:
                cancel_map[cancel_req.order_id] = cancel_req

    payments = []

    for order in user_orders:
        payment = payment_map.get(order.id)
        latest_cancel = cancel_map.get(order.id)
        items = order.items
        first_item = items[0] if items else None

        product_name = "Pesanan"
        items_summary = []

        if items:
            product_name = (
                items[0].product.name
                if items[0].product
                else "Produk tidak tersedia"
            )

            if len(items) > 1:
                product_name += f" dan {len(items) - 1} produk lainnya"

            for item in items:
                item_name = (
                    item.product.name
                    if item.product
                    else "Produk tidak tersedia"
                )
                item_subtotal = item.price_at_purchase * item.quantity

                items_summary.append({
                    'product_name': item_name,
                    'quantity': item.quantity,
                    'unit_price': format_rupiah(item.price_at_purchase),
                    'subtotal': format_rupiah(item_subtotal)
                })

        display_status = (
            "Dibatalkan"
            if order.status == "Dibatalkan"
            else (payment.status if payment else order.status)
        )
        payments.append({
            'id': order.id,
            'date': order.created_at.strftime("%d %b %Y")
                    if order.created_at else "-",
            'amount': format_rupiah(order.total_amount),
            'status': display_status,
            'order_status': order.status,
            'cancel_status': latest_cancel.status if latest_cancel else None,
            'method': payment.method if payment else "-",
            'product_name': product_name,
            'items': items_summary
        })

    latest_payment = payments[0] if payments else None
    order_notifications = get_customer_order_notifications(user.id)

    return render_template(
        'orders.html',
        payments=payments,
        latest_payment=latest_payment,
        order_notifications=order_notifications
    )


# =========================
# CONTEXT PROCESSOR
# =========================

@customer_bp.route('/profile', methods=['GET', 'POST'])
def profile():
    """Menampilkan dan memperbarui informasi profil pengguna."""
    user_id = session.get('user_id')

    if not user_id:
        return redirect(url_for('auth.login'))

    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        session.clear()
        return redirect(url_for('auth.login'))

    user = db.session.get(User, user_id)

    if not user or user.status != 'Aktif':
        session.clear()
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        phone = request.form.get('phone', '').strip()

        if not name:
            flash('Nama lengkap wajib diisi.', 'error')
            return redirect(url_for('customer.profile'))

        if len(name) > 100:
            flash('Nama maksimal 100 karakter.', 'error')
            return redirect(url_for('customer.profile'))

        if phone:
            phone_digits = phone[1:] if phone.startswith('+') else phone

            if (
                not phone_digits.isdigit()
                or not 8 <= len(phone_digits) <= 13
                or len(phone) > 13
            ):
                flash(
                    'Nomor telepon harus berisi 8–13 digit '
                    'dan boleh diawali tanda +.',
                    'error'
                )
                return redirect(url_for('customer.profile'))

        try:
            user.name = name
            user.phone = phone or None

            db.session.commit()

            session['user_name'] = user.name

            flash('Profil berhasil diperbarui.', 'success')

        except Exception:
            db.session.rollback()
            flash(
                'Profil gagal diperbarui.',
                'error'
            )

        return redirect(url_for('customer.profile'))

    return render_template('profile.html', user=user)


def _get_profile_upload_folder():
    return current_app.config.get("PROFILE_UPLOAD_FOLDER") or os.path.join(
        current_app.root_path,
        "static",
        "uploads",
        "profiles",
    )


def _get_authenticated_active_user():
    user_id = session.get('user_id')
    if not user_id:
        return None
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        session.clear()
        return None
    user = db.session.get(User, user_id)
    if not user or user.status != 'Aktif':
        session.clear()
        return None
    return user


@customer_bp.route('/profile/photo', methods=['POST'])
@limiter.limit("5 per minute", methods=["POST"])
def upload_profile_photo():
    """Mengunggah atau mengganti foto profil pengguna (Admin & Pelanggan)."""
    from app.utils.profile_photo import (
        delete_profile_image_file,
        process_profile_image,
    )

    user = _get_authenticated_active_user()
    if not user:
        return redirect(url_for('auth.login'))

    upload_folder = _get_profile_upload_folder()
    photo_file = request.files.get('profile_photo')
    old_photo = user.profile_photo

    try:
        new_rel_path = process_profile_image(photo_file, upload_folder)
    except ValueError as exc:
        flash(str(exc), 'error')
        return redirect(url_for('customer.profile'))

    try:
        user.profile_photo = new_rel_path
        db.session.commit()
    except Exception:
        db.session.rollback()
        delete_profile_image_file(new_rel_path, upload_folder)
        flash('Foto profil gagal disimpan.', 'error')
        return redirect(url_for('customer.profile'))

    if old_photo and old_photo != new_rel_path:
        delete_profile_image_file(old_photo, upload_folder)

    flash('Foto profil berhasil diperbarui.', 'success')
    return redirect(url_for('customer.profile'))


@customer_bp.route('/profile/photo/delete', methods=['POST'])
def delete_profile_photo():
    """Menghapus foto profil pengguna dan kembali ke avatar inisial."""
    from app.utils.profile_photo import delete_profile_image_file

    user = _get_authenticated_active_user()
    if not user:
        return redirect(url_for('auth.login'))

    old_photo = user.profile_photo
    if not old_photo:
        flash('Tidak ada foto profil untuk dihapus.', 'info')
        return redirect(url_for('customer.profile'))

    try:
        user.profile_photo = None
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash('Foto profil gagal dihapus.', 'error')
        return redirect(url_for('customer.profile'))

    delete_profile_image_file(old_photo, _get_profile_upload_folder())
    flash('Foto profil berhasil dihapus.', 'success')
    return redirect(url_for('customer.profile'))


@customer_bp.app_context_processor
def inject_cart_count():
    cart_items = _get_session_cart()

    return {
        'cart_count': sum(
            item['quantity'] for item in cart_items
        ),
        'format_rupiah': format_rupiah
    }


# ============================================================
# PENGELOLAAN ALAMAT PENGIRIMAN
# ============================================================

from flask import flash, redirect, render_template, request, session, url_for
from app.extensions import db as address_db
from app.models import User, UserAddress


def _address_get_active_user():
    """Mengambil akun aktif dari session login."""
    user_id = session.get("user_id")
    if not user_id:
        return None

    user = address_db.session.get(User, user_id)
    if not user or user.status != "Aktif":
        return None

    return user


def _address_validate_form():
    """Validasi seluruh input alamat di sisi server."""
    data = {
        "label": request.form.get("label", "").strip(),
        "recipient_name": request.form.get("recipient_name", "").strip(),
        "recipient_phone": request.form.get("recipient_phone", "").strip(),
        "address": request.form.get("address", "").strip(),
        "province": request.form.get("province", "").strip(),
        "city": request.form.get("city", "").strip(),
        "district": request.form.get("district", "").strip(),
        "postal_code": request.form.get("postal_code", "").strip(),
    }

    limits = {
        "label": 30,
        "recipient_name": 100,
        "recipient_phone": 20,
        "address": 500,
        "province": 100,
        "city": 100,
        "district": 100,
    }

    for field, maximum in limits.items():
        if not data[field]:
            return None, f"{field.replace('_', ' ').capitalize()} wajib diisi."
        if len(data[field]) > maximum:
            return None, f"{field.replace('_', ' ').capitalize()} maksimal {maximum} karakter."

    phone = data["recipient_phone"]
    phone_digits = phone[1:] if phone.startswith("+") else phone

    if not phone_digits.isdigit() or not 8 <= len(phone_digits) <= 13:
        return None, "Nomor telepon harus terdiri dari 8–13 digit, boleh diawali tanda +."

    if not data["postal_code"].isdigit() or len(data["postal_code"]) != 5:
        return None, "Kode pos harus terdiri dari 5 angka."

    return data, None


def _address_set_default(user_id, address_id):
    """Memastikan hanya satu alamat milik pengguna yang menjadi alamat utama."""
    address_db.session.query(UserAddress).filter_by(
        user_id=user_id
    ).update(
        {UserAddress.is_default: False},
        synchronize_session=False
    )

    selected = UserAddress.query.filter_by(
        id=address_id,
        user_id=user_id
    ).first()

    if selected:
        selected.is_default = True


@customer_bp.route("/addresses", methods=["GET", "POST"])
def addresses():
    user = _address_get_active_user()
    if not user:
        flash("Silakan login kembali untuk mengelola alamat.", "warning")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        data, error = _address_validate_form()

        if error:
            flash(error, "danger")
            return redirect(url_for("customer.addresses"))

        try:
            address = UserAddress(
                user_id=user.id,
                label=data["label"],
                recipient_name=data["recipient_name"],
                recipient_phone=data["recipient_phone"],
                address=data["address"],
                province=data["province"],
                city=data["city"],
                district=data["district"],
                postal_code=data["postal_code"],
                is_default=False,
            )

            address_db.session.add(address)
            address_db.session.flush()

            has_default = UserAddress.query.filter_by(
                user_id=user.id,
                is_default=True
            ).first()

            make_default = request.form.get("is_default") in ("on", "1", "true")
            if make_default or not has_default:
                _address_set_default(user.id, address.id)

            address_db.session.commit()
            flash("Alamat berhasil ditambahkan.", "success")

        except Exception:
            address_db.session.rollback()
            flash("Alamat gagal disimpan.", "danger")

        return redirect(url_for("customer.addresses"))

    address_list = UserAddress.query.filter_by(
        user_id=user.id
    ).order_by(
        UserAddress.is_default.desc(),
        UserAddress.created_at.desc()
    ).all()

    return render_template(
        "addresses.html",
        user=user,
        addresses=address_list,
        edit_address=None
    )


@customer_bp.route("/addresses/<int:address_id>/edit", methods=["GET", "POST"])
def edit_address(address_id):
    user = _address_get_active_user()
    if not user:
        flash("Silakan login kembali.", "warning")
        return redirect(url_for("auth.login"))

    address = UserAddress.query.filter_by(
        id=address_id,
        user_id=user.id
    ).first_or_404()

    if request.method == "POST":
        data, error = _address_validate_form()

        if error:
            flash(error, "danger")
            return redirect(url_for("customer.edit_address", address_id=address.id))

        try:
            for field, value in data.items():
                setattr(address, field, value)

            if request.form.get("is_default") in ("on", "1", "true"):
                _address_set_default(user.id, address.id)

            address_db.session.commit()
            flash("Alamat berhasil diperbarui.", "success")

        except Exception:
            address_db.session.rollback()
            flash("Alamat gagal diperbarui.", "danger")

        return redirect(url_for("customer.addresses"))

    address_list = UserAddress.query.filter_by(
        user_id=user.id
    ).order_by(
        UserAddress.is_default.desc(),
        UserAddress.created_at.desc()
    ).all()

    return render_template(
        "addresses.html",
        user=user,
        addresses=address_list,
        edit_address=address
    )


@customer_bp.route("/addresses/<int:address_id>/delete", methods=["POST"])
def delete_address(address_id):
    user = _address_get_active_user()
    if not user:
        flash("Silakan login kembali.", "warning")
        return redirect(url_for("auth.login"))

    address = UserAddress.query.filter_by(
        id=address_id,
        user_id=user.id
    ).first_or_404()

    try:
        address_db.session.delete(address)
        address_db.session.commit()
        flash("Alamat berhasil dihapus.", "success")

    except Exception:
        address_db.session.rollback()
        flash("Alamat gagal dihapus.", "danger")

    return redirect(url_for("customer.addresses"))


@customer_bp.route("/addresses/<int:address_id>/default", methods=["POST"])
def set_default_address(address_id):
    user = _address_get_active_user()
    if not user:
        flash("Silakan login kembali.", "warning")
        return redirect(url_for("auth.login"))

    address = UserAddress.query.filter_by(
        id=address_id,
        user_id=user.id
    ).first_or_404()

    try:
        _address_set_default(user.id, address.id)
        address_db.session.commit()
        flash("Alamat utama diperbarui.", "success")

    except Exception:
        address_db.session.rollback()
        flash("Alamat utama gagal diperbarui.", "danger")

    return redirect(url_for("customer.addresses"))


@customer_bp.route('/orders/<string:order_id>')
def order_detail(order_id):
    if 'user_id' not in session:
        flash("Silakan login terlebih dahulu.", "warning")
        return redirect(url_for('auth.login'))

    user = db.session.get(User, session['user_id'])

    if user is None or user.status != 'Aktif':
        session.clear()
        flash("Akun tidak valid atau tidak aktif.", "warning")
        return redirect(url_for('auth.login'))

    # Batasi akses hanya pada pesanan milik pengguna yang login.
    order = Order.query.filter(
        Order.id == order_id,
        Order.user_id == user.id
    ).first_or_404()

    payment = Payment.query.filter(
        Payment.order_id == order.id,
        Payment.user_id == user.id
    ).first()

    latest_proof = None
    if payment:
        latest_proof = (
            PaymentProof.query
            .filter_by(payment_id=payment.id)
            .order_by(PaymentProof.uploaded_at.desc(), PaymentProof.id.desc())
            .first()
        )

    latest_cancel = (
        OrderCancellationRequest.query
        .filter_by(order_id=order.id, user_id=user.id)
        .order_by(
            OrderCancellationRequest.created_at.desc(),
            OrderCancellationRequest.id.desc()
        )
        .first()
    )
    cancel_eligibility = evaluate_cancellation_eligibility(
        order,
        payment=payment,
        latest_cancel=latest_cancel
    )

    items_data = []
    subtotal_amount = Decimal("0")

    for item in order.items:
        product_name = (
            item.product.name
            if item.product else "Produk tidak tersedia"
        )

        price = item.price_at_purchase or Decimal("0")
        quantity = item.quantity or 0
        item_subtotal = price * quantity
        subtotal_amount += item_subtotal

        items_data.append({
            "product_name": product_name,
            "quantity": quantity,
            "unit_price": format_rupiah(price),
            "subtotal": format_rupiah(item_subtotal)
        })

    order_notification = build_order_notification(
        order,
        payment=payment,
        latest_proof=latest_proof,
        latest_cancel=latest_cancel
    )
    shipping_info = build_shipping_summary(
        order,
        payment=payment,
        latest_cancel=latest_cancel,
    )

    midtrans_enabled = is_midtrans_available()
    is_midtrans_prod = bool(current_app.config.get("MIDTRANS_IS_PRODUCTION"))

    cancel_deadline_wib = (
        format_wib_datetime(cancel_eligibility["deadline_at"])
        if (
            cancel_eligibility
            and cancel_eligibility.get("mode") == "auto"
            and cancel_eligibility.get("deadline_at")
        )
        else None
    )

    return render_template(
        "order_detail.html",
        order=order,
        payment=payment,
        latest_proof=latest_proof,
        latest_cancel=latest_cancel,
        cancel_eligibility=cancel_eligibility,
        cancel_deadline_wib=cancel_deadline_wib,
        cancellation_reasons=CANCELLATION_REASON_CATEGORIES,
        order_notification=order_notification,
        shipping_info=shipping_info,
        items_data=items_data,
        subtotal_amount=format_rupiah(subtotal_amount),
        shipping_fee=format_rupiah(order.shipping_fee),
        total_amount=format_rupiah(order.total_amount),
        order_date=(
            order.created_at.strftime("%d %b %Y, %H:%M")
            if order.created_at else "-"
        ),
        midtrans_enabled=midtrans_enabled,
        midtrans_client_key=(
            current_app.config.get("MIDTRANS_CLIENT_KEY", "")
            if midtrans_enabled else ""
        ),
        midtrans_snap_js_url=(
            get_midtrans_snap_js_url(is_production=is_midtrans_prod)
            if midtrans_enabled else ""
        ),
        auto_open_snap=(request.args.get("pay") == "1")
    )


@customer_bp.route('/orders/<string:order_id>/invoice', methods=['GET'])
def download_order_invoice(order_id):
    if 'user_id' not in session:
        flash("Silakan login terlebih dahulu.", "warning")
        return redirect(url_for('auth.login'))

    user = db.session.get(User, session['user_id'])

    if user is None or user.status != 'Aktif':
        session.clear()
        flash("Akun tidak valid atau tidak aktif.", "warning")
        return redirect(url_for('auth.login'))

    order = Order.query.filter(
        Order.id == order_id,
        Order.user_id == user.id
    ).first_or_404()

    payment = Payment.query.filter(
        Payment.order_id == order.id,
        Payment.user_id == user.id
    ).first()

    pdf_buffer = generate_order_invoice_pdf(order, user, payment)

    return send_file(
        pdf_buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"nota-{order.id}.pdf"
    )


@customer_bp.route('/orders/<string:order_id>/cancel', methods=['POST'])
def cancel_order(order_id):
    if 'user_id' not in session:
        flash("Silakan login terlebih dahulu.", "warning")
        return redirect(url_for('auth.login'))

    user = db.session.get(User, session['user_id'])

    if user is None or user.status != 'Aktif':
        session.clear()
        flash("Akun tidak valid atau tidak aktif.", "warning")
        return redirect(url_for('auth.login'))

    reason_category = request.form.get("reason_category", "").strip()
    reason_detail = request.form.get("reason_detail", "").strip()

    if reason_category not in CANCELLATION_REASON_CATEGORIES:
        flash("Kategori alasan pembatalan tidak valid.", "danger")
        return redirect(url_for('customer.order_detail', order_id=order_id))

    if reason_category == "Lainnya" and not reason_detail:
        flash(
            "Penjelasan wajib diisi jika memilih alasan Lainnya.",
            "danger"
        )
        return redirect(url_for('customer.order_detail', order_id=order_id))

    if len(reason_detail) > 500:
        flash("Penjelasan pembatalan maksimal 500 karakter.", "danger")
        return redirect(url_for('customer.order_detail', order_id=order_id))

    try:
        order = (
            Order.query
            .filter(Order.id == order_id, Order.user_id == user.id)
            .with_for_update()
            .first_or_404()
        )

        payment = (
            Payment.query
            .filter(Payment.order_id == order.id, Payment.user_id == user.id)
            .with_for_update()
            .first()
        )

        latest_cancel = (
            OrderCancellationRequest.query
            .filter_by(order_id=order.id, user_id=user.id)
            .order_by(
                OrderCancellationRequest.created_at.desc(),
                OrderCancellationRequest.id.desc()
            )
            .with_for_update()
            .first()
        )

        eligibility = evaluate_cancellation_eligibility(
            order,
            payment=payment,
            latest_cancel=latest_cancel
        )

        if not eligibility["can_cancel"]:
            db.session.rollback()
            flash(
                eligibility["reason"] or "Pesanan tidak dapat dibatalkan.",
                "warning"
            )
            return redirect(url_for('customer.order_detail', order_id=order.id))

        previous_status = order.status

        if eligibility["mode"] == "auto":
            cancel_request = OrderCancellationRequest(
                order_id=order.id,
                user_id=user.id,
                reason_category=reason_category,
                reason_detail=reason_detail or None,
                previous_order_status=previous_status,
                status="Dibatalkan Otomatis",
                stock_restored=False,
            )
            db.session.add(cancel_request)
            order.status = "Dibatalkan"
            if payment is not None and payment.status != "Disetujui":
                payment.status = "Dibatalkan"
            restore_order_stock_once(order, cancel_request)
            db.session.commit()

            current_app.logger.info(
                "ORDER AUTO CANCELLED: user_id=%s, order_id=%s, IP=%s",
                user.id,
                order.id,
                request.remote_addr
            )
            flash(
                "Pesanan berhasil dibatalkan secara otomatis dan stok telah dikembalikan.",
                "success"
            )
        else:
            cancel_request = OrderCancellationRequest(
                order_id=order.id,
                user_id=user.id,
                reason_category=reason_category,
                reason_detail=reason_detail or None,
                previous_order_status=previous_status,
                status="Menunggu Persetujuan",
                stock_restored=False,
            )
            db.session.add(cancel_request)
            db.session.commit()

            current_app.logger.info(
                "ORDER CANCELLATION REQUESTED: user_id=%s, order_id=%s, IP=%s",
                user.id,
                order.id,
                request.remote_addr
            )
            flash(
                "Permintaan pembatalan berhasil dikirim dan menunggu persetujuan Admin.",
                "success"
            )

    except Exception as exc:
        if getattr(exc, "code", None) == 404:
            raise
        db.session.rollback()
        current_app.logger.exception(
            "ORDER CANCELLATION FAILED: user_id=%s, order_id=%s, IP=%s",
            user.id,
            order_id,
            request.remote_addr
        )
        flash("Permintaan pembatalan gagal diproses.", "danger")

    return redirect(url_for('customer.order_detail', order_id=order_id))


@customer_bp.route('/orders/<string:order_id>/midtrans/token', methods=['POST'])
@limiter.limit("10 per minute", methods=["POST"])
def create_midtrans_snap_token(order_id):
    """Buat atau ambil ulang Snap Token untuk pesanan Midtrans milik customer."""
    if 'user_id' not in session:
        return jsonify({"error": "Silakan login terlebih dahulu."}), 401

    user = db.session.get(User, session['user_id'])
    if user is None or user.status != 'Aktif':
        db.session.rollback()
        session.clear()
        return jsonify({"error": "Akun tidak valid atau tidak aktif."}), 401

    if not is_midtrans_available():
        db.session.rollback()
        return jsonify({"error": "Pembayaran Midtrans belum diaktifkan."}), 503

    finish_url = url_for("customer.order_detail", order_id=order_id, _external=True)
    db.session.rollback()

    outcome, status_code, message, saved_token, saved_redirect = execute_snap_token_singleflight(
        order_id=order_id,
        user_id=user.id,
        finish_url=finish_url,
        server_key=current_app.config.get("MIDTRANS_SERVER_KEY", ""),
        is_production=bool(current_app.config.get("MIDTRANS_IS_PRODUCTION")),
    )
    if outcome in ("saved", "reused"):
        return jsonify({
            "snap_token": saved_token,
            "redirect_url": saved_redirect,
        }), 200

    if status_code == 404:
        abort(404)

    return jsonify({"error": message or "Sesi pembayaran gagal disimpan."}), status_code


@customer_bp.route('/orders/<string:order_id>/midtrans/status', methods=['POST'])
@limiter.limit("12 per minute", methods=["POST"])
def poll_midtrans_order_status(order_id):
    """Periksa status pembayaran Midtrans ke Core Status API dan sinkronkan ke Order/Payment."""
    if 'user_id' not in session:
        return jsonify({"status": "error", "error": "Silakan login terlebih dahulu."}), 401

    user = db.session.get(User, session['user_id'])
    if user is None or user.status != 'Aktif':
        db.session.rollback()
        session.clear()
        return jsonify({"status": "error", "error": "Akun tidak valid atau tidak aktif."}), 401

    if not is_midtrans_available():
        db.session.rollback()
        return jsonify({"status": "error", "error": "Pembayaran Midtrans belum diaktifkan."}), 503

    db.session.rollback()
    status_code, outcome, message, state, changed = poll_and_sync_midtrans_status(
        order_id=order_id,
        user_id=user.id,
        server_key=current_app.config.get("MIDTRANS_SERVER_KEY", ""),
        is_production=bool(current_app.config.get("MIDTRANS_IS_PRODUCTION")),
        timeout=10,
    )

    if status_code == 200:
        body = {
            "status": "ok",
            "outcome": outcome,
            "message": message,
            "changed": bool(changed),
        }
        if state:
            body.update(state)
        return jsonify(body), 200

    err_body = {
        "status": "error",
        "outcome": outcome,
        "error": message or "Pemeriksaan status pembayaran gagal.",
    }
    if state:
        err_body.update(state)
    return jsonify(err_body), status_code


@customer_bp.route('/payments/midtrans/notification', methods=['POST'])
@csrf.exempt
def midtrans_notification_webhook():
    """Webhook resmi notifikasi server-to-server Midtrans."""
    payload = request.get_json(silent=True)
    verification_key = get_midtrans_signature_key()
    status_code, message = apply_midtrans_notification(payload, verification_key)
    return jsonify({
        "status": "ok" if status_code == 200 else "error",
        "message": message,
    }), status_code
