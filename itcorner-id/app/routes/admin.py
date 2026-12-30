
import logging
import os
import re
import uuid
from decimal import Decimal, InvalidOperation
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError


from datetime import date, datetime, timedelta, timezone

from flask import (
    current_app,
    Blueprint,
    render_template,
    redirect,
    url_for,
    session,
    flash,
    request,
    abort,
    send_file
)

from sqlalchemy import and_, case, func, or_

from app.extensions import db
from app.models import (
    Payment,
    PaymentProof,
    Product,
    ProductSpecification,
    User,
    Order,
    OrderItem,
    OrderCancellationRequest,
    ActivationRequest
)
from app.utils import format_rupiah, get_current_date_indo, escape_ilike_pattern
from app.utils.pagination import ADMIN_PER_PAGE, paginate_query, parse_page_arg
from app.utils.cancellations import (
    reserve_order_stock_if_restored,
    restore_order_stock_once,
)
from app.utils.midtrans_service import (
    MIDTRANS_PAYMENT_METHOD,
    _restore_stock_once_from_gateway,
)
from app.utils.shipping import (
    COURIER_CHOICES,
    SHIPPING_EDITABLE_STATUSES,
    build_shipping_summary,
    validate_shipping_input,
)


admin_bp = Blueprint('admin', __name__)


@admin_bp.route('/admin')
@admin_bp.route('/admin/dashboard')
def admin_dashboard():

    try:
        current_date = get_current_date_indo()

        # =========================
        # PAYMENT STATISTICS
        # =========================

        payment_stats = db.session.query(
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                Payment.status == 'Disetujui',
                                Order.status != 'Dibatalkan',
                            ),
                            Payment.amount_num,
                        ),
                        else_=0
                    )
                ),
                0
            ).label('total_omzet'),

            func.count(
                case(
                    (Payment.status == 'Menunggu Approval', 1)
                )
            ).label('menunggu_bayar'),

            func.count(
                case(
                    (
                        and_(
                            Payment.status == 'Disetujui',
                            Order.status != 'Dibatalkan',
                        ),
                        1,
                    )
                )
            ).label('disetujui'),

            func.count(
                case(
                    (Payment.status == 'Ditolak', 1)
                )
            ).label('ditolak')

        ).select_from(Payment).join(
            Order, Payment.order_id == Order.id
        ).one()

        # =========================
        # PRODUCT AND USER TOTAL
        # =========================

        total_products = db.session.query(
            func.count(Product.id)
        ).filter(Product.is_active.is_(True)).scalar() or 0

        total_users = db.session.query(
            func.count(User.id)
        ).scalar() or 0

        # =========================
        # DAILY REVENUE
        # =========================

        start_date = date.today() - timedelta(days=6)
        end_date = date.today() + timedelta(days=1)

        daily_revenue = db.session.query(
            func.date(Payment.payment_date).label('tanggal'),
            func.sum(Payment.amount_num).label('omzet')
        ).join(
            Order, Payment.order_id == Order.id
        ).filter(
            Payment.status == 'Disetujui',
            Order.status != 'Dibatalkan',
            Payment.payment_date >= start_date,
            Payment.payment_date < end_date
        ).group_by(
            func.date(Payment.payment_date)
        ).order_by(
            func.date(Payment.payment_date)
        ).all()

        revenue_by_date = {
            row.tanggal: row.omzet
            for row in daily_revenue
        }

        chart_data = []

        for i in range(6, -1, -1):
            chart_date = date.today() - timedelta(days=i)
            omzet = revenue_by_date.get(chart_date, 0)

            chart_data.append({
                'tanggal': chart_date,
                'label': chart_date.strftime('%d/%m'),
                'omzet': float(omzet)
            })

        max_omzet = max(
            (item['omzet'] for item in chart_data),
            default=0
        )

        for item in chart_data:
            item['tinggi'] = (
                min(100, max(8, int(round((item['omzet'] / max_omzet) * 100))))
                if max_omzet > 0 and item['omzet'] > 0
                else 0
            )

        # =========================
        # ORDER STATISTICS
        # =========================

        order_stats = db.session.query(
            func.count(
                case(
                    (Order.status == 'Menunggu Pembayaran', 1)
                )
            ).label('menunggu_bayar'),

            func.count(
                case(
                    (Order.status == 'Diproses', 1)
                )
            ).label('diproses'),

            func.count(
                case(
                    (Order.status == 'Dikirim', 1)
                )
            ).label('dikirim'),

            func.count(
                case(
                    (Order.status == 'Selesai', 1)
                )
            ).label('selesai')

        ).one()

        status_counts = {
            'menunggu_bayar': payment_stats.menunggu_bayar,
            'disetujui': payment_stats.disetujui,
            'ditolak': payment_stats.ditolak,
            'diproses': order_stats.diproses,
            'dikirim': order_stats.dikirim,
            'selesai': order_stats.selesai
        }

        # =========================
        # DASHBOARD SUMMARY
        # =========================

        stats = {
            'total_penjualan': format_rupiah(
                payment_stats.total_omzet
            ),
            'pesanan_baru': status_counts['menunggu_bayar'],
            'total_produk': total_products,
            'total_user': total_users
        }

        # =========================
        # LATEST PRODUCTS
        # =========================

        latest_products = Product.query.order_by(
            Product.id.asc()
        ).limit(5).all()

        formatted_products = []

        for product in latest_products:
            product_copy = {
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
                'is_active': product.is_active,
                'image': product.image,
                'specs': product.specs
            }

            formatted_products.append(product_copy)


        return render_template(
            'admin/dashboard.html',
            stats=stats,
            products=formatted_products,
            status_counts=status_counts,
            current_date=current_date,
            chart_data=chart_data
        )

    except Exception:
        logging.exception(
            "ERROR: Gagal mengambil data dashboard Admin"
        )

        db.session.rollback()

        flash(
            "Gagal mengambil data dashboard.",
            "error"
        )

        return redirect(url_for('auth.login'))


# --- CRUD PRODUK ORM (dipindahkan dari app.py) ---

def process_product_image(file):
    if not file or not file.filename:
        return None

    try:
        # Membaca dan membatasi ukuran file gambar.
        image_data = file.read()

        if not image_data:
            raise ValueError("File gambar kosong.")

        if len(image_data) > 2 * 1024 * 1024:
            raise ValueError("Ukuran gambar maksimal 2 MB.")

        # Periksa dimensi sebelum proses decoding penuh.
        image = Image.open(BytesIO(image_data), formats=("JPEG", "PNG", "WEBP"))

        if image.width * image.height > 16_000_000:
            raise ValueError("Jumlah piksel gambar maksimal 16 juta.")

        # Verifikasi isi file, bukan hanya ekstensi.
        image.verify()

        # Membuka ulang untuk pemrosesan
        image = Image.open(BytesIO(image_data), formats=("JPEG", "PNG", "WEBP"))

        allowed_formats = {
            "JPEG": "jpg",
            "PNG": "png",
            "WEBP": "webp"
        }

        if image.format not in allowed_formats:
            raise ValueError("Format gambar harus JPG, PNG, atau WebP.")

        # Mencegah gambar berdimensi berlebihan
        if image.width > 4000 or image.height > 4000:
            raise ValueError("Dimensi gambar maksimal 4000 x 4000 piksel.")

        # Memperbaiki orientasi gambar
        image = ImageOps.exif_transpose(image)

        # Mengubah ke RGB agar metadata dan konten tidak ikut terbawa
        image = image.convert("RGB")

        # Nama file acak
        filename = f"{uuid.uuid4().hex}.jpg"

        upload_path = os.path.join(
            current_app.config["PRODUCT_UPLOAD_FOLDER"],
            filename
        )

        # Menyimpan ulang sebagai JPEG
        image.save(upload_path, format="JPEG", quality=85, optimize=True)

        return f"uploads/products/{filename}"

    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError
    ) as error:
        raise ValueError(
            "Gambar tidak valid atau dimensinya terlalu besar."
        ) from error

@admin_bp.route('/admin/products', methods=['GET'])
def admin_products():
    try:
        search_query = request.args.get('q', '').strip()[:100]
        selected_category = request.args.get('category', 'all')
        selected_stock = request.args.get('stock', 'all')

        allowed_categories = {
            'Laptop', 'Aksesori', 'Monitor', 'Komponen', 'Audio'
        }
        allowed_stock = {'all', 'available', 'low', 'empty'}

        if selected_category not in allowed_categories:
            selected_category = 'all'

        if selected_stock not in allowed_stock:
            selected_stock = 'all'

        query = Product.query

        # Pencarian nama produk atau SKU
        if search_query:
            search_pattern = escape_ilike_pattern(search_query)
            query = query.filter(
                or_(
                    Product.name.ilike(search_pattern, escape='\\'),
                    Product.sku.ilike(search_pattern, escape='\\')
                )
            )

        # Filter kategori
        if selected_category != 'all':
            query = query.filter(Product.category == selected_category)

        # Filter kondisi stok
        if selected_stock == 'available':
            query = query.filter(Product.stock > 5)
        elif selected_stock == 'low':
            query = query.filter(Product.stock.between(1, 5))
        elif selected_stock == 'empty':
            query = query.filter(Product.stock == 0)

        # Produk terbaru atau terakhir diedit berada di atas
        total_products_count = Product.query.count()
        page = parse_page_arg(request.args.get('page'))
        ordered_query = query.order_by(
            Product.updated_at.desc(),
            Product.id.desc()
        )
        products_db_list, pagination = paginate_query(
            ordered_query,
            page,
            ADMIN_PER_PAGE
        )

        pagination_params = {}
        if search_query:
            pagination_params['q'] = search_query
        if selected_category != 'all':
            pagination_params['category'] = selected_category
        if selected_stock != 'all':
            pagination_params['stock'] = selected_stock

        formatted_products = []

        for p in products_db_list:
            formatted_products.append({
                "id": p.id,
                "name": p.name,
                "sku": p.sku,
                "category": p.category,
                "brand": p.brand,
                "price_num": p.price_num,
                "price": format_rupiah(p.price_num),
                "stock": p.stock,
                "is_active": p.is_active,
                "description": p.description
            })

        edit_id = request.args.get('edit', type=int)
        selected_product = None

        if edit_id is not None:
            selected_product = db.session.get(Product, edit_id)

        return render_template(
            'admin/products.html',
            products=formatted_products,
            selected_product=selected_product,
            search_query=search_query,
            selected_category=selected_category,
            selected_stock=selected_stock,
            pagination=pagination,
            pagination_params=pagination_params,
            total_products_count=total_products_count
        )

    except Exception:
        logging.exception("ERROR: Gagal mengambil daftar produk dari database")
        flash("Terjadi kesalahan saat mengambil data produk.", "error")
        return redirect(url_for('admin.admin_dashboard'))


_PRICE_INT_RE = re.compile(r'^\d+$')
_PRICE_DEC_DOT_RE = re.compile(r'^\d+\.\d{1,2}$')
_PRICE_THOUSAND_DOT_RE = re.compile(r'^\d{1,3}(?:\.\d{3})+$')
_PRICE_THOUSAND_COMMA_DEC_RE = re.compile(r'^\d{1,3}(?:\.\d{3})+,\d{1,2}$')
_PRICE_COMMA_DEC_RE = re.compile(r'^\d+,\d{1,2}$')


def parse_idr_price(raw_value: str) -> Decimal:
    """Parse input harga Rupiah tanpa menghapus titik desimal yang sah."""
    cleaned = (raw_value or '').strip()
    cleaned = cleaned.replace('Rp', '').replace('rp', '').replace(' ', '')
    if not cleaned:
        raise InvalidOperation

    if _PRICE_INT_RE.match(cleaned) or _PRICE_DEC_DOT_RE.match(cleaned):
        normalized = cleaned
    elif _PRICE_THOUSAND_DOT_RE.match(cleaned):
        normalized = cleaned.replace('.', '')
    elif _PRICE_THOUSAND_COMMA_DEC_RE.match(cleaned) or _PRICE_COMMA_DEC_RE.match(cleaned):
        normalized = cleaned.replace('.', '').replace(',', '.')
    else:
        raise InvalidOperation

    price_num = Decimal(normalized)
    if not price_num.is_finite() or price_num <= 0:
        raise InvalidOperation
    return price_num


@admin_bp.route('/admin/product/save', methods=['POST'])
def save_product():
    # 1. Memeriksa hak akses dan status Admin di PostgreSQL
    if not _active_admin():
        flash('Akses ditolak. Silakan login sebagai Admin aktif.', 'danger')
        return redirect(url_for('auth.login'))

    # 2. Mengambil data dari form
    product_id = request.form.get('product_id', '').strip()
    name = request.form.get('name', '').strip()
    category = request.form.get('category', '').strip()
    brand = request.form.get('brand', '').strip()
    description = request.form.get('description', '').strip()
    specs = request.form.get('specs', '').strip()

    # Mengambil atribut spesifikasi dari form dinamis
    attribute_names = request.form.getlist('attribute_name[]')
    attribute_values = request.form.getlist('attribute_value[]')

    if len(attribute_names) > 30 or len(attribute_values) > 30:
        flash('Maksimal 30 atribut spesifikasi.', 'danger')
        return redirect(url_for('admin.admin_products'))

    if len(attribute_names) != len(attribute_values):
        flash('Data atribut spesifikasi tidak valid.', 'danger')
        return redirect(url_for('admin.admin_products'))

    specifications = []
    used_names = set()

    for attribute_name, attribute_value in zip(
        attribute_names, attribute_values
    ):
        attribute_name = attribute_name.strip()
        attribute_value = attribute_value.strip()

        if not attribute_name and not attribute_value:
            continue

        if not attribute_name or not attribute_value:
            flash(
                'Nama dan nilai setiap atribut harus diisi.',
                'danger'
            )
            return redirect(url_for('admin.admin_products'))

        if len(attribute_name) > 80:
            flash('Nama atribut maksimal 80 karakter.', 'danger')
            return redirect(url_for('admin.admin_products'))

        if len(attribute_value) > 300:
            flash('Nilai atribut maksimal 300 karakter.', 'danger')
            return redirect(url_for('admin.admin_products'))

        normalized_name = attribute_name.casefold()

        if normalized_name in used_names:
            flash('Nama atribut tidak boleh duplikat.', 'danger')
            return redirect(url_for('admin.admin_products'))

        used_names.add(normalized_name)

        specifications.append({
            'attribute_name': attribute_name,
            'attribute_value': attribute_value
        })

    # 3. Validasi panjang spesifikasi
    if len(specs) > 5000:
        flash('Spesifikasi maksimal 5.000 karakter.', 'danger')
        return redirect(url_for('admin.admin_products'))

    # 4. Validasi nama produk
    if not name:
        flash('Nama produk wajib diisi.', 'danger')
        return redirect(url_for('admin.admin_products'))

    # 4. Mengambil, membersihkan, dan memvalidasi harga menggunakan Decimal
    try:
        price_num = parse_idr_price(request.form.get('price', ''))
    except (InvalidOperation, ValueError):
        flash('Harga harus berupa angka lebih dari Rp0.', 'danger')
        return redirect(url_for('admin.admin_products'))

    # 6. Mengambil dan memvalidasi stok
    stock_raw = request.form.get('stock', '').strip()

    if not stock_raw.isdigit():
        flash('Stok harus berupa bilangan bulat nonnegatif.', 'danger')
        return redirect(url_for('admin.admin_products'))

    stock = int(stock_raw)

    # Memproses upload gambar produk
    image_file = request.files.get("image")
    image_path = None

    if image_file and image_file.filename:
        try:
            image_path = process_product_image(image_file)

        except ValueError as error:
            flash(str(error), "danger")
            return redirect(url_for("admin.admin_products"))

    # 7. UPDATE PRODUK (menggunakan PostgreSQL)
    if product_id:
        try:
            p_id = int(product_id)

            # Mencari produk berdasarkan ID di PostgreSQL
            product = db.session.get(Product, p_id)

            if not product:
                flash('Produk tidak ditemukan.', 'danger')
                return redirect(url_for('admin.admin_products'))

            # Memperbarui data produk
            product.name = name
            product.category = category or None
            product.brand = brand or None
            product.price_num = price_num
            product.stock = stock
            product.description = description or None
            # Pertahankan spesifikasi teks lama jika field legacy tidak dikirim.
            if 'specs' in request.form:
                product.specs = specs or None

            # Mengganti atribut lama dengan atribut terbaru
            product.specifications.clear()

            for index, item in enumerate(specifications):
                product.specifications.append(
                    ProductSpecification(
                        attribute_name=item['attribute_name'],
                        attribute_value=item['attribute_value'],
                        sort_order=index
                    )
                )

            if image_path:
                product.image = image_path

            # Menyimpan perubahan ke database
            db.session.commit()

            logging.info(
                f"PRODUCT UPDATED: Admin '{session.get('user_name')}' "
                f"memperbarui produk '{name}' (ID: {p_id})"
            )

            flash('Produk berhasil diperbarui.', 'success')

            return redirect(
                url_for('admin.admin_products', edit=p_id) + '#form-produk'
            )

        except ValueError:
            db.session.rollback()
            flash('ID produk tidak valid.', 'danger')

        except Exception:
            db.session.rollback()
            logging.exception("Gagal memperbarui produk.")
            flash('Produk gagal diperbarui.', 'danger')

    # 8. CREATE PRODUK (menggunakan PostgreSQL)
    else:
        new_product = Product(
            sku=f"ITC-{uuid.uuid4().hex[:12].upper()}",
            name=name,
            category=category or None,
            brand=brand or None,
            price_num=price_num,
            stock=stock,
            description=description or None,
            specs=specs or None,
            image=image_path,
            is_promo=False
        )

        try:
            db.session.add(new_product)
            db.session.flush()

            # Menyimpan atribut spesifikasi produk baru
            for index, item in enumerate(specifications):
                db.session.add(
                    ProductSpecification(
                        product_id=new_product.id,
                        attribute_name=item['attribute_name'],
                        attribute_value=item['attribute_value'],
                        sort_order=index
                    )
                )

            db.session.commit()

            logging.info(
                f"PRODUCT ADDED: Admin '{session.get('user_name')}' "
                f"menambahkan produk '{name}' (ID: {new_product.id})"
            )

            flash('Produk berhasil ditambahkan.', 'success')

        except Exception:
            db.session.rollback()

            logging.exception(
                "Gagal menambahkan produk ke database."
            )

            flash('Produk gagal ditambahkan.', 'danger')

    return redirect(url_for('admin.admin_products'))

@admin_bp.route('/admin/product/toggle/<int:product_id>', methods=['POST'])
def toggle_product_status(product_id):
    denied = _enforce_admin_access()
    if denied is not None:
        return denied

    try:
        product = db.session.get(Product, product_id)

        if not product:
            flash("Produk tidak ditemukan.", "error")
            return redirect(url_for('admin.admin_products'))

        product.is_active = not product.is_active
        new_status = "Aktif" if product.is_active else "Nonaktif"

        db.session.commit()

        logging.info(
            "PRODUCT STATUS CHANGED: Admin '%s' mengubah status produk '%s' menjadi %s",
            session.get('user_name'),
            product.name,
            new_status
        )

        flash(f"Status produk berhasil diubah menjadi {new_status}.", "success")

    except Exception:
        db.session.rollback()
        logging.exception(
            "ERROR: Gagal mengubah status produk ID %s",
            product_id
        )
        flash("Gagal mengubah status produk.", "error")

    return redirect(url_for('admin.admin_products'))

@admin_bp.route('/admin/product/permanently-delete/<int:product_id>', methods=['POST'])
def permanently_delete_product(product_id):
    denied = _enforce_admin_access()
    if denied is not None:
        return denied

    try:
        product = db.session.get(Product, product_id)

        if not product:
            flash("Produk tidak ditemukan.", "error")
            return redirect(url_for('admin.admin_products'))

        # Periksa apakah produk pernah digunakan dalam pesanan
        order_item = OrderItem.query.filter_by(
            product_id=product_id
        ).first()

        if order_item:
            flash(
                "Produk tidak dapat dihapus karena memiliki riwayat pesanan.",
                "error"
            )
            return redirect(url_for('admin.admin_products'))

        product_name = product.name

        db.session.delete(product)
        db.session.commit()

        logging.info(
            "PRODUCT PERMANENTLY DELETED: Admin '%s' menghapus produk '%s' (ID: %s)",
            session.get('user_name'),
            product_name,
            product_id
        )

        flash("Produk berhasil dihapus permanen.", "success")

    except Exception:
        db.session.rollback()
        logging.exception(
            "ERROR: Gagal menghapus permanen produk ID %s",
            product_id
        )
        flash("Gagal menghapus produk.", "error")

    return redirect(url_for('admin.admin_products'))


# --- MANAJEMEN PENGGUNA DAN PEMBAYARAN ORM ---

def _active_admin():
    """Validasi admin berdasarkan data terbaru di PostgreSQL."""
    user_id = session.get("user_id")
    if not user_id:
        return None

    admin_user = db.session.get(User, user_id)

    if (
        not admin_user
        or admin_user.role != "Admin"
        or admin_user.status != "Aktif"
    ):
        return None

    return admin_user


def _enforce_admin_access():
    """Tolak akses non-admin: 302 ke login jika anonim, 404 jika sudah login bukan Admin aktif."""
    if _active_admin():
        return None

    logging.warning(
        "ADMIN ACCESS DENIED: user_id=%s, IP=%s, endpoint=%s",
        session.get("user_id"),
        request.remote_addr,
        request.endpoint
    )

    if not session.get("user_id"):
        flash("Akses Admin ditolak. Silakan login dengan akun Admin aktif.", "error")
        return redirect(url_for("auth.login"))

    abort(404)


@admin_bp.route('/admin/users', methods=['GET'])
def admin_users():
    if not _active_admin():
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    q = request.args.get('q', '').strip()[:100]
    role_filter = request.args.get('role', 'all')
    status_filter = request.args.get('status', 'all')
    edit_id = request.args.get('edit', type=int)

    stats = {
        'total': User.query.count(),
        'pelanggan_aktif': User.query.filter_by(
            role='Pelanggan', status='Aktif'
        ).count(),
        'admin': User.query.filter_by(role='Admin').count(),
        'nonaktif': User.query.filter_by(status='Nonaktif').count()
    }

    query = User.query

    if q:
        search_pattern = escape_ilike_pattern(q)
        query = query.filter(
            or_(
                User.name.ilike(search_pattern, escape='\\'),
                User.email.ilike(search_pattern, escape='\\')
            )
        )

    if role_filter in ('Pelanggan', 'Admin'):
        query = query.filter_by(role=role_filter)
    else:
        role_filter = 'all'

    if status_filter in ('Aktif', 'Nonaktif'):
        query = query.filter_by(status=status_filter)
    else:
        status_filter = 'all'

    page = parse_page_arg(request.args.get('page'))
    users, pagination = paginate_query(
        query.order_by(User.id.desc()),
        page,
        ADMIN_PER_PAGE
    )
    selected_user = db.session.get(User, edit_id) if edit_id else None

    pagination_params = {}
    if q:
        pagination_params['q'] = q
    if role_filter != 'all':
        pagination_params['role'] = role_filter
    if status_filter != 'all':
        pagination_params['status'] = status_filter

    return render_template(
        'admin/users.html',
        stats=stats,
        users=users,
        selected_user=selected_user,
        search_query=q,
        role_filter=role_filter,
        status_filter=status_filter,
        pagination=pagination,
        pagination_params=pagination_params
    )


@admin_bp.route('/admin/users/save', methods=['POST'])
def save_user_settings():
    admin_user = _active_admin()

    if not admin_user:
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    user_id = request.form.get('user_id', type=int)
    new_role = request.form.get('role', '').strip()
    new_status = request.form.get('status', '').strip()

    if new_role not in ('Pelanggan', 'Admin'):
        flash("Peran pengguna tidak valid.", "error")
        return redirect(url_for('admin.admin_users'))

    if new_status not in ('Aktif', 'Nonaktif'):
        flash("Status pengguna tidak valid.", "error")
        return redirect(url_for('admin.admin_users'))

    try:
        target_user = db.session.get(User, user_id)

        if not target_user:
            flash("Pengguna tidak ditemukan.", "error")
            return redirect(url_for('admin.admin_users'))

        if target_user.id == admin_user.id and (
            new_role != 'Admin' or new_status != 'Aktif'
        ):
            flash(
                "Anda tidak dapat menurunkan peran atau menonaktifkan akun sendiri.",
                "error"
            )
            return redirect(url_for('admin.admin_users'))

        # Lindungi agar selalu ada minimal satu Admin aktif.
        if (
            target_user.role == 'Admin'
            and target_user.status == 'Aktif'
            and (new_role != 'Admin' or new_status != 'Aktif')
        ):
            active_admins = (
                User.query
                .filter_by(role='Admin', status='Aktif')
                .order_by(User.id.asc())
                .with_for_update()
                .all()
            )

            if len(active_admins) <= 1:
                db.session.rollback()
                flash(
                    "Tidak dapat menonaktifkan atau menurunkan peran "
                    "Admin terakhir yang masih aktif.",
                    "error"
                )
                return redirect(url_for('admin.admin_users'))

        target_user.role = new_role
        target_user.status = new_status

        db.session.commit()

        logging.info(
            "USER SETTINGS UPDATED: Admin ID %s mengubah pengguna ID %s menjadi role=%s status=%s",
            admin_user.id,
            target_user.id,
            new_role,
            new_status
        )

        flash("Pengaturan akun berhasil disimpan.", "success")

    except Exception:
        db.session.rollback()
        logging.exception("Gagal memperbarui pengaturan pengguna.")
        flash("Gagal menyimpan pengaturan akun.", "error")

    return redirect(url_for('admin.admin_users'))


@admin_bp.route('/admin/payments/proof/<int:proof_id>')
def admin_payment_proof_image(proof_id):
    """Tampilkan bukti pembayaran hanya kepada admin aktif."""

    admin_user = _active_admin()
    if not admin_user:
        abort(403)

    proof = PaymentProof.query.filter_by(
        id=proof_id
    ).first_or_404()

    # Nama file dibatasi ke basename agar tidak bisa membaca file di luar folder.
    filename = os.path.basename(proof.filename)
    file_path = os.path.join(
        current_app.config["PAYMENT_PROOF_UPLOAD_FOLDER"],
        filename
    )

    if not os.path.isfile(file_path):
        abort(404)

    return send_file(
        file_path,
        mimetype="image/jpeg",
        as_attachment=False,
        download_name="bukti-pembayaran.jpg"
    )


@admin_bp.route('/admin/payments', methods=['GET'])
def admin_payments():
    if not _active_admin():
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    q = request.args.get('q', '').strip()[:100]
    status_filter = request.args.get('status', 'Menunggu Approval')
    selected_id = request.args.get('inv', '').strip()

    pending_count = Payment.query.filter_by(
        status='Menunggu Approval'
    ).count()
    reconciliation_count = Payment.query.filter_by(
        status='Perlu Rekonsiliasi'
    ).count()

    query = Payment.query.join(User)

    if q:
        search_pattern = escape_ilike_pattern(q)
        query = query.filter(
            or_(
                Payment.id.ilike(search_pattern, escape='\\'),
                Payment.order_id.ilike(search_pattern, escape='\\'),
                User.name.ilike(search_pattern, escape='\\'),
                User.email.ilike(search_pattern, escape='\\')
            )
        )

    allowed_statuses = (
        'Menunggu Approval',
        'Disetujui',
        'Ditolak',
        'Perlu Rekonsiliasi',
    )

    if status_filter in allowed_statuses:
        query = query.filter(Payment.status == status_filter)
    else:
        status_filter = 'all'

    page = parse_page_arg(request.args.get('page'))
    ordered_query = query.order_by(
        Payment.payment_date.desc(),
        Payment.id.desc()
    )
    payment_records, pagination = paginate_query(
        ordered_query,
        page,
        ADMIN_PER_PAGE
    )

    pagination_params = {'status': status_filter}
    if q:
        pagination_params['q'] = q

    def payment_view(payment):
        latest_proof = (
            PaymentProof.query
            .filter_by(payment_id=payment.id)
            .order_by(
                PaymentProof.uploaded_at.desc(),
                PaymentProof.id.desc()
            )
            .first()
        )

        order = payment.order
        invoice_items = []
        subtotal_amount = Decimal("0")

        if order:
            for item in order.items:
                product_name = (
                    item.product.name
                    if item.product else "Produk tidak tersedia"
                )
                quantity = item.quantity or 0
                unit_price = item.price_at_purchase or Decimal("0")
                item_subtotal = unit_price * quantity
                subtotal_amount += item_subtotal

                invoice_items.append({
                    'product_name': product_name,
                    'quantity': quantity,
                    'unit_price': format_rupiah(unit_price),
                    'subtotal': format_rupiah(item_subtotal)
                })

        shipping_fee = order.shipping_fee if order else Decimal("0")
        order_total = order.total_amount if order else Decimal("0")

        amount_matches_order = bool(
            order and payment.amount_num == order_total
        )
        invoice_matches_order = bool(
            order and subtotal_amount + shipping_fee == order_total
        )

        return {
            'id': payment.id,
            'order_id': payment.order_id,
            'user': payment.user.name if payment.user else 'Pengguna tidak ditemukan',
            'amount': format_rupiah(payment.amount_num),
            'status': payment.status,
            'method': payment.method,
            'date': (
                payment.payment_date.strftime('%d-%m-%Y %H:%M')
                if payment.payment_date else '-'
            ),
            'order_status': order.status if order else '-',
            'invoice_items': invoice_items,
            'subtotal': format_rupiah(subtotal_amount),
            'shipping_fee': format_rupiah(shipping_fee),
            'order_total': format_rupiah(order_total) if order else '-',
            'amount_matches_order': amount_matches_order,
            'invoice_matches_order': invoice_matches_order,
            'proof_id': latest_proof.id if latest_proof else None,
            'proof_status': latest_proof.review_status if latest_proof else None,
            'proof_date': (
                latest_proof.uploaded_at.strftime('%d-%m-%Y %H:%M')
                if latest_proof and latest_proof.uploaded_at else '-'
            ),
            'proof_rejection_reason': (
                latest_proof.rejection_reason if latest_proof else None
            ),
            'is_midtrans': payment.method == MIDTRANS_PAYMENT_METHOD,
            'midtrans_transaction_id': payment.midtrans_transaction_id,
            'midtrans_transaction_status': payment.midtrans_transaction_status,
            'midtrans_payment_type': payment.midtrans_payment_type,
            'midtrans_fraud_status': payment.midtrans_fraud_status,
            'midtrans_notified_at': (
                payment.midtrans_notified_at.strftime('%d-%m-%Y %H:%M')
                if payment.midtrans_notified_at else '-'
            ),
            'stock_restored_by_gateway': bool(payment.stock_restored_by_gateway),
        }

    payments = [payment_view(p) for p in payment_records]

    selected_record = next(
        (p for p in payment_records if p.id == selected_id),
        None
    )

    if not selected_record and selected_id:
        selected_record = query.filter(Payment.id == selected_id).first()

    if not selected_record and payment_records:
        selected_record = payment_records[0]

    selected_payment = (
        payment_view(selected_record) if selected_record else None
    )

    return render_template(
        'admin/payments.html',
        payments=payments,
        selected_payment=selected_payment,
        pending_count=pending_count,
        reconciliation_count=reconciliation_count,
        search_query=q,
        status_filter=status_filter,
        pagination=pagination,
        pagination_params=pagination_params
    )


@admin_bp.route('/admin/payments/action', methods=['POST'])
def process_payment_action():
    admin_user = _active_admin()

    if not admin_user:
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    payment_id = request.form.get('payment_id', '').strip()
    action = request.form.get('action', '').strip()
    reason = request.form.get('reason', '').strip()

    if action not in ('approve', 'reject'):
        flash("Aksi pembayaran tidak valid.", "error")
        return redirect(url_for('admin.admin_payments'))

    if action == 'reject' and not reason:
        flash("Alasan penolakan wajib diisi.", "error")
        return redirect(url_for('admin.admin_payments', inv=payment_id))

    if len(reason) > 500:
        flash("Alasan penolakan maksimal 500 karakter.", "error")
        return redirect(url_for('admin.admin_payments', inv=payment_id))

    try:
        # Pre-read non-lock untuk mengambil metadata relasi tanpa mengunci Payment lebih dulu.
        payment_meta = (
            db.session.query(Payment.order_id, Payment.user_id)
            .filter_by(id=payment_id)
            .first()
        )

        if not payment_meta:
            flash("Pembayaran tidak ditemukan.", "error")
            return redirect(url_for('admin.admin_payments'))

        # Urutan penguncian wajib konsisten dengan Midtrans polling & pembatalan:
        # Order -> Payment -> PaymentProof -> OrderCancellationRequest
        order = (
            Order.query
            .filter_by(id=payment_meta.order_id, user_id=payment_meta.user_id)
            .with_for_update()
            .first()
        )

        payment = (
            Payment.query
            .filter_by(
                id=payment_id,
                order_id=payment_meta.order_id,
                user_id=payment_meta.user_id,
            )
            .with_for_update()
            .first()
        )

        if not payment:
            db.session.rollback()
            flash("Pembayaran tidak ditemukan.", "error")
            return redirect(url_for('admin.admin_payments'))

        if payment.status == 'Perlu Rekonsiliasi':
            db.session.rollback()
            flash(
                "Pembayaran berstatus Perlu Rekonsiliasi tidak dapat diproses melalui "
                "approval transfer manual.",
                "warning"
            )
            return redirect(
                url_for('admin.admin_payments', inv=payment_id)
            )

        if payment.method == MIDTRANS_PAYMENT_METHOD:
            db.session.rollback()
            flash(
                "Pembayaran Midtrans Snap disinkronkan langsung melalui status transaksi Midtrans.",
                "warning"
            )
            return redirect(
                url_for('admin.admin_payments', inv=payment_id)
            )

        if payment.status != 'Menunggu Approval':
            db.session.rollback()
            flash("Pembayaran ini tidak sedang menunggu persetujuan.", "warning")
            return redirect(
                url_for('admin.admin_payments', inv=payment_id)
            )

        # Pastikan pesanan terkait tersedia, cocok dengan payment, dan masih menunggu pembayaran.
        if (
            not order
            or payment.order_id != order.id
            or payment.user_id != order.user_id
            or order.status != 'Menunggu Pembayaran'
        ):
            db.session.rollback()
            flash("Status pesanan tidak memungkinkan verifikasi pembayaran.", "warning")
            return redirect(
                url_for('admin.admin_payments', inv=payment_id)
            )

        # Hanya bukti terbaru yang boleh diproses.
        latest_proof = (
            PaymentProof.query
            .filter_by(payment_id=payment.id)
            .order_by(
                PaymentProof.uploaded_at.desc(),
                PaymentProof.id.desc()
            )
            .with_for_update()
            .first()
        )

        if not latest_proof or latest_proof.review_status != 'Menunggu':
            db.session.rollback()
            flash("Bukti transfer belum tersedia atau sudah diproses.", "warning")
            return redirect(
                url_for('admin.admin_payments', inv=payment_id)
            )

        # Validasi integritas invoice sebelum pembayaran disetujui.
        if action == 'approve':
            pending_cancel = (
                OrderCancellationRequest.query
                .filter_by(order_id=order.id, status='Menunggu Persetujuan')
                .with_for_update()
                .first()
            )
            if pending_cancel is not None:
                db.session.rollback()
                flash(
                    "Pembayaran tidak dapat disetujui karena pesanan masih memiliki "
                    "permintaan pembatalan yang menunggu persetujuan.",
                    "warning"
                )
                return redirect(
                    url_for('admin.admin_payments', inv=payment_id)
                )

            invoice_subtotal = sum(
                (
                    (item.price_at_purchase or Decimal("0")) * item.quantity
                    for item in order.items
                ),
                Decimal("0")
            )
            invoice_total = invoice_subtotal + (
                order.shipping_fee or Decimal("0")
            )

            if (
                payment.amount_num != order.total_amount
                or invoice_total != order.total_amount
            ):
                db.session.rollback()
                flash(
                    "Pembayaran tidak dapat disetujui karena nominal invoice tidak cocok.",
                    "error"
                )
                return redirect(
                    url_for('admin.admin_payments', inv=payment_id)
                )

        if action == 'approve':
            payment.status = 'Disetujui'
            order.status = 'Diproses'

            latest_proof.review_status = 'Disetujui'
            latest_proof.rejection_reason = None

            log_action = 'APPROVED'
            success_message = "Pembayaran disetujui dan pesanan masuk proses."

        else:
            payment.status = 'Ditolak'
            latest_proof.review_status = 'Ditolak'
            latest_proof.rejection_reason = reason

            log_action = 'REJECTED'
            success_message = "Pembayaran ditolak. Customer dapat mengunggah ulang bukti."

        latest_proof.reviewed_at = db.func.now()
        latest_proof.reviewed_by = admin_user.id

        db.session.commit()

        logging.info(
            "PAYMENT %s: Admin ID %s memproses pembayaran %s, bukti ID %s",
            log_action,
            admin_user.id,
            payment_id,
            latest_proof.id
        )

        flash(success_message, "success")

    except Exception:
        db.session.rollback()
        logging.exception(
            "Gagal memproses pembayaran ID %s",
            payment_id
        )
        flash("Gagal memproses pembayaran.", "error")

    return redirect(
        url_for('admin.admin_payments', inv=payment_id)
    )


@admin_bp.before_request
def protect_admin_routes():
    """Lindungi seluruh endpoint Admin berdasarkan data PostgreSQL."""
    return _enforce_admin_access()


# ==========================================
# FR-009: PERSETUJUAN AKTIVASI AKUN
# ==========================================

@admin_bp.route('/admin/activation-requests', methods=['GET'])
def admin_activation_requests():
    if not _active_admin():
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    page = parse_page_arg(request.args.get('page'))
    ordered_query = ActivationRequest.query.filter_by(
        status='Menunggu Persetujuan'
    ).order_by(
        ActivationRequest.verified_at.asc(),
        ActivationRequest.id.asc()
    )
    requests_list, pagination = paginate_query(
        ordered_query,
        page,
        ADMIN_PER_PAGE
    )

    return render_template(
        'admin/activation_requests.html',
        activation_requests=requests_list,
        pagination=pagination,
        pagination_params={}
    )


@admin_bp.route(
    '/admin/activation-requests/<int:request_id>/decision',
    methods=['POST']
)
def decide_activation_request(request_id):
    admin_user = _active_admin()

    if not admin_user:
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    decision = request.form.get('decision', '').strip()

    if decision not in ('approve', 'reject'):
        flash("Keputusan aktivasi tidak valid.", "error")
        return redirect(url_for('admin.admin_activation_requests'))

    try:
        activation = ActivationRequest.query.filter_by(
            id=request_id,
            status='Menunggu Persetujuan'
        ).with_for_update().first()

        if not activation:
            db.session.rollback()
            flash(
                "Pengajuan tidak ditemukan atau sudah diproses.",
                "error"
            )
            return redirect(url_for('admin.admin_activation_requests'))

        target_user = db.session.get(User, activation.user_id)

        if (
            not target_user
            or target_user.role != 'Pelanggan'
            or target_user.status != 'Nonaktif'
            or activation.verified_at is None
        ):
            db.session.rollback()
            flash(
                "Data akun tidak memenuhi syarat aktivasi.",
                "error"
            )
            return redirect(url_for('admin.admin_activation_requests'))

        activation.reviewed_by = admin_user.id
        activation.reviewed_at = datetime.now(timezone.utc)

        if decision == 'approve':
            target_user.status = 'Aktif'
            activation.status = 'Disetujui'
            activation.rejection_reason = None
            success_message = "Pengajuan aktivasi berhasil disetujui."
        else:
            reason = request.form.get(
                'rejection_reason', ''
            ).strip()

            activation.status = 'Ditolak'
            activation.rejection_reason = (
                reason[:255] if reason else "Tidak ada alasan diberikan."
            )
            # Status akun tetap Nonaktif.
            success_message = "Pengajuan aktivasi berhasil ditolak."

        db.session.commit()

        logging.info(
            "ACTIVATION DECISION: request_id=%s, admin_id=%s, decision=%s",
            activation.id,
            admin_user.id,
            activation.status
        )

        flash(success_message, "success")

    except Exception:
        db.session.rollback()
        logging.exception(
            "ACTIVATION DECISION FAILED: request_id=%s",
            request_id
        )
        flash("Gagal memproses keputusan aktivasi.", "error")

    return redirect(url_for('admin.admin_activation_requests'))


# ==========================================
# FR-010: LAPORAN TRANSAKSI
# ==========================================

def _get_report_period():
    """Validasi periode laporan dari parameter URL."""
    today = date.today()

    start_raw = request.args.get(
        'start_date',
        (today - timedelta(days=29)).isoformat()
    )
    end_raw = request.args.get(
        'end_date',
        today.isoformat()
    )

    try:
        start_date = date.fromisoformat(start_raw)
        end_date = date.fromisoformat(end_raw)
    except (TypeError, ValueError):
        abort(400, description="Format tanggal laporan tidak valid.")

    if start_date > end_date:
        abort(400, description="Tanggal awal tidak boleh melewati tanggal akhir.")

    if (end_date - start_date).days > 366:
        abort(400, description="Rentang laporan maksimal 367 hari.")

    return start_date, end_date


def _get_approved_report_query(start_date, end_date):
    """Bangun query pembayaran disetujui dalam rentang tanggal inklusif."""
    start_datetime = datetime.combine(
        start_date,
        datetime.min.time()
    )
    end_datetime = datetime.combine(
        end_date + timedelta(days=1),
        datetime.min.time()
    )

    return Payment.query.join(
        User,
        Payment.user_id == User.id
    ).join(
        Order,
        Payment.order_id == Order.id
    ).filter(
        Payment.status == 'Disetujui',
        Order.status != 'Dibatalkan',
        Payment.payment_date >= start_datetime,
        Payment.payment_date < end_datetime
    ).order_by(
        Payment.payment_date.desc(),
        Payment.id.desc()
    )


def _get_approved_report_data(start_date, end_date):
    """Ambil seluruh pembayaran disetujui dalam rentang tanggal inklusif (untuk ekspor)."""
    payments = _get_approved_report_query(start_date, end_date).all()

    total_revenue = sum(
        (payment.amount_num or Decimal("0") for payment in payments),
        Decimal("0")
    )

    return payments, total_revenue


@admin_bp.route('/admin/reports', methods=['GET'])
def admin_reports():
    start_date, end_date = _get_report_period()

    report_query = _get_approved_report_query(start_date, end_date)
    total_revenue = (
        report_query
        .with_entities(func.coalesce(func.sum(Payment.amount_num), 0))
        .order_by(None)
        .scalar()
    ) or Decimal("0")

    page = parse_page_arg(request.args.get('page'))
    payments, pagination = paginate_query(
        report_query,
        page,
        ADMIN_PER_PAGE
    )
    pagination_params = {
        'start_date': start_date.isoformat(),
        'end_date': end_date.isoformat(),
    }

    return render_template(
        'admin/reports.html',
        payments=payments,
        total_revenue=format_rupiah(total_revenue),
        format_rupiah=format_rupiah,
        total_transactions=pagination['total'],
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        pagination=pagination,
        pagination_params=pagination_params
    )

@admin_bp.route('/admin/reports/export/pdf', methods=['GET'])
def admin_export_report_pdf():
    """Ekspor laporan transaksi disetujui ke PDF."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

    start_date, end_date = _get_report_period()
    payments, total_revenue = _get_approved_report_data(start_date, end_date)

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=30,
        leftMargin=30,
        topMargin=30,
        bottomMargin=30
    )

    styles = getSampleStyleSheet()
    elements = [
        Paragraph("Laporan Transaksi ITCorner.id", styles["Title"]),
        Paragraph(
            f"Periode: {start_date.isoformat()} sampai {end_date.isoformat()}",
            styles["Normal"]
        ),
        Spacer(1, 16)
    ]

    rows = [[
        "ID Pembayaran", "ID Pesanan", "Pelanggan",
        "Metode", "Tanggal", "Nominal"
    ]]

    for payment in payments:
        customer_name = payment.user.name if payment.user else "Tidak tersedia"
        payment_date = (
            payment.payment_date.strftime("%d-%m-%Y %H:%M")
            if payment.payment_date else "-"
        )
        rows.append([
            str(payment.id),
            str(payment.order_id or "-"),
            str(customer_name or "-"),
            str(payment.method or "-"),
            payment_date,
            format_rupiah(payment.amount_num or Decimal("0"))
        ])

    table = Table(
        rows,
        repeatRows=1,
        colWidths=[105, 105, 130, 90, 110, 110]
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
            colors.white, colors.HexColor("#f1f5f9")
        ]),
        ("ALIGN", (-1, 1), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    elements.append(table)
    elements.append(Spacer(1, 12))
    elements.append(Paragraph(
        f"Total transaksi: {len(payments)} | Total omzet: {format_rupiah(total_revenue)}",
        styles["Heading2"]
    ))

    document.build(elements)
    buffer.seek(0)

    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"laporan-transaksi-{start_date.isoformat()}-sampai-{end_date.isoformat()}.pdf"
    )

def _safe_excel_text(value):
    """Cegah teks tidak tepercaya dieksekusi sebagai formula Excel."""
    text = str(value if value is not None else "")
    check = text.lstrip(" \t\r\n")
    if text.startswith(("\t", "\r")) or check.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text



@admin_bp.route('/admin/reports/export/excel', methods=['GET'])
def admin_export_report_excel():
    """Ekspor laporan transaksi disetujui ke Excel."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    start_date, end_date = _get_report_period()
    payments, total_revenue = _get_approved_report_data(start_date, end_date)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Laporan Transaksi"

    sheet.append(["LAPORAN TRANSAKSI ITCORNER.ID"])
    sheet.append([
        "Periode",
        f"{start_date.isoformat()} sampai {end_date.isoformat()}"
    ])
    sheet.append([])
    sheet.append([
        "ID Pembayaran", "ID Pesanan", "Pelanggan",
        "Metode", "Tanggal Pembayaran", "Nominal (Rp)"
    ])

    for cell in sheet[4]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1E293B")
        cell.alignment = Alignment(horizontal="center")

    for payment in payments:
        sheet.append([
            _safe_excel_text(payment.id),
            _safe_excel_text(payment.order_id),
            _safe_excel_text(payment.user.name if payment.user else "Tidak tersedia"),
            _safe_excel_text(payment.method),
            payment.payment_date.strftime("%d-%m-%Y %H:%M")
            if payment.payment_date else "-",
            float(payment.amount_num or Decimal("0"))
        ])

    sheet.append([])
    sheet.append(["Total transaksi", len(payments)])
    sheet.append(["Total omzet (Rp)", float(total_revenue)])

    widths = [22, 22, 28, 20, 24, 20]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    sheet.freeze_panes = "A5"
    sheet.auto_filter.ref = f"A4:F{4 + len(payments)}"

    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)

    return send_file(
        buffer,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"laporan-transaksi-{start_date.isoformat()}-sampai-{end_date.isoformat()}.xlsx"
    )



@admin_bp.route('/admin/cancellations', methods=['GET'])
def admin_cancellations():
    admin_user = _active_admin()
    if not admin_user:
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    status_filter = request.args.get('status', 'all').strip()
    search_query = request.args.get('q', '').strip()[:100]

    allowed_statuses = {
        'all',
        'Menunggu Persetujuan',
        'Disetujui',
        'Ditolak',
        'Dibatalkan Otomatis',
    }
    if status_filter not in allowed_statuses:
        status_filter = 'all'

    query = (
        OrderCancellationRequest.query
        .join(Order, Order.id == OrderCancellationRequest.order_id)
        .join(User, User.id == OrderCancellationRequest.user_id)
    )

    if status_filter != 'all':
        query = query.filter(OrderCancellationRequest.status == status_filter)

    if search_query:
        pattern = escape_ilike_pattern(search_query)
        query = query.filter(
            or_(
                OrderCancellationRequest.order_id.ilike(pattern, escape="\\"),
                User.name.ilike(pattern, escape="\\"),
            )
        )

    page = parse_page_arg(request.args.get('page'))
    ordered_query = query.order_by(
        OrderCancellationRequest.created_at.desc(),
        OrderCancellationRequest.id.desc()
    )
    requests_list, pagination = paginate_query(
        ordered_query,
        page,
        ADMIN_PER_PAGE
    )

    pagination_params = {}
    if search_query:
        pagination_params['q'] = search_query
    if status_filter != 'all':
        pagination_params['status'] = status_filter

    pending_count = OrderCancellationRequest.query.filter_by(
        status='Menunggu Persetujuan'
    ).count()

    order_ids = [req.order_id for req in requests_list]
    payment_map = {}
    if order_ids:
        payments = Payment.query.filter(Payment.order_id.in_(order_ids)).all()
        payment_map = {payment.order_id: payment for payment in payments}

    cancellation_rows = []
    for req in requests_list:
        payment = payment_map.get(req.order_id)
        cancellation_rows.append({
            'id': req.id,
            'order_id': req.order_id,
            'customer_name': req.user.name if req.user else '-',
            'customer_email': req.user.email if req.user else '-',
            'previous_order_status': req.previous_order_status,
            'current_order_status': req.order.status if req.order else '-',
            'payment_status': payment.status if payment else '-',
            'payment_method': payment.method if payment else '-',
            'is_midtrans': bool(payment and payment.method == MIDTRANS_PAYMENT_METHOD),
            'midtrans_transaction_status': payment.midtrans_transaction_status if payment else None,
            'midtrans_transaction_id': payment.midtrans_transaction_id if payment else None,
            'needs_reconciliation': bool(payment and payment.status == 'Perlu Rekonsiliasi'),
            'paid_while_pending': bool(
                payment and payment.status == 'Disetujui' and req.status == 'Menunggu Persetujuan'
            ),
            'total_amount': format_rupiah(req.order.total_amount) if req.order else '-',
            'reason_category': req.reason_category,
            'reason_detail': req.reason_detail,
            'status': req.status,
            'stock_restored': req.stock_restored,
            'admin_decision_note': req.admin_decision_note,
            'reviewer_name': req.reviewer.name if req.reviewer else None,
            'created_at': req.created_at.strftime('%d %b %Y, %H:%M') if req.created_at else '-',
            'reviewed_at': req.reviewed_at.strftime('%d %b %Y, %H:%M') if req.reviewed_at else None,
        })

    return render_template(
        'admin/cancellations.html',
        cancellations=cancellation_rows,
        pending_count=pending_count,
        status_filter=status_filter,
        search_query=search_query,
        pagination=pagination,
        pagination_params=pagination_params
    )


@admin_bp.route('/admin/cancellations/action', methods=['POST'])
def process_cancellation_action():
    admin_user = _active_admin()
    if not admin_user:
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    raw_id = request.form.get('cancellation_id', '').strip()
    action = request.form.get('action', '').strip()
    reason = request.form.get('reason', '').strip()

    if not raw_id.isdigit():
        flash("ID permintaan pembatalan tidak valid.", "error")
        return redirect(url_for('admin.admin_cancellations'))

    cancellation_id = int(raw_id)

    if action not in ('approve', 'reject'):
        flash("Aksi pembatalan tidak valid.", "error")
        return redirect(url_for('admin.admin_cancellations'))

    if action == 'reject' and not reason:
        flash("Alasan penolakan pembatalan wajib diisi.", "error")
        return redirect(url_for('admin.admin_cancellations'))

    if len(reason) > 500:
        flash("Catatan keputusan maksimal 500 karakter.", "error")
        return redirect(url_for('admin.admin_cancellations'))

    try:
        cancel_meta = (
            db.session.query(
                OrderCancellationRequest.order_id,
                OrderCancellationRequest.user_id,
            )
            .filter_by(id=cancellation_id)
            .first()
        )

        if not cancel_meta:
            flash("Permintaan pembatalan tidak ditemukan.", "error")
            return redirect(url_for('admin.admin_cancellations'))

        # Samakan urutan lock dengan endpoint customer:
        # Order -> Payment -> OrderCancellationRequest -> Product
        order = (
            Order.query
            .filter_by(id=cancel_meta.order_id, user_id=cancel_meta.user_id)
            .with_for_update()
            .first()
        )

        payment = (
            Payment.query
            .filter_by(order_id=cancel_meta.order_id, user_id=cancel_meta.user_id)
            .with_for_update()
            .first()
        )

        all_cancel_reqs = (
            OrderCancellationRequest.query
            .filter_by(order_id=cancel_meta.order_id)
            .order_by(OrderCancellationRequest.id.asc())
            .with_for_update()
            .all()
        )
        cancel_req = next(
            (req for req in all_cancel_reqs if req.id == cancellation_id),
            None,
        )

        if not cancel_req:
            db.session.rollback()
            flash("Permintaan pembatalan tidak ditemukan.", "error")
            return redirect(url_for('admin.admin_cancellations'))

        if cancel_req.status != 'Menunggu Persetujuan':
            db.session.rollback()
            flash("Permintaan pembatalan ini sudah diproses.", "warning")
            return redirect(url_for('admin.admin_cancellations'))

        if not order or order.status in ('Dikirim', 'Selesai', 'Dibatalkan'):
            db.session.rollback()
            flash(
                "Status pesanan tidak memungkinkan persetujuan pembatalan.",
                "warning"
            )
            return redirect(url_for('admin.admin_cancellations'))

        now = datetime.now(timezone.utc)
        cancel_req.reviewed_by = admin_user.id
        cancel_req.reviewed_at = now
        cancel_req.admin_decision_note = reason or None

        flash_category = "success"
        if action == 'approve':
            cancel_req.status = 'Disetujui'
            order.status = 'Dibatalkan'
            restore_order_stock_once(order, cancel_req)
            if payment is not None and payment.method == MIDTRANS_PAYMENT_METHOD and payment.status == 'Disetujui':
                payment.status = 'Perlu Rekonsiliasi'
                success_msg = (
                    f"Pembatalan pesanan {order.id} disetujui dan stok produk dikembalikan. "
                    "Pembayaran Midtrans yang sudah disetujui ditandai Perlu Rekonsiliasi."
                )
            elif payment is not None and payment.status in (
                'Menunggu Pembayaran',
                'Menunggu Approval',
                'Disetujui',
            ):
                payment.status = 'Dibatalkan'
                success_msg = (
                    f"Pembatalan pesanan {order.id} disetujui dan stok produk dikembalikan."
                )
            else:
                success_msg = (
                    f"Pembatalan pesanan {order.id} disetujui dan stok produk dikembalikan."
                )
            log_action = "CANCELLATION APPROVED"
        else:
            cancel_req.status = 'Ditolak'
            if (
                payment is not None
                and payment.status == 'Disetujui'
                and order.status == 'Menunggu Pembayaran'
            ):
                reserved_ok, _ = reserve_order_stock_if_restored(
                    order, payment, all_cancel_reqs
                )
                if reserved_ok:
                    order.status = 'Diproses'
                    success_msg = (
                        f"Permintaan pembatalan pesanan {order.id} ditolak. "
                        "Karena pembayaran sudah disetujui, status pesanan diperbarui menjadi Diproses."
                    )
                    log_action = "CANCELLATION REJECTED (SYNCED PROCESSING)"
                else:
                    order.status = 'Dibatalkan'
                    payment.status = 'Perlu Rekonsiliasi'
                    flash_category = "warning"
                    success_msg = (
                        f"Permintaan pembatalan pesanan {order.id} ditolak, tetapi stok produk "
                        "tidak mencukupi untuk mengaktifkan kembali pesanan. Pesanan dibatalkan "
                        "dan pembayaran ditandai Perlu Rekonsiliasi."
                    )
                    log_action = "CANCELLATION REJECTED (RECONCILIATION REQUIRED)"
            elif (
                payment is not None
                and payment.method == MIDTRANS_PAYMENT_METHOD
                and payment.status in ('Dibatalkan', 'Ditolak')
                and order.status == 'Menunggu Pembayaran'
            ):
                order.status = 'Dibatalkan'
                _restore_stock_once_from_gateway(order, payment)
                flash_category = "warning"
                success_msg = (
                    f"Permintaan pembatalan pesanan {order.id} ditolak, tetapi pembayaran Midtrans "
                    f"sudah berstatus {payment.status}. Pesanan disinkronkan menjadi Dibatalkan."
                )
                log_action = "CANCELLATION REJECTED (SYNCED GATEWAY CANCELLED)"
            else:
                success_msg = (
                    f"Permintaan pembatalan pesanan {order.id} ditolak. "
                    f"Pesanan tetap berstatus {order.status}."
                )
                log_action = "CANCELLATION REJECTED"

        db.session.commit()

        logging.info(
            "%s: Admin ID %s memproses pembatalan ID %s (order=%s)",
            log_action,
            admin_user.id,
            cancel_req.id,
            order.id,
        )
        flash(success_msg, flash_category)

    except Exception:
        db.session.rollback()
        logging.exception(
            "PROCESS CANCELLATION ACTION FAILED: admin_id=%s, cancellation_id=%s",
            admin_user.id,
            cancellation_id,
        )
        flash("Gagal memproses keputusan pembatalan.", "error")

    return redirect(url_for('admin.admin_cancellations'))


ORDER_ALLOWED_TRANSITIONS = {
    'Diproses': 'Dikirim',
    'Dikirim': 'Selesai',
}


@admin_bp.route('/admin/orders', methods=['GET'])
def admin_orders():
    admin_user = _active_admin()
    if not admin_user:
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    status_filter = request.args.get('status', 'all').strip()
    search_query = request.args.get('q', '').strip()[:100]
    selected_order_id = request.args.get('order', '').strip()

    allowed_statuses = (
        'Menunggu Pembayaran',
        'Diproses',
        'Dikirim',
        'Selesai',
        'Dibatalkan',
    )
    if status_filter not in allowed_statuses:
        status_filter = 'all'

    processing_count = Order.query.filter_by(status='Diproses').count()
    shipped_count = Order.query.filter_by(status='Dikirim').count()

    query = Order.query.join(User, Order.user_id == User.id)
    if status_filter != 'all':
        query = query.filter(Order.status == status_filter)

    if search_query:
        pattern = escape_ilike_pattern(search_query)
        query = query.filter(
            or_(
                Order.id.ilike(pattern, escape='\\'),
                User.name.ilike(pattern, escape='\\'),
                User.email.ilike(pattern, escape='\\'),
                Order.recipient_name.ilike(pattern, escape='\\'),
                Order.tracking_number.ilike(pattern, escape='\\'),
                Order.courier_name.ilike(pattern, escape='\\'),
            )
        )

    page = parse_page_arg(request.args.get('page'))
    ordered_query = query.order_by(Order.created_at.desc(), Order.id.desc())
    order_records, pagination = paginate_query(
        ordered_query,
        page,
        ADMIN_PER_PAGE
    )
    order_ids = [order.id for order in order_records]

    extra_selected_order = None
    if selected_order_id and selected_order_id not in order_ids:
        extra_selected_order = query.filter(Order.id == selected_order_id).first()

    lookup_order_ids = list(order_ids)
    if extra_selected_order is not None:
        lookup_order_ids.append(extra_selected_order.id)

    pagination_params = {}
    if search_query:
        pagination_params['q'] = search_query
    if status_filter != 'all':
        pagination_params['status'] = status_filter

    payment_map = {}
    cancel_map = {}
    if lookup_order_ids:
        payments = Payment.query.filter(Payment.order_id.in_(lookup_order_ids)).all()
        payment_map = {payment.order_id: payment for payment in payments}

        cancel_reqs = (
            OrderCancellationRequest.query
            .filter(OrderCancellationRequest.order_id.in_(lookup_order_ids))
            .order_by(
                OrderCancellationRequest.created_at.desc(),
                OrderCancellationRequest.id.desc(),
            )
            .all()
        )
        for cancel_req in cancel_reqs:
            if cancel_req.order_id not in cancel_map:
                cancel_map[cancel_req.order_id] = cancel_req

    def serialize_order(order):
        payment = payment_map.get(order.id)
        latest_cancel = cancel_map.get(order.id)
        has_pending_cancel = bool(
            latest_cancel and latest_cancel.status == 'Menunggu Persetujuan'
        )
        payment_status = payment.status if payment else '-'
        next_status = ORDER_ALLOWED_TRANSITIONS.get(order.status)
        shipping = build_shipping_summary(
            order,
            payment=payment,
            latest_cancel=latest_cancel,
        )

        order_items = []
        subtotal_amount = Decimal("0")
        for item in order.items:
            unit_price = item.price_at_purchase or Decimal("0")
            qty = item.quantity or 0
            item_subtotal = unit_price * qty
            subtotal_amount += item_subtotal
            order_items.append({
                'product_name': item.product.name if item.product else 'Produk tidak tersedia',
                'quantity': qty,
                'unit_price': format_rupiah(unit_price),
                'subtotal': format_rupiah(item_subtotal),
            })

        return {
            'id': order.id,
            'customer_name': order.user.name if order.user else 'Pengguna tidak ditemukan',
            'customer_email': order.user.email if order.user else '-',
            'recipient_name': order.recipient_name,
            'recipient_phone': order.recipient_phone,
            'shipping_address': order.shipping_address,
            'district': order.district,
            'city': order.city,
            'province': order.province,
            'postal_code': order.postal_code,
            'customer_note': order.customer_note,
            'created_at': (
                order.created_at.strftime('%d %b %Y, %H:%M')
                if order.created_at else '-'
            ),
            'status': order.status,
            'subtotal': format_rupiah(subtotal_amount),
            'shipping_fee': format_rupiah(order.shipping_fee or Decimal("0")),
            'total_amount': format_rupiah(order.total_amount),
            'payment_id': payment.id if payment else None,
            'payment_method': payment.method if payment else '-',
            'payment_status': payment_status,
            'cancel_status': latest_cancel.status if latest_cancel else None,
            'has_pending_cancel': has_pending_cancel,
            'order_items': order_items,
            'next_status': next_status,
            'courier_name': shipping['courier_name'],
            'tracking_number': shipping['tracking_number'],
            'shipping_note': shipping['shipping_note'],
            'shipping_updated_at': shipping['shipping_updated_at'],
            'shipped_at': shipping['shipped_at'],
            'delivered_at': shipping['delivered_at'],
            'has_shipping_info': shipping['has_shipping_info'],
            'shipping_history': shipping['history'],
            'can_edit_shipping': bool(
                order.status in SHIPPING_EDITABLE_STATUSES
                and payment_status == 'Disetujui'
                and not has_pending_cancel
            ),
            'can_advance': bool(
                next_status is not None
                and payment_status == 'Disetujui'
                and not has_pending_cancel
            ),
        }

    orders = [serialize_order(o) for o in order_records]
    selected_order = next(
        (o for o in orders if o['id'] == selected_order_id),
        None,
    )
    if selected_order is None and extra_selected_order is not None:
        selected_order = serialize_order(extra_selected_order)
    if selected_order is None and orders:
        selected_order = orders[0]

    return render_template(
        'admin/orders.html',
        orders=orders,
        selected_order=selected_order,
        processing_count=processing_count,
        shipped_count=shipped_count,
        status_filter=status_filter,
        search_query=search_query,
        courier_choices=COURIER_CHOICES,
        pagination=pagination,
        pagination_params=pagination_params,
    )


@admin_bp.route('/admin/orders/action', methods=['POST'])
def update_order_status():
    admin_user = _active_admin()
    if not admin_user:
        flash("Akses admin ditolak. Silakan login kembali.", "error")
        return redirect(url_for('auth.login'))

    order_id = request.form.get('order_id', '').strip()
    action_type = request.form.get('action_type', '').strip()
    target_status = request.form.get('target_status', '').strip()

    is_save_shipping = (action_type == 'save_shipping')
    if not order_id or action_type not in ('', 'status', 'save_shipping'):
        flash("Permintaan pembaruan status pesanan tidak valid.", "error")
        return redirect(
            url_for('admin.admin_orders', order=order_id) if order_id else url_for('admin.admin_orders')
        )

    if not is_save_shipping and target_status not in ('Dikirim', 'Selesai'):
        flash("Permintaan pembaruan status pesanan tidak valid.", "error")
        return redirect(
            url_for('admin.admin_orders', order=order_id) if order_id else url_for('admin.admin_orders')
        )

    try:
        # Urutan lock konsisten F-03: Order -> Payment -> OrderCancellationRequest
        order = (
            Order.query
            .filter_by(id=order_id)
            .with_for_update()
            .first()
        )
        if not order:
            db.session.rollback()
            flash("Pesanan tidak ditemukan.", "error")
            return redirect(url_for('admin.admin_orders'))

        payment = (
            Payment.query
            .filter_by(order_id=order.id, user_id=order.user_id)
            .with_for_update()
            .first()
        )

        pending_cancel = (
            OrderCancellationRequest.query
            .filter_by(order_id=order.id, status='Menunggu Persetujuan')
            .with_for_update()
            .first()
        )

        if is_save_shipping:
            if order.status not in SHIPPING_EDITABLE_STATUSES:
                db.session.rollback()
                flash(
                    f"Informasi pengiriman tidak dapat diubah saat pesanan berstatus {order.status}.",
                    "warning",
                )
                return redirect(url_for('admin.admin_orders', order=order.id))

            if payment is None or payment.status != 'Disetujui':
                db.session.rollback()
                flash(
                    "Informasi pengiriman tidak dapat disimpan karena pembayaran belum berstatus Disetujui.",
                    "warning",
                )
                return redirect(url_for('admin.admin_orders', order=order.id))

            if pending_cancel is not None:
                db.session.rollback()
                flash(
                    "Informasi pengiriman tidak dapat disimpan karena terdapat permintaan pembatalan "
                    "yang menunggu persetujuan Admin.",
                    "warning",
                )
                return redirect(url_for('admin.admin_orders', order=order.id))

            validated_shipping, shipping_error = validate_shipping_input(
                request.form.get('courier_name', ''),
                request.form.get('tracking_number', ''),
                request.form.get('shipping_note', ''),
            )
            if shipping_error:
                db.session.rollback()
                flash(shipping_error, "warning")
                return redirect(url_for('admin.admin_orders', order=order.id))

            if (
                order.courier_name == validated_shipping['courier_name']
                and order.tracking_number == validated_shipping['tracking_number']
                and order.shipping_note == validated_shipping['shipping_note']
            ):
                db.session.rollback()
                flash(
                    "Informasi pengiriman sudah tersimpan dan tidak ada perubahan baru.",
                    "info",
                )
                return redirect(url_for('admin.admin_orders', order=order.id))

            now = datetime.now(timezone.utc).replace(tzinfo=None)
            order.courier_name = validated_shipping['courier_name']
            order.tracking_number = validated_shipping['tracking_number']
            order.shipping_note = validated_shipping['shipping_note']
            order.shipping_updated_at = now
            db.session.commit()

            logging.info(
                "ORDER SHIPPING UPDATED: Admin ID %s memperbarui pengiriman pesanan %s (kurir=%s)",
                admin_user.id,
                order.id,
                order.courier_name,
            )
            flash(
                f"Informasi pengiriman pesanan {order.id} berhasil disimpan.",
                "success",
            )
            return redirect(url_for('admin.admin_orders', order=order.id))

        expected_next = ORDER_ALLOWED_TRANSITIONS.get(order.status)
        if expected_next != target_status:
            db.session.rollback()
            flash(
                f"Transisi status pesanan dari {order.status} ke {target_status} tidak diperbolehkan.",
                "warning",
            )
            return redirect(url_for('admin.admin_orders', order=order.id))

        if payment is None or payment.status != 'Disetujui':
            db.session.rollback()
            flash(
                "Status pesanan tidak dapat diperbarui karena pembayaran belum berstatus Disetujui.",
                "warning",
            )
            return redirect(url_for('admin.admin_orders', order=order.id))

        if pending_cancel is not None:
            db.session.rollback()
            flash(
                "Status pesanan tidak dapat diperbarui karena terdapat permintaan pembatalan "
                "yang menunggu persetujuan Admin.",
                "warning",
            )
            return redirect(url_for('admin.admin_orders', order=order.id))

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if target_status == 'Dikirim':
            shipping_form_submitted = (
                request.form.get('shipping_form_submitted') == '1'
                or any(
                    field in request.form
                    for field in ('courier_name', 'tracking_number', 'shipping_note')
                )
            )
            if shipping_form_submitted:
                validated_shipping, shipping_error = validate_shipping_input(
                    request.form.get('courier_name', ''),
                    request.form.get('tracking_number', ''),
                    request.form.get('shipping_note', ''),
                )
                if shipping_error:
                    db.session.rollback()
                    flash(shipping_error, "warning")
                    return redirect(url_for('admin.admin_orders', order=order.id))

                order.courier_name = validated_shipping['courier_name']
                order.tracking_number = validated_shipping['tracking_number']
                order.shipping_note = validated_shipping['shipping_note']

            order.shipped_at = order.shipped_at or now
            order.shipping_updated_at = now
        elif target_status == 'Selesai':
            order.delivered_at = order.delivered_at or now
            order.shipping_updated_at = now

        previous_status = order.status
        order.status = target_status
        db.session.commit()

        logging.info(
            "ORDER STATUS UPDATED: Admin ID %s mengubah status pesanan %s dari %s menjadi %s",
            admin_user.id,
            order.id,
            previous_status,
            target_status,
        )
        flash(
            f"Status pesanan {order.id} berhasil diperbarui menjadi {target_status}.",
            "success",
        )

    except Exception:
        db.session.rollback()
        logging.exception(
            "UPDATE ORDER STATUS FAILED: admin_id=%s, order_id=%s, action_type=%s, target_status=%s",
            admin_user.id,
            order_id,
            action_type,
            target_status,
        )
        flash("Gagal memperbarui status pesanan.", "error")

    return redirect(url_for('admin.admin_orders', order=order_id))
